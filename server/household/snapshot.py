"""One-way, read-only projection. Run outside the public app, on a timer."""

import hashlib
import json
import os
import sqlite3
import subprocess
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Chicago")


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
    if service == "stirberry":
        # The preview has one private cookbook. The operator explicitly maps its reader.
        (raw,) = read(path, """SELECT json_group_array(json_object(
            'id',id,
            'name',substr(json_extract(body,'$.title'),1,120),
            'date',substr(json_extract(body,'$.date'),1,10),
            'time',substr(json_extract(body,'$.total_time'),1,180),
            'steps',json_extract(body,'$.steps'),
            'ingredients',json_extract(body,'$.ingredients')))
            FROM (SELECT id,body FROM recipes ORDER BY json_extract(body,'$.date') DESC LIMIT 300)""")
        rows=[]
        for item in json.loads(raw):
            lines=[]
            for row in (item["ingredients"] or [])[:60]:
                if isinstance(row,dict):
                    row=" ".join(str(row.get(k) or "") for k in ("quantity","item"))
                if isinstance(row,str):
                    lines.append(row.strip()[:180])
            rows.append({"id":item["id"], "name":item["name"] or "", "date":item["date"] or "",
                         "time":item["time"] or "", "ingredients":lines,
                         "steps":[v[:600] for v in (item["steps"] or [])[:30] if isinstance(v,str)]})
        return {"recipes":rows}
    if service == "jellyfin":
        name, year, stamp, amount = read(
            path,
            """SELECT Name, ProductionYear, DateCreated,
            count(*) over () FROM BaseItems WHERE Type='MediaBrowser.Controller.Entities.Movies.Movie'
            AND Path LIKE '/media/movies/%' AND IsVirtualItem=0 ORDER BY DateCreated DESC,Id DESC LIMIT 1""",
        )
        added = datetime.fromisoformat(stamp).replace(tzinfo=UTC).astimezone(ZONE)
        return (
            f"{amount} movies · Latest addition: {name} ({year}), added {added.date()}"
        )
    if service == "folio":
        books = json.loads(Path(sources["catalog"]).read_text())["Books"]
        latest = read(
            path,
            """SELECT key,json_extract(value,'$.pct') FROM entries
                   WHERE key LIKE 'pos:%' AND json_extract(value,'$.time') IS NOT NULL
                   ORDER BY json_extract(value,'$.time') DESC LIMIT 1""",
        )
        if latest:
            title = next(
                (b["Title"] for b in books if b["Work ID"] == latest[0].split(":")[1]),
                None,
            )
            if title:
                return f"{len(books)} books · Last opened: {title} ({latest[1]}%)"
        return f"{len(books)} books"
    if service == "memos":
        amount, pins, stamp = read(
            path,
            """SELECT count(*),sum(pinned),max(updated_ts)
         FROM memo WHERE creator_id=? AND row_status='NORMAL'""",
            key,
        )
        return f"{amount} active memos · {pins or 0} pinned" + (
            f" · Last edit {datetime.fromtimestamp(stamp, ZONE).date()}"
            if stamp
            else ""
        )
    if service in ("signal", "immich"):
        data = json.loads(Path(sources["indicators"]).read_text())
        if time.time() - data["asof"] > 420 or not data.get(service):
            return False
        if service == "immich":
            return data[service]
        (stamp,) = read(
            path,
            """SELECT max(m.created_at) FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE c.channel='signal'""",
        )
        return "Signal bridge online" + (
            f" · Last BopBop activity {datetime.fromtimestamp(stamp, ZONE).date()}"
            if stamp
            else ""
        )
    if service == "outing":
        start = datetime.now(ZONE).date()
        monday = start - timedelta(days=start.weekday())
        saved = read(
            path,
            """SELECT substr(json_extract(entry_json,'$.name'),1,80),date(json_extract(entry_json,'$.startDate')) FROM trip_meta t JOIN trip_members m ON m.trip_id=t.trip_id
        WHERE m.username=? AND t.deleted=0 AND json_extract(entry_json,'$.kind')='outing'
        AND coalesce(json_extract(entry_json,'$.status'),'') NOT IN ('draft','cancelled','canceled')
        AND date(json_extract(entry_json,'$.startDate')) BETWEEN ? AND ?
        ORDER BY 2 LIMIT 1""",
            key,
            str(monday),
            str(monday + timedelta(days=6)),
        )
        idea = read(
            path,
            """SELECT substr(title,1,80) FROM outing_ideas WHERE username=? AND saved_trip_id IS NULL
            AND trim(title)<>'' ORDER BY created_at DESC,idea_id LIMIT 1 OFFSET ?""",
            key,
            monday.isocalendar().week % 4,
        )
        if not idea:
            idea = read(
                path,
                "SELECT substr(title,1,80) FROM outing_ideas WHERE username=? AND saved_trip_id IS NULL ORDER BY created_at DESC LIMIT 1",
                key,
            )
        return {"outing": saved, "idea": idea[0] if idea else None}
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


