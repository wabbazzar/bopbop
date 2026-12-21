"""One-way, read-only projection. Run outside the public app, on a timer."""

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def read(path, query, *params):
    # An idle WAL database may have no sidecars. SQLite otherwise tries
    # to create them on a read-only mount. Discard a racing checkpoint.
    file = Path(path)
    wal = Path(str(path) + "-wal")
    stamp = file.stat()
    idle = not wal.exists()
    uri = file.as_uri() + "?mode=ro" + ("&immutable=1" if idle else "")
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        result = db.execute(query, params).fetchone()
        if idle and (
            wal.exists()
            or stamp.st_mtime_ns != file.stat().st_mtime_ns
            or stamp.st_ino != file.stat().st_ino
        ):
            raise ValueError("Source changed during snapshot")
        return result


def summary(service, key, sources):
    if not key:
        return None
    path = sources[service]
    if service == "shredly":
        days, last = read(
            path,
            """SELECT count(distinct date(h.date)), max(date(h.date))
            FROM users u LEFT JOIN history_rows h ON h.user_id=u.id AND h.deleted=0
            AND h.completed=1 WHERE u.id=? GROUP BY u.id""",
            key,
        )
        return (
            f"{days} training days · Last workout {last}"
            if last
            else "No completed workouts yet"
        )
    if service == "quizly":
        decks, due = read(
            path,
            """SELECT (select count(*) from decks where user_id=u.id and deleted=0),
            (select count(*) from card_schedules c join study_decks s using(user_id,deck_id)
             join decks d on d.id=c.deck_id and d.user_id=c.user_id
             where c.user_id=u.id and s.is_active=1 and d.deleted=0 and datetime(c.due_at)<=datetime('now'))
             FROM users u WHERE u.id=?""",
            key,
        )
        return f"{decks} decks · {due} scheduled cards due"
    if service == "bopthere":
        if not read(sources["members"], "select 1 from users where username=?", key):
            raise ValueError("No matching account")
        count, upcoming = read(
            path,
            """SELECT count(*), min(case when date(json_extract(t.entry_json,'$.startDate'))>=date('now')
            then date(json_extract(t.entry_json,'$.startDate')) end) FROM trip_members m
            JOIN trip_meta t ON t.trip_id=m.trip_id WHERE m.username=? AND t.deleted=0""",
            key,
        )
        return f"{count} trips · " + (
            "Next departure " + upcoming if upcoming else "No upcoming dates"
        )
    raise ValueError("Unknown service")


def export(config, dest):
    profiles = {}
    for profile, mappings in config["profiles"].items():
        profiles[profile] = {}
        for service, key in mappings.items():
            try:
                profiles[profile][service] = summary(service, key, config["sources"])
            except (sqlite3.Error, TypeError, ValueError, OSError):
                profiles[profile][service] = False
                print("Unavailable:", service, flush=True)
    tmp = dest.with_suffix(".new")
    tmp.write_text(json.dumps({"asof": int(time.time()), "profiles": profiles}))
    tmp.chmod(0o640)
    os.replace(tmp, dest)


if __name__ == "__main__":
    export(
        json.loads(Path(os.environ["MAP_FILE"]).read_text()), Path(os.environ["FEED"])
    )
