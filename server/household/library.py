"""Direct household library requests. The private worker owns job execution."""

import json
import os
import re
import socket
from functools import partial

if __package__:
    from .toolbox import Stop
else:
    from toolbox import Stop


APPS = {"movie": "jellyfin", "show": "jellyfin", "book": "folio"}
EXAMPLES = {
    "movie": "Arrival (2016)",
    "show": "Severance season 2",
    "book": "Dune by Frank Herbert",
}
LIMITS = {
    "title": 160,
    "year": 4,
    "season": 3,
    "author": 160,
    "category": 60,
    "job": 12,
    "format": ["epub", "pdf", "mobi", "azw3"],
    "quality": ["4k", "1080p", "720p", "best"],
}
SUBJECTS = (
    "fiction", "history_politics", "economics_finance", "business_management",
    "biography_memoir", "philosophy_spirituality", "consciousness_parapsychology",
    "psychology_behavior", "personal_development", "science_mathematics", "engineering",
    "computing_software", "data_science", "cooking_food", "practical_living",
)
JOB = re.compile(r"[0-9a-f]{12}")
RESULT = re.compile(
    r"(?:Movie|Show|Book)(?: · (?:19|20)[0-9]{2})?(?: · S[0-9]{1,3})?"
    r"(?: · (?:4K|1080p|720p|EPUB|PDF|MOBI|AZW3))?(?: · [0-9]{1,7} MiB)?"
)
KIND = r"(?:movie|film|(?:tv )?show|series|book)"
ITEM = rf"(?:the |a |an )?({KIND})\b"
PREFIX = r"(?:please )?(?:(?:can|could|would) you (?:please )?)?"
STATUS = rf"(?:my |the )?({KIND}) (?:download|job|request|search|queue)(?: status)?\b"


def matches(question):
    """Recognize private requests more broadly than the executable grammar."""
    text = " ".join(question.casefold().split())
    if re.match(r"^(?:please )?(?:save|create|add) (?:a )?(?:private )?memo:", text):
        return False
    if re.search(r"/add-(?:movie|show|book)\b", text):
        return True
    if re.search(rf"\b(?:add|download|queue) {ITEM}|\b{STATUS}", text):
        return True
    return bool(
        re.search(rf"\bsearch (?:for )?{ITEM}", text)
        and not re.search(r"\b(?:jellyfin|folio|my library)\b", text)
    )


def invalid(kind):
    hint = " Include the release year." if kind == "movie" else ""
    raise Stop(
        "clarify",
        f"Give one {kind} title.{hint} Try “Add the {kind} {EXAMPLES[kind]}”.",
    )


def fields(kind, action, text):
    """Only recognized options are data. No command line is ever constructed."""
    if action == "status":
        if text and not JOB.fullmatch(text):
            raise Stop(
                "clarify",
                f"Try “Check my {kind} download” or include its 12-character job ID.",
            )
        return {"job": text} if text else {}

    args = {}

    def option(name, value):
        if name in args:
            invalid(kind)
        args[name] = value

    # Consume explicit options, then common title suffixes.
    parts = re.split(r"\s+--", text)
    text = parts.pop(0).strip()
    for part in parts:
        name, _, value = part.partition(" ")
        if (
            name not in ("quality", "year", "season", "author", "category", "format")
            or not value
        ):
            invalid(kind)
        option(name, value.strip())
    if kind != "book":
        quality = re.search(r"(?i) (?:in )?(4k|1080p|720p|best)$", text)
        if quality:
            option("quality", quality[1].lower())
            text = text[: quality.start()]
    if kind == "show":
        season = re.search(r"(?i) (?:season |s)([0-9]+)$", text)
        if season:
            option("season", season[1])
            text = text[: season.start()]
    else:
        year = re.search(r" (?:\(([0-9]{4})\)|([0-9]{4}))$", text)
        if year:
            option("year", year[1] or year[2])
            text = text[: year.start()]
    if kind == "book":
        by = re.split(" by ", text, maxsplit=1, flags=re.IGNORECASE)
        if len(by) == 2:
            text, author = by
            option("author", author)
    option("title", text)
    for name in ("title", "author"):
        if name not in args:
            continue
        value = args[name]
        if value.startswith(('"', "“")) and value.endswith(('"', "”")):
            value = args[name] = value[1:-1]
        elif re.search(
            r"(?i)^(?:to|about|on|for|by|it|that|this|something|some|like)\b|"
            r"\b(?:season|if|unless|instead|or|and then|and add|not|don['’]t|never|maybe|would|"
            r"could|should|please|but|except|without|to my|to the|to our|wishlist|calendar)\b",
            value,
        ):
            invalid(kind)
        if (
            not re.fullmatch(r"[\w .,:+'’()!-]{1,160}", value)
            or not any(c.isalnum() for c in value)
            or value != value.strip()
            or value.startswith(("-", "."))
            or re.search(r"(?i)\.\.|--|magnet:|btih:|[a-f0-9]{32}", value)
        ):
            invalid(kind)
    if kind != "book" and args.keys() & {"author", "format", "category"}:
        invalid(kind)
    if kind == "book" and "quality" in args:
        invalid(kind)
    if "category" in args and not re.fullmatch("[a-z_]{1,60}", args["category"]):
        invalid(kind)
    if "season" in args and (
        kind != "show" or not re.fullmatch("[1-9][0-9]{0,2}", args["season"])
    ):
        invalid(kind)
    if "year" in args and (
        not re.fullmatch("[0-9]{4}", args["year"])
        or kind == "show"
        or not (
            1000 <= int(args["year"]) <= 9999
            if kind == "book"
            else 1888 <= int(args["year"]) <= 2100
        )
    ):
        invalid(kind)
    if kind == "movie" and action == "add" and "year" not in args:
        invalid(kind)
    return args


