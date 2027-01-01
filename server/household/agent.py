"""Let the member's chosen model use the member's own app tools.

The model reads the conversation, picks actions and sees each outcome. This
module turns its loose arguments into the exact ones an app needs. Authority,
retries and receipts stay with toolbox.Task, so a model can only reach tools
the signed-in member already has.
"""

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime

if __package__:
    from . import apps, library, review, search, toolbox
    from .toolbox import Stop
else:
    import apps
    import library
    import review
    import search
    import toolbox
    from toolbox import Stop

STEPS = 6
CALLS = 4  # Per model reply.
LAST_START = 58  # Seconds. A later model call could outlive the request.
MARKER = "BOPBOP_TOOL"
# Characters of tool context. Local models have a much smaller window.
PROMPT_LIMIT = {"cloud": 26000, "local": 9000}
HISTORY_LIMIT = {"cloud": 5800, "local": 2500}
# These answers hold titles, the household's shared ratings or the TV's state, so a later turn may see them.
SHAREABLE = {"jellyfin", "folio", "tv"}
CLAIM = re.compile(
    r"\bI(?:['’]ve| have)? (?:just |now |already )?(?:added|queued|saved|scheduled|created|downloaded|"
    r"started|turned|opened|launched|put)\b|"
    # A bare promise. "Tell me which one and I'll get it" is a fair offer.
    r"(?:^|[.!\n] ?)I['’](?:ll|m) (?:add|get|queue|download|schedul|put|turn|open|sav|creat)[^?.]*[.!]",
    re.IGNORECASE,
)
# True of an earlier request as well, so the member's own list can support these.
STATUS = re.compile(
    r"\b(?:is|are|it['’]s) (?:now )?(?:queued|downloading|scheduled)\b|"
    r"\b(?:has|have) been (?:added|queued|saved|scheduled|created|turned|opened)\b|\bon (?:its|their) way\b",
    re.IGNORECASE,
)
# Questions whose answers live in an app. Weaker models invent these.
RECORDS = re.compile(
    r"\b(?:my|our|we|calendar|trips?|workouts?|training|e-?mails?|inbox|photos?|memos?|notes?|recipes?|cookbook|"
    r"movies?|films?|shows?|books?|library|rat(?:ed?|ings?)|downloads?|jellyfin|folio|tv|flashcards?|decks?)\b",
    re.IGNORECASE,
)
ASKED = re.compile(
    r"\b(?:add|download|get|grab|find|queue|put|schedule|save|create|make|turn|switch|open|launch|play|watch|book|"
    r"remind|set|start|try|do|look|yes|please)\b",
    re.IGNORECASE,
)


def enabled():
    return os.getenv("BOPBOP_HOME_ACTIONS") == "1"


@dataclass(frozen=True)
class Action:
    name: str
    about: str
    # Argument name to its explanation. A leading "optional" is meaningful.
    fields: dict
    run: Callable
    writes: bool = False
    # Public results may be followed by a web search. Personal ones may not.
    private: bool = True

    def describe(self):
        return {"tool": self.name, "about": self.about, "arguments": self.fields, "changes": self.writes}

    def check(self, args):
        if type(args) is not dict:
            raise Stop("invalid", "Arguments must be an object.")
        clean = {}
        for key, value in args.items():
            if key not in self.fields:
                raise Stop("invalid", f"Unknown argument: {str(key)[:40]}.")
            if type(value) in (int, float):
                value = str(value)
            if value is None or value == "":
                continue
            if type(value) is not str or len(value) > 1000:
                raise Stop("invalid", f"{key} must be text.")
            clean[key] = value.strip()
        for key, about in self.fields.items():
            if not about.startswith("optional") and not clean.get(key):
                raise Stop("invalid", f"{key} is required.")
        return clean


def words(text):
    text = re.sub(r"['’‘`]", "", text.casefold())
    return [w for w in re.findall(r"[^\W_]+", text) if w not in ("the", "a", "an", "and")]


def submitted(title):
    """Remove characters the private worker refuses. Release names lack them too."""
    return " ".join(re.sub(r"[/\\]", " ", title).split()).lstrip("-.= ")[:160]


