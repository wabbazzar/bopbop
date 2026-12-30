"""Owner-only control counts. Each service aggregates all its clients in SQLite."""

import json
import os
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Chicago")
# The installed web worker has a sibling copy of the public UI catalog.
CATALOG = Path(__file__).with_name("controls.json")
if not CATALOG.exists():
    CATALOG = Path(__file__).resolve().parents[2] / "src/lib/controls.json"
GROUPS = json.loads(CATALOG.read_text())
LABELS = {k: v for group in GROUPS.values() for k, v in group.items()}
LAYOUTS = ("phone", "wide")


def enabled():
    return os.getenv("BOPBOP_BUTTON_USAGE") == "1"


def day():
    return datetime.now(ZONE).date()


@contextmanager
def database(root):
    with closing(sqlite3.connect(root / "buttons.db", timeout=3)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS counts(
          day TEXT, layout TEXT, action TEXT, presses INTEGER, upper INTEGER,
          PRIMARY KEY(day,layout,action))""")
        db.execute("""CREATE TABLE IF NOT EXISTS weeks(
          monday TEXT PRIMARY KEY, report TEXT, unread INTEGER)""")
        yield db


def save(root, private, batch):
    if not isinstance(batch, list) or not 1 <= len(batch) <= 256:
        raise ValueError
    today = str(day())
    rows = []
    for row in batch:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError
        layout, action, n, top = row
        if (
            layout not in LAYOUTS
            or not isinstance(action, str)
            or action not in LABELS
            or type(n) is not int
            or type(top) is not int
            or not 0 <= top <= n <= 1000
        ):
            raise ValueError
        if not action.startswith(("file.", "usage.", "/", "pair.file")):
            if private != action.startswith(("term.", "key.", "pair.term")):
                raise ValueError
        rows.append((today, layout, action, n, top))
    with database(root) as db:
        db.executemany(
            """INSERT INTO counts VALUES (?,?,?,?,?)
            ON CONFLICT(day,layout,action) DO UPDATE SET
            presses=presses+excluded.presses,upper=upper+excluded.upper""",
            rows,
        )


def advice(stats, layout):
    # Recommend reversible changes only. Avoid treating hidden controls or
    # rarely needed safety actions as candidates for removal.
    popular = sorted(stats, key=lambda k: -stats[k][0])

    def eligible(k):
        return not k.startswith(("/", "usage.", "pair.")) and k not in (
            "term.usage",
            "term.direct",  # Retired, but still present in older clients and reports.
            "term.fold",
            "settings.usage",
            "settings.terminalUsage",
            "term.end",
            "term.remove",
            "chat.remove",
            "brief.remove",
            "tv.remove",
            "tv.power",
            "file.signal",
            "file.memos",
            "file.share",
            "term.lock",
            "term.yes",
            "term.no",
            "settings.logout",
            "settings.delete",
            "file.delete",
            "settings.disconnect",
            "chat.confirm",
        )

    active = [k for k in popular if eligible(k) and stats[k][0]]
    tips = []
    if active:
        hot = active[0]
        n = stats[hot][0]
        upper = max(active, key=lambda k: stats[k][2])
        high_reach = layout == "phone" and stats[upper][2] >= 5
        suggest_swap = high_reach and upper == "term.pane" and "term.swap" in stats
        if suggest_swap:
            tips.append(
                f"You reached up to open a pane {stats[upper][2]} times. "
                "Use Swap panes beside Draft to return to the last pane."
            )
        elif high_reach:
            tips.append(
                f"Try a bottom shortcut for {LABELS[upper]}. You reached the top third "
                f"for it {stats[upper][2]} times. Keep the original during the trial."
            )
        elif n >= 5:
            tips.append(
                f"Keep {LABELS[hot]} within one tap. It led with {n} uses. "
                "Test giving it a larger target before adding another control."
            )
        else:
            tips.append(
                f"Keep the layout for now. The busiest control, {LABELS[hot]}, "
                f"had only {n} use{'s' if n != 1 else ''}."
            )
        cold = [
            k
            for k in popular
            if k.startswith(("nav.", "key.", "term.", "chat."))
            and eligible(k)
            and not stats[k][0]
            and stats[k][1] >= 3
            and not (suggest_swap and k == "term.swap")
            and k
            not in (
                "nav.back",
                "term.send",
                "chat.send",
                "term.back",
                "term.menu",
                "term.detach",
                "term.cancelSelection",
                "term.jump",
                "term.cancel",
                "key.stop",
                "key.esc",
                "term.closeCopy",
                "term.cancelFile",
                "term.closeLinks",
                "term.closeManage",
                "chat.dismiss",
                "chat.close",
            )
        ]
        if cold and sum(stats[k][0] for k in active) >= 15:
            k = max(cold, key=lambda k: stats[k][1])
            tips.append(
                f"Try moving {LABELS[k]} into More for a week. It was visible on "
                f"{stats[k][1]} days with no presses. Keep a way to restore it."
            )
    combinations = [k for k in popular if k.startswith("pair.") and stats[k][0] >= 3]
    if combinations:
        k = combinations[0]
        shortcut = {
            "pair.termFile": "hold + to choose a file",
            "pair.chatFile": "hold + to choose a file",
            "pair.termRecent": "hold + to open Recent",
            "pair.chatRecent": "hold + to open Recent",
            "pair.termNew": "hold Sessions to open New session",
            "pair.termPane": "use the existing sideways swipe to switch panes",
            "pair.termLibrary": "hold Sessions to open Artifacts",
            "pair.chatModel": "tap the model name in chat to open the model picker",
            "pair.fileAttach": "add an Attach action to each file row",
            "pair.fileDownload": "add Download to each file row",
        }[k]
        tips.append(
            f"{LABELS[k]} appeared {stats[k][0]} times. To save a tap, try this change — {shortcut}."
        )
    commands = [
        k for k in popular if k.startswith("/") and k != "/other" and stats[k][0] >= 2
    ]
    if commands:
        k = commands[0]
        binding = (
            "a dedicated shortcut key beside the prompt"
            if layout == "phone"
            else "a configurable Ctrl+Alt+J shortcut"
        )
        tips.append(
            f"Try {binding} to insert {k} into an empty draft. "
            f"You used it {stats[k][0]} times. Leave submission manual."
        )
    elif active:
        keys = [k for k in active if k.startswith("key.") and stats[k][0] >= 4]
        if keys:
            k = keys[0]
            tips.append(
                f"Pin {LABELS[k]} at the right edge of the shortcut row "
                f"for one-handed use ({stats[k][0]} presses)."
            )
    return tips or ["Keep the current layout until you have more usage to compare."]


def summarize(db, first, until):
    result = {"start": str(first), "end": str(until - timedelta(days=1))}
    for layout in LAYOUTS:
        stats = {
            action: [total, days, upper]
            for action, total, days, upper in db.execute(
                """SELECT action,sum(presses),count(*),sum(upper) FROM counts
            WHERE day>=? AND day<? AND layout=? GROUP BY action ORDER BY action""",
                (str(first), str(until), layout),
            )
            if action in LABELS
        }
        result[layout] = {"counts": stats, "tips": advice(stats, layout)}
    return result


def weekly(root, today=None):
    """Roll up completed Central weeks, including missed runs after downtime."""
    if not (root / "buttons.db").exists():
        return
    today = today or day()
    monday = today - timedelta(days=today.weekday())
    with database(root) as db:
        cutoff = str(today - timedelta(days=34))
        db.execute("DELETE FROM counts WHERE day<?", (cutoff,))
        db.execute(
            "DELETE FROM weeks WHERE monday<?", (str(monday - timedelta(weeks=4)),)
        )
        for offset in range(4, 0, -1):
            start = monday - timedelta(weeks=offset)
            if db.execute(
                "SELECT 1 FROM weeks WHERE monday=?", (str(start),)
            ).fetchone():
                continue
            data = summarize(db, start, start + timedelta(days=7))
            if any(data[k]["counts"] for k in LAYOUTS):
                db.execute(
                    "INSERT OR IGNORE INTO weeks VALUES(?,?,1)",
                    (str(start), json.dumps(data)),
                )


def unread(root):
    if not (root / "buttons.db").exists():
        return False
    try:
        with closing(sqlite3.connect(root / "buttons.db", timeout=0.1)) as db:
            return bool(
                db.execute("SELECT 1 FROM weeks WHERE unread=1 LIMIT 1").fetchone()
            )
    except sqlite3.Error:
        # An unavailable badge must never block chat or Terminal.
        return False


def handle(root, private, body):
    if not isinstance(body, dict):
        raise ValueError
    if set(body) == {"batch"}:
        save(root, private, body["batch"])
        return {"ok": True}
    if set(body) != {"report"} or body["report"] is not True:
        raise ValueError
    today = day()
    weekly(root, today)
    with database(root) as db:
        live = summarize(db, today - timedelta(days=6), today + timedelta(days=1))
        archive = [
            json.loads(r[0])
            for r in db.execute("SELECT report FROM weeks ORDER BY monday DESC")
        ]
        fresh = bool(
            db.execute("SELECT 1 FROM weeks WHERE unread=1 LIMIT 1").fetchone()
        )
        db.execute("UPDATE weeks SET unread=0")
    return {"periods": [live, *archive], "unread": fresh}
