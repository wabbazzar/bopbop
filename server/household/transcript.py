"""Per-member history on Ice. Keep this file outside account backups and review."""

import json
import re
import secrets
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import abort, g

ZONE = ZoneInfo("America/Chicago")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS chat.head(
            owner TEXT PRIMARY KEY, revision INTEGER NOT NULL, thread INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS chat.turns(
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, thread INTEGER NOT NULL,
            stamp INTEGER NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
            plain INTEGER NOT NULL, brief INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS chat.by_owner ON turns(owner,id);
    """)
    if "draft" not in {row[1] for row in db.execute("PRAGMA chat.table_info(turns)")}:
        db.execute("ALTER TABLE chat.turns ADD COLUMN draft TEXT")
    if "artifact" not in {row[1] for row in db.execute("PRAGMA chat.table_info(turns)")}:
        db.execute("ALTER TABLE chat.turns ADD COLUMN artifact TEXT")
    if "scope" not in {row[1] for row in db.execute("PRAGMA chat.table_info(turns)")}:
        db.execute("ALTER TABLE chat.turns ADD COLUMN scope TEXT NOT NULL DEFAULT 'local'")


def head():
    row = g.db.execute(
        "SELECT revision,thread FROM chat.head WHERE owner=?", (g.user["name"],)
    ).fetchone()
    return tuple(row) if row else (0, 0)


def snapshot(*, internal=False):
    # Read the cursor and its turns together, releasing the read lock before inference.
    g.db.execute("BEGIN")
    if internal:
        # Authentication precedes the snapshot. Reject settings changed in between.
        current = g.db.execute("SELECT model, disabled FROM users WHERE name=?", (g.user["name"],)).fetchone()
        if tuple(current) != (g.user["model"], g.user["disabled"]):
            abort(409)
    revision, thread = head()
    cutoff = datetime.now(ZONE).date() - timedelta(days=34)
    start = datetime.combine(cutoff, datetime.min.time(), ZONE).timestamp()
    rows = g.db.execute(
        """SELECT thread,stamp,question,answer,plain,scope,artifact,draft FROM chat.turns
           WHERE owner=? AND stamp>=? ORDER BY id""",
        (g.user["name"], start),
    ).fetchall()
    g.db.commit()
    return {
        "revision": revision,
        "thread": thread,
        "turns": [
            {"thread": t, "stamp": s, "user": q, "reply": a, "plain": bool(p),
             **({"draft": public_draft(json.loads(draft))} if draft else {}),
             **({"artifact": ref} if ref else {}),
             **({"scope": scope} if internal else {})}
            for t, s, q, a, p, scope, ref, draft in rows
        ],
    }


def advance(action, expected=None):
    # Serialize changes only while writing. A slow reply cannot undo a reset,
    # deletion, settings change or newer reply on a different device.
    if not g.db.in_transaction:
        g.db.execute("BEGIN IMMEDIATE")
    owner = g.user["name"]
    revision, thread = head()
    if expected is not None and expected != revision:
        abort(409)
    if action in ("new", "delete"):
        thread += 1
    if action in ("context", "google"):
        # Keep the visible thread. Invalidate context even if the user switches back.
        g.db.execute("UPDATE chat.turns SET scope='' WHERE owner=? AND thread=?", (owner, thread))
    if action == "delete":
        g.db.execute("DELETE FROM chat.turns WHERE owner=?", (owner,))
    elif action == "google":
        g.db.execute("DELETE FROM chat.turns WHERE owner=? AND brief=1", (owner,))
    g.db.execute(
        "INSERT OR REPLACE INTO chat.head VALUES(?,?,?)", (owner, revision + 1, thread)
    )
    return revision + 1, thread


def public_draft(draft):
    return {k:v for k,v in draft.items() if k!="binding"}


def save(state, question, data, brief=False, scope="local"):
    revision, thread = advance("append", state["revision"])
    owner = g.user["name"]
    plain = bool(data.get("plain"))
    answer = data["reply"]
    if not plain:
        answer = re.sub(r"<emote>\w+</emote>", "", answer, flags=re.IGNORECASE)
    stamp = int(time.time())
    draft = None
    if data.get("draft"):
        details = dict(data["draft"], id=secrets.token_hex(16), binding=g.google.get("binding",""))
        draft = json.dumps(details)
        data["draft"] = public_draft(details)
    g.db.execute(
        """INSERT INTO chat.turns(owner,thread,stamp,question,answer,plain,brief,scope,artifact,draft)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (owner, thread, stamp, question, answer, plain, brief, scope, data.get("artifact"), draft),
    )
    g.db.execute(
        """DELETE FROM chat.turns WHERE owner=? AND id IN
           (SELECT id FROM chat.turns WHERE owner=? ORDER BY id DESC LIMIT -1 OFFSET 30)""",
        (owner, owner),
    )
    g.db.commit()
    return dict(data, revision=revision, stamp=stamp)


def prompt(state, facts, question, scope="local", apps=None):
    body = {"message": question}
    if apps is not None:
        body["apps"]=apps
    if scope == "local":
        body.update(name=g.user["name"], connected_summaries=facts)
    prior = []

    def encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    # Preserve JSON boundaries and the current question within the bridge limit.
    for turn in reversed(state["turns"]):
        if turn["thread"] != state["thread"]:
            break
        if turn["plain"]:
            continue
        if turn["scope"] != scope:
            break
        candidate = [{"user": turn["user"], "reply": turn["reply"]}, *prior]
        if (
            len(encode(candidate)) > 6000
            or len(encode(dict(body, prior_chat=candidate))) > 14000
        ):
            break
        prior = candidate
        if len(prior) == 4:
            break
    result = encode(dict(body, prior_chat=prior))
    if len(result) > 14000:
        abort(413)
    return result