class Conversation:
    def __init__(self, task, state, profile, google):
        self.task, self.state, self.profile, self.google = task, state, profile, google
        self.now = datetime.now(apps.ZONE)
        task.max_calls = 24
        self.used = {}
        self.known = {}
        self.writes = set()
        self.receipts = []
        self.draft = None
        self.uncertain = []
        self.actions = {}
        self.build()

    # Tool access

    def has(self, key):
        tool = self.task.catalog.get(key)
        return bool(tool and self.task.authorize(tool))

    def read(self, key, args=None):
        """Read once per turn. Finding a film and then adding it is one lookup."""
        args = args or {}
        signature = (key, json.dumps(args, sort_keys=True))
        if signature not in self.known:
            self.known[signature] = self.task.call(key, args, route="agent")
        # Access can end mid-turn. A remembered answer needs the same grant.
        elif not self.has(key):
            raise Stop("denied", "Access to this operation is unavailable.")
        return self.known[signature]

    def forget(self, app):
        """A change makes that app's earlier reads stale."""
        self.known = {k: v for k, v in self.known.items() if not k[0].startswith(app + ".")}
        self.task.seen = {s for s in self.task.seen if not s[0].startswith(app + ".") or s in self.writes}

    def write(self, key, args, receipt):
        """Run one non-destructive change the person asked for in this turn."""
        tool = self.task.catalog[key]
        fields = tool.fields
        if tool.app in library.APPS.values():
            fields = {k: library.LIMITS[k] for k in args}
        slot = ""
        if tool.app in (*library.APPS.values(), "tv"):
            # "Add all three" is several intended writes with the same tool.
            slot = ":" + hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()[:12]
        self.task.catalog[key] = replace(tool, fields=fields, slot=slot)
        self.task.bind(key, args)
        self.writes.add((key, json.dumps(args, sort_keys=True)))
        try:
            result = self.task.call(key, args, route="agent")
        finally:
            self.forget(tool.app)
        self.receipts.append(receipt(result) if callable(receipt) else receipt)
        return result

    def offer(self, name, about, fields, run, **options):
        self.actions[name] = Action(name, about, fields, run, **options)

    # Films, shows and books

    def candidates(self, kind, title):
        return self.read("jellyfin.lookup_" + kind, {"title": submitted(title)})["items"]

    def request(self, kind, args, text):
        key = library.APPS[kind] + "." + library.operation(kind, "add")
        try:
            state = self.write(key, args, f"Requested · {text}")["state"]
        except Stop as exc:
            if exc.outcome == "unknown":
                raise Stop("unknown", f"I couldn't confirm the library received {text}. "
                                      "Ask how your downloads are going before trying again.") from None
            raise
        return {"outcome": "done", "status": library.MESSAGES[state], "title": text}

    def add_screen(self, kind, args):
        """Submit only a title and year that the public catalogue confirms."""
        if "quality" in args and args["quality"] not in library.LIMITS["quality"]:
            raise Stop("invalid", "quality is one of " + ", ".join(library.LIMITS["quality"]))
        found = self.candidates(kind, args["title"])
        wanted = words(args["title"])
        matches = [r for r in found if words(r["title"]) == wanted and str(r["year"]) == args.get("year")]
        if not matches:
            return {
                "outcome": "not_added",
                "message": "No exact title and year match. Choose the one the person means and call again.",
                "candidates": [{k: r[k] for k in ("title", "year", "in_library")} for r in found[:8]],
            }
        film = matches[0]
        text = f"{film['title']} ({film['year']})"
        if film.get("released") and film["released"] > str(self.now.date()):
            return {"outcome": "not_released", "title": text, "released": film["released"]}
        request = {"title": submitted(film["title"])}
        if kind == "movie":
            if film["in_library"]:
                return {"outcome": "already_in_library", "title": text}
            request["year"] = str(film["year"])
        else:
            present = film.get("seasons_in_library") or []
            season = args.get("season", "").lower().removeprefix("season").strip()
            if season:
                if not re.fullmatch("[1-9][0-9]{0,2}", season):
                    raise Stop("invalid", "season is one number. Add several seasons with separate calls.")
                if int(season) in present:
                    return {"outcome": "already_in_library", "title": text, "seasons": present}
                request["season"] = season
                text += f" season {season}"
            elif present:
                return {
                    "outcome": "already_in_library",
                    "title": text,
                    "seasons": present,
                    "message": "To add another season, call again with its number.",
                }
        if "quality" in args:
            request["quality"] = args["quality"]
        return self.request(kind, request, text)

    def add_book(self, args):
        if args["category"] not in library.SUBJECTS:
            raise Stop("invalid", "category is one of " + ", ".join(library.SUBJECTS))
        if "format" in args and args["format"].lower() not in library.LIMITS["format"]:
            raise Stop("invalid", "format is one of " + ", ".join(library.LIMITS["format"]))
        title = submitted(args["title"])
        owned = self.read("folio.library_book", {"title": title})["items"]
        author = set(words(args["author"]))
        for row in owned:
            if words(row["title"]) == words(title) and author & set(words(row.get("author") or "")):
                return {"outcome": "already_in_library", "title": row["title"], "author": row["author"]}
        request = {"title": title, "author": submitted(args["author"]), "category": args["category"]}
        if "format" in args:
            request["format"] = args["format"].lower()
        return self.request("book", request, f"{title} by {args['author']}")

    def owned(self, kind, args):
        """List the library, or the household's favourites to recommend from."""
        data = self.read("jellyfin.library_" + kind, {"title": args.get("search") or "*"})
        if "search" in args and not data["items"]:
            return dict(data, message="Nothing matched those words. Try one distinctive word, or the whole list, "
                                      "before saying the library doesn't have it.")
        if "min_stars" not in args:
            # Descriptions only help with picking something similar.
            return dict(data, items=[{k: v for k, v in r.items() if k != "about"} for r in data["items"]])
        try:
            least = float(args["min_stars"])
        except ValueError:
            least = 0
        if not 0 < least <= 5:
            raise Stop("invalid", "min_stars is a number from 0.5 to 5.")
        if data.get("ratings") == "unavailable":
            raise Stop("unavailable", "Jellyfin's ratings can't be read right now.")

        def best(row):
            return max((row.get("ratings") or {}).values(), default=0)

        loved = sorted((r for r in data["items"] if best(r) >= least), key=best, reverse=True)
        result = {"items": loved, "total": len(loved), "rated_in_all": sum(1 for r in data["items"] if best(r)),
                  "partial": data["partial"]}
        if "search" not in args:
            result["also_in_library"] = [r["title"] for r in data["items"] if best(r) < least]
        return result

    def library_actions(self):

        for kind, noun in (("movie", "film"), ("show", "TV show")):
            if self.has("jellyfin.lookup_" + kind):
                self.offer(
                    f"jellyfin.find_{kind}",
                    f"Look up any real {noun}, released or upcoming, with its year and whether the library has it. "
                    "Search with only the main title words, never words like new or latest.",
                    {"title": "main title words"},
                    lambda a, k=kind: {"found": self.candidates(k, a["title"])},
                    private=False,
                )
            if self.has("jellyfin.library_" + kind):
                self.offer(
                    f"jellyfin.list_{kind}s",
                    f"List the household's {noun}s in Jellyfin, newest additions first, with the stars out of 5 that "
                    "each Jellyfin profile here gave. People may share a profile. Use this for anything about my, our "
                    "or the household's ratings. Never guess a rating.",
                    {"search": "optional title words, one genre or a year. Leave out for everything",
                     "min_stars": "optional lowest rating such as 4. Gives the best rated first, and every other title "
                                  "already owned so you don't suggest it"},
                    lambda a, k=kind: self.owned(k, a),
                    private=False,
                )
        quality = "optional, only if the person asked: " + ", ".join(library.LIMITS["quality"])
        if self.has("jellyfin.add_movie"):
            self.offer(
                "jellyfin.add_movie",
                "Download a film into Jellyfin. Use this for add, get, download, queue or put on Jellyfin.",
                {"title": "exact title from find_movie", "year": "its year from find_movie", "quality": quality},
                lambda a: self.add_screen("movie", a), writes=True, private=False,
            )
        if self.has("jellyfin.add_show"):
            self.offer(
                "jellyfin.add_show",
                "Download a TV show into Jellyfin, one season or all of them.",
                {"title": "exact title from find_show", "year": "its year from find_show",
                 "season": "optional season number. Leave out for all seasons", "quality": quality},
                lambda a: self.add_screen("show", a), writes=True, private=False,
            )
        if self.has("jellyfin.downloads"):
            self.offer("jellyfin.my_requests", "Progress of the films and shows this person requested.", {},
                       lambda a: self.read("jellyfin.downloads"), private=False)
        if self.has("folio.library_book"):
            self.offer("folio.list_books", "Search the household's book library.",
                       {"search": "optional title, author or subject words"},
                       lambda a: self.read("folio.library_book", {"title": a.get("search") or "*"}), private=False)
        if self.has("folio.add_book"):
            self.offer(
                "folio.add_book",
                "Download a book into the household library. Work out the full title and author yourself.",
                {"title": "full title", "author": "author's full name",
                 "category": "closest of " + ", ".join(library.SUBJECTS),
                 "format": "optional, only if asked: " + ", ".join(library.LIMITS["format"])},
                self.add_book, writes=True, private=False,
            )
        if self.has("folio.downloads"):
            self.offer("folio.my_requests", "Progress of the books this person requested.", {},
                       lambda a: self.read("folio.downloads"), private=False)
        if self.has("folio.find"):
            self.offer("folio.reading_progress", "This person's saved reading progress in a book.",
                       {"title": "book title"}, lambda a: self.read("folio.find", {"query": a["title"]}))

    # Training

    def schedule_workout(self, args):
        day = self.day(args["date"])
        if day < self.now.date():
            raise Stop("invalid", "Choose today or a later date.")
        saved = self.read("shredly.get_user_context")["workouts"]
        wanted = words(args["workout"])
        hits = [w for w in saved if words(w["name"]) == wanted] or [
            w for w in saved if set(wanted) <= set(words(w["name"]))
        ]
        if len(hits) != 1:
            return {"outcome": "not_scheduled", "message": "Choose one saved workout.",
                    "saved_workouts": [w["name"] for w in hits or saved][:20]}
        self.write("shredly.schedule_workout_on_date", {"scheduleId": hits[0]["id"], "date": str(day)},
                   f"Scheduled in Shredly · {hits[0]['name']} on {day:%A, %b %-d}")
        self.used["shredly"] = hits[0]["id"]
        return {"outcome": "done", "workout": hits[0]["name"], "date": str(day)}

    def training_actions(self):
        for name, key, about in (
            ("recent_workouts", "get_user_history", "This person's last two completed workouts with exercises, sets and reps."),
            ("today", "today_workouts", "Workouts planned for today."),
            ("totals", "summary", "Total training days and the last workout date."),
        ):
            if self.has("shredly." + key):
                self.offer("shredly." + name, about, {}, lambda a, k=key: self.read("shredly." + k))
        if self.has("shredly.get_user_context"):
            self.offer("shredly.saved_workouts", "Saved single-day workouts that can be scheduled.", {},
                       lambda a: {"workouts": [w["name"] for w in self.read("shredly.get_user_context")["workouts"]]})
            if self.has("shredly.schedule_workout_on_date"):
                self.offer("shredly.schedule_workout", "Put a saved workout on a date.",
                           {"workout": "saved workout name", "date": "YYYY-MM-DD"}, self.schedule_workout, writes=True)
        if self.has("shredly.get_app_help"):
            self.offer("shredly.help", "How to do something inside the Shredly app.", {"question": "what they want to do"},
                       lambda a: self.read("shredly.get_app_help", {"query": a["question"][:500]}))

    # Everything else

    def day(self, text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise Stop("invalid", "Use a date like " + str(self.now.date())) from None

    def add_event(self, args):
        try:
            start = datetime.fromisoformat(args["start"]).replace(tzinfo=apps.ZONE)
            minutes = int(args["minutes"])
        except ValueError:
            raise Stop("invalid", "start is YYYY-MM-DDTHH:MM and minutes is a number.") from None
        draft = apps.propose(args["title"], start, minutes, self.now)
        if not draft:
            raise Stop("invalid", "The event needs a title and a future time within a year, up to 24 hours long.")
        if not self.has("calendar.create_event"):
            self.draft = draft
            return {"outcome": "needs_review", "message": "A card is shown. The person saves the event from it."}
        when = f"{start:%A, %b %-d at %-I:%M %p}"
        self.write("calendar.create_event", dict(draft, minutes=str(minutes)),
                   f"Added to Google Calendar · {draft['title']}, {when}")
        return {"outcome": "done", "title": draft["title"], "start": draft["start"]}

    def tv(self, args):
        action, name = args["action"].lower(), args.get("app", "")
        if action not in ("on", "off", "home", "open", "search"):
            raise Stop("invalid", "action is on, off, home, open or search.")
        if action in ("open", "search") and not name:
            raise Stop("invalid", "app is required for that action.")
        control = {"open": "launch", "search": "store"}.get(action, action)
        if action not in ("on", "off") and not self.read("tv.status")["power"]:
            self.write("tv.control", {"action": "on", "name": "TV"}, "TV · Turned on")
        label = {"on": "Turned on", "off": "Turned off", "home": "Home screen", "open": f"Opened {name}",
                 "search": f"Opened the Play Store for {name}"}[action]
        self.write("tv.control", {"action": control, "name": name or "TV"}, "TV · " + label)
        return {"outcome": "done", "tv": label}

    def recipe_actions(self):
        def fields(key):
            return {
                k: "one of " + ", ".join(rule) if isinstance(rule, list) else f"text, up to {rule} characters"
                for k, rule in self.task.catalog[key].fields.items()
            }

        for name, about in (
            ("stirberry_find_recipes", "Search saved recipes. Returns the id the other recipe tools need."),
            ("stirberry_get_recipe", "Read one part of a recipe by id."),
            ("stirberry_list_notes", "Read a recipe's notes and current revision by id."),
        ):
            key = "stirberry." + name
            if self.has(key):
                self.offer("stirberry." + name.removeprefix("stirberry_"), about, fields(key),
                           lambda a, k=key: self.read(k, a))
        key = "stirberry.stirberry_append_note"
        if self.has(key):
            def append(args):
                self.write(key, args, "Saved a note in Stirberry")
                self.used["stirberry"] = args["id"]
                return {"outcome": "done"}

            self.offer("stirberry.add_note", "Add a note to a recipe. Read its notes first for the revision.",
                       fields(key), append, writes=True)

    def memo_actions(self):
        if self.has("memos.search_memos"):
            self.offer("memos.search", "Search this person's memos by words.", {"search": "words"},
                       lambda a: self.read("memos.search_memos", {"query": a["search"][:160]}))
        if self.has("memos.create_memo"):
            def save(args):
                self.write("memos.create_memo", {"content": args["text"]}, "Saved a private memo")
                return {"outcome": "done"}

            self.offer("memos.save", "Save a private memo or reminder text.", {"text": "the memo"}, save, writes=True)

    def build(self):
        self.library_actions()
        self.training_actions()
        self.recipe_actions()
        self.memo_actions()

        def clean_trips(data):
            keep = ("title", "start", "end", "arrival")
            return {"trips": [{k: row.get(k) for k in keep} for row in data["items"]], "partial": data["partial"]}

        if self.has("bopthere.list_trips"):
            self.offer("bopthere.trips", "Current and upcoming trips with dates.", {},
                       lambda a: clean_trips(self.read("bopthere.list_trips")))
        for name, about in (
            ("bopthere.summary", "How many trips are saved and the next departure."),
            ("quizly.summary", "Number of decks and cards due."),
            ("quizly.activity", "Study streak and days studied this week."),
            ("immich.summary", "Photo and video counts."),
            ("signal.summary", "Whether the Signal bridge is up."),
            ("tv.status", "Whether the TV is on and what is open."),
        ):
            if self.has(name):
                self.offer(name, about, {}, lambda a, k=name: self.read(k), private=not name.startswith("tv."))
        if self.has("quizly.find"):
            self.offer("quizly.decks", "Active decks with cards due.", {"search": "optional deck name"},
                       lambda a: self.read("quizly.find", {"query": a.get("search") or "*"}))
        if self.has("immich.find"):
            self.offer("immich.day", "Photos and videos from one day.", {"date": "YYYY-MM-DD"},
                       lambda a: self.read("immich.find", {"query": str(self.day(a["date"]))}))
        if self.has("calendar.events"):
            self.offer("calendar.day", "Events on one day, from this week up to seven days ahead.", {"date": "YYYY-MM-DD"},
                       lambda a: self.read("calendar.events", {"day": str(self.day(a["date"]))}))
            self.offer("calendar.add_event", "Add a personal event without guests.",
                       {"title": "event title", "start": "YYYY-MM-DDTHH:MM in Central time", "minutes": "length in minutes"},
                       self.add_event, writes=True)
        if self.has("gmail.unread"):
            self.offer("gmail.unread", "Number of unread inbox messages. Messages can't be read.", {},
                       lambda a: self.read("gmail.unread"))
        if self.has("tv.control"):
            self.offer("tv.control", "Control the living room TV.",
                       {"action": "on, off, home, open (an installed app) or search (the Play Store)",
                        "app": "optional app name for open or search, such as Netflix, YouTube, Jellyfin Ice, "
                               "Prime Video, HBO Max, Apple TV, Disney+, Hulu, Peacock, YouTube TV, Pluto TV"},
                       self.tv, writes=True, private=False)
        for app, info in self.profile["agents"].items():
            if self.has(app + ".consult"):
                when = "" if info["mode"] == "auto" else f" Only when the person asks for {info['name']} by name."
                self.offer(f"{app}.ask_{re.sub('[^a-z]', '', info['name'].lower()) or 'agent'}",
                           f"Ask {info['name']}, the {apps.LABELS[app]} specialist, for advice. Takes a while.{when}",
                           {"question": "the full question"},
                           lambda a, k=app: {"advice": self.read(k + ".consult", {"question": a["question"]})["advice"]})

    # Conversation

    def app_states(self):
        rows = []
        for app, label in apps.LABELS.items():
            if app in ("calendar", "gmail"):
                state = "connected" if self.google.get("linked") else "not linked"
            elif app == "tv":
                state = "off" if app in self.profile["disabled"] else "connected"
            else:
                state = self.profile["services"].get(app, {}).get("state", "not linked")
            if state == "connected" and not toolbox.enabled(app) and app != "naughtybot":
                state = "not linked"
            rows.append({"app": label, "is": apps.ABOUT[app],
                         "state": {"unlinked": "not linked"}.get(state, state)})
        return rows

    def prior(self, scope):
        """Recent turns of this chat with this model. Personal records stay out."""
        limit = HISTORY_LIMIT["local" if scope == "local" else "cloud"]
        turns, size = [], 0
        for turn in reversed(self.state["turns"]):
            if turn["thread"] != self.state["thread"] or not turn.get("scope") or len(turns) == 4:
                break
            reply = turn["reply"][: 4000 if not turns else 1500]
            if turn["scope"] == "apps":
                if provenance(turn) != scope:
                    # Literal commands never went to a model.
                    continue
                used = set(turn.get("appRefs", {}))
                if not used <= SHAREABLE:
                    names = ", ".join(sorted(apps.LABELS.get(k, k) for k in used - SHAREABLE))
                    reply = f"[Answered from {names}. Read it again if it matters now.]"
            elif turn["scope"] == "brief":
                continue
            elif turn["scope"] != scope:
                break
            pair = {"user": turn["user"][:1200], "reply": reply[: max(0, limit - 400)]}
            size += len(json.dumps(pair, ensure_ascii=False, separators=(",", ":")))
            if size > limit:
                break
            turns.insert(0, pair)
        return turns

    def run(self, action, args):
        """Return evidence for the model. A refusal is an answer, not a crash."""
        start = len(self.receipts)
        try:
            result = action.run(action.check(args))
            return {"outcome": "ok", **result} if type(result) is dict else {"outcome": "ok", "data": result}
        except Stop as exc:
            if exc.outcome == "unknown":
                self.uncertain.append(exc.message)
            return {"outcome": exc.outcome, "message": exc.message}
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            return {"outcome": "unavailable", "message": "The app returned something unexpected."}
        finally:
            app = action.name.split(".")[0]
            if len(self.receipts) > start or not action.writes:
                self.used.setdefault(app, "")


def provenance(turn):
    """Which model answered an app turn, or None for a rule."""
    try:
        source = json.loads(turn.get("pending") or "{}")
    except ValueError:
        return None
    return source.get("model") if type(source) is dict and source.get("kind") == "agent" else None


def shorten(results, room):
    """Trim the longest lists first and mark what was left out."""
    def size(row):
        return len(json.dumps(row, ensure_ascii=False))

    while sum(map(size, results)) > room:
        row = max(results, key=size)
        lists = [k for k, v in row["data"].items() if type(v) is list and len(v) > 1]
        if not lists:
            if size(row) < 1200:
                return
            row["data"] = {"outcome": "too_large", "message": "Too much to read at once. Narrow the request."}
            continue
        key = max(lists, key=lambda k: len(json.dumps(row["data"][k])))
        kept = row["data"][key][: len(row["data"][key]) * 2 // 3 or 1]
        row["data"] = dict(row["data"], **{key: kept, "partial": True})


def calls(reply):
    """Read tool requests from a reply, tolerating prose or code fences around them."""
    found = []
    decoder = json.JSONDecoder()
    for part in reply.split(MARKER)[1:]:
        part = part.lstrip(" :\n\t`")
        try:
            value, _ = decoder.raw_decode(part)
        except ValueError:
            continue
        if type(value) is dict and type(value.get("tool")) is str:
            found.append((value["tool"], value.get("arguments") or {}))
    return found[:CALLS]


def exact(chat, question):
    """Run a complete, literal library command without a model."""
    try:
        kind, action, args = library.parse(question)
    except Stop:
        return None
    if action != "add" or kind != "movie" or not chat.has("jellyfin.add_movie"):
        return None
    result = chat.run(chat.actions["jellyfin.add_movie"], args)
    if result["outcome"] == "already_in_library":
        return f"{result['title']} is already in Jellyfin."
    if result["outcome"] == "done":
        return "On it."
    # A near miss, an upcoming film or a failure deserves a real answer.
    return None if not chat.uncertain else ""


def answer(chat, question, infer, scope, *, web=False):
    """Alternate between the model and its tools until there is an answer."""
    task = chat.task
    prior = chat.prior(scope)
    results = []
    reply = None
    corrected = False
    seen, repeats = set(), 0
    # Claude and Codex read the tools reliably. Others get one reminder.
    strict = scope not in search.NATIVE
    status = 200
    if (reply := exact(chat, question)) is None:
        for step in range(STEPS):
            if time.monotonic() - task.start > LAST_START:
                break
            # A model that keeps asking for the same thing has to answer now.
            final = step == STEPS - 1 or repeats == 2
            bindings = {k: task.authorize(t) for k, t in task.catalog.items() if t.app in chat.used}
            context = {
                "now": f"{chat.now:%A %Y-%m-%d %H:%M} Central",
                "apps": chat.app_states(),
                "tools": [] if final else [a.describe() for a in chat.actions.values()],
                "results": results,
                # Personal records and an open web query never share a prompt.
                "web": web and not any(r.get("personal") for r in results),
            }
            fixed = len(json.dumps(dict(context, results=[]), ensure_ascii=False))
            shorten(results, PROMPT_LIMIT["local" if scope == "local" else "cloud"] - fixed)
            started = time.monotonic()
            for wait in (1, 3, 0):
                output, status = infer({"message": question, "prior_chat": prior, "agent": context})
                if status not in (429, 503) or time.monotonic() - started > 6 or not wait:
                    break
                time.sleep(wait)  # A busy worker refuses at once.
            review.operation(
                task.id, "household", "inference", 1, "agent", task.model, started,
                "completed" if status == 200 else "unavailable", 0, step > 0, False, False, output.get("usage"),
            )
            if any(task.authorize(task.catalog[k]) != before for k, before in bindings.items()):
                raise Stop("denied", "The connection changed while I was working. Please ask again.")
            if status != 200:
                break
            text = re.sub(r"^\s*<emote>\w+</emote>", "", output["reply"]).strip()
            requested = calls(text)
            if not requested:
                text = text.split(MARKER)[0].strip()
                requests = any(r["tool"].endswith(".my_requests") and any(
                    type(v) is list and v for v in r["data"].values()) for r in results)
                unproven = ASKED.search(question) and not (chat.receipts or chat.draft) and (
                    CLAIM.search(text[:600]) or (not requests and STATUS.search(text[:600]))
                )
                if unproven and (final or (corrected and strict)):
                    raise Stop("unsupported", "I couldn't do that, and nothing was changed. Please try again, "
                                              "or pick another model in Settings.")
                if text and not corrected and not final and (
                    unproven or (strict and not results and RECORDS.search(question))
                ):
                    corrected = True
                    results.append({"tool": "check", "arguments": {}, "data": {
                        "outcome": "nothing_happened" if unproven else "no_records",
                        "message": "No tool made a change, and you have no facts from an app beyond the results. "
                                   "If the request needs an app, call its tool now. Otherwise answer again "
                                   "without claiming a change or inventing records."}})
                    continue
                reply = text or None
                break
            asked = {json.dumps(call, sort_keys=True) for call in requested}
            repeats += asked <= seen
            seen |= asked
            for name, args in requested:
                action = chat.actions.get(name)
                if action is None:
                    results.append({"tool": name[:80], "arguments": {}, "data": {
                        "outcome": "unavailable", "message": "No such tool for this person."}})
                    continue
                results.append({"tool": name, "arguments": args, "data": chat.run(action, args),
                                **({"personal": True} if action.private else {})})
    lines = [f"✓ {line}" for line in chat.receipts]
    if chat.uncertain and not lines:
        reply = ""  # The model's own summary could overstate an unconfirmed change.
    if not reply:
        advice = [r["data"]["advice"] for r in results if r["data"].get("advice")]
        if advice:
            reply = advice[-1]
        elif lines or chat.uncertain:
            reply = ""
        elif chat.draft:
            reply = "Review the event below before saving it."
        elif status != 200:
            raise Stop("unavailable", output.get("error") or "The selected model is unavailable. Try again shortly.")
        else:
            raise Stop("unavailable", "I couldn't finish that one. Nothing was changed. Please try again.")
    parts = [reply, "\n".join(lines), "\n".join(dict.fromkeys(chat.uncertain))]
    return "\n\n".join(p for p in parts if p)


def literal(question, state):
    """Commands whose exact words are the data stay on the rules path."""
    text = question.casefold().strip()
    previous = state["turns"][-1] if state["turns"] else {}
    waiting = json.loads(previous.get("pending") or "{}") if previous.get("scope") == "apps" else {}
    return bool(
        re.match(
            r"(?:please )?(?:(?:save|create|add) (?:a )?(?:private )?memo:|(?:find|search) (?:my )?memos |"
            r"(?:(?:show(?: me)?|list|read|find) )?(?:my |the )?(?:latest|newest|last|recent|most recent|pinned) memos?\b|"
            r"(?:(?:show(?: me)?|list) )?(?:my )?memos tagged\b|"
            r"(?:add|create) (?:a )?(?:personal )?(?:calendar )?event [\"“])",
            text,
        )
        or re.fullmatch(r"(?:show (?:me )?)?(?:my )?(?:recent )?app (?:activity|changes)[?]?", text)
        or (waiting.get("kind") == "memo_results" and re.match(r"(?:please )?(?:read|open|show)\b.{0,40}$", text))
    )


def respond(task, state, profile, google, question, infer, *, web=False):
    """Answer one typed message. The result records which model saw it."""
    scope = profile["model"] if profile["model"] in profile["cloud"] else "local"
    chat = Conversation(task, state, profile, google)
    try:
        reply = answer(chat, question, infer, scope, web=web)
        outcome = "unknown" if chat.uncertain else "approval" if chat.draft else "completed"
    except Stop as exc:
        reply, outcome = exc.message, exc.outcome
    task.finish(outcome)
    result = {"reply": reply[:12000], "tool_outcome": outcome}
    if chat.used:
        result.update(appRefs=chat.used, pending=json.dumps({"kind": "agent", "model": scope}))
    if chat.draft:
        result.update(draft=chat.draft, plain=True)
    if {"calendar", "gmail"} & set(chat.used):
        result["google_lookup"] = True
    return result
