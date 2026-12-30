"""Gmail review drafts. Only a confirmed form can reach the Google worker."""

import re

if __package__:
    from . import apps as routing
else:
    import apps as routing


ADDRESS = re.compile(
    r"[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,63}"
)
MAIL = re.compile(r"\b(?:gmail|e-?mails?|mail|mailbox|inbox|dmarc)\b", re.I)
FILTER = re.compile(
    r"\b(?:create|make|add|set up|setup|build)\b.{0,45}\b(?:filter|rule)\b"
    r"|\b(?:automatically|always|auto)[ -]?(?:archive|file|label|move|route|filter)\b"
    r"|\bfilter\b.*\b(?:folder|label|from|subject|into)\b", re.I
)
LIMITS = (
    "I can check the unread inbox count and prepare a Gmail filter for review. "
    "I can’t inspect individual emails or attachments."
)


def valid_filter(draft):
    """Validate literal Gmail criteria and a single user label, never a raw query."""
    for key, limit in (("sender", 254), ("subject", 120), ("label", 64)):
        value = draft.get(key)
        if (not isinstance(value, str) or len(value) > limit or value != value.strip()
                or not value.isprintable()):
            return False
    sender, subject, label = draft["sender"], draft["subject"], draft["label"]
    return (
        type(draft.get("archive")) is bool
        and bool(sender or subject)
        and (not sender or bool(ADDRESS.fullmatch(sender)))
        and (not subject or any(c.isalnum() for c in subject))
        and bool(re.fullmatch(r"[\w][\w .&'()-]*", label))
        and label.casefold() not in {
            "inbox", "spam", "trash", "draft", "drafts", "sent", "unread",
            "starred", "important", "chats", "all mail", "snoozed",
        }
    )


def is_mail(question, previous, apps):
    """Use the last visible topic only for a filter follow-up, never for criteria."""
    if question.startswith("/") or re.match(
        r"(?i)^(?:please )?(?:ask|consult|(?:save|create|add) (?:a )?(?:private )?memo:)", question
    ):
        return False
    text = routing.routing_text(question)
    if not MAIL.search(text):
        if re.search(r"\bfilter\b", question, re.I) and (
            ADDRESS.search(question) or re.search(r"\bsubject\b", question, re.I)
        ):
            return True
        return bool(
            not apps and FILTER.search(question)
            and re.search(r"\b(?:them|those|these|it|that|the reports)\b", question, re.I)
            and previous.get("scope") and not previous.get("via") and not previous.get("artifact")
            and (MAIL.search(routing.routing_text(previous["user"]))
                 or MAIL.search(routing.routing_text(previous["reply"])))
        )
    mail_topic = re.search(
        r"\bdmarc\b|\b(?:e-?mails?|mail)\s+(?:from|about|for)\b", text, re.I
    )
    if apps - {"gmail"} and not mail_topic and not FILTER.search(question):
        return False
    # Let the existing member-scoped reader handle genuine count requests.
    return not (
        "gmail" in apps and re.search(r"\bunread\b", question, re.I)
        and not re.search(r"\b(filter|rule|from|subject|show|list|read|archive|move)\b", question, re.I)
    )


def review(question, instructions):
    """Prefill only values supplied in this request. Leave uncertain fields editable."""
    sender = re.search(r"\bfrom\s+<?([^\s>,]+)", question, re.I)
    subject = re.search(r'\bsubject(?: contains| containing| is|:)?\s*["“]([^"”]+)["”]', question, re.I)
    label = re.search(r'\b(?:label|folder)(?: called| named|:)?\s*["“]([^"”]+)["”]', question, re.I)
    folder = re.search(r'\b(?:to|into|in) (?:a |the )?([\w-]+) folder\b', question, re.I)
    archive = re.search(r"\b(?:archive|skip (?:the )?inbox)\b", instructions)
    return {
        "kind": "filter",
        "sender": sender[1] if sender and ADDRESS.fullmatch(sender[1]) else "",
        "subject": subject[1].strip() if subject and len(subject[1]) <= 120 else "",
        "label": label[1].strip() if label else folder[1].capitalize() if folder else "",
        "archive": bool(archive and not re.search(r"\b(?:no|not|never|don.t|keep|without)\b", instructions)),
    }


def respond(question, google):
    """Return None for ordinary explanations, which don't need private tools."""
    # A subject like "Archive" or an address like archive@example.org
    # must never opt a draft into skipping the inbox.
    text = ADDRESS.sub(" ", re.sub(r'["“][^"”]*["”]', " ", question.lower()))
    if re.search(r"\b(?:what can you|what access|capabilities|can you (?:access|read))\b", text):
        if not google.get("linked"):
            return {"reply": "Connect Google in Settings to check your unread count or enable Gmail filters."}
        setup = "" if google.get("filters") else " Enable Gmail filters in Settings to save a rule."
        return {"reply": LIMITS + setup}
    if re.match(r"^(?:how (?:do|can|would|should) i|how to|explain|what is)\b", text):
        return None
    if FILTER.search(text) and not re.search(r"\b(?:never|don.t|do not) (?:make|create|add|set up)\b", text):
        if re.search(r"\b(?:forward|delete|trash|mark (?:as )?read|spam)\b", text):
            return {"reply": "I can only label future messages and optionally skip the inbox. Nothing changed."}
        if not google.get("linked") or not google.get("binding"):
            return {"reply": "Connect Google in Settings to review a Gmail filter. Nothing changed."}
        reply = "Review which new messages to label. Existing mail stays where it is."
        if not google.get("filters"):
            reply = "Enable Gmail filters for your linked account, then review this draft. Nothing has changed."
        return {"reply": reply, "draft": review(question, text)}
    if re.search(r"\b(?:show|list|read|check|open|search|inspect|find|count|how many|move|archive|send|delete)\b", text):
        return {"reply": LIMITS}
    return None
