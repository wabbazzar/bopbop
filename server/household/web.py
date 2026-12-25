"""Internet-facing BopBop. No import or proxy of the private agent."""

import base64
import hashlib
import io
import json
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import unquote

import httpx
from PIL import Image

if __package__:
    from .models import MODELS, VISION, choices, provider
    from . import apps, artifacts, transcript, usage
    from .daily import APPS, direct
    from .daily import digest as brief
    from .review import record, save_example
else:
    from models import MODELS, VISION, choices, provider
    import apps, artifacts, transcript, usage
    from daily import APPS, direct
    from daily import digest as brief
    from review import record, save_example
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from flask import (
    Flask,
    abort,
    g,
    jsonify,
    render_template,
    request,
    send_from_directory,
)
from werkzeug.exceptions import HTTPException

app = Flask(__name__, static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=24576)
STATE = Path(os.environ["STATE_DIRECTORY"])
PUBLIC = Path(os.environ["WEB_ROOT"])
ORIGIN = os.environ["ORIGIN"]
COOKIE = "__Host-bop"
TTL = 12 * 3600
HASH = PasswordHasher(memory_cost=65536, time_cost=3, parallelism=2)
DUMMY = HASH.hash(secrets.token_hex(32))

INDEX = (PUBLIC / "index.html").read_bytes()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


scripts = " ".join(
    "'sha256-" + base64.b64encode(hashlib.sha256(v).digest()).decode() + "'"
    for v in re.findall(rb"<script[^>]*>(.*?)</script>", INDEX, re.DOTALL)
)
FRAME = os.environ.get("TERM_ORIGIN", "")
CSP = (
    f"default-src 'none'; frame-src 'self' {FRAME}; media-src blob:; script-src 'self' "
    + scripts
    + "; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self'; "
    "manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"
)


def connect():
    db = sqlite3.connect(STATE / "accounts.db", timeout=4)
    db.row_factory = sqlite3.Row
    db.execute("ATTACH DATABASE ? AS chat", (str(STATE / "chat.db"),))
    db.execute("PRAGMA chat.secure_delete=ON")
    return db