def parse(question):
    if question.isprintable():
        text = " ".join(question.split()).rstrip("?.!")
        status = re.fullmatch(
            rf"{PREFIX}(?:check |show |what(?:['’]s| is) (?:the status of )?)?{STATUS}(?: (.*))?",
            text,
            re.IGNORECASE,
        )
        command = re.fullmatch(
            rf"{PREFIX}(add|download|queue|search(?: for)?) {ITEM}(?: (.*))?",
            text,
            re.IGNORECASE,
        )
        slash = re.fullmatch(r"/add-(movie|show|book)(?: (.*))?", text, re.IGNORECASE)
        if status:
            kind, action, rest = status[1], "status", status[2]
        elif command:
            kind, rest = command[2], command[3]
            action = "search" if command[1].lower().startswith("search") else "add"
        elif slash:
            kind, action, rest = slash[1], "add", slash[2]
        else:
            kind = None
        if kind:
            kind = {"film": "movie", "series": "show", "tv show": "show"}.get(
                kind.lower(), kind.lower()
            )
            return kind, action, fields(kind, action, rest or "")
    raise Stop(
        "clarify",
        "Nothing submitted. Ask directly to add or search for one movie, show or book.",
    )


def exchange(owner, kind, action, args, token):
    packet = {
        "member": owner,
        "kind": kind,
        "action": action,
        "token": token,
        "arguments": {
            k: int(v) if k in ("year", "season") else v for k, v in args.items()
        },
    }
    with socket.socket(socket.AF_UNIX) as client:
        # Catalogue reads may wait on the library server. Submissions return at once.
        client.settimeout(14 if action in ("lookup", "library") else 5)
        client.connect(os.getenv("BOP_LIBRARY_SOCKET", "/run/bop-library.sock"))
        client.sendall(json.dumps(packet).encode() + b"\n")
        client.shutdown(socket.SHUT_WR)
        with client.makefile("rb") as stream:
            return json.loads(stream.readline(65536))


MESSAGES = {
    "queued": "Queued. Delivery has not been verified.",
    "running": "In progress.",
    "verified": "Verified in your library.",
    "partial": "Only part of this request was verified.",
    "failed": "The job failed.",
    "blocked": "The worker blocked this request.",
    "unknown": "The outcome is unknown.",
    "subject": "Repeat the book request with a subject, for example --category fiction or --category history_politics.",
    "results": "Search results",
    "empty": "No matches.",
}


def verify(kind, action, args, result):
    if result == {"job": "", "state": "empty"}:
        return action == "status" and not args
    state, job = result["state"], result["job"]
    if state not in MESSAGES or not JOB.fullmatch(job) or args.get("job", job) != job:
        return False
    # Only an explicit status read can establish delivery.
    if action != "status" and state in ("verified", "partial"):
        return False
    if state == "subject" and (kind != "book" or action == "search"):
        return False
    if state == "results":
        items = result["items"]
        return (
            action != "add"
            and set(result) == {"job", "state", "items"}
            and type(items) is list
            and 1 <= len(items) <= 5
            and all(
                type(s) is str
                and s.startswith(kind.capitalize())
                and RESULT.fullmatch(s)
                for s in items
            )
        )
    return set(result) == {"job", "state"} and not (
        action == "add" and state == "empty"
    )


def catalogue(kind, args, result):
    """Accept only the public fields the assistant needs."""
    fields = {
        "title": str, "year": int, "released": str, "about": str, "in_library": bool,
        "seasons_in_library": list, "genres": list, "author": str, "category": str, "ratings": dict,
    }
    return set(result) <= {"items", "total", "partial", "ratings"} and len(result["items"]) <= 300 and all(
        type(item) is dict
        and type(item.get("title")) is str
        and all(type(stars) in (int, float) and 0 <= stars <= 5 for stars in (item.get("ratings") or {}).values())
        and all(k in fields and (v is None or type(v) is fields[k]) for k, v in item.items())
        for item in result["items"]
    )


