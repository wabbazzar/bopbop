"""Local calendar rules, grounded lookups and the morning card."""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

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
            "account": google.get("account", ""),
            "issue": google.get("issue", ""),
            "mail": google.get("mail"),
        },
    }


def direct(q, p):
    text = q.lower()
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
        and ("jellyfin" in text or "added" in text)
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
        if key not in keys and key in text and re.search(pattern, text):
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
    if "gmail" in text and ("unread" in text or "how many" in text):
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
