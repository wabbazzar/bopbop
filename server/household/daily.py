"""Local calendar rules, grounded lookups and the morning card."""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

if __package__:
    from . import apps
else:
    import apps

ZONE = ZoneInfo("America/Chicago")
APPS = (
    "stirberry",
    "shredly",
    "bopthere",
    "quizly",
    "jellyfin",
    "immich",
    "folio",
    "memos",
    "signal",
    "naughtybot",
    "tv",
)
DATE = re.compile(
    r"\b(date night|date with|dinner date|night out|anniversary dinner)\b",
    re.IGNORECASE,
)


def digest(profile, outing, google, now=None):
    today = (now or datetime.now(ZONE)).date()
    start = today - timedelta(days=today.weekday())
    days = []
    week = []
    plans = []
    past = []

    def local(value):
        return (
            datetime.fromisoformat(value).astimezone(ZONE)
            if "T" in value
            else datetime.fromisoformat(value).replace(tzinfo=ZONE)
        )

    def label(day):
        return day.strftime("%a, %b %-d")

    calendar = google.get("calendar")
    for item in calendar or []:
        a, b = local(item["start"]), local(item["end"])
        title = item["name"]
        all_day = "T" not in item["start"]
        if DATE.search(title):
            if start <= a.date() < start + timedelta(days=7):
                plans.append(f"{label(a)} · {title}")
            elif a.date() < start and not re.fullmatch(
                "date night", title, re.IGNORECASE
            ):
                past.append(title)
        if b.date() < today or (b.date() == today and b.hour == 0 and b.minute == 0):
            continue
        if a.date() <= today:
            days.append(
                (
                    "All day"
                    if all_day
                    else "Ongoing"
                    if a.date() < today
                    else a.strftime("%-I:%M %p")
                )
                + " · "
                + title
            )
        if today < a.date() <= start + timedelta(days=6):
            week.append(
                label(a)
                + (" · All day" if all_day else a.strftime(" · %-I:%M %p"))
                + " · "
                + title
            )
    if calendar is None:
        days = [
            "Reconnect Calendar in Settings."
            if google.get("linked")
            else "Connect Google for your schedule."
            if google.get("ready")
            else "Google setup is pending."
        ]
        week = ["The week ahead will appear here when Calendar is available."]
    else:
        days = days or ["No events on your primary calendar today."]
        week = week or ["No events after today on your primary calendar this week."]
    if google.get("partial"):
        days.append("Calendar results are incomplete.")
        week.append("Calendar results are incomplete.")
    if plans:
        date = "On your calendar · " + plans[0]
    elif outing.get("outing"):
        name, stamp = outing["outing"]
        date = f"BopThere outing · {stamp} · {name}. Is this your date night?"
    elif outing.get("idea"):
        date = (
            "Date-night idea from BopThere · "
            + outing["idea"]
            + ". Check availability together."
        )
    elif past:
        date = "Revisit a past date · " + past[-1]
    else:
        date = "Pick an evening together this week. Call it “Date night” in Calendar so I can find it."
    if google.get("mail") is not None:
        days.append(f"Gmail · {google['mail']} unread in your inbox")
    elif google.get("linked"):
        days.append("Gmail unavailable. Check Settings.")
    for key in ("bopthere", "quizly"):
        fact = profile["services"][key]["summary"]
        if fact:
            days.append(key.title().replace("Bopthere", "BopThere") + " · " + fact)
    if not calendar and not google.get("linked") and len(days) > 1:
        days.append(days.pop(0))
    return {
        "until": str(start + timedelta(days=6)),
        "date": today.isoformat(),
        "monday": today.weekday() == 0,
        "day": days,
        "week": week,
        "night": date,
        "google": {
            "ready": google.get("ready", False),
            "linked": google.get("linked", False),
            "writable": google.get("writable", False),
            "filters": google.get("filters", False),
            "account": google.get("account", ""),
            "issue": google.get("issue", ""),
            "mail": google.get("mail"),
        },
    }


