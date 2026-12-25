"""Private library adapters. No household credentials or cross-account reads."""

import asyncio
import base64
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote

from aiohttp import web

import access

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from household import artifacts, usage

ROOT = Path(os.getenv("BOPBOP_ARTIFACTS", access.STATE / "artifacts"))
TRANSFERS = access.STATE / "transfers"
TRANSFER_LOCK = asyncio.Lock()
DESTINATIONS = {"Signal": "TERM_SIGNAL_ENV", "Memos": "TERM_MEMOS_UPLOAD"}


def sync_memos(root, path, owner):
    """Read new attachments for one configured creator. Never load memo text."""
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as src:
        with artifacts.library(root) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cursor(owner INTEGER PRIMARY KEY, last INTEGER)"
            )
            row = db.execute(
                "SELECT last FROM cursor WHERE owner=?", (owner,)
            ).fetchone()
            if not row:
                latest = src.execute(
                    "SELECT coalesce(max(id),0) FROM resource"
                ).fetchone()[0]
                db.execute("INSERT INTO cursor VALUES(?,?)", (owner, latest))
                return
        rows = src.execute(
            """SELECT r.id, r.filename, r.memo_id, length(r.blob)
            FROM resource r JOIN memo m ON m.id=r.memo_id
            WHERE r.creator_id=? AND m.creator_id=? AND r.id>? AND m.row_status='NORMAL'
            ORDER BY r.id LIMIT 20""",
            (owner, owner, row[0]),
        ).fetchall()
        for key, name, memo, size in rows:
            if size and size <= artifacts.PRIVATE_MAX:
                blob = src.execute(
                    "SELECT blob FROM resource WHERE id=? AND creator_id=?",
                    (key, owner),
                ).fetchone()
                if blob:
                    artifacts.put(
                        root,
                        blob[0],
                        name or "Attachment",
                        "Memos",
                        batch=f"memo-{memo}",
                        private=True,
                    )
            with artifacts.library(root) as db:
                db.execute("UPDATE cursor SET last=? WHERE owner=?", (key, owner))


def latest():
    path = ROOT / "index.db"
    if path.exists():
        try:
            with closing(
                sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)
            ) as db:
                return db.execute(
                    "SELECT coalesce(max(stamp),0) FROM files"
                ).fetchone()[0]
        except sqlite3.Error:
            pass
    return 0


last_review = None


async def button_usage(req):
    if not usage.enabled():
        raise web.HTTPForbidden()
    if req.content_length and req.content_length > 24576:
        raise web.HTTPBadRequest()
    try:
        data = await req.json()
        if data == {"status": True}:
            return web.json_response({"ok": True})
        result = await asyncio.to_thread(usage.handle, access.STATE, True, data)
        return web.json_response(result)
    except ValueError:
        raise web.HTTPBadRequest() from None


def review_buttons():
    global last_review
    # A failed optional import must not prevent the weekly button review.
    today = usage.day()
    if today != last_review:
        usage.weekly(access.STATE, today)
        last_review = today


def sweep():
    for path in TRANSFERS.glob("*"):
        if path.stat().st_mtime < time.time() - 86400:
            path.unlink(missing_ok=True)
    with artifacts.library(ROOT):
        pass
    if os.getenv("TERM_MEMOS_DB"):
        sync_memos(
            ROOT, Path(os.environ["TERM_MEMOS_DB"]), int(os.environ["TERM_MEMOS_OWNER"])
        )


def transfer(name, data):
    # No supplied path or filename is ever inserted as shell input.
    TRANSFERS.mkdir(mode=0o700, exist_ok=True)
    if sum(p.stat().st_size for p in TRANSFERS.glob("*")) + len(data) > 1024**3:
        raise ValueError("Transfer space full.")
    path = TRANSFERS / (secrets.token_hex(16) + artifacts.extension(name))
    if not re.fullmatch(r"[/a-zA-Z0-9._-]+", str(path)):
        raise ValueError("Unsupported transfer directory.")
    with path.open("xb") as f:
        f.write(data)
    return str(path)


def share(destination, name, data):
    config = os.environ[DESTINATIONS[destination]]
    name = re.sub(r"[^\w. -]", "_", name).lstrip(". ") or "attachment"
    if destination == "Memos":
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / name
            path.write_bytes(data)
            subprocess.run(
                [
                    config,
                    str(path),
                    "-m",
                    "BopBop · " + name,
                    "--visibility",
                    "PRIVATE",
                ],
                timeout=90,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    else:
        fields = {}
        for line in Path(config).read_text().splitlines():
            key, _, value = line.partition("=")
            if key in ("SIGNAL_ACCOUNT", "SIGNAL_HTTP_URL"):
                fields[key] = value.strip().strip("\"'")
        number = fields["SIGNAL_ACCOUNT"]
        url = fields.get("SIGNAL_HTTP_URL", "http://127.0.0.1:8080")
        if not re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d+", url) or not number:
            raise ValueError
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        attachment = (
            f"data:{mime};filename={name};base64," + base64.b64encode(data).decode()
        )
        payload = dict(
            number=number,
            recipients=[number],
            message="📎 " + name,
            base64_attachments=[attachment],
        )
        req = urllib.request.Request(
            url + "/v2/send",
            json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=80) as response:
            if not json.load(response).get("timestamp"):
                raise ValueError


async def handle(req):
    try:
        if req.path == "/artifacts/upload":
            if TRANSFER_LOCK.locked():
                raise web.HTTPTooManyRequests()
            async with TRANSFER_LOCK:
                name = unquote(req.headers.get("X-Filename", ""))
                data = await req.read()
                ref = await asyncio.to_thread(
                    artifacts.put,
                    ROOT,
                    data,
                    name,
                    "Upload",
                    batch=req.headers.get("X-Batch", ""),
                    private=True,
                )
                return web.json_response({"id": ref})
        body = await req.json()
        action = body["action"]
        if action not in ("list", "thumbnails") and not isinstance(body.get("id"), str):
            raise web.HTTPBadRequest()
        if action in ("get", "attach", "share"):
            name, data = await asyncio.to_thread(artifacts.fetch, ROOT, body["id"])
            if action == "get":
                return web.Response(body=data, content_type="application/octet-stream")
            if action == "attach":
                import mux

                target = await mux.target(body["target"])
                project = artifacts.project(target["pane_current_path"])
                source = "Terminal · " + target["pane_current_command"]
                await asyncio.to_thread(
                    artifacts.put, ROOT, data, name, source, project, private=True
                )
                path = await asyncio.to_thread(transfer, name, data)
                return web.json_response({"path": path})
            if (
                body["destination"] not in DESTINATIONS
                or not body.get("confirmed") is True
            ):
                raise web.HTTPBadRequest()
            if TRANSFER_LOCK.locked():
                raise web.HTTPTooManyRequests()
            async with TRANSFER_LOCK:
                try:
                    await asyncio.to_thread(share, body["destination"], name, data)
                except Exception:
                    return web.json_response(
                        {"error": "Delivery unconfirmed. Check before retrying."},
                        status=502,
                    )
                return web.json_response({"ok": True})
        result = await asyncio.to_thread(artifacts.manage, ROOT, body)
        if action == "list":
            result["destinations"] = [
                d for d, key in DESTINATIONS.items() if os.getenv(key)
            ]
        return web.json_response(result)
    except FileNotFoundError:
        raise web.HTTPNotFound() from None
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def viewer(req):
    return web.Response(text=artifacts.VIEWER, content_type="text/html")
