"""Per-member history on Ice. Keep this file outside account backups and review."""

import json
import re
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


def head():
    row = g.db.execute(
        "SELECT revision,thread FROM chat.head WHERE owner=?", (g.user["name"],)
    ).fetchone()
    return tuple(row) if row else (0, 0)


def snapshot():
    # Read the cursor and its turns together, releasing the read lock before inference.
    g.db.execute("BEGIN")
    revision, thread = head()
    cutoff = datetime.now(ZONE).date() - timedelta(days=34)
    start = datetime.combine(cutoff, datetime.min.time(), ZONE).timestamp()
    rows = g.db.execute(
        """SELECT thread,stamp,question,answer,plain FROM chat.turns
           WHERE owner=? AND stamp>=? ORDER BY id""",
        (g.user["name"], start),
    ).fetchall()
    g.db.commit()
    return {
        "revision": revision,
        "thread": thread,
        "turns": [
            {"thread": t, "stamp": s, "user": q, "reply": a, "plain": bool(p)}
            for t, s, q, a, p in rows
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
    if action != "append":
        thread += 1
    if action == "delete":
        g.db.execute("DELETE FROM chat.turns WHERE owner=?", (owner,))
    elif action == "google":
        g.db.execute("DELETE FROM chat.turns WHERE owner=? AND brief=1", (owner,))
    g.db.execute(
        "INSERT OR REPLACE INTO chat.head VALUES(?,?,?)", (owner, revision + 1, thread)
    )
    return revision + 1, thread


def save(state, question, data, brief=False):
    revision, thread = advance("append", state["revision"])
    owner = g.user["name"]
    plain = bool(data.get("plain"))
    answer = data["reply"]
    if not plain:
        answer = re.sub(r"<emote>\w+</emote>", "", answer, flags=re.IGNORECASE)
    stamp = int(time.time())
    g.db.execute(
        """INSERT INTO chat.turns(owner,thread,stamp,question,answer,plain,brief)
           VALUES(?,?,?,?,?,?,?)""",
        (owner, thread, stamp, question, answer, plain, brief),
    )
    g.db.execute(
        """DELETE FROM chat.turns WHERE owner=? AND id IN
           (SELECT id FROM chat.turns WHERE owner=? ORDER BY id DESC LIMIT -1 OFFSET 30)""",
        (owner, owner),
    )
    g.db.commit()
    return dict(data, revision=revision, stamp=stamp)


def prompt(state, facts, question):
    body = {"name": g.user["name"], "message": question, "connected_summaries": facts}
    prior = []

    def encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    # Preserve JSON boundaries and the current question within the bridge limit.
    for turn in reversed(state["turns"]):
        if turn["thread"] != state["thread"]:
            break
        if turn["plain"]:
            continue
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