def details(service,key,sources):
    """Opt-in, bounded projections. Never put these records in a browser profile."""
    path=sources[service]
    if service=="bopthere":
        query="""SELECT json_group_array(json_object('record',record,'title',title,'start',start,'end',finish,'arrival',arrival))
                FROM (SELECT CAST(t.trip_id AS TEXT) record,substr(json_extract(entry_json,'$.name'),1,100) title,
                       json_extract(entry_json,'$.startDate') start,json_extract(entry_json,'$.endDate') finish,
                       json_extract(entry_json,'$.arrivalAtHome') arrival
                       FROM trip_meta t JOIN trip_members m ON m.trip_id=t.trip_id
                       WHERE m.username=? AND t.deleted=0 AND coalesce(json_extract(entry_json,'$.kind'),'trip')='trip'
                       AND coalesce(json_extract(entry_json,'$.status'),'active')='active'
                       AND date(json_extract(entry_json,'$.endDate'))>=date('now','-1 day') ORDER BY start,record LIMIT 101)"""
    elif service=="quizly":
        query="""SELECT json_group_array(json_object('id',id,'title',title,'due',due))
                 FROM (SELECT d.id,coalesce(json_extract(d.deck_json,'$.metadata.deck_name'),json_extract(d.deck_json,'$.name'),json_extract(d.deck_json,'$.title'),d.id) title,
                       count(c.card_id) due FROM decks d JOIN study_decks s ON s.user_id=d.user_id AND d.id=s.deck_id
                       LEFT JOIN card_schedules c ON c.user_id=d.user_id AND d.id=c.deck_id AND datetime(c.due_at)<=datetime('now')
                       WHERE d.user_id=? AND d.deleted=0 AND s.is_active=1 GROUP BY d.id ORDER BY title LIMIT 101)"""
    elif service=="jellyfin":
        query="""SELECT json_group_array(json_object('title',Name,'year',ProductionYear))
                 FROM (SELECT Name,ProductionYear FROM BaseItems WHERE Type='MediaBrowser.Controller.Entities.Movies.Movie'
                   AND Path LIKE '/media/movies/%' AND IsVirtualItem=0 ORDER BY DateCreated DESC LIMIT 2001)"""
    elif service=="folio":
        books=json.loads(Path(sources["catalog"]).read_text())["Books"]
        rows=json.loads(read(path,"""SELECT json_group_object(key,json_extract(value,'$.pct'))
                            FROM entries WHERE key LIKE 'pos:%'""")[0])
        by_work={}
        for position,pct in rows.items():
            _,work,edition=position.split(":",2)
            by_work.setdefault(work,[]).append((edition,pct))
        matches=[]
        for book in books:
            work=str(book["Work ID"])
            for edition,pct in by_work.get(work,[("",None)]):
                matches.append({"title":book["Title"],"work":work,"edition":edition[:10],"progress":pct})
                if len(matches)>=2001:
                    return matches
        return matches
    elif service=="immich":
        return json.loads(Path(sources["indicators"]).read_text())["assets"]
    else:
        raise ValueError
    return json.loads(read(path,query,*(() if service=="jellyfin" else (key,)))[0])


def study_queue(key, sources):
    result = subprocess.run(
        ["/usr/local/bin/node", str(Path(__file__).with_name("quizly-study.mjs")),
         sources["quizly_server"], sources["quizly"]],
        input=json.dumps(key), text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=8,
    )
    data = json.loads(result.stdout)
    decks = data["decks"]
    if len(decks) <= 100 and any(
        sum(row[k] for row in decks) != data[k] for k in ("due","fresh")
    ):
        raise ValueError("Inconsistent study totals")
    return (f"{data['active']} active decks · {data['ready']} due now · "
            f"{data['due']} due this study day · {data['fresh']} new"), decks, data.get("activity")


def export(config, dest):
    profiles = {}
    records = {}
    bindings = {}
    for profile, mappings in config["profiles"].items():
        profiles[profile] = {}
        records[profile] = {}
        # Bind references to this member and source without copying operator
        # mappings or database paths into the public profile.
        bindings[profile] = {
            app: hashlib.sha256(json.dumps(
                [profile, app, key, str(config["sources"].get(app))], sort_keys=True
            ).encode()).hexdigest()
            for app, key in mappings.items() if key and app in ("stirberry", "memos")
        }
        for service, key in mappings.items():
            detailed = service in config.get("details",{}).get(profile,[])
            try:
                if service == "quizly" and key and config["sources"].get("quizly_server"):
                    text, decks, activity = study_queue(key, config["sources"])
                    profiles[profile][service] = text
                    if detailed:
                        records[profile][service] = decks
                        if activity is not None:
                            records[profile]["quizly_activity"] = activity
                    continue
                profiles[profile][service] = summary(service, key, config["sources"])
            except (
                sqlite3.Error,
                subprocess.SubprocessError,
                TypeError,
                ValueError,
                OSError,
                KeyError,
                IndexError,
            ):
                profiles[profile][service] = False
                print("Unavailable:", service, flush=True)
            if key and profiles[profile].get(service) and detailed:
                try:
                    records[profile][service]=details(service,key,config["sources"])
                except (sqlite3.Error,KeyError,ValueError,TypeError,OSError):
                    print("Details unavailable:",service,flush=True)
    tmp = dest.with_suffix(".new")
    tmp.write_text(json.dumps({"asof": int(time.time()), "profiles": profiles,"details": records,"bindings": bindings}))
    tmp.chmod(0o640)
    os.replace(tmp, dest)


if __name__ == "__main__":
    export(
        json.loads(Path(os.environ["MAP_FILE"]).read_text()), Path(os.environ["FEED"])
    )
