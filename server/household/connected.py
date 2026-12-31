"""Household workflows over member-scoped tools. No private gateway access."""

import json
import os
import re
import socket
import time
from datetime import date, datetime, timedelta
from itertools import pairwise

from flask import abort, g

if __package__:
    from . import apps, library, recall, review, transcript
    from .toolbox import Stop, Task, Tool, enabled
else:
    import apps
    import library
    import recall
    import review
    import transcript
    from toolbox import Stop, Task, Tool, enabled


def specialists(member, services, disabled, cloud):
    """Expose only the member's own usable agent metadata. Never pass through config."""
    available = {}
    try:
        configs = json.loads(os.getenv("BOPBOP_HOME_AGENTS", "{}"))
    except ValueError:
        return available
    for key, service in services.items():
        if service["state"] != "connected" or not enabled(key, "consult"):
            continue
        cfg = configs.get(key) if isinstance(configs, dict) else None
        if not cfg and key in os.getenv("BOPBOP_HOME_SPECIALISTS", "").split():
            cfg = {
                "name": apps.LABELS[key],
                "model": "Local",
                "members": [member],
                "route": "local",
            }
        if (
            not isinstance(cfg, dict)
            or type(cfg.get("members")) is not list
            or member not in cfg["members"]
        ):
            continue
        if not all(
            isinstance(cfg.get(k), str) and 0 < len(cfg[k]) <= 80
            for k in ("name", "model")
        ):
            continue
        if cfg.get("route") == "app-zdr":
            if not any(m in cloud for m in ("cloud:oss", "cloud:llama")):
                continue
        elif cfg.get("route") != "local":
            continue
        mode = (
            "off"
            if "agent." + key in disabled
            else "ask"
            if "auto." + key in disabled
            else "auto"
        )
        available[key] = {
            "name": cfg["name"],
            "model": cfg["model"],
            "route": cfg["route"],
            "mode": mode,
        }
    return available


def adapter(owner, app, name, args):
    with socket.socket(socket.AF_UNIX) as client:
        # Advice uses a separate application-owned worker when configured.
        if (
            name == "consult"
            and json.loads(os.getenv("BOPBOP_HOME_AGENTS", "{}"))
            .get(app, {})
            .get("route")
            == "app-zdr"
        ):
            client.settimeout(65)
            client.connect("/run/bop-advice-" + app + ".sock")
        else:
            client.settimeout(15)
            client.connect(
                os.getenv("BOPBOP_CONNECTOR_SOCKET", "/run/bop-connector.sock")
            )
        client.sendall(
            json.dumps(
                {"member": owner, "app": app, "tool": name, "arguments": args}
            ).encode()
            + b"\n"
        )
        with client.makefile("rb") as stream:
            result = json.loads(stream.readline(512000))
        if not result:
            raise ValueError
        return result


def sessions(data):
    grouped = {}
    for row in data["rows"]:
        if not row["completed"] or row["is_compound_parent"]:
            continue
        day = date.fromisoformat(row["date"][:10])
        key = (day, row["workout_program_id"], row["week_number"], row["day_number"])
        current = grouped.setdefault(
            key, {"date": str(day), "sets": 0, "total_reps": 0, "exercises": []}
        )
        current["sets"] += 1
        if row["reps"] is None:
            current["total_reps"] = None
        elif current["total_reps"] is not None:
            current["total_reps"] += row["reps"]
        name = row["exercise_name"][:80]
        if name not in current["exercises"] and len(current["exercises"]) < 12:
            current["exercises"].append(name)
    if data["truncated"] and len(grouped) < 3:
        raise Stop(
            "partial",
            "Shredly returned incomplete history. I can't verify two full sessions.",
        )
    items = sorted(grouped.values(), key=lambda item: item["date"], reverse=True)[:2]
    if not items:
        raise Stop("empty", "No completed Shredly sessions found in the last 365 days.")
    return {"sessions": items}


def session_label(item):
    reps = (
        "reps unavailable"
        if item["total_reps"] is None
        else f"{item['total_reps']} reps total"
    )
    return f"{item['date']} · {item['sets']} sets · {reps} · " + ", ".join(
        "Exercise name omitted" if "BOPBOP_" in name.upper() else " ".join(name.split())
        for name in item["exercises"]
    )


def comparison(data):
    first, *rest = data["sessions"]
    if not rest:
        raise Stop(
            "partial",
            "Shredly has only one completed session in range. " + session_label(first),
        )
    last = rest[0]
    change = f"{first['sets'] - last['sets']:+} sets"
    if None not in (first["total_reps"], last["total_reps"]):
        change += f" and {first['total_reps'] - last['total_reps']:+} reps"
    return f"Shredly · {change} in the latest workout\n{session_label(first)}\n{session_label(last)}"


def wants_advice(text):
    return bool(
        re.search(
            r"\b(recommend(?:ations?)?|suggest(?:ions?)?|advice|adapt|coach|should|how (?:can|do) i improve|how (?:am i doing|is my training going)|am i (?:progressing|overtraining)|what (?:to do|to change|would you do) next)\b",
            text,
        )
        and not re.search(
            r"\b(save|delete|add|send|schedule|create|edit|cancel|buy|no advice|without advice|do not (?:ask|consult)|don't (?:ask|consult))\b",
            text,
        )
    )


def workout_comparison(task, question, agent):
    data = task.call("shredly.get_user_history", {})
    report = comparison(data)
    if not wants_advice(question.lower()):
        return report
    if agent.get("mode") != "auto" or "shredly.consult" not in task.catalog:
        task.partial = True
        return report + "\n\nAutomatic Shredly advice is off or unavailable."
    # Pass validated measurements only. Stored exercise labels never become
    # instructions to the app's agent.
    totals = [
        {k: s[k] for k in ("date", "sets", "total_reps")} for s in data["sessions"]
    ]
    prompt = question + "\nVerified sessions, newest first. " + json.dumps(totals)
    try:
        advice = task.call("shredly.consult", {"question": prompt})["advice"]
    except Stop as exc:
        if exc.outcome not in {"unavailable", "limit", "invalid"}:
            raise
        task.partial = True
        advice = "I couldn't verify Shredly's advice. The comparison is from your saved workouts."
    if not task.authorize(task.catalog["shredly.get_user_history"]):
        raise Stop("denied", "The connection changed.")
    return report + "\n\n" + advice


def local_date(trip):
    if trip.get("arrival"):
        dt = datetime.fromisoformat(trip["arrival"])
        if dt.tzinfo:
            return dt.astimezone(apps.ZONE).date()
    raise Stop(
        "clarify",
        f"BopThere lists {trip['end']} as the trip end. What date do you get home in Central time? Use YYYY-MM-DD.",
    )


def recheck_trip(data, selected):
    # Bind the reply to both the app record and the displayed itinerary.
    if data["partial"] or data["items"].count(selected) != 1:
        raise Stop("stale", "The trip changed. Check the return date again.")
    return selected


def trip_records(rows, title=None):
    """Limit material from the active-trip projection before model delivery."""
    if rows is None:
        raise Stop("unavailable", "Detailed trips are unavailable for this account.")
    today = datetime.now(apps.ZONE).date()
    items = []
    partial = len(rows) > 100
    for trip in rows[:100]:
        try:
            name = trip["title"]
            start = date.fromisoformat(trip["start"])
            end = date.fromisoformat(trip["end"])
            if not isinstance(name, str) or not name.strip() or start > end:
                raise ValueError
        except (ValueError, TypeError, KeyError):
            partial = True
            continue
        if end >= today and (
            not title
            or re.search(r"(?<!\w)" + re.escape(title) + r"(?!\w)", name, re.IGNORECASE)
        ):
            items.append(trip)
    if title:
        exact = [t for t in items if t["title"].casefold() == title.casefold()]
        items = exact or items
    items.sort(key=lambda t: t["start"])
    return {"items": items[:20], "partial": partial or len(items) > 20}


TRIP_HINT = "Give a trip title to search for, or say “List my upcoming trips”."


