"""Per-member history on Ice. Keep this file outside account backups and review."""

import json
import re
import secrets
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import abort, g

if __package__:
    from . import brief_changes
else:
    import brief_changes

ZONE = ZoneInfo("America/Chicago")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS chat.head(
            owner TEXT PRIMARY KEY, revision INTEGER NOT NULL, thread INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS chat.turns(
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, thread INTEGER NOT NULL,
            stamp INTEGER NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
            plain INTEGER NOT NULL, brief INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS chat.evenings(
            owner TEXT NOT NULL, day TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(owner, day));
        CREATE TABLE IF NOT EXISTS chat.brief_changes(
            owner TEXT NOT NULL, day TEXT NOT NULL, evening INTEGER NOT NULL,
            binding TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(owner, day, evening));
        CREATE TABLE IF NOT EXISTS chat.briefs(
            owner TEXT NOT NULL, day TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(owner, day));
        CREATE INDEX IF NOT EXISTS chat.by_owner ON turns(owner,id);
    """)
    columns = {row[1] for row in db.execute("PRAGMA chat.table_info(turns)")}
    for name in ("via", "pending", "draft", "artifact", "request_id", "app_refs"):
        if name not in columns:
            db.execute(f"ALTER TABLE chat.turns ADD COLUMN {name} TEXT")
    if "scope" not in columns:
        db.execute(
            "ALTER TABLE chat.turns ADD COLUMN scope TEXT NOT NULL DEFAULT 'local'"
        )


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
        current = g.db.execute(
            "SELECT model, disabled FROM users WHERE name=?", (g.user["name"],)
        ).fetchone()
        if tuple(current) != (g.user["model"], g.user["disabled"]):
            abort(409)
    revision, thread = head()
    cutoff = datetime.now(ZONE).date() - timedelta(days=34)
    start = datetime.combine(cutoff, datetime.min.time(), ZONE).timestamp()
    rows = g.db.execute(
        """SELECT thread,stamp,question,answer,plain,scope,artifact,draft,pending,via,app_refs FROM chat.turns
           WHERE owner=? AND stamp>=? ORDER BY id""",
        (g.user["name"], start),
    ).fetchall()
    g.db.commit()
    return {
        "revision": revision,
        "thread": thread,
        "turns": [
            {
                "thread": t,
                "stamp": s,
                "user": q,
                "reply": a,
                "plain": bool(p),
                **({"draft": public_draft(json.loads(draft))} if draft else {}),
                **({"artifact": ref} if ref else {}),
                **({"via": via} if via else {}),
                **({"appRefs": json.loads(refs)} if refs else {}),
                **({"scope": scope, "pending": pending} if internal else {}),
            }
            for t, s, q, a, p, scope, ref, draft, pending, via, refs in rows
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
    if action in ("context", "google", "disconnect"):
        # Keep the visible thread. Invalidate context even if the user switches back.
        g.db.execute(
            "UPDATE chat.turns SET scope='' WHERE owner=? AND thread=?", (owner, thread)
        )
    if action in ("delete", "google", "disconnect"):
        g.db.execute("DELETE FROM chat.brief_changes WHERE owner=?", (owner,))
        g.db.execute("DELETE FROM chat.briefs WHERE owner=?", (owner,))
        g.db.execute("DELETE FROM chat.evenings WHERE owner=?", (owner,))
    if action == "delete":
        g.db.execute("DELETE FROM chat.turns WHERE owner=?", (owner,))
        g.db.execute("DELETE FROM chat.operations WHERE owner=?", (owner,))
    elif action == "google":
        g.db.execute("DELETE FROM chat.operations WHERE owner=? AND operation='calendar.create_event'",(owner,))
        g.db.execute("DELETE FROM chat.turns WHERE owner=? AND brief=1", (owner,))
    g.db.execute(
        "INSERT OR REPLACE INTO chat.head VALUES(?,?,?)", (owner, revision + 1, thread)
    )
    return revision + 1, thread


def public_draft(draft):
    return {k: v for k, v in draft.items() if k != "binding"}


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
        details = dict(
            data["draft"], id=secrets.token_hex(16), binding=g.google.get("binding", "")
        )
        draft = json.dumps(details)
        data["draft"] = public_draft(details)
    g.db.execute(
        """INSERT INTO chat.turns(owner,thread,stamp,question,answer,plain,brief,scope,artifact,draft,pending,via,request_id,app_refs)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            owner,
            thread,
            stamp,
            question,
            answer,
            plain,
            brief,
            scope,
            data.get("artifact"),
            draft,
            data.pop("pending", None),
            data.get("via"),
            state.get("request_id"),
            json.dumps(data["appRefs"]) if data.get("appRefs") else None,
        ),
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
        body["apps"] = apps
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


def remember_brief(brief, revision, edition=None):
    # Serialize against deletion, settings changes and account disconnect.
    g.db.execute("BEGIN IMMEDIATE")
    saved = False
    if head()[0] == revision and not g.google.get("partial"):
        brief_changes.annotate(brief, edition, save=True)
        day = brief["date"]
        # A shared plan can be withdrawn. Never put it into another member's archive.
        body = list(brief["day"])
        if "shared" not in brief:
            body.append(brief["night"])
        if edition != "morning" and brief.get("evening") and not brief["google"]["issue"]:
            saved = True
            g.db.execute("""INSERT INTO chat.evenings VALUES(?,?,?)
                ON CONFLICT(owner,day) DO UPDATE SET body=excluded.body WHERE body!=excluded.body""",
                (g.user["name"], day, "\n".join(brief["evening"])[:8000]))
        if edition != "evening" and not brief["google"]["issue"] and (
            not brief.get("showEvening") or edition == "morning" or
            not g.db.execute("SELECT 1 FROM chat.briefs WHERE owner=? AND day=?", (g.user["name"],day)).fetchone()
        ):
            saved = True
            g.db.execute(
                """INSERT INTO chat.briefs VALUES(?,?,?)
                ON CONFLICT(owner,day) DO UPDATE SET body=excluded.body WHERE body!=excluded.body""",
                (g.user["name"], day, "\n".join(body)[:8000]),
            )
    g.db.commit()
    return saved


def past_brief(period, current, question):
    if not period:
        return "Which brief? Try yesterday, last week or a date like 2026-01-25."
    start, end = period
    owner = g.user["name"]
    today = datetime.now(ZONE).date()
    if start == end == today:
        brief_changes.annotate(current)
    if re.search(r"\b(?:evening|tonight)\b", question, re.IGNORECASE):
        if start == end == today:
            return "Evening brief · "+str(today)+"\n"+"\n".join(current.get("evening",[]))
        rows=g.db.execute("""SELECT day,body FROM chat.evenings
                    WHERE owner=? AND day BETWEEN ? AND ? ORDER BY day DESC LIMIT 7""",
                    (owner,str(max(start,today-timedelta(days=34))),str(end)))
        blocks=[f"Evening brief · {day}\n{body}" for day,body in rows]
        return "\n\n".join(blocks)[:15000] or "No saved evening brief for that period."
    if start == end == today:
        return (
            "Morning brief · "
            + str(today)
            + "\n"
            + "\n".join([*current["day"], current["night"]])
        )
    if start > today:
        return "That morning brief hasn’t happened yet. Ask about the upcoming calendar instead."
    first = max(start, today - timedelta(days=34))
    rows = {
        day: ("Morning brief", body)
        for day, body in g.db.execute(
            "SELECT day,body FROM chat.briefs WHERE owner=? AND day BETWEEN ? AND ?",
            (owner, str(first), str(end)),
        )
    }
    # Older releases saved direct answers even though the card itself was ephemeral.
    for stamp, q, a in g.db.execute(
        """SELECT stamp,question,answer FROM chat.turns
            WHERE owner=? AND brief=1 AND plain=1 AND draft IS NULL
            AND answer NOT LIKE 'Morning brief · %' AND answer NOT LIKE 'Saved chat excerpt · %'
            ORDER BY id DESC""",
        (owner,),
    ):
        day = datetime.fromtimestamp(stamp, ZONE).date()
        if (
            first <= day <= end
            and re.search(r"\b(?:today|morning brief|daily brief)\b", q, re.IGNORECASE)
            and re.search(
                r"\b(?:Gmail ·|Date-night idea|BopThere ·|Quizly ·|All day ·|primary calendar today)",
                a,
            )
            and not re.search(r"\b(?:yesterday|previous|past|last week)\b", q, re.IGNORECASE)
        ):
            rows.setdefault(str(day), ("Saved chat excerpt", a))
    if not rows:
        return (
            f"No saved brief for {start}"
            + (f" through {end}" if end != start else "")
            + ". I can only recall days captured in the last 35 days."
        )
    days = sorted(rows, reverse=True)
    if start != end and re.search(
        r"\b(?:previous|last|prior) (?:morning |daily )?brief\b", question, re.IGNORECASE
    ):
        days = days[:1]
    blocks = [f"{rows[day][0]} · {day}\n{rows[day][1]}" for day in days[:7]]
    if len(days) > 7:
        blocks.append(
            "Also saved · " + ", ".join(days[7:]) + ". Ask for a date to see it."
        )
    return "\n\n".join(blocks)[:15000]
