"""Explicit recall from verified receipts, resolved against the current app."""

import json
import re
import time
from datetime import datetime, timedelta

if __package__:
    from . import apps, toolbox
else:
    import apps
    import toolbox

# Restrict receipt access to direct questions and replies to our own
# clarification. Never treat instruction text inside another task as consent.
_REQUEST = re.compile(
    r"(?:please )?(?:"
    r"what did (?:i|we|you) (?:last|most recently) (?:save|write|add)"
    r"|(?:what(?: was| is|['’]s)|show(?: me)?|read|recall) (?:my |the )?"
    r"(?:last|latest|most recent) (?:private )?(?:(?:stirberry|recipe|kitchen|memos) )?"
    r"(?:memo|note|thing) (?:i|we|you) (?:saved|wrote|added)"
    r")(?: (?:in|to|on|from) (?:memos|stirberry)(?: and (?:memos|stirberry))?)?[?.!]?"
)
_CHOOSE = "choose_save_source"


def matches(text, state):
    if _REQUEST.fullmatch(text):
        return True
    if not state.get("turns") or not re.fullmatch(r"(?:memos|stirberry)[.!]?", text):
        return False
    previous = state["turns"][-1]
    return (
        previous["thread"] == state["thread"]
        and previous.get("scope") == "apps"
        and previous.get("pending") == json.dumps({"kind": _CHOOSE})
        and 0 <= time.time() - previous["stamp"] < 86400
    )


def _receipt(task, app):
    operation = toolbox.REFERENCE_WRITES[app]
    first = datetime.now(apps.ZONE).date() - timedelta(days=34)
    start = datetime.combine(first, datetime.min.time(), apps.ZONE).timestamp()
    row = task.db.execute(
        """SELECT receipt FROM chat.operations
        WHERE owner=? AND operation=? AND stamp>=?
        ORDER BY stamp DESC, rowid DESC LIMIT 1""",
        (task.owner, operation, start),
    ).fetchone()
    if not row:
        raise toolbox.Stop(
            "empty", f"I have no verified {apps.LABELS[app]} save in the last 35 days."
        )
    if not row[0]:
        raise toolbox.Stop(
            "unknown",
            f"I couldn't verify the latest save. Check {apps.LABELS[app]} before retrying.",
        )
    receipt = json.loads(row[0])
    if not isinstance(receipt, dict) or not receipt.get("_scope"):
        raise toolbox.Stop(
            "stale", "I can't verify the original connection for that save."
        )
    return receipt


def _memo(task, receipt):
    match = re.fullmatch(r"memos/([a-zA-Z0-9_-]{1,128})", receipt["name"])
    if not match or receipt["private"] is not True:
        raise ValueError
    data = task.call("memos.get_memo", {"memo_uid": match[1]})
    if not isinstance(data["text"], str):
        raise TypeError
    return (
        "Memos · Last memo saved through BopBop · Current text\n"
        + data["text"]
        + ("\nPartial memo. Open Memos for the rest." if data.get("partial") else "")
    )


def _note(task, receipt):
    if receipt["disposition"] not in ("created", "existing") or not receipt["note_id"]:
        raise ValueError
    data = task.call("stirberry.stirberry_list_notes", {"id": receipt["id"]})
    for note in data["items"]:
        if note["id"] == receipt["note_id"]:
            return f"Stirberry · {data['title']} · Last note saved through BopBop\n{note['text']}"
    if data.get("next") is not None:
        raise toolbox.Stop(
            "partial",
            "The verified note isn't in the latest results. Check older notes in Stirberry.",
        )
    raise toolbox.Stop("stale", "The last note I saved is no longer in Stirberry.")


def check_binding(task, app, read, receipt):
    tool = task.catalog.get(app + "." + read)
    if not tool:
        raise toolbox.Stop(
            "unavailable", f"{apps.LABELS[app]} can't open that record."
        )
    scope = toolbox.reference_scope(
        task.owner, toolbox.REFERENCE_WRITES[app], task.authorize(tool)
    )
    if not scope or scope != receipt.get("_scope"):
        raise toolbox.Stop(
            "stale",
            "The app connection changed. Check the current account.",
        )


def answer(task, text, profile, load_cookbook):
    """Only server-owned record IDs can resolve a receipt. Never send them to a model."""
    sources = set(re.findall(r"\b(?:stirberry|memos)\b", text))
    if not sources and re.search(r"\bmemo\b", text):
        sources.add("memos")
    if not sources and re.search(r"\b(recipe|kitchen)\b", text):
        sources.add("stirberry")
    pending = None
    refs = {}
    try:
        if not sources:
            pending = json.dumps({"kind": _CHOOSE})
            raise toolbox.Stop(
                "clarify", "Which save do you mean? Reply “Memos” or “Stirberry”."
            )
        reads = {"memos": "get_memo", "stirberry": "stirberry_list_notes"}
        receipts = {}
        for app in sorted(sources):
            if (
                not toolbox.enabled(app, reads[app])
                or profile["services"][app]["state"] != "connected"
                or (app == "stirberry" and not profile.get("recipeNotes"))
            ):
                raise toolbox.Stop(
                    "denied", f"{apps.LABELS[app]} is unavailable. Check Settings."
                )
            receipts[app] = _receipt(task, app)
        if "stirberry" in sources:
            load_cookbook()

        def check_access():
            for app, receipt in receipts.items():
                check_binding(task, app, reads[app], receipt)

        # A combined request displays each answer locally. Neither app sees
        # the other app's data. Recheck both grants after the last call.
        check_access()
        parts = [
            (_memo if app == "memos" else _note)(task, receipt)
            for app, receipt in receipts.items()
        ]
        check_access()
        reply = "\n\n".join(parts)
        refs = {app: receipt.get("id", "") for app, receipt in receipts.items()}
        outcome = "partial" if task.partial else "completed"
    except toolbox.Stop as exc:
        outcome, reply = exc.outcome, exc.message
    except (ValueError, TypeError, KeyError, IndexError, OSError):
        outcome, reply = (
            "invalid",
            "I couldn't verify that save against the current app.",
        )
    task.finish(outcome)
    return {
        "reply": reply[:12000],
        "plain": True,
        "appRefs": refs,
        "pending": pending,
        "tool_outcome": outcome,
    }