def trip_read(task, text, selected, question):
    """Answer bounded itinerary reads. Never infer an arrival from a date or schedule a change."""
    text = re.sub(r"\b(?:(?:in|on|from|using) )?bop ?there\b[:,]?", "", text).strip(
        " .?!"
    )
    if re.search(
        r"\b(add|book|save|create|edit|delete|remove|cancel|update|change|send|schedule)\b",
        text,
    ):
        return None
    if not selected and not re.search(
        r'\b(next|upcoming|active|planned|current|travel calendar|when|where|what|which|show|list|find|look up|search|today|tomorrow|trips|do (?:i|we) have)\b|["“]|\d{4}-\d\d-\d\d',
        text,
    ):
        return None
    quoted = re.search(r'["“]([^"”]+)["”]', text)
    title = selected["title"] if selected else quoted[1].strip() if quoted else ""
    if not selected and not quoted:
        if re.search(r'["“”]', text):
            raise Stop("clarify", TRIP_HINT)
        named = re.search(r"\btrips? (?:to|called|named|for|in) (.+)$", text)
        if not named and not re.search(r"\btrips\b", text):
            named = re.search(
                r"\b(?:my|our|the) (?:next )?([\w'-]+(?: [\w'-]+){0,5}) trip\b", text
            )
        if not named:
            named = re.fullmatch(r"(?:find|look up|search(?: for)?) (.+)", text)
        if named:
            title = named[1].strip()
            if re.fullmatch(
                r"(?:(?:my|our|the|all|next|active|planned|upcoming|current|saved) )*trips?|next|upcoming|current|active|planned|longer|longest|shorter|shortest",
                title,
            ):
                title = ""
        if re.search(r"\btrips? (?:to|called|named|for|in)$", text):
            raise Stop("clarify", TRIP_HINT)
    if (quoted and not title) or title == "*" or len(title) > 160:
        raise Stop("clarify", TRIP_HINT)
    data = (
        task.call("bopthere.find", {"query": title})
        if title
        else task.call("bopthere.list_trips", {})
    )
    rows = [recheck_trip(data, selected)] if selected else data["items"]
    if quoted:
        rows = [t for t in rows if t["title"].casefold() == title.casefold()]
    today = str(datetime.now(apps.ZONE).date())
    on = re.search(r"\b(\d{4}-\d\d-\d\d|today|tomorrow)\b", text)
    home = re.search(r"\b(?:home|return|back|arrive|arrival)\b", text)
    next_trip = re.search(r"\bnext (?:trip|departure)\b", text)
    if on:
        try:
            day = (
                str(date.fromisoformat(today) + timedelta(days=on[1] == "tomorrow"))
                if on[1] in ("today", "tomorrow")
                else str(date.fromisoformat(on[1]))
            )
        except ValueError:
            raise Stop(
                "clarify", "Which date should I check? Use YYYY-MM-DD."
            ) from None
        if day < today:
            raise Stop(
                "unsupported", "BopThere provides current and upcoming trips only."
            )
        rows = [t for t in rows if t["start"] <= day <= t["end"]]
    elif next_trip or re.search(r"\bupcoming\b", text):
        rows = [t for t in rows if t["start"] >= today]
        if next_trip:
            rows = [t for t in rows if t["start"] == rows[0]["start"]]
    elif home or re.search(r"\bcurrent\b", text):
        now = [t for t in rows if t["start"] <= today]
        if (not title and now) or "current" in text:
            rows = now
    if data["partial"] and (next_trip or home or not rows):
        raise Stop(
            "partial", "The trip list is incomplete. Check BopThere for the dates."
        )
    if not rows:
        raise Stop("empty", "No matching current or upcoming BopThere trips.")
    if home and len(rows) > 1:
        task.pending = {
            "kind": "choose_trip",
            "choices": rows[:5],
            "question": question,
        }
        dates = "\n".join(
            f"Trip {i} · {r['title']} · {r['start']} to {r['end']}"
            for i, r in enumerate(rows[:5], 1)
        )
        raise Stop(
            "clarify",
            "Which trip? Reply with “Trip 1”, for example, or its exact name.\n"
            + dates,
        )
    if home:
        trip = rows[0]
        if trip.get("arrival"):
            try:
                dt = datetime.fromisoformat(trip["arrival"])
            except (TypeError, ValueError):
                dt = None
            if dt and dt.tzinfo:
                return f"BopThere · {trip['title']} · Home on {dt.astimezone(apps.ZONE).date()} Central time."
        return f"BopThere · {trip['title']} · {trip['end']} is the trip end. Your home arrival isn’t confirmed."
    if not title and re.search(r"\b(?:long|short)(?:est|er(?! than))\b", text):
        if data["partial"]:
            raise Stop(
                "partial", "The trip list is incomplete. Check BopThere before comparing dates."
            )

        def duration(row):
            return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days + 1

        choose = min if re.search(r"\bshort(?:er|est)\b", text) else max
        length = choose(map(duration, rows))
        matches = [row["title"] for row in rows if duration(row) == length]
        names = ", ".join(matches)
        if re.search(r"\b(?:only (?:the )?(?:title|name)|(?:title|name) only)\b", text):
            return names
        return f"BopThere · {names} · {length} calendar day{'s' if length != 1 else ''}"
    lines = [f"{r['title']} · {r['start']} through {r['end']}" for r in rows]
    if data["partial"]:
        lines.append("Partial results.")
    return "\n".join(lines)


def records(rows, query, limit):
    if rows is None:
        raise Stop(
            "unavailable", "Detailed records are unavailable for this connection."
        )
    candidates = rows[:limit]
    # Resolve a movie by release year before clipping matches to a page.
    if candidates and "year" in candidates[0]:
        movie = re.fullmatch(r"(.+?)\s+\(?(\d{4})\)?", query)
        if movie:
            exact = [r for r in candidates if r["title"].casefold() == query.casefold()]
            if exact:
                candidates = exact
            else:
                query = movie[1]
                candidates = [r for r in candidates if str(r["year"]) == movie[2]]
    matches = [
        r for r in candidates if query.casefold() in str(r.get("title", "")).casefold()
    ]
    return {"items": matches[:20], "partial": len(rows) > limit or len(matches) > 20}


def timeline(rows, query):
    try:
        if date.fromisoformat(query).isoformat() != query:
            raise ValueError
    except ValueError:
        raise Stop(
            "clarify", "Which date should I check in Immich? Use YYYY-MM-DD."
        ) from None
    # During a rolling upgrade older feeds contain individual assets.
    grouped = rows and "photos" in rows[0]
    return records(rows, query, 36525 if grouped else 2000)


def study_activity(report):
    # Quizly owns the learner's rollover hour, streak rules and review counts.
    streak = report["streakDays"]
    reviews = report["reviewedYesterday"]
    week = report["week"]
    if (
        type(streak) is not int
        or streak < 0
        or type(reviews) is not int
        or reviews < 0
        or not isinstance(week, list)
        or len(week) != 7
        or any(type(day["studied"]) is not bool for day in week)
        or week[-2]["studied"] != bool(reviews)
    ):
        raise ValueError
    days = [date.fromisoformat(day["key"]) for day in week]
    if any((b - a).days != 1 for a, b in pairwise(days)):
        raise ValueError
    return {
        "streakDays": streak,
        "reviewedYesterday": reviews,
        "yesterday": str(days[-2]),
        "through": str(days[-1]),
        "studied": [str(d) for d, day in zip(days, week) if day["studied"]],
    }


def library_turn(state, profile, bridge, question):
    task = None
    try:
        request = library.parse(question)
        task = build_task(state, profile, bridge, question, library_request=request)
        reply = library.answer(task, request)
        outcome = "completed"
    except Stop as exc:
        reply, outcome = exc.message, exc.outcome
    if task:
        task.finish(outcome)
    refs = {library.APPS[request[0]]: ""} if task else {}
    return {"reply": reply, "plain": True, "tool_outcome": outcome, "appRefs": refs}