def direct(q, p):
    text = apps.routing_text(q)
    named = apps.named_apps(text)
    if re.search(
        r"\b(please add|add it|send|delete|download|schedule a|move my|install|remove|book a|cancel)\b",
        text,
    ):
        return None
    brief = p["brief"]
    if re.search(
        r"\b(add|download|delete|send|schedule|create|book|move|cancel|install|order|remove|change)\b",
        text,
    ) and not re.search(r"\b(what book|my book|my schedule|our schedule)\b", text):
        return None
    parts = []
    keys = []
    if (
        re.search(r"\b(latest|last|most recent|newest|recently)\b", text)
        and re.search(r"\b(movies?|films?)\b", text)
        and ("jellyfin" in named or "added" in text)
    ):
        keys.append("jellyfin")
    for key, pattern in [
        ("shredly", r"workouts?|training|exercise|last logged"),
        ("bopthere", r"trips?|departure|travel"),
        ("quizly", r"due|decks?|cards?|study"),
        ("jellyfin", r"how many (?:movies|films)|movie count"),
        ("immich", r"photos?|videos?|images?"),
        ("folio", r"reading|books?|progress"),
        ("memos", r"how many|count|pinned|last edit"),
        ("signal", r"online|status|connected|last activity|working|running"),
    ]:
        if key not in keys and key in named and re.search(pattern, text):
            keys.append(key)
    for key in keys:
        parts.append(
            p["services"][key]["summary"]
            or f"{key.title()} is unavailable. Check Settings."
        )
    if re.search(r"\b(date night|date-night|night out)\b", text):
        parts.append(brief["night"])
    if re.search(r"\b(weekly brief|this week|week ahead)\b", text) and re.search(
        r"brief|calendar|schedule|happening|planned|going on", text
    ):
        parts.extend(brief["week"])
        parts.extend(brief["day"])
        parts.append(brief["night"])
    if re.search(
        r"\b(morning brief|daily brief|today.s brief|today.s schedule|today.s calendar)\b",
        text,
    ) or (
        "today" in text
        and re.search(r"calendar|schedule|happening|planned|going on", text)
    ):
        parts.extend(brief["day"])
        parts.append(brief["night"])
    if "gmail" in named and ("unread" in text or "how many" in text):
        n = brief["google"]["mail"]
        parts.append(
            f"{n} unread in your Gmail inbox."
            if n is not None
            else "Check your Google connection in Settings."
        )
    if not parts:
        return None
    if (" and " in text or "?" in text[:-1]) and len(parts) == 1:
        return None
    if len(parts) > len(keys):
        keys.append("brief")
    return ("+".join(keys) or "brief", "\n".join(dict.fromkeys(parts)))


def brief_period(question, today, following=False):
    """Return an inclusive date range. An empty range requests clarification."""
    text = question.casefold().replace("’", "'")
    text=re.sub(r"\b(?:evening|tonight's) (?=brief)","morning ",text)
    named = re.search(r"\b(?:briefs?|briefings?)\b", text)
    if not named and not following:
        return None
    if not named and not re.match(
        r"(?:and |how about |what about |show me |what was on )?(?:the )?(?:day before|yesterday|last |today|\d{4}-)",
        text,
    ):
        return None
    if (
        named
        and re.search(
            r"\b(?:write|draft|prepare|make|in brief|brief (?:summary|overview|description|explanation|answer|history of)|keep it brief|legal|project|creative)\b",
            text,
        )
        and not re.search(r"\b(?:morning|daily|weekly)\b", text)
    ):
        return None
    yesterday = today - timedelta(days=1)
    if "day before yesterday" in text:
        start = yesterday - timedelta(days=1)
    elif "yesterday" in text:
        start = yesterday
    elif match := re.search(r"\b(\d{4}-\d\d-\d\d)\b", text):
        try:
            start = datetime.fromisoformat(match[1]).date()
        except ValueError:
            return ()
    elif "last week" in text:
        end = today - timedelta(days=today.weekday() + 1)
        return end - timedelta(days=6), end
    elif match := re.search(r"\b(?:past|last) (\d{1,2}) (?:days?|briefs?)\b", text):
        return today - timedelta(days=min(34, int(match[1]))), yesterday
    elif re.search(
        r"\b(?:past|previous|older|earlier|recent|prior|history|last|paat)\b", text
    ):
        if match := re.search(
            r"\b(mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday)?\b", text
        ):
            weekday = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(match[1])
            start = today - timedelta(days=(today.weekday() - weekday) % 7 or 7)
        else:
            return today - timedelta(days=34), yesterday
    elif match := re.search(
        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* (\d{1,2})(?:,? (\d{4}))?\b",
        text,
    ):
        try:
            start = datetime.strptime(
                f"{match[1]} {match[2]} {match[3] or today.year}", "%b %d %Y"
            ).date()
            if start > today and not match[3]:
                start = start.replace(year=start.year - 1)
        except (TypeError, ValueError):
            return ()
    elif re.search(r"\b(?:today|this morning)\b", text) or re.fullmatch(
        r"(?:show (?:me )?)?(?:my |the )?(?:morning |daily )?brief(?:ing)?[?!. ]*", text
    ):
        start = today
    elif re.search(r"\b(?:morning|daily|weekly) brief\b", text) and not re.search(
        r"\b(?:tomorrow|next|on|from|for)\b", text
    ):
        return None
    elif named and re.search(
        r"\b(?:my|our|morning|daily|weekly|briefs|briefings)\b", text
    ):
        return ()
    else:
        return None
    return start, start


