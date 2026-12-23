"""Local usage review, separate from the household account backup."""

import json
import math
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Chicago")


def open_log():
    db = sqlite3.connect(Path(os.environ["STATE_DIRECTORY"]) / "review.db")
    db.execute("PRAGMA secure_delete=ON")
    db.execute(
        "CREATE TABLE IF NOT EXISTS usage(day TEXT,route TEXT,model TEXT,ms INTEGER,ok INTEGER,prompt INTEGER,reply INTEGER)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS examples(day TEXT, example TEXT)")
    return db


def save_example(text):
    with closing(open_log()) as db:
        db.execute(
            "INSERT INTO examples VALUES(?,?)", (str(datetime.now(ZONE).date()), text)
        )
        db.commit()


def record(route, model, started, ok, counts):
    with closing(open_log()) as db:
        db.execute(
            "INSERT INTO usage VALUES(?,?,?,?,?,?,?)",
            (
                str(datetime.now(ZONE).date()),
                route,
                model,
                round((time.monotonic() - started) * 1000),
                int(ok),
                counts.get("in"),
                counts.get("out"),
            ),
        )
        db.commit()


def expire_chats(today):
    path = Path(os.environ["STATE_DIRECTORY"]) / "chat.db"
    if path.exists():
        first = today - timedelta(days=34)
        start = datetime.combine(first, datetime.min.time(), ZONE).timestamp()
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM turns WHERE stamp<?", (start,))
            db.commit()


def report(today):
    first = today.replace(day=1)
    start = (first - timedelta(days=1)).replace(day=1)
    with closing(open_log()) as db:
        db.execute(
            "DELETE FROM examples WHERE day<=?", (str(today - timedelta(days=35)),)
        )
        db.execute("DELETE FROM usage WHERE day<=?", (str(today - timedelta(days=35)),))
        db.commit()
        rows = db.execute(
            "SELECT route,model,ms,ok,prompt,reply FROM usage WHERE day>=? AND day<? ORDER BY ms",
            (str(start), str(first)),
        ).fetchall()
        output = []
        for route, model in sorted({row[:2] for row in rows}):
            jobs = [r for r in rows if r[:2] == (route, model)]

            def pct(p, jobs=jobs):
                return jobs[math.ceil(len(jobs) * p) - 1][2]

            output.append(
                {
                    "route": route,
                    "model": model,
                    "attempts": len(jobs),
                    "responses": sum(j[3] for j in jobs),
                    "p50_ms": pct(0.5),
                    "p95_ms": pct(0.95),
                    "measured_tokens": sum((j[4] or 0) + (j[5] or 0) for j in jobs),
                    "token_samples": sum(j[4] is not None for j in jobs),
                }
            )
        return {"month": str(start)[:7], "local_only": True, "routes": output}


if __name__ == "__main__":
    today = datetime.now(ZONE).date()
    account = Path(os.environ["STATE_DIRECTORY"]) / "accounts.db"
    if account.exists():
        with closing(sqlite3.connect(account)) as db:
            db.execute("DELETE FROM nights WHERE week<?", (str(today),))
            db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            db.commit()
    # The isolated (-I) timer installs the sibling library beside this script.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import artifacts
    import usage

    for dbfile in account.parent.glob("artifacts/*/index.db"):
        with artifacts.library(dbfile.parent):
            pass
    expire_chats(today)
    data = report(today)
    out = Path(os.environ["STATE_DIRECTORY"]) / "last-month.json"
    if (
        today.day == 1
        or not out.exists()
        or json.loads(out.read_text())["month"] != data["month"]
    ):
        tmp = out.with_suffix(".new")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(out)
    usage.weekly(account.parent, today)