def build_task(state, profile, bridge, question, google_request=None, *, library_request=None):
    owner = g.user["name"]
    google = g.google

    def authorize(tool):
        if not g.db.execute(
            "SELECT 1 FROM sessions WHERE name=? AND id=? AND expires>?",
            (owner, g.token, time.time()),
        ).fetchone():
            abort(401)
        if transcript.head()[0] != state["revision"]:
            abort(409)
        app = tool.app
        if not enabled(app, tool.name):
            return False
        if app in ("calendar", "gmail"):
            return google.get("linked") and google.get("binding", True)
        if app == "tv":
            return app not in profile["disabled"]
        service = profile["services"][app]
        if service["state"] != "connected":
            return False
        if app != "naughtybot" and time.time() - profile["asof"] > 300:
            return False
        if app in library.APPS.values():
            if service.get("requestsOnly") and not tool.direct_only:
                return False
            if tool.direct_only and (
                not library.allowed(owner) or not 0 <= time.time() - profile["asof"] <= 300
            ):
                return False
        if app in ("memos", "stirberry"):
            source = getattr(g, "tool_bindings", {}).get(app)
            if isinstance(source, str) and source:
                return json.dumps([source, service.get("url")])
            # Older feeds retain direct reads without cross-chat provenance.
            return (service["url"],) if service.get("url") else True
        return service.get("url") or True

    task = Task(
        g.db,
        owner,
        state.get("request_id"),
        profile["model"],
        authorize,
        correction=bool(apps.CORRECTION.match(question)),
    )

    def add(
        app,
        name,
        help,
        fields,
        fn,
        effect="read",
        verify=None,
        advice_model="",
        direct_only=False,
    ):
        if enabled(app, name):
            task.add(
                Tool(
                    app,
                    name,
                    help,
                    fields,
                    fn,
                    effect,
                    verify=verify,
                    advice_model=advice_model,
                    direct_only=direct_only,
                )
            )

    library.register(owner, add, library_request)

    if google_request and google.get("writable") and google.get("binding"):

        def create_event(args, token):
            draft = dict(
                args, id=token, minutes=int(args["minutes"]), binding=google["binding"]
            )
            if google_request("create", draft=draft).get("created") is not True:
                raise ValueError
            return {"event_id": token, "start": args["start"]}

        add(
            "calendar",
            "create_event",
            "Create a personal event without guests",
            {"start": 48, "title": 120, "minutes": 4},
            create_event,
            "schedule",
            lambda a, r: bool(r["event_id"]) and r["start"] == a["start"],
        )

    def remote(app, name):
        return lambda a, t: adapter(owner, app, name, a)

    for key, item in profile["services"].items():
        if key != "naughtybot":
            add(
                key,
                "summary",
                apps.HELP[key],
                {},
                lambda a, t, s=item: {"summary": s["summary"]},
            )
    add(
        "bopthere",
        "find",
        "Find current and upcoming trips. Supply a nonempty query with the trip title.",
        {"query": 160},
        lambda a, t: trip_records(g.tool_records.get("bopthere"), a["query"].strip()),
    )
    if enabled("bopthere", "find"):
        add(
            "bopthere",
            "list_trips",
            "List current and upcoming trips and dates, with no arguments.",
            {},
            lambda a, t: trip_records(g.tool_records.get("bopthere")),
        )
    if "quizly_activity" in g.tool_records:
        add(
            "quizly",
            "activity",
            "Current streak, yesterday’s review count and days studied over the last seven Quizly study days",
            {},
            lambda a, t: study_activity(g.tool_records["quizly_activity"]),
        )
    for key in ("quizly", "folio", "jellyfin", "immich"):
        add(
            key,
            "find",
            {
                "quizly": "Active decks and due counts",
                "folio": "Find books with reading progress",
                "jellyfin": "Find saved movies by title",
                "immich": "Find timeline assets by YYYY-MM-DD",
            }[key],
            {"query": 160},
            lambda a, t, k=key: (
                timeline(g.tool_records.get(k), a["query"])
                if k == "immich"
                else records(
                    g.tool_records.get(k),
                    "" if a["query"] == "*" else a["query"],
                    100 if k == "quizly" else 2000,
                )
            ),
        )

    def unread(a, t):
        if google.get("mail") is None:
            raise Stop("unavailable", "Gmail couldn't report your unread count.")
        return {"unread": google["mail"]}

    add("gmail", "unread", apps.HELP["gmail"], {}, unread)

    def events(a, t):
        if google.get("calendar") is None:
            raise Stop("unavailable", "Calendar is unavailable.")
        day = date.fromisoformat(a["day"])
        today = datetime.now(apps.ZONE).date()
        if (
            not today - timedelta(days=today.weekday())
            <= day
            <= today + timedelta(days=7)
        ):
            raise Stop("partial", "That date is outside the available calendar window.")
        items = [
            e
            for e in google["calendar"]
            if apps.event_time(e["start"]).date() <= day
            and apps.event_time(e["end"])
            > datetime.combine(day, datetime.min.time(), apps.ZONE)
        ]
        return {
            "events": items[:20],
            "partial": bool(google.get("partial") or len(items) > 20),
        }

    add("calendar", "events", "Primary events on a Central date", {"day": 10}, events)
    add(
        "shredly",
        "get_app_help",
        "Find instructions in Shredly's own help catalog",
        {"query": 500},
        remote("shredly", "get_app_help"),
    )
    add(
        "shredly",
        "get_user_history",
        "Compare the last two completed workouts",
        {},
        lambda a, t: sessions(adapter(owner, "shredly", "get_user_history", {})),
    )
    add(
        "shredly",
        "get_user_context",
        "Saved single-day workout names",
        {},
        lambda a, t: {
            "workouts": adapter(owner, "shredly", "get_user_context", {})["workouts"]
        },
    )

    def today_workouts(a, t):
        context = adapter(owner, "shredly", "get_user_context", {})
        if context["today"] != str(datetime.now(apps.ZONE).date()):
            raise Stop(
                "stale",
                "Shredly and Chat disagree about today's date. Check the date in Shredly.",
            )
        rows = context["todayWorkouts"]
        if type(rows) is not list:
            raise ValueError
        return {"date": context["today"], "workouts": rows}

    if enabled("shredly", "get_user_context"):
        add(
            "shredly",
            "today_workouts",
            "Today's planned workouts from Shredly's calendar",
            {},
            today_workouts,
        )
    add(
        "shredly",
        "schedule_workout_on_date",
        "Schedule a saved workout",
        {"scheduleId": 160, "date": 10},
        remote("shredly", "schedule_workout_on_date"),
        "schedule",
        lambda a, r: r["saved"] is True and all(r[k] == v for k, v in a.items()),
    )
    add(
        "memos",
        "search_memos",
        "Search your own memos",
        {"query": 160},
        remote("memos", "search_memos"),
    )
    if enabled("memos", "search_memos"):
        add(
            "memos",
            "list_memos",
            "Check the first 25 of your memos for recent or pinned entries",
            {"view": ["latest", "pinned"]},
            remote("memos", "search_memos"),
            direct_only=True,
        )
        add(
            "memos",
            "tagged_memos",
            "Find your own memos with one tag",
            {"tag": 80},
            remote("memos", "search_memos"),
            direct_only=True,
        )
    add(
        "memos",
        "get_memo",
        "Read one of your memo search results",
        {"memo_uid": 128},
        remote("memos", "get_memo"),
        direct_only=True,
    )
    add(
        "memos",
        "create_memo",
        "Save a private memo",
        {"content": 1000},
        remote("memos", "create_memo"),
        "create",
        lambda a, r: r["private"] is True and bool(r["name"]),
    )

    def tv(a, t):
        result, status = bridge("tv", a)
        if status != 200 or "error" in result or type(result.get("power")) is not bool:
            if t:
                raise Stop(
                    "unknown",
                    "The TV didn't confirm the change. Check the TV before trying again.",
                )
            raise Stop(
                "unavailable",
                "I couldn't reach the TV. Check its power and network connection.",
            )
        return {"power": result["power"], "app": result.get("app", "")}

    add(
        "tv",
        "status",
        "Current power and app",
        {},
        lambda a, t: tv({"action": "status"}, t),
    )
    add(
        "tv",
        "control",
        "Set TV power or open a configured app",
        {"action": ["on", "off", "home", "launch", "store"], "name": 48},
        tv,
        "control",
        lambda a, r: (
            r["power"] == (a["action"] != "off")
            and (
                a["action"] in ("on", "off")
                or r["app"].casefold()
                == {"home": "Home", "store": "Play Store"}.get(
                    a["action"], a["name"]
                ).casefold()
            )
        ),
    )
    for key, agent in profile["agents"].items():
        if agent["mode"] == "off":
            continue

        def consult(a, t, k=key, info=agent):
            response = adapter(owner, k, "consult", a)
            if info["route"] == "app-zdr" and (
                response.get("route") != "app-zdr"
                or response.get("model") != info["model"]
            ):
                raise Stop(
                    "unavailable", "The app's verified model route is unavailable."
                )
            answer = response["advice"]
            if (
                type(answer) is not str
                or not 0 < len(answer.strip()) <= 4000
                or "BOPBOP_" in answer
            ):
                raise ValueError
            return {
                "advice": info["name"]
                + " · "
                + info["model"]
                + " · Advice only\n"
                + answer,
                "usage": response.get("usage", {}),
            }

        add(
            key,
            "consult",
            "Ask " + agent["name"] + " for advice using " + agent["model"],
            {"question": 1000},
            consult,
            advice_model=agent["model"],
        )

    return task


def descriptions(profile, revision, bridge, google_request):
    """Use the same declarations as Chat without calling the connected apps."""
    if not os.getenv("BOPBOP_HOME_TOOLS"):
        return {}
    task = build_task({"revision": revision}, profile, bridge, "", google_request)
    details = {}
    for tool in task.catalog.values():
        if tool.app not in profile["services"] or tool.name in ("summary", "consult"):
            continue
        if tool.name in ("find", "list_trips") and tool.app not in g.tool_records:
            continue
        if task.authorize(tool):
            details.setdefault(tool.app, []).append(tool.help)
    # The cookbook publishes a live catalog only when requested. Keep its
    # preview useful even while the notes connection is unavailable.
    if profile["recipeNotes"] and enabled("stirberry", "stirberry_append_note"):
        details["stirberry"] = [
            "Saved recipes, timing and kitchen notes",
            "Save a note on request",
        ]
    return {k: " · ".join(values) for k, values in details.items()}


def cookbook_tools(task, bridge):
    def book(payload):
        data, status = bridge("cookbook", payload)
        if status == 409:
            raise Stop("stale", "The recipe changed. Please check the current version.")
        if status != 200 or (payload.get("id") and data["id"] != payload["id"]):
            raise ValueError
        return data

    def append(args, token):
        if not args["revision"].isdigit():
            raise ValueError
        result = book(dict(args, revision=int(args["revision"]), token=token))
        if result.get("disposition") == "removed":
            raise Stop("stale", "That note has already been removed.")
        return result

    def receipt(args, result):
        return (
            result["id"] == args["id"]
            and result["disposition"] in ("created", "existing")
            and isinstance(result["note_id"], str)
            and bool(result["note_id"])
        )

    # An app update may change the schema but cannot acquire new effects.
    handlers = {
        "stirberry_find_recipes": ("read", lambda a, t: book({"query": a["query"]})),
        "stirberry_get_recipe": (
            "read",
            lambda a, t: book({"id": a["id"], "section": a["section"]}),
        ),
        "stirberry_list_notes": (
            "read",
            lambda a, t: book({"id": a["id"], "section": "notes"}),
        ),
        "stirberry_append_note": ("append", append),
    }
    catalog = book({"catalog": True})
    if catalog["app"] != "stirberry" or catalog["version"] != 1:
        raise Stop(
            "unavailable", "The connected cookbook uses an incompatible tool version."
        )
    for entry in catalog["tools"]:
        name = entry["name"]
        if name not in handlers or not enabled("stirberry", name):
            continue
        effect, handler = handlers[name]
        if entry["effect"] != effect or type(entry["fields"]) is not dict:
            raise Stop("unavailable", "The cookbook definition changed.")
        task.add(
            Tool(
                "stirberry",
                name,
                entry["help"],
                entry["fields"],
                handler,
                effect,
                verify=receipt if effect == "append" else None,
            )
        )