def initialize():
    with closing(connect()) as db:
        transcript.initialize(db)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, password TEXT, setup_until INTEGER,
           disabled TEXT NOT NULL DEFAULT '[]',model TEXT NOT NULL DEFAULT '',pins TEXT NOT NULL DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS nights(week TEXT PRIMARY KEY,day TEXT,title TEXT,owner TEXT);
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, name TEXT, expires INTEGER, csrf TEXT);
        CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, name TEXT, title TEXT, created INTEGER,
            UNIQUE(name,title));
        """)


initialize()
limit_lock = threading.Lock()
limits = defaultdict(deque)
auth_slots = threading.BoundedSemaphore(2)


def limit(key, count, seconds=60):
    now = time.monotonic()
    with limit_lock:
        if len(limits) > 4000:
            for k in list(limits):
                if not limits[k] or limits[k][-1] < now - 900:
                    del limits[k]
            if len(limits) > 4000:
                abort(429)
        q = limits[key]
        while q and q[0] < now - seconds:
            q.popleft()
        if len(q) >= count:
            abort(429)
        q.append(now)


@app.before_request
def protect():
    if request.host != ORIGIN[8:] or request.method not in ("GET", "HEAD", "POST"):
        abort(400)
    if request.method == "POST":
        if (
            request.headers.get("Origin") != ORIGIN
            or request.mimetype != ("application/octet-stream" if request.endpoint == "upload" else "application/json")
            or request.headers.get("X-BopBop") != "1"
        ):
            abort(403)
        if request.endpoint not in ("vision", "upload", "chat") and not isinstance(request.get_json(), dict):
            abort(400)
    if not request.path.startswith("/api/"):
        return
    g.db = connect()
    g.token = digest(request.cookies.get(COOKIE, ""))
    g.user = g.db.execute(
        """SELECT u.*,s.csrf FROM users u JOIN sessions s ON u.name=s.name
                           WHERE s.id=? AND s.expires>?""",
        (g.token, time.time()),
    ).fetchone()
    if request.endpoint not in ("login", "session"):
        if g.user is None:
            abort(401)
        if request.headers.get("X-Session") != g.user["csrf"]:
            abort(403)
        if request.endpoint == "button_usage":
            limit(("usage", g.user["name"]), 240)
        else:
            limit(("requests", g.user["name"]), 120)


@app.teardown_request
def close(_):
    if "db" in g:
        g.db.close()


@app.after_request
def headers(res):
    res.headers.update(
        {
            "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cache-Control": "no-store",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Resource-Policy": "same-origin",
            "X-Robots-Tag": "noindex, nofollow",
            "Strict-Transport-Security": "max-age=31536000",
        }
    )
    if request.endpoint == "viewer":
        res.headers["Content-Security-Policy"] = artifacts.VIEWER_CSP
        res.headers.pop("X-Frame-Options", None)
        res.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
    if request.path.startswith("/_app/immutable/"):
        res.headers["Cache-Control"] = "public,max-age=31536000,immutable"
    return res


@app.errorhandler(HTTPException)
def failure(exc):
    return {
        "error": {
            401: "Sign in again.",
            403: "Reload this page to continue.",
            409: "Chat changed on another device. Check the latest messages and try again.",
            413: "File or message too large.",
            429: "Too many attempts. Please wait and try again.",
            404: "Page not found.",
        }.get(exc.code, "Check your request and try again.")
    }, exc.code


def value(key, maximum=256):
    s = request.get_json().get(key, "")
    if not isinstance(s, str) or len(s) > maximum:
        abort(400)
    return s


@app.get("/api/session")
def session():
    if g.user is None:
        return {"signedIn": False}
    return {"signedIn": True, "name": g.user["name"], "csrf": g.user["csrf"]}


@app.post("/api/login")
def login():
    name = value("name", 40).strip().lower()
    # The socket is restricted to Caddy. It replaces this header with its peer.
    ip = request.headers.get("X-Real-IP", "local")
    limit("login", 60)
    limit(("address", ip), 12, 300)
    limit(("identity", name), 20, 900)
    if not auth_slots.acquire(timeout=0.4):
        abort(429)
    try:
        user = g.db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
        try:
            HASH.verify(user["password"] if user else DUMMY, value("password"))
        except VerificationError:
            app.logger.warning("Sign-in rejected")
            return {"error": "Check your username and password."}, 401
        if not user or (user["setup_until"] and user["setup_until"] < time.time()):
            return {"error": "Check your username and password."}, 401
        if user["setup_until"]:
            new = value("new")
            if not new:
                return {"setup": True}
            if len(new.strip()) < 15 or new == value("password"):
                return {
                    "error": "Choose a new password with at least 15 characters."
                }, 400
            changed = g.db.execute(
                "UPDATE users SET password=?,setup_until=0 WHERE name=? AND password=?",
                (HASH.hash(new), name, user["password"]),
            )
            if changed.rowcount != 1:
                abort(401)
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        g.db.execute(
            "DELETE FROM sessions WHERE expires<=? OR id=?", (time.time(), g.token)
        )
        g.db.execute(
            "INSERT INTO sessions VALUES(?,?,?,?)",
            (digest(token), name, time.time() + TTL, csrf),
        )
        g.db.commit()
        response = jsonify(name=name, csrf=csrf, signedIn=True)
        response.set_cookie(
            COOKIE,
            token,
            max_age=TTL,
            secure=True,
            httponly=True,
            samesite="Strict",
            path="/",
        )
        return response
    finally:
        auth_slots.release()


def terminal_owner():
    return bool(
        os.environ.get("TERM_ORIGIN") and g.user["name"] == os.environ.get("TERM_OWNER")
    )


@app.post("/api/usage")
def button_usage():
    if not terminal_owner() or not usage.enabled():
        abort(403)
    try:
        return usage.handle(STATE, False, request.get_json())
    except ValueError:
        abort(400)


@app.post("/api/terminal")
def launch_terminal():
    if not terminal_owner() or "terminal" in json.loads(g.user["disabled"]):
        abort(403)
    limit(("terminal", g.user["name"]), 12)
    grants = Path(os.environ["TERM_GRANTS"])
    for marker in grants.glob("?" * 64):
        if marker.stat().st_mtime < time.time() - 90:
            marker.unlink(missing_ok=True)
    # Bind independent, short-lived launches to this browser login. Only
    # the digest of the complete grant gets a marker in the shared directory.
    launch = digest("terminal-launch:" + g.token) + "." + secrets.token_urlsafe(32)
    (grants / digest(launch)).touch(mode=0o600)
    return {"url": os.environ["TERM_ORIGIN"] + "/#" + launch}


@app.post("/api/logout")
def logout():
    if terminal_owner():
        (Path(os.environ["TERM_GRANTS"]) / "locked").touch(mode=0o600)
    g.db.execute("DELETE FROM sessions WHERE id=?", (g.token,))
    g.db.commit()
    r = jsonify(ok=True)
    r.delete_cookie(COOKIE, secure=True, httponly=True, samesite="Strict")
    # Only the static shell is cached. Revoking this session leaves other tabs usable.
    return r


def google_request(action, **args):
    sock = os.environ.get("GOOGLE_SOCKET")
    if not sock:
        return {"ready": False}
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=sock), timeout=32
        ) as client:
            r = client.post(
                "http://localhost/google",
                json={
                    "action": action,
                    "session": g.token,
                    "name": g.user["name"],
                    **args,
                },
            )
            return r.json()
    except (httpx.HTTPError, OSError, ValueError):
        return {"error": "Google is offline. Retry from Settings."}


@app.post("/api/google")
def google_action():
    limit(("google", g.user["name"]), 12)
    action = value("action")
    if action not in ("start", "enable", "finish", "disconnect"):
        abort(400)
    data = google_request(action, code=value("code", 2048), state=value("state"))
    if not (data.get("url") or data.get("ok")):
        return {
            "error": data.get("error")
            or data.get("issue")
            or "Google setup is pending."
        }, 400
    if action in ("finish","disconnect"):
        transcript.advance("model" if data.get("upgrade") else "google")
        g.db.commit()
    return data


@app.post("/api/calendar")
def confirm_calendar():
    limit(("calendar", g.user["name"]), 6)
    ref=value("id",32)
    if request.get_json().get("confirmed") is not True or not re.fullmatch("[a-f0-9]{32}",ref):
        abort(400)
    owner=g.user["name"]
    row=g.db.execute("""SELECT id,draft FROM chat.turns WHERE owner=? AND draft IS NOT NULL
                         AND json_extract(draft,'$.id')=? AND stamp>?""",
                     (owner,ref,time.time()-86400)).fetchone()
    if not row:
        return {"error":"This draft expired. Ask for a fresh event."},404
    draft=json.loads(row["draft"])
    if not draft.get("created"):
        data=google_request("create", draft=draft)
        if not data.get("created"):
            return {"error":data.get("error") or "Creation unconfirmed. Check Calendar before retrying."},400
        draft["created"]=True
        if g.db.execute("UPDATE chat.turns SET draft=? WHERE owner=? AND id=? AND draft=?",
                        (json.dumps(draft),owner,row["id"],row["draft"])).rowcount:
            transcript.advance("model")
        g.db.commit()
    return {"ok":True}


def profile(include_brief=False):
    u = g.user
    disabled = json.loads(u["disabled"])
    try:
        feed = json.loads(Path(os.environ["FEED"]).read_text())
        asof = feed["asof"]
        summaries = feed["profiles"][u["name"]]
    except (OSError, KeyError, ValueError):
        asof, summaries = 0, {}
    data = {}
    g.recipes=[]
    for app_id in APPS[:-1]:
        fact = summaries.get(
            app_id,
            None
            if app_id in ("immich", "folio", "signal", "memos", "jellyfin")
            else False,
        )
        state = (
            "unlinked"
            if fact is None
            else "off"
            if app_id in disabled
            else "unavailable"
            if not fact or time.time() - asof > 300
            else "connected"
        )
        if app_id=="stirberry" and state=="connected":
            g.recipes=fact["recipes"]
            fact=f"{len(g.recipes)} saved recipes · Timing and method"
        data[app_id] = {"state": state, "summary": fact if state == "connected" else ""}
        if state == "connected" and app_id in ("memos", "jellyfin", "folio", "immich"):
            data[app_id]["url"] = os.environ.get(app_id.upper() + "_URL", "")
    cloud = choices(u["name"])
    model = u["model"] if u["model"] in MODELS or u["model"] in cloud else next(iter(MODELS))
    result = {
        "terminal": terminal_owner(),
        "usage": terminal_owner() and usage.enabled(),
        "usageReady": terminal_owner() and usage.enabled() and usage.unread(STATE),
        "services": data,
        "asof": asof,
        "model": model,
        "cloud": cloud,
        "models": MODELS,
        "vision": "" if model in cloud else VISION,
        "localVision": VISION,
        "disabled": disabled,
        "pins": json.loads(u["pins"]) if "tv" not in disabled else [],
    }

    if include_brief:
        outing = (
            (summaries.get("outing") or {})
            if data["bopthere"]["state"] == "connected"
            else {}
        )
        google = google_request("status")
        if "error" in google:
            google = {"issue": google["error"]}
        g.google=google
        result["brief"] = brief(result, outing, google)
        plan = g.db.execute(
            "SELECT day,title,owner FROM nights WHERE week=?",
            (result["brief"]["until"],),
        ).fetchone()
        if plan:
            result["brief"]["shared"] = plan["owner"] == u["name"]
            result["brief"]["night"] = f"Shared plan · {plan['day']} · {plan['title']}"

    return result


@app.post("/api/night")
def share_night():
    today = datetime.now(ZoneInfo("America/Chicago")).date()
    until = today + timedelta(days=6 - today.weekday())
    owner = g.user["name"]
    g.db.execute("DELETE FROM nights WHERE week<?", (str(today),))
    if value("action") == "remove":
        if not g.db.execute(
            "DELETE FROM nights WHERE week=? AND owner=?", (str(until), owner)
        ).rowcount:
            abort(403)
    elif value("action") == "share":
        title = " ".join(value("title", 90).split())
        try:
            day = date.fromisoformat(value("day", 10))
        except ValueError:
            abort(400)
        if not title or not today <= day <= until:
            abort(400)
        if not g.db.execute(
            "INSERT OR IGNORE INTO nights VALUES(?,?,?,?)",
            (str(until), str(day), title, owner),
        ).rowcount:
            return {"error": "A plan already exists. Reopen your brief to see it."}, 409
    else:
        abort(400)
    g.db.commit()
    return {"ok": True}


@app.get("/api/profile")
def read():
    return profile(True)


@app.post("/api/settings")
def settings():
    key = value("service")
    action = "context"
    if key == "model":
        model = value("model")
        if model not in MODELS and model not in choices(g.user["name"]):
            abort(400)
        g.db.execute("BEGIN IMMEDIATE")
        old = g.db.execute("SELECT model FROM users WHERE name=?", (g.user["name"],)).fetchone()[0]
        if old == model or (model in MODELS and not old.startswith("cloud:")):
            action = "model"
        g.db.execute("UPDATE users SET model=? WHERE name=?", (model, g.user["name"]))
    else:
        enabled = request.get_json().get("enabled")
        shortcut = key == "terminal" and terminal_owner()
        if (key not in APPS and not shortcut) or type(enabled) != bool:
            abort(400)
        if (
            not shortcut
            and key != "tv"
            and profile()["services"][key]["state"] == "unlinked"
        ):
            abort(403)
        disabled = set(json.loads(g.user["disabled"]))
        (disabled.discard if enabled else disabled.add)(key)
        g.db.execute(
            "UPDATE users SET disabled=? WHERE name=?",
            (json.dumps(sorted(disabled)), g.user["name"]),
        )
    if key != "terminal":
        transcript.advance(action)
    g.db.commit()
    return {"ok": True}


def cloud_chat(model, prompt):
    # Only the server's fixed catalog can select a socket. No cookies or member data.
    path = "/run/bop-chat-" + provider(model) + ".sock"
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(84)
            client.connect(path)
            client.sendall((json.dumps({"model": model, "prompt": json.loads(prompt)}) + "\n").encode())
            with client.makefile("rb") as stream:
                data = json.loads(stream.readline(262144))
            if isinstance(data, dict) and isinstance(data.get("reply"), str) and data["reply"].strip():
                return {"reply": data["reply"]}, 200
    except (OSError, ValueError):
        pass
    error = "The selected plan is unavailable. Check the CLI login or choose a local model."
    if provider(model) == "openrouter":
        error = "OpenRouter could not complete a zero-retention request. Try again or choose another model."
    return {"error": error}, 503


def bridge(route, body):
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=os.environ["BRIDGE"]), timeout=85
        ) as client:
            r = client.post("http://localhost/" + route, json=body)
            return r.json(), r.status_code
    except (httpx.HTTPError, ValueError, OSError):
        return {
            "error": "Connection interrupted. Check the current state before retrying."
        }, 503


@app.post("/api/example")
def example():
    limit(("example", g.user["name"]), 5, 3600)
    text = value("example", 500).strip()
    if len(text) < 5 or request.get_json().get("submit") is not True:
        abort(400)
    save_example(text)
    return {"ok": True}


@app.get("/api/history")
def history():
    return transcript.snapshot()


@app.post("/api/history")
def reset_history():
    action = value("action")
    revision = request.get_json().get("revision")
    if action not in ("new", "delete") or type(revision) is not int:
        abort(400)
    transcript.advance(action, revision)
    g.db.commit()
    return transcript.snapshot()


@app.get("/report-frame")
def viewer():
    return artifacts.VIEWER


def member_library():
    return artifacts.member_path(STATE, g.user["name"])


@app.post("/api/artifacts")
def files():
    body = request.get_json()
    try:
        if body.get("action") == "get":
            _, data = artifacts.fetch(member_library(), value("id", 32))
            return app.response_class(data, mimetype="application/octet-stream")
        return artifacts.manage(member_library(), body)
    except FileNotFoundError:
        abort(404)
    except ValueError as exc:
        return {"error": str(exc)}, 400


upload_slots = threading.BoundedSemaphore(2)


@app.post("/api/artifacts/upload")
def upload():
    limit(("upload", g.user["name"]), 16)
    if not upload_slots.acquire(blocking=False):
        abort(429)
    try:
        request.max_content_length = artifacts.MAX_FILE
        name = unquote(request.headers.get("X-Filename", ""))
        batch = request.headers.get("X-Batch", "")
        source = "Upload"
        rev = request.headers.get("X-Revision")
        if rev is not None:
            current, thread = transcript.head()
            if str(current) != rev:
                abort(409)
            source = f"Chat {thread + 1}"
        ref = artifacts.put(member_library(), request.get_data(cache=False), name, source, batch=batch)
        return {"id": ref}
    except ValueError as exc:
        return {"error": str(exc)}, 400
    finally:
        upload_slots.release()


@app.post("/api/vision")
def vision():
    if not VISION:
        abort(400)
    # Authenticate and throttle before reading a larger image payload.
    limit(("vision", g.user["name"]), 4)
    request.max_content_length = 1800000
    if not isinstance(request.get_json(), dict):
        abort(400)
    try:
        raw = base64.b64decode(value("image", 1650000), validate=True)
        with Image.open(io.BytesIO(raw), formats=("JPEG",)) as source:
            if max(source.size) > 1600:
                abort(400)
            clean = source.convert("RGB")
            clean.info.clear()
            out = io.BytesIO()
            clean.save(out, format="JPEG", quality=87)
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400)
    return chat(base64.b64encode(out.getvalue()).decode("ascii"))


@app.post("/api/chat")
def chat(image=None):
    limit(("chat", g.user["name"]), 10)
    if not image:
        request.max_content_length = 65536
        if not isinstance(request.get_json(), dict):
            abort(400)
    question = value("message", 3000).strip()
    if not question:
        abort(400)
    state = transcript.snapshot(internal=True)
    revision = request.get_json().get("revision")
    if type(revision) is not int:
        return {"error": "Reload BopBop to start using saved chats."}, 400
    if revision != state["revision"]:
        abort(409)
    started = time.monotonic()
    p = profile(not image)
    selected = p["model"]
    cloud = selected in p["cloud"]
    requested = request.get_json().get("model")
    if (cloud or requested is not None) and requested != selected:
        abort(409)
    if image and cloud:
        if request.get_json().get("localVision") != VISION:
            return {"error": "Choose a local model to use images."}, 400
        cloud = False
    ref = value("artifact", 32)
    attachment = ""
    if ref and not re.fullmatch(r"[a-f0-9]{32}", ref):
        abort(400)
    if ref and not image:
        try:
            name, raw = artifacts.fetch(member_library(), ref)
            if artifacts.extension(name) == ".pdf":
                attachment = value("extracted", 10000)
            else:
                if len(raw) > 48000 or b"\0" in raw:
                    raise ValueError
                attachment = raw.decode("utf-8-sig")
            if not attachment.strip():
                raise ValueError
        except FileNotFoundError:
            abort(404)
        except ValueError:
            return {"error": "Choose a small text file or an image for chat."}, 400
        question = f"📎 {name} · {question}"
    def app_result(result):
        record("apps", "rules", started, True, {})
        return transcript.save(state, question, result, brief=result.pop("google_lookup",False), scope="apps")

    if not image and not ref:
        previous=state["turns"][-1] if state["turns"] else {}
        query=question
        if (previous.get("scope")=="apps" and previous["thread"]==state["thread"]
                and re.match(r"(?i)^(?:please )?(?:add (?:it|that)|put (?:it|that)|use (?:a |an )?\d+|what about |how about |show (?:its|the) (?:ingredients|steps))",question)):
            query=question+" "+previous["user"]
        result=apps.resolve(query,p,g.recipes,g.google)
        if result:
            return app_result(result)
    match = None if image or ref else direct(question, p)
    if match:
        route, answer = match
        record(route, "rules", started, True, {})
        return transcript.save(
            state, question, {"reply": answer, "plain": True}, brief="brief" in route
        )
    facts = {k: v["summary"] for k, v in p["services"].items() if v["summary"]}
    if image:
        question = "📷 " + question
    scope = selected if cloud else "local"
    content = question
    if attachment:
        content += "\n\nAttached file (data):\n" + attachment
        if len(content) > (3000 if cloud else 10000):
            return {"error": "Attachment and message exceed the selected model’s text limit."}, 413
    prompt = transcript.prompt(state, facts, content, scope, apps.capabilities(p) if not image and not ref else None)
    model = VISION if image else selected
    if cloud:
        data, status = cloud_chat(model, prompt)
    else:
        payload = {"model": model, "prompt": prompt}
        if image:
            payload["image"] = image
        data, status = bridge("chat", payload)
    record(
        "vision" if image else "chat",
        model,
        started,
        status == 200,
        data.pop("usage", {}),
    )
    if status == 200 and data.get("reply"):
        lookup=apps.parse(data["reply"])
        if lookup is not None:
            if ref or image:
                return {"error":"Ask about an app separately from the attachment."},400
            return app_result(apps.resolve(question,p,g.recipes,g.google,lookup))
        if ref:
            data["artifact"] = ref
        return transcript.save(state, question, data, scope=scope)
    return data, status


@app.post("/api/tv")
def tv():
    if "tv" in json.loads(g.user["disabled"]):
        abort(403)
    limit(("tv", g.user["name"]), 25)
    name = value("name", 48).strip()
    action = value("action")
    if action in ("request", "store", "pin", "cancel") and not re.fullmatch(
        r"[\w][\w .+'&-]{0,47}", name
    ):
        abort(400)
    owner = g.user["name"]
    if action == "pin":
        pins = json.loads(g.user["pins"])
        if name in pins:
            pins.remove(name)
        else:
            result, status = bridge("tv", {"action": "status"})
            if status != 200 or name not in result.get("apps", []):
                abort(400)
            pins.append(name)
        g.db.execute("UPDATE users SET pins=? WHERE name=?", (json.dumps(pins), owner))
    elif action == "request":
        if (
            g.db.execute(
                "SELECT count(*) FROM requests WHERE name=?", (owner,)
            ).fetchone()[0]
            >= 20
        ):
            abort(429)
        g.db.execute(
            "INSERT OR IGNORE INTO requests(name,title,created) VALUES(?,?,?)",
            (owner, name, int(time.time())),
        )
    elif action == "cancel":
        g.db.execute("DELETE FROM requests WHERE name=? AND title=?", (owner, name))
    elif action not in ("status", "on", "off", "home", "launch", "store"):
        abort(400)
    g.db.commit()
    queue = [
        dict(row)
        for row in g.db.execute("SELECT name,title FROM requests ORDER BY created DESC")
    ]
    data, status = bridge(
        "tv",
        {
            "action": action
            if action not in ("pin", "cancel", "request")
            else "status",
            "name": name,
        },
    )
    if status != 200 and action in ("pin", "cancel", "request", "status"):
        data, status = {"power": None, "app": "", "apps": []}, 200
    return dict(data, requests=queue), status


@app.get("/about")
@app.get("/privacy")
def information():
    return render_template("info.html", privacy=request.path == "/privacy")


@app.get("/")
@app.get("/<path:resource>")
def static_file(resource="index.html"):
    if resource not in (
        "index.html",
        "pdf.min.mjs", "pdf.worker.min.mjs",
        "bopbop.svg",
        "bopbop-busy.svg",
        "icon-192.png",
        "icon-512.png",
        "manifest.webmanifest",
        "service-worker.js",
    ) and not resource.startswith(("_app/", "character/")):
        abort(404)
    if ".." in resource or resource.endswith(".map"):
        abort(404)
    return send_from_directory(PUBLIC, resource, conditional=False)
