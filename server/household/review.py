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
    db.execute("""CREATE TABLE IF NOT EXISTS operations(
        day TEXT,task TEXT,app TEXT,operation TEXT,version INTEGER,route TEXT,model TEXT,
        ms INTEGER,outcome TEXT,bytes INTEGER,retry INTEGER,verified INTEGER,correction INTEGER,
        input_tokens INTEGER,output_tokens INTEGER,cost REAL)""")
    return db


def operation(
    task,
    app,
    name,
    version,
    route,
    model,
    started,
    outcome,
    size,
    retry,
    verified,
    correction,
    counts=None,
):
    # No free-form arguments, record keys, questions, errors or account identifiers.
    counts = counts or {}
    try:
        with closing(open_log()) as db:
            db.execute(
                "INSERT INTO operations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(datetime.now(ZONE).date()),
                    task,
                    app,
                    name,
                    version,
                    route,
                    model,
                    round(1000 * (time.monotonic() - started)),
                    outcome,
                    size,
                    int(retry),
                    int(verified),
                    int(correction),
                    counts.get("in"),
                    counts.get("out"),
                    counts.get("cost"),
                ),
            )
            db.commit()
    except (OSError, sqlite3.Error):
        # Failure to log cannot cause a second write.
        pass


def tool_review(db, start, end):
    rows = db.execute(
        """SELECT app,operation,version,count(distinct task),count(*),
         sum(retry),sum(outcome!='completed'),sum(ms),sum(bytes),
         count(distinct case when correction then task end),sum(cost),sum(input_tokens),sum(output_tokens),
         count(distinct case when verified and outcome='completed' then task end),
         count(distinct case when outcome='clarify' then task end),
         count(distinct case when outcome='unknown' then task end),
         count(cost),sum(outcome='invalid_fields'),sum(outcome='invalid_blank'),
         sum(outcome='invalid_value')
         FROM operations WHERE day>=? AND day<? GROUP BY app,operation,version
         ORDER BY sum(retry)+sum(outcome!='completed') DESC,sum(ms) DESC""",
        (str(start), str(end)),
    )
    fields = [
        "app",
        "operation",
        "version",
        "tasks",
        "calls",
        "retries",
        "incomplete",
        "ms",
        "bytes",
        "corrected_tasks",
        "cost",
        "input_tokens",
        "output_tokens",
        "completed_tasks",
        "clarifications",
        "uncertain_tasks",
        "cost_samples",
    ]
    results = []
    for row in rows:
        item = dict(zip(fields, row))
        errors = dict(zip(("fields", "blank", "value"), row[len(fields):]))
        if any(errors.values()):
            item["argument_errors"] = errors
        if item["app"] != "household":
            if "argument_errors" in item:
                item["investigate"] = "Check tool arguments and examples against rejected proposals"
            elif item["retries"] or item["calls"] > item["tasks"] * 2:
                item["investigate"] = "Check repeated requests and retry handling"
            elif item["incomplete"] > item["clarifications"] or item["corrected_tasks"]:
                item["investigate"] = "Replay target selection and validation"
            elif item["bytes"] > 8192 * item["calls"]:
                item["investigate"] = "Compare a narrower read"
            elif item["ms"] > 2000 * item["calls"]:
                item["investigate"] = "Separate app and model latency"
        results.append(item)
    return results


def inference_review(db, start, end):
    """Aggregate only actual model calls, excluding deterministic reads and task totals."""
    rows = db.execute(
        """SELECT app,route,model,count(*),count(distinct task),
        sum(outcome='completed'),sum(ms),sum(input_tokens),sum(output_tokens),
        count(cost),sum(cost) FROM operations WHERE day>=? AND day<? AND
        ((operation='inference' AND route='private') OR (operation='consult' AND route='advice'))
        GROUP BY app,route,model ORDER BY sum(ms) DESC""",
        (str(start), str(end)),
    )
    fields = [
        "app",
        "route",
        "model",
        "calls",
        "tasks",
        "completed",
        "ms",
        "input_tokens",
        "output_tokens",
        "cost_samples",
        "cost",
    ]
    return [dict(zip(fields, row)) for row in rows]


def workflow_review(db, start, end):
    """Find completed workflows that still took extra work. No record IDs or prompts."""
    rows = db.execute(
        """SELECT task, app, operation, ms, bytes, retry, correction, outcome
        FROM operations WHERE day>=? AND day<? ORDER BY task,rowid""",
        (str(start), str(end)),
    )
    jobs = {}
    for task, app, op, ms, size, retry, correction, outcome in rows:
        job = jobs.setdefault(
            task,
            {
                "steps": [],
                "ms": 0,
                "bytes": 0,
                "retries": 0,
                "corrected": 0,
                "complete": False,
            },
        )
        if app == "household" and op == "task":
            job["ms"] += ms
            job["complete"] |= outcome == "completed"
        else:
            job["steps"].append(app + "." + op)
            job["bytes"] += size
        job["corrected"] |= int(bool(correction))
        job["retries"] += retry
    groups = {}
    for job in jobs.values():
        if not job["complete"] or not job["steps"]:
            continue
        path = tuple(dict.fromkeys(job["steps"]))
        group = groups.setdefault(
            path,
            {
                "steps": list(path),
                "tasks": 0,
                "calls": 0,
                "repeats": 0,
                "ms": 0,
                "bytes": 0,
                "retries": 0,
                "corrected": 0,
            },
        )
        group["tasks"] += 1
        group["calls"] += len(job["steps"])
        group["repeats"] += len(job["steps"]) - len(path)
        for key in ("ms", "bytes", "corrected", "retries"):
            group[key] += job[key]
    findings = []
    for item in groups.values():
        count = item["tasks"]
        if item["retries"]:
            note = "Check lost acknowledgements and preserve receipt verification"
        elif item["corrected"]:
            note = "Replay the target choice on disposable records"
        elif item["bytes"] > 16384 * count:
            note = "Compare a narrower app read"
        elif item["repeats"] >= count and "household.inference" in item["steps"]:
            note = (
                "Test a direct tool on held-out requests before changing model routing"
            )
        elif item["calls"] >= 3 * count and count >= 3:
            note = "Check for an existing app operation that covers these steps"
        elif item["ms"] >= 10000 * count:
            note = "Compare app and inference latency separately"
        else:
            continue
        findings.append({**item, "investigate": note})
    return sorted(
        findings,
        key=lambda x: (x["corrected"] + x["retries"], x["calls"], x["ms"]),
        reverse=True,
    )[:20]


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
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='briefs'").fetchone():
                db.execute("DELETE FROM briefs WHERE day<?", (first.isoformat(),))
            for table, column, cutoff in [
                ("operations", "stamp", start),
                ("evenings", "day", str(first)),
                ("brief_changes", "day", str(today - timedelta(days=2))),
            ]:
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name=?", (table,)
                ).fetchone():
                    db.execute(f"DELETE FROM {table} WHERE {column}<?", (cutoff,))
            db.commit()


def report(today):
    first = today.replace(day=1)
    start = (first - timedelta(days=1)).replace(day=1)
    with closing(open_log()) as db:
        db.execute(
            "DELETE FROM examples WHERE day<=?", (str(today - timedelta(days=35)),)
        )
        db.execute(
            "DELETE FROM operations WHERE day<=?", (str(today - timedelta(days=35)),)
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
        return {
            "month": str(start)[:7],
            "local_only": True,
            "routes": output,
            "tools": tool_review(db, start, first),
            "tool_inference": inference_review(db, start, first),
            "workflows": workflow_review(db, start, first),
        }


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