def private_answer(task, allowed, question, results, infer):
    tools = task.offer(allowed)
    if allowed == {"shredly"} and re.search(
        r"(?i)\b(session|sessions|reps|sets|performance|trained|training)\b", question
    ):
        tools = [tool for tool in tools if tool["tool"] == "get_user_history"]
    if not tools:
        raise Stop("unsupported", "I don't have a suitable read for that question.")
    # A question about the member's latest completed sessions already
    # identifies the only relevant read. Spend inference on the explanation.
    if (
        allowed == {"shredly"}
        and not results
        and len(tools) == 1
        and tools[0]["tool"] == "get_user_history"
        and not tools[0]["arguments"]
        and re.search(
            r"(?i)\bmy (?:most recent|last|prior|previous|latest|recent) (?:completed )?(?:sessions?|training sessions?|workouts?)\b",
            question,
        )
    ):
        value = task.call("shredly.get_user_history", {})
        if len(value["sessions"]) == 2:
            value["comparison"] = comparison(value)
        results.append({"app": "shredly", "tool": "get_user_history", "data": value})
    for step in range(3):
        if time.monotonic() > task.deadline:
            break
        bindings = {}
        for item in results:
            key = item["app"] + "." + item["tool"]
            bindings[key] = task.authorize(task.catalog[key])
            if not bindings[key]:
                raise Stop("denied", "The connection changed.")
        available = [
            tool
            for tool in tools
            if tool["arguments"]
            or not any(
                done["app"] == tool["app"] and done["tool"] == tool["tool"]
                for done in results
            )
        ]
        context = {"tools": available[:12] if step < 2 else [], "results": results}
        if len(json.dumps(context, ensure_ascii=False)) > 9000:
            raise Stop(
                "clarify", "That's too much data for one answer. Narrow the request."
            )
        start = time.monotonic()
        result, status = infer(
            {"message": question, "prior_chat": [], "tool_context": context}
        )
        review.operation(
            task.id,
            "household",
            "inference",
            1,
            "private",
            task.model,
            start,
            "completed" if status == 200 else "unavailable",
            0,
            result.get("retried") is True,
            False,
            False,
            result.get("usage"),
        )
        if any(
            task.authorize(task.catalog[k]) != previous
            for k, previous in bindings.items()
        ):
            raise Stop("denied", "The connection changed.")
        if status != 200:
            break
        answer = re.sub(r"^<emote>\w+</emote>", "", result["reply"]).strip()
        if answer.startswith("BOPBOP_TOOL") and step < 2:
            try:
                call = json.loads(answer[len("BOPBOP_TOOL") :])
            except ValueError:
                break
            if (
                results
                and not available
                and any(
                    type(call) is dict
                    and done["app"] == call.get("app")
                    and done["tool"] == call.get("tool")
                    for done in results
                )
            ):
                break
            if type(call) is not dict or not any(
                tool["app"] == call.get("app") and tool["tool"] == call.get("tool")
                for tool in context["tools"]
            ):
                raise Stop("invalid", "The model requested an unsupported operation.")
            try:
                value = task.proposal(call, allowed)
            except Stop as exc:
                if (
                    exc.outcome == "invalid"
                    and call.get("app") == "bopthere"
                    and call.get("tool") == "find"
                ):
                    raise Stop("clarify", TRIP_HINT) from None
                raise
            if call["app"] == "bopthere" and call["tool"] in ("find", "list_trips"):
                # Selection keys stay in server-side continuations.
                value = dict(
                    value,
                    items=[
                        {k: row.get(k) for k in ("title", "start", "end", "arrival")}
                        for row in value["items"]
                    ],
                )
            if call["tool"] == "get_user_history" and len(value["sessions"]) == 2:
                value["comparison"] = comparison(value)
                if re.search(r"(?i)\breps?\b", question) and re.search(
                    r"(?i)\b(more|less|fewer|difference|change)\b", question
                ):
                    return value["comparison"]
            results.append({"app": call["app"], "tool": call["tool"], "data": value})
        elif results and answer and "BOPBOP_" not in answer:
            if (
                allowed == {"shredly"}
                and len(results) == 1
                and results[0]["tool"] == "get_user_history"
                and re.search(
                    r"(?i)\b(?:per set|each set|reps? each|repetitions each|sets? of \d+|\d+\s*[×x]\s*\d+)\b",
                    answer.replace("*", ""),
                )
            ):
                # A session aggregate cannot establish individual set sizes.
                return (
                    comparison(results[0]["data"])
                    + "\nOnly session totals are available here."
                )
            return answer
        else:
            break
    if results and results[-1]["tool"] == "get_user_history":
        return comparison(results[-1]["data"])
    raise Stop(
        "unavailable", "I couldn't finish that answer using verified app records."
    )


def recipe_context(recent, recipes):
    """A selected recipe or a full title in the user's own words. No model guesses."""
    for turn in recent:
        ref = turn.get("appRefs", {}).get("stirberry")
        if ref:
            return [{"id": ref, "revision": None, "title": None}]
        if turn.get("pending"):
            break
        if turn.get("plain"):
            continue
        text = " ".join(turn["user"].casefold().split())
        matches = []
        for recipe in recipes:
            name = " ".join(recipe["name"].casefold().split())
            if not recipe.get("id") or not name or name not in text:
                continue
            if len(name.split()) == 1 and text != name and '"' + name + '"' not in text:
                continue
            if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text):
                matches.append(
                    {"id": recipe["id"], "title": recipe["name"], "revision": None}
                )
        if matches:
            return matches
    return []


def last_recipe_change(task, refs, selected):
    first = datetime.now(apps.ZONE).date() - timedelta(days=34)
    row = g.db.execute(
        """SELECT receipt FROM chat.operations
        WHERE owner=? AND operation='stirberry.stirberry_append_note' AND stamp>=?
        AND json_extract(receipt,'$.id')=? ORDER BY stamp DESC,rowid DESC LIMIT 1""",
        (
            g.user["name"],
            datetime.combine(first, datetime.min.time(), apps.ZONE).timestamp(),
            selected,
        ),
    ).fetchone()
    if not row:
        raise Stop(
            "empty", "I have no verified note save for that recipe in the last 35 days."
        )
    receipt = json.loads(row[0])
    recall.check_binding(task, "stirberry", "stirberry_list_notes", receipt)
    data = task.call("stirberry.stirberry_list_notes", {"id": selected})
    refs["stirberry"] = selected
    for item in data["items"]:
        if item["id"] == receipt["note_id"]:
            return f"{data['title']} · Last verified note I saved\n{item['text']}"
    if data.get("next") is not None:
        raise Stop(
            "partial",
            "I verified a save, but the note is outside the latest results or has been removed. Check Stirberry.",
        )
    return f"{data['title']} · The last note I saved is no longer in Stirberry."


def recipe(task, question, recent, refs, resume, infer):
    text = question.lower()
    note = apps.NOTE.search(question)
    draft = re.fullmatch(
        r"(?i)(?:draft|preview) (?:a )?note(?: for (?:stirberry|this recipe))?:\s*(.+)",
        question,
    )
    explicit = re.match(
        r"(?i)^(?:please )?(?:(?:pull up|show|open) (?:the |my |that |this )?(?:stirberry )?recipe and )?(?:add|save|append|write|leave|put) (?:a |this |the |my )?note\b",
        question,
    )
    preview = not explicit or bool(
        re.search(
            r"\b(draft|preview|suggest|would|could|should|example|don't|do not|never|without|instead|if)\b",
            text,
        )
    )
    selected = expected_title = None
    lead = question[: note.start()] if note else question
    content = note[1].strip() if note else ""
    explicit_target = False
    revision = None
    if resume:
        selected = resume["id"]
        expected_title = resume.get("title")
        revision = resume["revision"]
        content = resume["text"]
        lead = ""
        note = True
        preview = resume["preview"]
    elif draft:
        note = True
        lead = ""
        content = draft[1].strip()
        preview = True
    elif note and re.search(r"(?i)\bnote (?:for|on|to|about) ", question):
        if ":" not in content:
            raise Stop(
                "clarify",
                "Use the recipe title followed by a colon and the exact note.",
            )
        lead, content = map(str.strip, content.split(":", 1))
        lead = re.sub(
            r"(?i)^(?:to |on )?(?:my |the )?(?:stirberry )?(?:recipe )?(?:for )?",
            "",
            lead,
        ).strip(' “"”')
        explicit_target = True
    title = re.search(r'["“]([^"”]+)["”]', lead)
    if title:
        lead = title[1]
        explicit_target = True
    cleaned = re.sub(
        r"(?i)\b(show|me|the|my|our|please|pull up|saved|stirberry|recipes?|find|open|look up|notes?|latest|last|newest|kitchen|ingredients|steps|method|timing|for|on|of|to|that|this|it|and|its|what|are|in|give|from|add|save|append)\b",
        " ",
        lead,
    )
    query = " ".join((lead if explicit_target else cleaned).strip(" .?!,:").split())
    if note and content and (query or not selected):
        task.pending = {"kind": "recipe_title", "text": content, "preview": preview}
    if query:
        found = task.call("stirberry.stirberry_find_recipes", {"query": query})
        rows = found["items"]
        if not rows:
            raise Stop(
                "empty",
                "No saved Stirberry title matched. Which recipe should I look up?",
            )
        exact = [r for r in rows if r["title"].casefold() == query.casefold()]
        if len(exact) == 1 and not found.get("next"):
            rows = exact
        if len(rows) != 1 or found.get("next") is not None:
            if note and content and not found.get("next"):
                task.pending = {
                    "kind": "choose_recipe",
                    "choices": [
                        {"id": r["id"], "title": r["title"], "revision": r["revision"]}
                        for r in rows[:5]
                    ],
                    "text": content,
                    "preview": preview,
                }
            raise Stop(
                "clarify",
                "Which Stirberry recipe? " + " · ".join(r["title"] for r in rows[:5]),
            )
        selected = rows[0]["id"]
        revision = rows[0]["revision"]
    if not selected:
        candidates = recipe_context(recent, g.recipes)
        if len(candidates) > 1:
            if note and content:
                task.pending = {
                    "kind": "choose_recipe",
                    "choices": candidates[:5],
                    "text": content,
                    "preview": preview,
                }
            raise Stop(
                "clarify",
                "Which Stirberry recipe? "
                + " · ".join(r["title"] for r in candidates[:5]),
            )
        if not candidates:
            raise Stop("clarify", "Which Stirberry recipe should I use?")
        selected = candidates[0]["id"]
        expected_title = candidates[0]["title"]
    task.pending = None
    refs["stirberry"] = selected
    section = (
        "summary"
        if note
        else next(
            (
                k
                for pattern, k in [
                    ("ingredient", "ingredients"),
                    ("note", "notes"),
                    ("time|timing", "total_time"),
                ]
                if re.search(pattern, text)
            ),
            "steps",
        )
    )
    result = (
        task.call("stirberry.stirberry_list_notes", {"id": selected})
        if section == "notes"
        else task.call(
            "stirberry.stirberry_get_recipe", {"id": selected, "section": section}
        )
    )
    title = result["title"]
    if (expected_title and expected_title != title) or (
        revision is not None and revision != result["revision"]
    ):
        raise Stop("stale", "The recipe changed. Check it again.")
    if note:
        if not content:
            raise Stop("clarify", "What should the note say?")
        if (not resume or resume.get("kind") != "save_note") and re.match(
            r"(?i)^(explaining|suggesting|about how|on how)\b", content
        ):
            evidence = task.call(
                "stirberry.stirberry_get_recipe", {"id": selected, "section": "steps"}
            )
            if evidence["revision"] != result["revision"]:
                raise Stop("stale", "The recipe changed. Check it again.")
            content = private_answer(
                task,
                {"stirberry"},
                "Write only the requested short kitchen note " + content,
                [
                    {
                        "app": "stirberry",
                        "tool": "stirberry_get_recipe",
                        "data": evidence,
                    }
                ],
                infer,
            )
        if preview:
            task.pending = {
                "kind": "save_note",
                "title": title,
                "id": selected,
                "revision": result["revision"],
                "text": content,
            }
            return f"Draft for {title} · {content}\nNothing saved."
        if query and query.casefold() != title.casefold():
            raise Stop(
                "clarify",
                f"Did you mean {title}? Use the exact title to save the note.",
            )
        args = {"id": selected, "revision": str(result["revision"]), "text": content}
        key = "stirberry.stirberry_append_note"
        task.bind(key, args)
        receipt = task.call(key, args)
        return f"Saved in Stirberry · {title}\n{content}\nNote {receipt['note_id']}"
    if section == "notes":
        lines = [n["text"] for n in result["items"]]
        if "latest" in text or "last" in text:
            lines = lines[:1]
        return title + " · Kitchen notes\n" + ("\n".join(lines) or "No notes recorded.")
    data = result[section]
    if isinstance(data, list):
        data = "\n".join(
            (
                " ".join(str(s.get(k) or "") for k in ("quantity", "item")).strip()
                if isinstance(s, dict)
                else str(s)
            )
            for s in data
        )
    return f"Stirberry · {title}\n{data or 'No saved details.'}"


