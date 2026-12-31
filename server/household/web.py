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
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx
from PIL import Image

if __package__:
    from . import (
        agent,
        apps,
        artifacts,
        brief_changes,
        connected,
        library,
        mail_filters,
        recall,
        search,
        toolbox,
        transcript,
        usage,
    )
    from .daily import APPS, brief_period, direct, evening, morning_prep
    from .daily import digest as brief
    from .models import MODELS, VISION, choices, provider
    from .review import record, save_example
else:
    import agent
    import apps
    import artifacts
    import brief_changes
    import connected
    import library
    import mail_filters
    import recall
    import search
    import toolbox
    import transcript
    import usage
    from daily import APPS, brief_period, direct, evening, morning_prep
    from daily import digest as brief
    from models import MODELS, VISION, choices, provider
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
TTL = 30 * 24 * 3600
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
        toolbox.initialize(db)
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
active_turns = set()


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
    if "active_turn" in g:
        with limit_lock:
            active_turns.discard(g.active_turn)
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
    if action not in ("start", "enable", "enable_filters", "finish", "disconnect"):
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
    if draft.get("kind") not in (None, "event"):
        abort(404)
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


@app.post("/api/gmail-filter")
def confirm_gmail_filter():
    owner = g.user["name"]
    limit(("gmail-filter", owner), 6)
    fields = request.get_json().copy()
    ref = fields.pop("id", None)
    if (
        fields.pop("confirmed", None) is not True
        or not isinstance(ref, str)
        or not re.fullmatch("[a-f0-9]{32}", ref)
        or set(fields) != {"sender", "subject", "label", "archive"}
    ):
        abort(400)
    if not mail_filters.valid_filter(fields):
        return {
            "error": "Enter a sender email or subject phrase and a custom label. "
            "Use a simple label name such as Reports."
        }, 400
    row = g.db.execute(
        """SELECT id,draft FROM chat.turns WHERE owner=? AND scope='apps'
           AND thread=(SELECT thread FROM chat.head WHERE owner=?)
           AND json_extract(draft,'$.id')=? AND stamp>?""",
        (owner, owner, ref, time.time() - 86400),
    ).fetchone()
    if not row:
        return {"error": "This draft expired. Ask for a fresh filter."}, 404
    draft = json.loads(row["draft"])
    if draft.get("kind") != "filter":
        abort(404)
    if draft.get("created"):
        if any(draft.get(k) != v for k, v in fields.items()):
            return {"error": "This filter was already saved with different settings."}, 409
        return {"ok": True}
    uncertain = {"error": "Filter creation unconfirmed. Check Gmail before making another filter."}
    if draft.get("submitted"):
        return uncertain, 409
    status = google_request("status")
    if (
        status.get("linked") is not True
        or status.get("filters") is not True
        or not draft.get("binding")
        or status.get("binding") != draft["binding"]
    ):
        return {"error": "Check Gmail filter access for this account in Settings."}, 403

    # Claim exactly this review before contacting Google. A timeout may hide a
    # successful write, so even a concurrent tab must never resubmit the draft.
    reviewed = dict(fields, kind="filter", id=ref, binding=draft["binding"])
    claimed = json.dumps(dict(reviewed, submitted=True))
    if not g.db.execute(
        """UPDATE chat.turns SET draft=? WHERE owner=? AND id=? AND draft=? AND scope='apps'
           AND thread=(SELECT thread FROM chat.head WHERE owner=?) AND stamp>?""",
        (claimed, owner, row["id"], row["draft"], owner, time.time() - 86400),
    ).rowcount:
        return {"error": "This review changed. Check Chat and Gmail."}, 409
    transcript.advance("model")
    g.db.commit()
    result = google_request("create_filter", draft=reviewed)
    if result.get("created") is not True:
        return uncertain, 502
    completed = json.dumps(dict(reviewed, submitted=True, created=True))
    if g.db.execute(
        "UPDATE chat.turns SET draft=? WHERE owner=? AND id=? AND draft=?",
        (completed, owner, row["id"], claimed),
    ).rowcount:
        transcript.advance("model")
    g.db.commit()
    return {"ok": True}