def downloads(owner, app, args, token):
    """Describe this member's own requests without exposing job internals."""
    kinds = [k for k, v in APPS.items() if v == app]
    data = exchange(owner, kinds[0], "jobs", {}, None)
    rows = []
    for job in data["jobs"]:
        if job["kind"] not in kinds:
            continue
        if job["state"] not in MESSAGES or type(job["title"]) is not str:
            raise ValueError
        row = {"title": job["title"][:200], "kind": job["kind"], "status": MESSAGES[job["state"]]}
        if job["state"] == "queued":
            row["status"] = f"Waiting in line behind {int(job['ahead'])} other request(s)."
        elif job.get("waiting"):
            row["status"] = "Next in line. Waiting for the current download to finish."
        elif job["state"] == "running" and "percent" in job:
            row["status"] = f"Downloading, {int(job['percent'])}% done."
            if "minutes" in job:
                left = int(job["minutes"])
                row["status"] += f" About {left} minute{'s' * (left != 1)} left, then a few more to prepare it."
        elif job["state"] == "running" and job.get("stage") in STAGES:
            row["status"] = STAGES[job["stage"]]
        elif job["state"] == "verified":
            row["status"] = "Ready to watch." if app == "jellyfin" else "Ready to read."
        if job.get("english") in ENGLISH:
            row["language"] = ENGLISH[job["english"]]
        rows.append(row)
    return {"requests": rows}


STAGES = {
    "searching": "Looking for a good copy. The download has not started.",
    "finalizing": "Downloaded. Preparing the file and checking it for English. Usually ready within minutes.",
}
ENGLISH = {
    "audio": "English audio confirmed",
    "subtitles": "English subtitles, no English audio",
    "unlabelled": "Audio language is not labelled",
    "none": "No English audio or subtitles",
}


def operation(kind, action):
    return kind + "_status" if action == "status" else action + "_" + kind


def allowed(member):
    if "BOP_LIBRARY_MEMBERS" in os.environ:
        return member in os.environ["BOP_LIBRARY_MEMBERS"].split()
    return bool(member) and member == os.getenv("BOP_LIBRARY_MEMBER")


def requests_only(member, app):
    return (
        app in APPS.values()
        and allowed(member)
        and member in os.getenv("BOP_LIBRARY_REQUEST_ONLY", "").split()
    )


def register(owner, add, selected):
    if not allowed(owner):
        return
    for kind, app in APPS.items():
        if kind != "book":
            add(app, "lookup_" + kind, f"Look up any {kind} by title", {"title": 160},
                partial(exchange, owner, kind, "lookup"),
                verify=partial(catalogue, kind), direct_only=True)

        def owned(args, token, kind=kind):
            query = {} if args["title"] == "*" else args
            return exchange(owner, kind, "library", query, token)

        add(app, "library_" + kind, f"See which {kind}s are in the library", {"title": 160},
            owned, verify=partial(catalogue, kind), direct_only=True)
        if kind != "show":
            add(app, "downloads", "Check the requests you made", {},
                partial(downloads, owner, app), direct_only=True)
        for action, example in (
            ("add", f"Add the {kind} {EXAMPLES[kind]}"),
            ("search", f"Search for the {kind} {EXAMPLES[kind]}"),
            ("status", f"Check my {kind} download"),
        ):
            keys = () if action == "status" else ("title",)
            if selected and selected[:2] == (kind, action):
                keys = selected[2]
            add(
                app,
                operation(kind, action),
                example,
                {k: LIMITS[k] for k in keys},
                partial(exchange, owner, kind, action),
                "read" if action == "status" else "create",
                verify=partial(verify, kind, action),
                direct_only=True,
            )


def answer(task, request):
    kind, action, args = request
    key = APPS[kind] + "." + operation(kind, action)
    if key not in task.catalog:
        raise Stop("denied", "Library requests are unavailable for this account.")
    if action != "status":
        task.bind(key, args)
    hint = f"Check my {kind} download"
    try:
        result = task.call(key, args)
    except Stop as exc:
        if exc.outcome == "unknown":
            raise Stop(
                "unknown",
                f"I couldn't verify submission. Try “{hint}” before retrying.",
            ) from exc
        raise
    job, state = result["job"], result["state"]
    if not job:
        return f"No recent {kind} job."
    message = f"{MESSAGES[state]} · {kind.capitalize()} job {job}"
    if state == "results":
        message += "\n" + "\n".join(result["items"])
    if state in ("queued", "running", "unknown"):
        message += f"\nFor status, ask “{hint} {job}”."
    if state in ("unknown", "failed", "blocked", "partial", "subject"):
        raise Stop("clarify" if state == "subject" else state, message)
    return message