def place_workout(task, refs, label, day, *, trip=None, selection=None):
    if day < datetime.now(apps.ZONE).date():
        raise Stop("clarify", "Which future date should I use?")
    library = task.call("shredly.get_user_context", {})["workouts"]
    label = (
        label.casefold()
        if selection
        else label.casefold().removeprefix("saved ").strip(' “"”')
    )
    hits = [w for w in library if w["name"].casefold() in (label, label + " workout")]
    if selection is not None:
        hits = [w for w in library if w["name"].casefold() == label]
        if hits != [selection]:
            raise Stop(
                "stale", "The workout library changed. Check the workout in Shredly."
            )
    if len(hits) != 1:
        if not library:
            raise Stop("empty", "Shredly has no saved single-day workouts to schedule.")
        candidates = (
            hits or [w for w in library if label in w["name"].casefold()] or library
        )[:5]
        task.pending = {
            "kind": "choose_workout",
            "choices": candidates,
            "date": day.isoformat(),
            "trip": trip,
        }
        raise Stop(
            "clarify",
            f"Which saved workout should I schedule on {day}? Reply with an exact name. "
            + " · ".join(w["name"] for w in candidates),
        )
    args = {"scheduleId": hits[0]["id"], "date": str(day)}
    task.bind("shredly.schedule_workout_on_date", args)
    task.call("shredly.schedule_workout_on_date", args)
    refs["shredly"] = args["scheduleId"]
    return f"Shredly · Scheduled {hits[0]['name']} on {day}."


def activity(profile):
    """Answer from the member's receipts without sending history to a model."""
    labels = {
        "stirberry.stirberry_append_note": "Recipe note",
        "calendar.create_event": "Personal event",
        "shredly.schedule_workout_on_date": "Workout placement",
        "memos.create_memo": "Private memo",
        "tv.control": "TV command",
    }
    first = datetime.now(apps.ZONE).date() - timedelta(days=34)
    rows = g.db.execute(
        """SELECT stamp,operation,receipt FROM chat.operations
                        WHERE owner=? AND stamp>=? ORDER BY stamp DESC,rowid DESC LIMIT 50""",
        (
            g.user["name"],
            datetime.combine(first, datetime.min.time(), apps.ZONE).timestamp(),
        ),
    )
    lines = []
    for stamp, key, receipt in rows:
        app = key.split(".")[0]
        if key not in labels or app not in apps.capabilities(profile)["enabled"]:
            continue
        label = labels[key]
        result = json.loads(receipt) if receipt else {}
        when = datetime.fromtimestamp(stamp, apps.ZONE)
        detail = (
            result.get("date")
            or result.get("start")
            or result.get("note_id")
            or result.get("name")
            or ""
        )
        status = "verified" if receipt else "unverified · check the app before retrying"
        lines.append(
            f"{when:%b %-d, %-I:%M %p} CT · {label} · {status}"
            + (" · " + detail if detail else "")
        )
    return {
        "plain": True,
        "reply": "Recent app activity\n"
        + ("\n".join(lines[:10]) or "No recent changes recorded for connected apps."),
        "google_lookup": True,
        "tool_outcome": "completed",
    }