def preparation(event, recipes, now):
    """Only exact timed recipe matches can supply a deadline."""
    if __package__:
        from . import apps
    else:
        import apps
    if event.get("status") in ("cancelled", "canceled") or "T" not in event["start"]:
        return None
    start = apps.event_time(event["start"])
    name = event["name"].casefold().strip()
    candidates = [
        r for r in recipes if r["name"] and name in (
            r["name"].casefold(), "dinner · " + r["name"].casefold(),
            "dinner: " + r["name"].casefold())
    ]
    if (len(candidates) != 1 or start.timestamp() <= now.timestamp()
            or start.date() > now.date()+timedelta(days=1)):
        return None
    recipe = candidates[0]
    timing = recipe.get("time") or ""
    minutes = apps.cook_minutes(timing)
    if not minutes:
        return None
    prep = re.match(r"(\d{1,2})(?:[-–—]\d{1,2})? hours? to (brine|marinate|chill|soak), then", timing, re.IGNORECASE)
    if "then" in timing.lower() and not prep:
        return None
    cooking = datetime.fromtimestamp(start.timestamp() - 60 * minutes, ZONE)
    steps = []
    if prep:
        deadline = datetime.fromtimestamp(cooking.timestamp() - 3600 * int(prep[1]), ZONE)
        steps.append((deadline, prep[2]))
    steps.append((cooking, "start cooking"))
    for when, action in steps:
        if when.date() == now.date() and when.timestamp() >= now.timestamp():
            target = "tomorrow" if start.date() > now.date() else "today"
            return f"{recipe['name']} · {action} by {apps.clock(when)} CT for {apps.clock(start)} CT {target}."
    if start.date() > now.date() and steps[0][0].timestamp() < now.timestamp():
        return f"{recipe['name']} · Check prep before tomorrow. The planned start has passed."
    return None


def morning_prep(google, recipes, now=None):
    now = now or datetime.now(ZONE)
    if not recipes or google.get("issue") or google.get("partial"):
        return []
    reminders = []
    for event in google.get("calendar") or []:
        line = preparation(event, recipes, now)
        if line:
            reminders.append(line)
    return list(dict.fromkeys(reminders))[:12]


def evening(google, recipes, now=None):
    """Recompute from current records on each brief load. Never send notifications."""
    if __package__:
        from . import apps
    else:
        import apps
    now = now or datetime.now(ZONE)
    tomorrow = now.date() + timedelta(days=1)
    calendar = google.get("calendar")
    if calendar is None or google.get("issue"):
        return ["Calendar is unavailable. Check tomorrow's plans directly."]
    if google.get("partial"):
        return ["Calendar is incomplete. Check tomorrow's plans directly."]
    lines = []
    for event in sorted(calendar, key=lambda x:x["start"]):
        if event.get("status") in ("cancelled", "canceled"):
            continue
        start = apps.event_time(event["start"])
        if start.date() != tomorrow:
            continue
        if "T" not in event["start"] or start.hour < 10:
            lines.append("Tomorrow · " + apps.event_label(event))
        line = preparation(event, recipes, now)
        if line:
            lines.append(line)
    return list(dict.fromkeys(lines))[:12] or ["No early events or overnight recipe prep found for tomorrow."]
