"""Compare complete primary calendar editions without archiving event details."""

import hashlib
import json
from datetime import date, datetime, timedelta

from flask import g

if __package__:
    from . import apps
else:
    import apps


def extract(google):
    """Keep even opaque event keys out of the calendar used by tools and prompts."""
    g.brief_events = google.get("calendar")
    if g.brief_events is None:
        return google
    calendar = [
        {k: e[k] for k in ("name", "start", "end", "status") if k in e}
        for e in g.brief_events
        if e.get("status") not in ("cancelled", "canceled")
    ]
    return dict(google, calendar=calendar)


def snapshot(events, day):
    """Cover today through day seven, matching the worker's exclusive timeMax."""
    start = apps.event_time(str(day)).timestamp()
    end = apps.event_time(str(day + timedelta(days=8))).timestamp()
    records, labels = {}, {}
    for event in events:
        if event.get("status") in ("cancelled", "canceled"):
            continue
        a = apps.event_time(event["start"]).timestamp()
        b = apps.event_time(event["end"]).timestamp()
        if a >= end or b <= start:
            continue
        key = event.get("identity")
        if not key or b <= a or (key not in records and len(records) >= 500):
            return None
        entry = [
            a,
            b,
            "T" not in event["start"],
            hashlib.sha256(event["name"].encode()).hexdigest(),
        ]
        if key in records and records[key] != entry:
            return None
        records[key] = entry
        labels[key] = apps.event_label(event)
    return records, labels


def changes(previous_day, previous, day, current, labels):
    # The trailing day just entered the window. An event that ended before
    # today's midnight likewise fell out naturally, even after a skipped day.
    upper = apps.event_time(str(previous_day + timedelta(days=8))).timestamp()
    lower = apps.event_time(str(day)).timestamp()
    lines = []
    for key, item in current.items():
        old = previous.get(key)
        if old == item:
            continue
        if old:
            action = "Moved" if old[0] != item[0] else "Updated"
        elif item[0] < upper:
            action = "Added"
        else:
            continue
        line = f"{action} · {labels[key]}"
        if action == "Moved":
            before = datetime.fromtimestamp(old[0], apps.ZONE)
            stamp = before.strftime(
                "%a, %b %-d" if old[2] else "%a, %b %-d at %-I:%M %p CT"
            )
            line += f" (was {stamp})"
        elif old and old[1] != item[1]:
            end = datetime.fromtimestamp(item[1], apps.ZONE)
            line += (
                f" · Through {end - timedelta(days=1):%a, %b %-d}"
                if item[2]
                else f" · Ends {end:%a, %b %-d at %-I:%M %p CT}"
            )
        lines.append(line)
    missing = sum(previous[k][1] > lower for k in previous.keys() - current.keys())
    result = lines[:5]
    if len(lines) > 5:
        result.append(f"{len(lines) - 5} more changes in Calendar.")
    if missing:
        noun = "event" if missing == 1 else "events"
        result.append(
            f"{missing} {noun} no longer listed. Check Calendar for cancellations or date changes."
        )
    return result


def annotate(brief, edition=None, *, save=False):
    """Only advance in the same revision-checked transaction as the archive."""
    google = g.google
    binding = google.get("binding")
    if (
        not (binding and google.get("linked"))
        or google.get("issue")
        or google.get("partial")
        or g.brief_events is None
    ):
        return
    day = date.fromisoformat(brief["date"])
    result = snapshot(g.brief_events, day)
    if result is None:
        return
    records, labels = result
    evening = int(edition == "evening" if edition else brief["showEvening"])
    owner = g.user["name"]
    cutoff = str(day - timedelta(days=2))
    previous = g.db.execute(
        """SELECT day,body FROM chat.brief_changes
           WHERE owner=? AND binding=? AND day>=? AND (day,evening)<(?,?)
           ORDER BY day DESC,evening DESC LIMIT 1""",
        (owner, binding, cutoff, str(day), evening),
    ).fetchone()
    if previous:
        lines = changes(
            date.fromisoformat(previous[0]),
            json.loads(previous[1]),
            day,
            records,
            labels,
        )
        if lines:
            brief["evening" if evening else "day"][:0] = [
                "Calendar changes since your last brief",
                *lines,
            ]
    if save:
        g.db.execute(
            "DELETE FROM chat.brief_changes WHERE owner=? AND (binding!=? OR day<?)",
            (owner, binding, cutoff),
        )
        g.db.execute(
            """INSERT INTO chat.brief_changes VALUES(?,?,?,?,?)
               ON CONFLICT(owner,day,evening) DO UPDATE SET body=excluded.body WHERE body!=excluded.body""",
            (
                owner,
                str(day),
                evening,
                binding,
                json.dumps(records, separators=(",", ":")),
            ),
        )
        # Same-edition refreshes always compare to the prior complete edition.
        g.db.execute(
            """DELETE FROM chat.brief_changes WHERE owner=? AND rowid NOT IN
               (SELECT rowid FROM chat.brief_changes WHERE owner=? ORDER BY day DESC,evening DESC LIMIT 2)""",
            (owner, owner),
        )