def route(question, state, profile, bridge, infer, lookup=None, google_request=None):
    text = question.lower().strip()
    if lookup is None and recall.matches(text, state):
        task = build_task(state, profile, bridge, question, google_request)
        return recall.answer(task, text, profile, lambda: cookbook_tools(task, bridge))
    recent = list(apps.recent_turns(state))
    changes = re.fullmatch(
        r"what (?:did (?:we|you) change|changed) last time(?: (?:in stirberry|on (?:that|this|the) recipe))?[?]?",
        text,
    )
    selected = (
        next(
            (
                t["appRefs"]["stirberry"]
                for t in recent
                if t.get("appRefs", {}).get("stirberry")
            ),
            None,
        )
        if changes
        else None
    )
    if re.fullmatch(
        r"(?:show (?:me )?)?(?:my )?(?:recent )?app (?:activity|changes)[?]?", text
    ) or (
        changes
        and not (
            selected
            and enabled("stirberry", "stirberry_list_notes")
            and profile.get("recipeNotes")
        )
    ):
        return activity(profile)
    if not os.getenv("BOPBOP_HOME_TOOLS"):
        return None
    previous = state["turns"][-1] if state["turns"] else {}
    resumed = note_resume = chosen_trip = workout_choice = memo_choice = None
    pending = {}
    # Resume only from server-created state. Never parse assistant prose as authority.
    if (
        previous.get("scope") == "apps"
        and previous.get("thread") == state["thread"]
        and previous.get("pending")
        and time.time() - previous["stamp"] < 86400
    ):
        pending = json.loads(previous["pending"])
        if pending["kind"] == "memo_results":
            pick = re.fullmatch(
                r"(?:please )?(?:read|open|show)(?: me)? (?:the )?(?:full )?(?:memo )?(?:(first|second|third|fourth|fifth|[1-5])(?: one| memo)?|it|that memo|memo)(?: in full)?[.!?]?",
                text,
            )
            if pick:
                choices = pending["choices"]
                index = 0
                if pick[1]:
                    index = (
                        int(pick[1]) - 1
                        if pick[1].isdigit()
                        else ["first", "second", "third", "fourth", "fifth"].index(
                            pick[1]
                        )
                    )
                if index >= len(choices) or (not pick[1] and len(choices) > 1):
                    return {
                        "reply": "Which result? Say “Read memo 1” or give another result number.",
                        "plain": True,
                        "pending": json.dumps(pending),
                        "tool_outcome": "clarify",
                    }
                memo_choice = choices[index]
        elif pending["kind"] == "recipe_title":
            targets = [
                r
                for r in g.recipes
                if r.get("id") and r["name"].casefold() == text.strip('“”"').casefold()
            ]
            if len(targets) == 1:
                note_resume = dict(
                    pending,
                    id=targets[0]["id"],
                    title=targets[0]["name"],
                    revision=None,
                )
        elif pending["kind"] == "choose_recipe":
            hits = [
                r
                for r in pending["choices"]
                if r["title"].casefold() == text.casefold()
            ]
            if len(hits) == 1:
                note_resume = dict(
                    hits[0], text=pending["text"], preview=pending["preview"]
                )
        elif pending["kind"] == "save_note" and re.fullmatch(
            r"(?:please )?save (?:it|that|the note|that note)[.!]?", text
        ):
            note_resume = dict(pending, preview=False)
        elif pending["kind"] == "choose_workout":
            hits = [
                w
                for w in pending["choices"]
                if w["name"].casefold() == text.strip('“”"').casefold()
            ]
            if len(hits) == 1:
                workout_choice = hits[0]
                chosen_trip = pending.get("trip")
            elif hits:
                return {
                    "tool_outcome": "clarify",
                    "plain": True,
                    "reply": "More than one saved workout has that name. Open Shredly to choose the right one.",
                }
        elif pending["kind"] == "choose_trip":
            matches = [
                t
                for t in pending["choices"]
                if t["title"].casefold() == text.strip('“”"').casefold()
            ]
            pick = re.fullmatch(r"trip ([1-5])[.!]?", text)
            if pick:
                index = int(pick[1]) - 1
                matches = pending["choices"][index : index + 1]
            if len(matches) == 1:
                chosen_trip = matches[0]
                question = pending.get("question", previous["user"])
                text = question.lower()
            elif pick or matches:
                return {
                    "tool_outcome": "clarify",
                    "plain": True,
                    "pending": json.dumps(pending),
                    "reply": "Choose one of the listed trips by number, for example “Trip 1”.",
                }
        elif pending["kind"] == "arrival" and re.fullmatch(r"\d{4}-\d\d-\d\d", text):
            resumed = text
            chosen_trip = pending["trip"]
            question = pending.get("question", previous["user"])
            text = question.lower()
    text = apps.routing_text(text)
    keys = apps.named_apps(text)
    if re.search(r"\bmy (?:study|flashcard) streak\b", text):
        keys.add("quizly")
    requested = set()
    asking = re.match(r"^(?:please )?(?:ask|consult)\b", text)
    # Recognize the member's configured name even when the connection
    # is disabled. A named request must never fall through to generic chat.
    aliases = dict(profile["agents"])
    try:
        configured = json.loads(os.getenv("BOPBOP_HOME_AGENTS", "{}"))
    except ValueError:
        configured = {}
    if isinstance(configured, dict):
        for key, cfg in configured.items():
            if (
                key in profile["services"]
                and isinstance(cfg, dict)
                and isinstance(cfg.get("members"), list)
                and g.user["name"] in cfg["members"]
                and isinstance(cfg.get("name"), str)
                and cfg["name"]
            ):
                aliases.setdefault(key, cfg)
    for app_id, info in aliases.items():
        agent_name = re.escape(info["name"].lower())
        if re.match(
            rf"^(?:(?:please )?(?:ask|consult) (?:the |my )?|(?:what (?:does|would) )){agent_name}\b|^{agent_name}[:,]",
            text,
        ):
            requested.add(app_id)
            keys.add(app_id)
    if asking:
        requested.update(
            k for k in keys if re.search(rf"\b(?:ask|consult) (?:the |my )?{k}\b", text)
        )
    if requested and any(not enabled(k) for k in requested):
        return {
            "plain": True,
            "reply": "That app’s agent is unavailable. I haven’t contacted it.",
            "tool_outcome": "unavailable",
        }
    if not keys - {"bopthere"} and re.search(
        r"\b(?:what (?:workout|training) (?:would you (?:suggest|recommend)|should i do)|how should i train|recommend (?:me )?a workout|how should i (?:exercise|work out)|suggest (?:a |an )?(?:workout|training plan))\b",
        text,
    ):
        keys.add("shredly")
    # Automatic inserts require a complete, literal personal event. Free-form
    # requests still use the existing editable calendar draft.
    event = re.fullmatch(
        r'(?i)(?:please )?(?:add|create) (?:a )?(?:personal )?(?:calendar )?event ["“]([^"”]{1,120})["”] (?:on )?(\d{4}-\d\d-\d\d) (?:at )?(\d\d:\d\d)(?: CT)? for (\d{1,4}) minutes?[.!]?',
        question,
    )
    if event:
        keys = {"calendar"}
    workout = re.fullmatch(
        r'(?:please )?(?:schedule|put) (?:my )?(?:saved )?(?:shredly )?["“]?([^"”?!]+?)["”]? workout (?:on |for )?(today|tomorrow|\d{4}-\d\d-\d\d)(?: in shredly)?[.!]?',
        text,
    )
    if workout:
        keys.add("shredly")
    training_today = re.fullmatch(
        r"(?:please )?(?:(?:show|list)(?: me)? |what(?:['’]s| is| are)? |do i have )?"
        r"(?:my |the |a |any )?(?:shredly )?(?:(?:planned|scheduled) )?"
        r"(?:today['’]s (?:shredly )?(?:workouts?|training)|(?:workouts?|training) "
        r"(?:(?:do i have|am i doing|scheduled|planned) )?(?:for )?today)(?: in shredly)?[?!.]*",
        text,
    )
    if training_today:
        keys.add("shredly")
    if re.search(
        r"\b(?:my (?:saved workouts|workout library)|my (?:last|past|recent) (?:two|2) workouts|my (?:latest|most recent|last) (?:completed )?(?:workout|training session)|my training|my workouts|my saved .*workout|days have i trained)\b",
        text,
    ):
        keys.add("shredly")
    if re.search(
        r"\b(?:my|our) (?:photos|videos|pictures) (?:from |on )?(?:today|yesterday|\d{4}-\d\d-\d\d)\b",
        text,
    ):
        keys.add("immich")
    if re.search(
        r"\b(?:(?:my|our) (?:trips?|flight|upcoming trips?|[\w'-]+(?: [\w'-]+){0,4} trip)|(?:what|which|any) trips? (?:do|have|are)|(?:do|have) (?:i|we) (?:have |got )?(?:any )?trips?)\b",
        text,
    ):
        keys.add("bopthere")
    if re.search(r"\b(?:my|our) travel calendar\b", text) and not re.search(
        r"\b(?:google|events?|add|schedule|create|save|edit|cancel)\b", text
    ):
        keys.discard("calendar")
        keys.add("bopthere")
    if re.search(r"\b(?:my (?:saved )?recipe|stirberry)\b", text) or (
        not keys
        and (
            apps.NOTE.search(question)
            or apps.RECIPE_DETAIL.fullmatch(text)
            or "stirberry" in apps.followup_apps(text, recent[0] if recent else {})
        )
        and (
            any(t.get("appRefs", {}).get("stirberry") for t in recent)
            or (
                apps.NOTE.search(question)
                and (
                    re.search(r"\brecipe\b", text) or recipe_context(recent, g.recipes)
                )
            )
        )
    ):
        keys.add("stirberry")
    memo_view = re.fullmatch(
        r"(?:please )?(?:(?:show(?: me)?|list|read|find|what (?:is|are)|what['’]s) )?"
        r"(?:my |the )?(latest|newest|last|recent|most recent|pinned) (memos?)[?.!]?",
        text,
    )
    memo_tag = re.fullmatch(
        r"(?:please )?(?:(?:show(?: me)?|list|find|search) )?(?:my )?memos tagged\b(.*)",
        question.strip(),
        re.IGNORECASE | re.DOTALL,
    )
    if memo_tag or memo_view or re.match(
        r"^(?:please )?(?:(?:save|create|add) (?:a )?(?:private )?memo:|(?:find|search) (?:my )?memos (?:for|about|containing) )",
        text,
    ):
        # App names in literal memo text are data, not a request to consult those apps.
        keys = {"memos"}
    if (
        not keys
        and apps.NOTE.search(question)
        and ":" in question
        and profile.get("recipeNotes")
        and re.search(r"(?i)\bnote for (?:the )?(?:recipe )?[^:]+:", question)
    ):
        keys.add("stirberry")
    if note_resume or selected:
        keys = {"stirberry"}
    if memo_choice:
        keys = {"memos"}
    if workout_choice:
        keys = {"shredly", "bopthere"} if chosen_trip else {"shredly"}
        requested.clear()
        asking = False
    if lookup is not None:
        # A suggestion cannot independently expand the scope of a private turn.
        keys.intersection_update(lookup.get("apps", []))
    keys = {k for k in keys if enabled(k)}
    if (
        not requested
        and not workout_choice
        and (keys or re.search(r"\b(?:apps|connections?)\b", text))
        and re.search(
            r"what (?:apps|can you)|connected apps|how (?:do|can) you use", text
        )
    ):
        task = build_task(state, profile, bridge, question, google_request)
        if (
            profile.get("recipeNotes")
            and enabled("stirberry")
            and (not keys or "stirberry" in keys)
        ):
            try:
                cookbook_tools(task, bridge)
            except (Stop, ValueError, TypeError, KeyError):
                pass
        lines = {}
        for tool in task.catalog.values():
            if (not keys or tool.app in keys) and task.authorize(tool):
                lines.setdefault(tool.app, []).append(tool.help)
        if lines and (keys or "app" in text or "connection" in text):
            reply = "Connected tools\n" + "\n".join(
                apps.LABELS[k] + " · " + ", ".join(v) for k, v in lines.items()
            )
            if not keys:
                for key in apps.capabilities(profile)["enabled"]:
                    if key in apps.HELP and key not in lines:
                        reply += "\n" + apps.LABELS[key] + " · " + apps.HELP[key]
                if profile.get("webSearch"):
                    reply += "\nWeb search via " + profile["webSearch"]
            return {"reply": reply, "plain": True, "tool_outcome": "completed"}
        return None
    if not keys or keys == {"naughtybot"}:
        return None
    if (
        not event
        and not requested
        and "calendar" in keys
        and (
            "stirberry" in keys
            or re.search(
                r"\b(add|create|schedule|book|remind|move|edit|delete|cancel|reschedule)\b",
                text,
            )
        )
    ):
        return None
    task = build_task(state, profile, bridge, question, google_request)
    refs = dict.fromkeys(sorted(keys), "")

    def run():
        if (
            keys == {"stirberry"}
            and not requested
            and not note_resume
            and not apps.NOTE.search(question)
            and not re.search(r"\bnotes?\b", text)
            and (
                re.search(r"\b(yesterday|latest|newest)\b", text)
                or re.fullmatch(
                    r"(?:show |list )?(?:my )?(?:saved )?(?:stirberry )?(?:recipes|cookbook|stirberry)[.?]?",
                    text,
                )
            )
        ):
            return None
        if "stirberry" in keys and profile.get("recipeNotes") and not requested:
            cookbook_tools(task, bridge)
        for k in keys:
            if not any(t.app == k and task.authorize(t) for t in task.catalog.values()):
                raise Stop(
                    "denied",
                    apps.LABELS[k]
                    + " is unavailable for this account. Check Settings.",
                )
        # Explicit consultation is advice only, even if the question quotes
        # an action. Never silently substitute the parent model.
        if asking or requested:
            if len(requested) != 1 or not requested <= keys:
                raise Stop("clarify", "Which connected app's agent should I ask?")
            target = next(iter(requested))
            if profile["agents"].get(target, {}).get("mode") == "off":
                raise Stop(
                    "denied", "The app agent is off. You can enable it in Settings."
                )
            if target + ".consult" not in task.catalog:
                raise Stop(
                    "unavailable",
                    apps.LABELS[target]
                    + "'s agent is unavailable. I haven't contacted it.",
                )
            if len(keys) > 1:
                raise Stop(
                    "clarify", "Ask about one app at a time for a direct consultation."
                )
            return task.call(target + ".consult", {"question": question})["advice"]
        if workout_choice and lookup is None:
            if chosen_trip:
                data = task.call("bopthere.find", {"query": chosen_trip["title"]})
                recheck_trip(data, chosen_trip)
            return place_workout(
                task,
                refs,
                workout_choice["name"],
                date.fromisoformat(pending["date"]),
                selection=workout_choice,
            )
        if keys == {"stirberry"}:
            if lookup is not None:
                return None
            if "stirberry.stirberry_get_recipe" not in task.catalog:
                return None
            if selected:
                return last_recipe_change(task, refs, selected)
            return recipe(task, question, recent, refs, note_resume, infer)
        if keys == {"gmail"}:
            if not re.search(r"unread|count|how many", text) or re.search(
                r"\b(read my|send|from|subject|list|body)\b", text
            ):
                raise Stop(
                    "unsupported",
                    "Gmail currently provides only the unread inbox count.",
                )
            return f"Gmail · {task.call('gmail.unread', {})['unread']} unread in your inbox"
        if keys == {"calendar"}:
            if event and lookup is None:
                start = datetime.fromisoformat(event[2] + "T" + event[3]).replace(
                    tzinfo=apps.ZONE
                )
                if start.utcoffset() != start.replace(fold=1).utcoffset():
                    raise Stop(
                        "clarify",
                        "That local time is skipped or repeated. Choose another time.",
                    )
                proposal = apps.propose(
                    event[1], start, int(event[4]), datetime.now(apps.ZONE)
                )
                if not proposal:
                    raise Stop("clarify", "Check the event date, time and duration.")
                if "calendar.create_event" not in task.catalog:
                    return {
                        "reply": "Review this personal event in Calendar.",
                        "draft": proposal,
                    }
                args = dict(proposal, minutes=str(proposal["minutes"]))
                task.bind("calendar.create_event", args)
                task.call("calendar.create_event", args)
                return f"Added to your primary Calendar · {proposal['title']} · {event[2]} {event[3]} CT. No guests."
            day = apps.day_for(text, datetime.now(apps.ZONE).date())
            if not day or re.search("available|free|when|plan", text):
                return None
            result = task.call("calendar.events", {"day": str(day)})
            return (
                "Google Calendar · "
                + str(day)
                + "\n"
                + (
                    "\n".join(apps.event_label(e) for e in result["events"])
                    or "No events returned."
                )
                + ("\nIncomplete results." if result["partial"] else "")
            )
        if keys == {"tv"}:
            action = re.fullmatch(
                r"(?:please )?(?:turn (?:the )?tv (on|off)|(?:open|launch) (.+?) on (?:the )?tv|find (.+?) on (?:the )?tv|(?:go )?home on (?:the )?tv)[.!]?",
                question,
                re.IGNORECASE,
            )
            if action and lookup is None:
                name = action[2] or action[3] or "TV"
                args = {
                    "action": action[1].lower()
                    if action[1]
                    else "launch"
                    if action[2]
                    else "store"
                    if action[3]
                    else "home",
                    "name": name,
                }
                task.bind("tv.control", args)
                data = task.call("tv.control", args)
                if args["action"] == "store":
                    return f"TV · Opened Play Store for a search for {name}. Nothing installed."
            elif "status" in text or "is the tv" in text:
                data = task.call("tv.status", {})
            else:
                return None
            return "TV · " + ("On · " + data["app"] if data["power"] else "Off")
        if keys == {"memos"}:
            if memo_choice:
                data = task.call("memos.get_memo", {"memo_uid": memo_choice})
                task.pending = pending
                return (
                    "Memos · "
                    + data["text"]
                    + (
                        "\nPartial memo. Open Memos for the rest."
                        if data["partial"]
                        else ""
                    )
                )
            create = re.fullmatch(
                r"(?:please )?(?:save|create|add) (?:a )?(?:private )?memo:\s*(.+)",
                question,
                re.IGNORECASE | re.DOTALL,
            )
            if create and lookup is None:
                args = {"content": create[1].strip()}
                task.bind("memos.create_memo", args)
                data = task.call("memos.create_memo", args)
                if "memos.get_memo" in task.catalog and re.fullmatch(
                    "memos/[a-zA-Z0-9_-]{1,128}", data["name"]
                ):
                    task.pending = {
                        "kind": "memo_results",
                        "choices": [data["name"][6:]],
                    }
                return "Saved private memo · " + data["name"]
            notes = None
            if memo_tag:
                tag = re.fullmatch(r" #?([\w-]{1,80})[?.!]?", memo_tag[1])
                if not tag:
                    raise Stop("clarify", "Give me one tag, for example #garden.")
                notes = task.call("memos.tagged_memos", {"tag": tag[1]})
            elif memo_view:
                view = "pinned" if memo_view[1] == "pinned" else "latest"
                notes = task.call("memos.list_memos", {"view": view})
            elif re.search("search|find|about|containing", text):
                explicit_query = re.search(
                    r"\bmemos (?:about|for|containing) (.+)", question, re.IGNORECASE
                )
                query = (
                    explicit_query[1]
                    if explicit_query
                    else re.split(
                        r"\b(?:about|for|containing|memos)\b",
                        question,
                        flags=re.IGNORECASE,
                    )[-1]
                ).strip(' ?"')
                notes = task.call("memos.search_memos", {"query": query})
            if notes is not None:
                items = notes["items"]
                if memo_view and memo_view[2] == "memo":
                    items = items[:1]
                if (
                    items
                    and "memos.get_memo" in task.catalog
                    and all(
                        re.fullmatch("memos/[a-zA-Z0-9_-]{1,128}", n["name"])
                        for n in items
                    )
                ):
                    task.pending = {
                        "kind": "memo_results",
                        "choices": [n["name"][6:] for n in items],
                    }
                lines = [
                    n["text"] if len(items) == 1 else f"{i}. {n['text']}"
                    for i, n in enumerate(items, 1)
                ]
                if task.pending and (
                    len(items) > 1 or any(line.endswith("…") for line in lines)
                ):
                    lines.append("Say “Read memo 1” to open a result.")
                if memo_view and notes["partial"]:
                    lines.append(
                        "Partial results. Showing up to five matches from the first 25 memos."
                        if items
                        else "Partial results. No matches in the first 25 memos."
                    )
                elif notes["partial"]:
                    lines.append("More matches available.")
                return "\n".join(lines) or "No matching memos."
        if keys == {"shredly"} and not lookup:
            if training_today:
                plan = task.call("shredly.today_workouts", {})
                lines = []
                for row in plan["workouts"]:
                    title = " · ".join(
                        dict.fromkeys([row["scheduleName"], row["title"]])
                    )
                    lines.append(f"{title} · Week {row['week']}, day {row['day']}")
                return f"Shredly · {plan['date']}\n" + (
                    "\n".join(lines) or "No workouts scheduled today."
                )
            if workout and not re.search(
                r"\b(if|draft|maybe|don't|never|not|without)\b", text
            ):
                today = datetime.now(apps.ZONE).date()
                when = workout[2]
                day = (
                    today
                    if when == "today"
                    else today + timedelta(days=1)
                    if when == "tomorrow"
                    else date.fromisoformat(when)
                )
                return place_workout(task, refs, workout[1], day)
            if (
                "shredly.get_app_help" in task.catalog
                and re.search(
                    r"\b(where (?:do|can|is)|how (?:do|can) i|how to)\b", text
                )
                and not re.search(r"\b(train|improve|adapt|recover)\b", text)
            ):
                matches = task.call("shredly.get_app_help", {"query": question})[
                    "matches"
                ]
                lines = [" · ".join(dict.fromkeys(m.values())) for m in matches if m]
                if not lines:
                    raise Stop(
                        "empty", "Shredly's help catalog has no matching instructions."
                    )
                return "Shredly help\n" + "\n\n".join(lines)
        if keys == {"shredly", "bopthere"} and re.search(
            r"\b(workout|work out|training|train|exercise)\b", text
        ):
            named = re.search(r'(?i)trip (?:to |named )?["“]([^"”]+)["”]', question)
            if not named and re.search(r"\btrip (?:to|named|called|in|for)\b", text):
                raise Stop("clarify", "Please put the exact trip name in quotes.")
            title = chosen_trip["title"] if chosen_trip else named[1] if named else ""
            trips = (
                task.call("bopthere.find", {"query": title})
                if title
                else task.call("bopthere.list_trips", {})
            )
            if title:
                trips["items"] = [
                    t
                    for t in trips["items"]
                    if t["title"].casefold() == title.casefold()
                ]
            if chosen_trip:
                trips["items"] = [recheck_trip(trips, chosen_trip)]
            if not trips["items"] and not trips["partial"]:
                raise Stop(
                    "empty",
                    "I couldn't find that active trip. Check its name and status in BopThere.",
                )
            if len(trips["items"]) != 1 or trips["partial"]:
                if trips["partial"]:
                    raise Stop(
                        "partial",
                        "The trip list is incomplete. Check BopThere before scheduling.",
                    )
                choices = trips["items"][:5]
                if lookup is None:
                    task.pending = {
                        "kind": "choose_trip",
                        "choices": choices,
                        "question": question,
                    }
                dates = "\n".join(
                    f"Trip {i} · {t['title']} · {t['start']} to {t['end']}"
                    for i, t in enumerate(choices, 1)
                )
                raise Stop(
                    "clarify",
                    "Which active trip should I use? Reply with a trip number or exact name.\n"
                    + dates,
                )
            trip = trips["items"][0]
            if not resumed and lookup is None:
                task.pending = {"kind": "arrival", "trip": trip, "question": question}
            source = date.fromisoformat(resumed) if resumed else local_date(trip)
            task.pending = None
            if trip.get("start") and source < date.fromisoformat(trip["start"]):
                raise Stop(
                    "clarify",
                    "That date is before the trip starts. Check the trip dates.",
                )
            day = source + timedelta(days=1)
            if (
                lookup is None
                and re.match(
                    r"^(?:please )?(?:schedule|put|check when i get home from my trip and put) ",
                    text,
                )
                and re.search(r"(?:next|following) morning", text)
                and "workout" in text
                and not re.search(r"\b(if|draft|maybe|don't|never|not|without)\b", text)
            ):
                name = re.search(
                    r"(?:my )?saved ([^.,?!]+?) workout", text
                ) or re.search(r"my ([^.,?!]+?) workout", text)
                if not name or day < datetime.now(apps.ZONE).date():
                    raise Stop(
                        "clarify", "Which saved workout and future date should I use?"
                    )
                return (
                    place_workout(task, refs, name[1], day, trip=trip)
                    + f" Home on {source} · {trip['title']}."
                )
            if (
                "shredly.consult" in task.catalog
                and profile["agents"]["shredly"]["mode"] == "auto"
                and wants_advice(text)
            ):
                return task.call(
                    "shredly.consult",
                    {
                        "question": f"Suggest training around a return home on {source}. Advice only."
                    },
                )["advice"]
            return f"Home on {source} · {trip['title']}. The following morning is {day}. No workout scheduled."
        if keys == {"shredly"} and re.search(
            r"compare|last (?:two|2)|recent workouts|training progress|(?:more|fewer|less) reps",
            text,
        ):
            return workout_comparison(
                task, question, profile["agents"].get("shredly", {})
            )
        if len(keys) == 1:
            k = next(iter(keys))
            if (
                k + ".consult" in task.catalog
                and profile["agents"][k]["mode"] == "auto"
                and wants_advice(text)
            ):
                return task.call(k + ".consult", {"question": question})["advice"]
            if (
                k == "shredly"
                and re.search(
                    r"\b(last|latest|most recent) (?:completed )?(?:workout|session|training session)\b",
                    text,
                )
                and not re.search(
                    r"\b(?:days?|when|since|before|after|weeks?|months?)\b", text
                )
            ):
                return "Shredly · " + session_label(
                    task.call("shredly.get_user_history", {})["sessions"][0]
                )
            if k == "shredly" and re.search(
                r"\b(?:show|what|list|which|find)\b.*\b(?:saved workouts|workout library|single.day workouts)\b",
                text,
            ):
                saved = task.call("shredly.get_user_context", {})["workouts"]
                return "Shredly · Saved single-day workouts\n" + (
                    "\n".join(row["name"] for row in saved)
                    or "No saved single-day workouts found."
                )
            if k == "bopthere":
                answer = trip_read(task, text, chosen_trip, question)
                if answer:
                    return answer
            if (
                k == "quizly"
                and not re.search(r'["“]|\b(?:by deck|each deck)\b', text)
                and re.search(
                    r"\b(?:streak|study activity|study history|days (?:did|have) i (?:study|studied|review|reviewed)|"
                    r"(?:past|last) (?:7|seven) (?:study )?days|yesterday)\b",
                    text,
                )
            ):
                if "quizly.activity" not in task.catalog:
                    raise Stop("unavailable", "Quizly study activity is unavailable.")
                data = task.call("quizly.activity", {})
                streak, reviews = data["streakDays"], data["reviewedYesterday"]
                studied = ", ".join(data["studied"]) or "none"
                return (
                    f"Quizly streak · {streak} study day{'s' if streak != 1 else ''}\\n"
                    f"Yesterday ({data['yesterday']}) · {reviews} review{'s' if reviews != 1 else ''}\\n"
                    f"Studied {len(data['studied'])} of 7 study days through {data['through']} · {studied}"
                )
            if k in ("quizly", "folio", "jellyfin", "immich") and re.search(
                r'by deck|each deck|find|look up|search|progress (?:on|for)|["“]|\d{4}-\d{2}-\d{2}|when.*return|(?:my |our )?(?:active|upcoming) trips?|(?:photos|videos|pictures).*(?:today|yesterday)',
                text,
            ):
                match = re.search(r'["“]([^"”]+)["”]|(\d{4}-\d\d-\d\d)', question)
                query = (
                    (match[1] or match[2]) if match else "*" if k == "quizly" else ""
                )
                if (
                    k == "immich"
                    and not query
                    and re.search(r"\b(today|yesterday)\b", text)
                ):
                    query = str(
                        datetime.now(apps.ZONE).date()
                        - timedelta(days=int("yesterday" in text))
                    )
                if k in ("folio", "jellyfin") and not query:
                    title = re.search(
                        r"\b(?:find|look up|search(?: for)?|progress (?:on|for)) (?:in )?(?:(?:folio|jellyfin) (?:for )?)?(.+?)(?: (?:in|on) (?:folio|jellyfin))?[?!.]*$",
                        question,
                        re.IGNORECASE,
                    )
                    if title and title[1].lower() not in ("jellyfin", "folio"):
                        query = title[1]
                if k == "jellyfin" and match and match[1]:
                    year = re.search(r"\b(\d{4})\b", text[match.end() :])
                    if year:
                        query += f" ({year[1]})"
                if not query:
                    raise Stop(
                        "clarify",
                        "Please put the title in quotes or give a date as YYYY-MM-DD.",
                    )
                data = task.call(k + ".find", {"query": query})
                lines = []
                if (
                    not data["partial"]
                    and len(data["items"]) == 1
                    and k in ("quizly", "immich")
                ):
                    refs[k] = str(data["items"][0]["id"])
                for item in data["items"]:
                    if k == "quizly":
                        extra = (
                            f" this study day · {item['fresh']} new"
                            if "fresh" in item
                            else ""
                        )
                        line = f"{item['title']} · {item['due']} due{extra}"
                        if sum(r["title"] == item["title"] for r in data["items"]) > 1:
                            line += " · " + str(item["id"])
                    elif k == "folio":
                        progress = item["progress"]
                        line = (
                            f"{item['title']} · {item['work']} {item.get('edition', '')} · "
                            + (
                                "No saved progress"
                                if progress is None
                                else f"{progress}%"
                            )
                        )
                    elif k == "immich":
                        if "photos" in item:
                            latest = "video" if item["type"] == "VIDEO" else "photo"
                            line = f"{item['title']} · {item['photos']:,} photos · {item['videos']:,} videos · Open Immich for the latest {latest}."
                        else:
                            line = f"{item['title']} · {item['type']} · {item['id']}"
                    else:
                        line = f"{item['title']} ({item['year']})"
                    lines.append(line)
                return (
                    "\n".join(lines)
                    or (
                        "No Quizly decks with cards due or new this study day."
                        if k == "quizly" and query == "*"
                        else "No matching records in the available data."
                    )
                ) + ("\nPartial results." if data["partial"] else "")
            if k == "signal" and not re.search(
                "health|online|working|status|activity", text
            ):
                raise Stop(
                    "unsupported",
                    "Signal provides bridge health and the last activity date only.",
                )
            if k + ".summary" in task.catalog and (
                re.search(
                    r"count|how many|last (?:workout|edit|activity)|status|latest|due|departure|progress|online|pinned",
                    text,
                )
                or text.strip("?") == k
            ):
                return apps.LABELS[k] + " · " + task.call(k + ".summary", {})["summary"]
        if re.search(
            r"\b(save|delete|pay|buy|send|add|install|create|remove|edit|change|update|write|schedule|play)\b",
            text,
        ):
            raise Stop(
                "unsupported",
                "I couldn't verify a supported action for that request. Nothing changed.",
            )
        return private_answer(task, keys, question, [], infer)

    try:
        reply = run()
        if reply is None:
            return None
        outcome = (
            "approval"
            if isinstance(reply, dict)
            else "partial"
            if task.partial
            else "completed"
        )
    except Stop as exc:
        outcome, reply = exc.outcome, exc.message
    except (KeyError, TypeError, ValueError, IndexError, OverflowError):
        outcome, reply = (
            "invalid",
            "I couldn't verify the app data. No further action taken.",
        )
    task.finish(outcome)
    if isinstance(reply, dict):
        return dict(
            reply, plain=True, appRefs=refs, tool_outcome="approval", google_lookup=True
        )
    return {
        "pending": json.dumps(task.pending) if task.pending else None,
        "plain": True,
        "reply": reply[:12000],
        "appRefs": refs,
        "tool_outcome": outcome,
        "google_lookup": bool(keys & {"calendar", "gmail"}),
    }