@app.post("/api/recipe-note")
def confirm_recipe_note():
    limit(("recipe-note", g.user["name"]), 8)
    ref, text = value("id", 32), value("text", 1000).strip()
    if not text or request.get_json().get("confirmed") is not True:
        abort(400)
    if not profile()["recipeNotes"]:
        abort(403)
    row = g.db.execute(
        """SELECT id,draft FROM chat.turns WHERE owner=? AND scope='apps'
           AND json_extract(draft,'$.id')=? AND stamp>?""",
        (g.user["name"], ref, time.time()-86400),
    ).fetchone()
    if not row:
        abort(404)
    draft = json.loads(row["draft"])
    if draft.get("kind") != "note" or not any(
        r.get("id") == draft["recipe"] and r["name"] == draft["title"] for r in g.recipes
    ):
        abort(404)
    if draft.get("created"):
        if draft["text"] != text:
            abort(409)
        return {"ok":True}
    result, status = bridge("recipe-notes", {
        "recipe":draft["recipe"], "title":draft["title"], "token":ref, "text":text,
    })
    if status != 200 or not result.get("created"):
        return {"error":result.get("error") or "Check the note in Stirberry."}, 503
    draft.update(created=True, text=text)
    if g.db.execute("UPDATE chat.turns SET draft=? WHERE id=? AND owner=? AND draft=?",
                    (json.dumps(draft), row["id"], g.user["name"], row["draft"])).rowcount:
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
    g.tool_records=feed.get("details",{}).get(u["name"],{}) if asof and time.time()-asof<=300 else {}
    g.tool_bindings = feed.get("bindings", {}).get(u["name"], {}) if asof and time.time()-asof <= 300 else {}
    g.recipes=[]
    bot_enabled = os.getenv("BOPBOP_HOME_NAUGHTYBOT") == "1"
    for app_id in APPS[:-1]:
        if app_id == "naughtybot":
            state = (
                "unlinked"
                if not bot_enabled
                else "off" if app_id in disabled else "connected"
            )
            data[app_id] = {
                "state": state,
                "summary": "Brave Search · Proton VPN" if state == "connected" else "",
            }
            if (
                state == "connected"
                and terminal_owner()
                and os.environ.get("NAUGHTYBOT_URL")
            ):
                data[app_id]["url"] = os.environ["NAUGHTYBOT_URL"]
            continue
        if library.requests_only(u["name"], app_id):
            g.tool_records.pop(app_id, None)
            g.tool_bindings.pop(app_id, None)
            state = "connected" if asof and 0 <= time.time() - asof <= 300 else "unavailable"
            if not toolbox.enabled(app_id):
                state = "unlinked"
            elif app_id in disabled:
                state = "off"
            data[app_id] = {
                "state": state,
                "requestsOnly": True,
                "summary": "Library requests only" if state == "connected" else "",
            }
            continue
        fact = summaries.get(
            app_id,
            (
                None
                if app_id in ("immich", "folio", "signal", "memos", "jellyfin", "stirberry")
                else False
            ),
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
        if state == "connected" and app_id in ("memos", "jellyfin", "folio", "immich", "stirberry"):
            data[app_id]["url"] = os.environ.get(app_id.upper() + "_URL", "")
    cloud = choices(u["name"])
    model = u["model"] if u["model"] in MODELS or u["model"] in cloud else next(iter(MODELS))
    if model in search.NATIVE:
        route = search.NATIVE[model] if os.getenv("BOPBOP_HOME_SEARCH") == "1" else ""
    else:
        route = "NaughtyBot" if data["naughtybot"]["state"] == "connected" else ""
    result = {
        "terminal": terminal_owner(),
        "usage": terminal_owner() and usage.enabled(),
        "usageReady": terminal_owner() and usage.enabled() and usage.unread(STATE),
        "services": data,
        "agents": connected.specialists(u["name"], data, disabled, cloud),
        "toolApps": [k for k in apps.LABELS if toolbox.enabled(k)],
        "autoCalendar": toolbox.enabled("calendar","create_event"),
        "recipeNotes": bool(data["stirberry"].get("url") and os.getenv("BOPBOP_STIRBERRY_NOTES") == "1"),
        "asof": asof,
        "model": model,
        "cloud": cloud,
        "models": MODELS,
        "vision": model if model in ("cloud:claude", "cloud:codex") else VISION,
        "webSearch": route,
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
        g.google = google = brief_changes.extract(google)
        result["brief"] = brief(result, outing, google)
        result["brief"]["day"][:0] = morning_prep(google, g.recipes)
        result["brief"]["evening"]=evening(google,g.recipes)
        if data["stirberry"]["state"] == "unavailable" and os.getenv("BOPBOP_STIRBERRY_NOTES")=="1":
            result["brief"]["evening"].append("Stirberry is unavailable. Check recipe timing directly.")
        result["brief"]["showEvening"]=datetime.now(ZoneInfo("America/Chicago")).hour>=17
        pending = g.db.execute(
            """SELECT operation FROM chat.operations WHERE owner=? AND receipt IS NULL
               AND stamp>=?""",(u["name"],int(time.time())-86400)
        )
        enabled=set(apps.capabilities(result)["enabled"])
        count=sum(row[0].split(".")[0] in enabled for row in pending)
        if count:
            result["brief"]["evening"].insert(0,
                f"Check app activity · {count} unverified in the past day. Check the app before retrying.")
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


def prepare_briefs(now=None):
    """Run only from the local timer. No model, external delivery or app writes."""
    now = now or datetime.now(ZoneInfo("America/Chicago"))
    if now.hour < 6:
        return 0
    edition = "evening" if now.hour >= 17 else "morning"
    with closing(connect()) as db:
        names = [r[0] for r in db.execute("SELECT name FROM users WHERE COALESCE(setup_until,0)=0")]
    saved = 0
    for name in names:
        with app.app_context(), closing(connect()) as db:
            g.db = db
            g.user = {"name":name}
            revision = transcript.head()[0]
            g.user = db.execute("SELECT * FROM users WHERE name=? AND COALESCE(setup_until,0)=0", (name,)).fetchone()
            if g.user is None:
                continue
            g.token = ""  # The Google status read needs no interactive login session.
            card = profile(True)["brief"]
            if card["date"] != now.date().isoformat():
                continue
            saved += transcript.remember_brief(card, revision, edition)
    print("Brief archives refreshed", edition, saved, "of", len(names), flush=True)
    return saved


@app.get("/api/profile")
def read():
    revision = transcript.head()[0]
    result = profile(True)
    result["toolHelp"] = connected.descriptions(result, revision, bridge, google_request)
    transcript.remember_brief(result["brief"], revision)
    return result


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
    elif key == "specialist":
        source, mode = value("app"), value("mode")
        if mode not in ("auto","ask","off") or source not in profile()["agents"]:
            abort(400)
        g.db.execute("BEGIN IMMEDIATE")
        row=g.db.execute("SELECT disabled FROM users WHERE name=?", (g.user["name"],)).fetchone()
        disabled=set(json.loads(row[0]))-{"auto."+source,"agent."+source}
        if mode!="auto":
            disabled.add(("auto." if mode=="ask" else "agent.")+source)
        g.db.execute("UPDATE users SET disabled=? WHERE name=?", (json.dumps(sorted(disabled)),g.user["name"]))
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
        if not enabled and key in ("quizly", "bopthere","stirberry"):
            action = "disconnect"
        g.db.execute(
            "UPDATE users SET disabled=? WHERE name=?",
            (json.dumps(sorted(disabled)), g.user["name"]),
        )
        if not enabled and key in ("memos", "stirberry"):
            toolbox.forget_references(g.db, g.user["name"], key)
    if key != "terminal":
        transcript.advance(action)
    g.db.commit()
    return {"ok": True}


def cloud_chat(model, prompt, image=None):
    # Only the server's fixed catalog can select a socket. No cookies or member data.
    path = "/run/bop-chat-" + provider(model) + ".sock"
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(84)
            client.connect(path)
            packet = {"model": model, "prompt": json.loads(prompt)}
            if image:
                if model not in ("cloud:claude", "cloud:codex"):
                    abort(400)
                packet["image"] = image
            client.sendall((json.dumps(packet) + "\n").encode())
            with client.makefile("rb") as stream:
                data = json.loads(stream.readline(262144))
            if isinstance(data, dict) and isinstance(data.get("reply"), str) and data["reply"].strip():
                response = {"reply": data["reply"]}
                if type(data.get("usage")) is dict:
                    response["usage"] = {k:v for k,v in data["usage"].items()
                                         if k in ("in","out","cost") and type(v) in (int,float) and 0<=v<10**9}
                return response, 200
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
    turn = request.headers.get("X-Turn")
    if turn is not None:
        if not re.fullmatch("[a-f0-9]{32}", turn):
            abort(400)
        key = (g.user["name"], turn)
        with limit_lock:
            if key in active_turns:
                return {"pending": True}
        if not saved_turn(key):
            return {"pending": False}
    return transcript.snapshot()


def saved_turn(key):
    return g.db.execute(
        "SELECT 1 FROM chat.turns WHERE owner=? AND request_id=?", key
    ).fetchone() is not None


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


def act(p, state, question, scope, app_result, infer, started, native, bot):
    """Give the selected model this member's tools, then save one answer."""
    task = connected.build_task(state, p, bridge, question, google_request)
    if p["recipeNotes"] and toolbox.enabled("stirberry"):
        try:
            connected.cookbook_tools(task, bridge)
        except (toolbox.Stop, ValueError, TypeError, KeyError):
            pass  # The rest of the household still works without the cookbook.
    result = agent.respond(task, state, p, g.google, question, infer, web=bool(native and p["webSearch"]))
    if "BOPBOP_SEARCH" in result["reply"]:
        if bot and not native and "appRefs" not in result:
            result["reply"], result["pending"] = search.suggestion(result["reply"])
        else:
            result["reply"] = result["reply"].partition("BOPBOP_SEARCH")[0].strip() or "I couldn’t answer that."
    if "appRefs" in result:
        return app_result(result)
    outcome = result.pop("tool_outcome")
    record("chat", p["model"], started, outcome == "completed", {})
    if outcome == "unavailable":
        return {"error": result["reply"]}, 503
    return transcript.save(state, question, result, scope=scope)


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
    turn = request.get_json().get("requestId")
    if turn is not None:
        if not isinstance(turn, str) or not re.fullmatch("[a-f0-9]{32}", turn):
            abort(400)
        key = (g.user["name"], turn)
        with limit_lock:
            if key in active_turns:
                abort(409)
            active_turns.add(key)
            g.active_turn = key
        if saved_turn(key):
            abort(409)
        state["request_id"] = turn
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
    if image:
        # Old clients advertised local-only images. Never reinterpret their upload
        # as permission to send it to a cloud plan.
        target = p["vision"]
        if not target:
            return {"error": "Image analysis is unavailable."}, 400
        if request.get_json().get("imageModel") != target and (
            target in p["cloud"] or request.get_json().get("localVision") != target
        ):
            return {"error": "Reload BopBop and confirm the image destination."}, 400
        cloud = target in p["cloud"]
    ref = value("artifact", 32)
    attachment = ""
    # With actions on, the member's model reads library requests in any wording.
    # A job ID is the one form that needs no interpretation.
    acting = agent.enabled() and not ref and not image
    private_job = library.matches(question) and not (acting and not re.search(r"\b[0-9a-f]{12}\b", question))
    if private_job and (ref or image):
        return {"error": "Ask about a library job separately from an attachment."}, 400
    if (ref or image) and search.BOT.match(question):
        return {
            "error": "Send /naughtybot with public keywords separately from the attachment."
        }, 400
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
        if result.pop("read_notes", False):
            recipe = result["appRefs"]["stirberry"]
            title = next((r["name"] for r in g.recipes if r.get("id") == recipe), None)
            notes = None
            if p["recipeNotes"] and recipe and title:
                answer, status = bridge("recipe-notes", {"recipe":recipe, "title":title})
                if status == 200:
                    notes = answer.get("notes")
            result["reply"] += "\n" + ("Open Stirberry to check the notes." if notes is None
                                      else "\n".join(notes) or "No notes recorded.")
        outcome=result.pop("tool_outcome",None)
        ok=outcome=="completed" if outcome else not re.search(
            r"unavailable|no changes|couldn.t|which .*\?|check settings|incomplete|reconnect",result["reply"],re.IGNORECASE)
        record("apps", "tools" if outcome else "rules", started, ok, {})
        return transcript.save(
            state,
            question,
            result,
            brief=result.pop("google_lookup", False),
            scope="apps",
        )

    if private_job:
        return app_result(connected.library_turn(state, p, bridge, question))

    def infer_private(body):
        if transcript.head()[0] != state["revision"]:
            abort(409)
        if cloud:
            return cloud_chat(selected,json.dumps(body,ensure_ascii=False))
        body.update(name="",connected_summaries={})
        return bridge("chat",{"model":selected,"prompt":json.dumps(body,ensure_ascii=False)})

    scope = selected if cloud else "local"
    model = p["vision"] if image else selected
    sources = []
    query = None
    typed = not image and not ref
    previous = state["turns"][-1] if state["turns"] else {}
    if previous.get("thread") != state["thread"]:
        previous = {}
    photo_followup = False
    native = model in search.NATIVE
    bot = p["services"]["naughtybot"]["state"] == "connected"
    mail = typed and mail_filters.is_mail(question, previous, apps.named_apps(question.lower()))
    if mail:
        result = mail_filters.respond(question, g.google)
        if acting and not (result and mail_filters.FILTER.search(question)):
            # Only filters need the review card. The model explains the rest.
            mail, result = False, None
        if result:
            return app_result(dict(result, plain=True, google_lookup=True,
                                   tool_outcome="approval" if "draft" in result else "unsupported"))
    if typed:
        # Related turns about local photos stay local even with a text-only
        # cloud selection. A real model change clears the old scope.
        photo_followup = bool(
            previous.get("scope")
            and previous.get("via")
            and (
                search.CONFIRM.fullmatch(question)
                or re.search(
                    r"(?i)\b(?:image|picture|photo|background|foreground|label|these|those|they|them|that one|you (?:say|said)|tell me more|what about|what else|how about)\b"
                    r"|^(?:is|does|can|will|would) it\b",
                    question,
                )
            )
        )
        if photo_followup and previous.get("scope") == "local" and VISION:
            scope, cloud, model = "local", False, VISION
        # The selected plan owns its searches. NaughtyBot is always explicit
        # on these plans, and a separate turn without native tools.
        if mail:
            query = None
        elif command := search.BOT.match(question):
            query, authorized = question[command.end() :].strip(), True
        elif native:
            if search.SLASH.match(question):
                if not p["webSearch"]:
                    return {"error": "Native search is disabled."}, 403
                if not search.request_for(question):
                    return {"error": "Add public search terms after /search."}, 400
        else:
            query, authorized = search.requested(question, previous, scope)
            if query and not authorized and apps.named_apps(question.lower()):
                query = None
            if acting and query is not None and not (
                search.SLASH.match(question)
                or bot and (previous.get("pending") or re.search(r"(?i)\b(?:web|internet|online)\b", question))
            ):
                # "Look up the new film and add it" is a request for the apps.
                query = None

        if (
            query is None
            and re.search(r"\bnaughty[ -]?bot\b", apps.routing_text(question))
            and re.search(
                r"(?i)\b(?:what is|how does|how do I use|tell me about|explain|where is)\b",
                question,
            )
        ):
            return app_result(
                {
                    "plain": True,
                    "reply": apps.BOT_INFO
                    + (
                        " It’s enabled for you."
                        if bot
                        else " It’s off for this account."
                    ),
                }
            )

        if not mail and query is None and not (native and search.SLASH.match(question)):
            period = brief_period(
                apps.routing_text(question),
                date.fromisoformat(p["brief"]["date"]),
                previous.get("scope") == "brief",
            )
            if period is not None:
                answer = transcript.past_brief(period, p["brief"], question)
                record("brief", "rules", started, True, {})
                return transcript.save(
                    state,
                    question,
                    {"reply": answer, "plain": True},
                    brief=True,
                    scope="brief",
                )
            if acting and not photo_followup and not agent.literal(question, state) and not recall.matches(
                question.lower().strip(), state
            ):
                return act(p, state, question, scope, app_result, infer_private, started, native, bot)
            result = connected.route(question,state,p,bridge,infer_private,google_request=google_request) or apps.resolve(
                question, p, g.recipes, g.google, recent=list(apps.recent_turns(state)))
            if result:
                return app_result(result)
            match = direct(question, p)
            if match:
                route, answer = match
                record(route, "rules", started, True, {})
                return transcript.save(
                    state,
                    question,
                    {"reply": answer, "plain": True},
                    brief="brief" in route,
                    scope="brief" if "brief" in route else "apps",
                )
            if (
                not native
                and bot
                and search.CURRENT.search(question)
                and search.terms(question)
            ):
                query, authorized = question, False

        if query is not None:
            if not bot:
                return {
                    "error": "NaughtyBot is off. Check your connections in Settings."
                }, 403
            if not search.terms(query):
                return {
                    "error": "Use /naughtybot with a short public topic. Leave out personal details, private links and account data."
                }, 400
            if not authorized:
                offer = {"reply": search.offer(query), "plain": True, "pending": query}
                if photo_followup:
                    offer["via"] = previous["via"]
                return transcript.save(state, question, offer, scope=scope)
            limit(("search", g.user["name"]), 6)
            try:
                sources = search.lookup(query)
            except search.Blocked:
                return {
                    "error": "NaughtyBot blocked possible personal details. Edit the search terms and try again."
                }, 422
            if not sources:
                record("search", "web", started, False, {})
                return {
                    "error": "NaughtyBot returned no usable sources. Try different terms or check its connection."
                }, 503

    if image:
        question = "📷 " + question
    content = search.grounded(query, sources) if sources else question
    if attachment:
        content += "\n\nAttached file (data):\n" + attachment
        if len(content) > (3000 if cloud else 10000):
            return {
                "error": "Attachment and message exceed the selected model’s text limit."
            }, 413
    capabilities = apps.capabilities(p) if typed and not sources else None
    if photo_followup or mail:
        capabilities = None
    if (image or photo_followup) and p["webSearch"] and not sources:
        capabilities = {
            "enabled": ["web", "naughtybot"] if bot else ["web"],
            "today": str(datetime.now(apps.ZONE).date()),
        }
    # Private summaries stay in the app route, never in general conversation.
    prompt = transcript.prompt(state, {}, content, scope, capabilities)
    if cloud:
        data, status = (
            cloud_chat(model, prompt, image) if image else cloud_chat(model, prompt)
        )
    else:
        payload = {"model": model, "prompt": prompt}
        if image:
            payload["image"] = image
        data, status = bridge("chat", payload)
    record(
        "search" if sources else "vision" if image else "chat",
        model,
        started,
        status == 200,
        data.pop("usage", {}),
    )
    if sources:
        if status != 200 or not data.get("reply"):
            data = {
                "reply": "The selected model couldn’t summarize the search. Verified results follow.\n\n"
                + "\n\n".join(f"{r['fact']} [{i}]" for i, r in enumerate(sources, 1))
            }
        data["reply"] = search.with_sources(data["reply"], sources)
        if photo_followup:
            data["via"] = previous["via"]
        return transcript.save(state, question, data, scope=scope)
    if status == 200 and data.get("reply"):
        if "BOPBOP_SEARCH" in data["reply"]:
            if not mail and not native and bot and not attachment:
                data["reply"], data["pending"] = search.suggestion(data["reply"])
            else:
                data["reply"] = (
                    data["reply"].partition("BOPBOP_SEARCH")[0].strip()
                    or "Web search is unavailable for this message."
                )
        lookup = apps.parse(data["reply"])
        if lookup is not None:
            if mail:
                return app_result({"plain": True, "google_lookup": True, "tool_outcome": "unsupported",
                                   "reply": mail_filters.LIMITS})
            if ref or image or photo_followup:
                return {
                    "error": "Ask about an app separately from the attachment."
                }, 400
            routed = connected.route(question, state, p, bridge, infer_private, lookup)
            if not routed:
                routed = apps.resolve(question, p, g.recipes, g.google, lookup,
                                      recent=list(apps.recent_turns(state)))
            if routed:
                return app_result(routed)
            # One ordinary answer from the same model. No broker, tool or search retry.
            retry = transcript.prompt(state, {}, content, scope)
            started = time.monotonic()
            data, status = (cloud_chat(model, retry) if cloud else
                            bridge("chat", {"model": model, "prompt": retry}))
            record("chat", model, started, status == 200, data.pop("usage", {}))
            if status != 200:
                return data, status
            if not data.get("reply") or re.search(r"BOPBOP_(?:LOOKUP|SEARCH|TOOL)", data["reply"]):
                data = {"plain": True, "reply": "I couldn’t answer that. Could you rephrase the question?"}
        if image or photo_followup:
            data["via"] = p["cloud"].get(model) or MODELS[model]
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
