"""The selected model acting through one member's tools. No live service is contacted."""

import json
import os
import secrets
import socketserver
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from threading import Thread
from unittest.mock import patch

import httpx

from . import agent, apps, bridge, cloud, connected, models, test_home, test_tools

web = test_home.web
FILMS = [
    ("The Hunger Games: Sunrise on the Reaping", 2026, "2026-11-18", False),
    ("The Hunger Games", 2012, "2012-03-12", True),
    ("The Hunger Games: Catching Fire", 2013, "2013-11-15", False),
    ("Digger", 2026, "2026-10-02", False),
    ("Face/Off", 1997, "1997-06-27", False),
    ("Tomorrow", 2090, "2090-01-01", False),
]


class Worker(socketserver.StreamRequestHandler):
    """Stand in for the private library worker."""

    def handle(self):
        packet = json.loads(self.rfile.readline())
        self.server.calls.append(packet)
        action, args = packet["action"], packet["arguments"]
        words = set(agent.words(args.get("title", "")))
        result = {}
        if action == "lookup" and packet["kind"] == "movie":
            result = {"items": [
                {"title": t, "year": y, "released": r, "about": "A film.", "in_library": owned}
                for t, y, r, owned in FILMS if words and words <= set(agent.words(t.replace("/", " ")))
            ]}
        elif action == "lookup":
            result = {"items": [{"title": "Severance", "year": 2022, "released": "2022-02-18", "about": "",
                                 "in_library": True, "seasons_in_library": [1]}]}
        elif action == "library" and packet["kind"] == "book":
            result = {"items": [{"title": "Dune", "author": "Frank Herbert", "category": "fiction"}],
                      "total": 1, "partial": False}
        elif action == "library":
            result = {"items": [
                {"title": "The Hunger Games", "year": 2012, "genres": ["Action"]},
                {"title": "Arrival", "year": 2016, "genres": ["Drama"], "ratings": {"den": 4}, "about": "Visitors."},
                {"title": "Her", "year": 2013, "genres": [], "ratings": {"den": 2, "attic": 4.5}, "about": "A voice."},
                {"title": "Cats", "year": 2019, "genres": [], "ratings": {"den": 0.5}, "about": "Cats."}],
                "total": 4, "partial": False, **self.server.extra}
        elif action == "jobs":
            result = {"jobs": [
                {"job": "0" * 12, "kind": "movie", "title": "Digger (2026)", "state": "running",
                 **self.server.job},
                {"job": "1" * 12, "kind": "movie", "title": "Arrival (2016)", "state": "verified", "english": "audio"},
                {"job": "2" * 12, "kind": "book", "title": "Emma", "state": "queued", "ahead": 2}]}
        elif action == "add" and not self.server.broken:
            result = {"job": secrets.token_hex(6), "state": "queued"}
        self.wfile.write(json.dumps(result).encode() + b"\n")


def use(tool, **arguments):
    return "BOPBOP_TOOL " + json.dumps({"tool": tool, "arguments": arguments})


class Acting(unittest.TestCase):
    def setUp(self):
        self.env = test_tools.Household()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.call = self.env.call
        path = str(test_home.base / "agent.sock")
        self.enterContext(patch.dict(
            os.environ, BOPBOP_HOME_ACTIONS="1", BOP_LIBRARY_MEMBERS="alpha", BOP_LIBRARY_REQUEST_ONLY="alpha",
            BOP_LIBRARY_SOCKET=path, BOPBOP_HOME_SEARCH="1", BOPBOP_STIRBERRY_NOTES="0"))
        self.worker = self.enterContext(socketserver.UnixStreamServer(path, Worker))
        self.worker.calls, self.worker.broken, self.worker.extra, self.worker.job = [], False, {}, {"percent": 41}
        thread = Thread(target=self.worker.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.worker.shutdown)
        self.addCleanup(os.unlink, path)
        self.select("cloud:claude")
        self.prompts = []

    def select(self, model):
        self.model = model
        self.assertEqual(self.call("settings", {"service": "model", "model": model}).status_code, 200)

    def ask(self, question, *steps, request=None, status=200):
        """Play a scripted model. Each step is a reply or a function of its prompt."""
        web.limits.clear()
        queue = list(steps)
        self.prompts = []

        def model(name, prompt, *image):
            prompt = json.loads(prompt)
            cloud.validate(cloud.provider(name), {"model": name, "prompt": prompt})
            self.prompts.append(prompt)
            step = queue.pop(0)
            return {"reply": step(prompt) if callable(step) else step}, 200

        with patch.object(web, "cloud_chat", side_effect=model):
            response = self.call("chat", {"message": question, "model": self.model,
                                          "requestId": request or secrets.token_hex(16)})
        self.assertEqual(response.status_code, status, response.text[:300])
        self.assertEqual(queue, [], "the model was called fewer times than expected")
        return response.json

    def added(self):
        return [(p["kind"], p["arguments"]) for p in self.worker.calls if p["action"] == "add"]

    def results(self):
        return self.prompts[-1]["agent"]["results"]

    def test_loose_title_is_resolved_before_submission(self):
        answer = self.ask(
            "Download the new sunrise on the reaping into Jellyfin",
            use("jellyfin.find_movie", title="sunrise on the reaping"),
            use("jellyfin.add_movie", title="The Hunger Games: Sunrise on the Reaping", year="2026"),
            "It's on its way.",
        )
        self.assertEqual(self.added(), [
            ("movie", {"title": "The Hunger Games: Sunrise on the Reaping", "year": 2026})])
        self.assertIn("✓ Requested · The Hunger Games: Sunrise on the Reaping (2026)", answer["reply"])
        self.assertEqual(answer["appRefs"], {"jellyfin": ""})
        self.assertNotIn("pending", answer)
        self.assertTrue(all(p["member"] == "alpha" for p in self.worker.calls))

    def test_follow_up_carries_the_earlier_request(self):
        self.ask("Add movie - the newest hunger games",
                 use("jellyfin.find_movie", title="newest hunger games"), "I couldn't find that.")
        self.ask("Fucking look it up",
                 use("jellyfin.find_movie", title="hunger games"),
                 use("jellyfin.add_movie", title="the hunger games sunrise on the reaping", year=2026),
                 "Found it. It's on its way.")
        self.assertEqual(self.prompts[0]["prior_chat"], [
            {"user": "Add movie - the newest hunger games", "reply": "I couldn't find that."}])
        self.assertEqual(self.added()[0][1]["title"], "The Hunger Games: Sunrise on the Reaping")

    def test_wrong_year_owned_and_unreleased_films_are_not_submitted(self):
        for args, outcome in (
            ({"title": "Digger", "year": "2025"}, "not_added"),
            ({"title": "Hunger Games", "year": "2012"}, "already_in_library"),
            ({"title": "Tomorrow", "year": "2090"}, "not_released"),
            ({"title": "Digger", "year": "2026", "quality": "8k"}, "invalid"),
            ({"year": "2026"}, "invalid"),
            ({"title": "Digger", "year": "2026", "path": "/etc"}, "invalid"),
        ):
            with self.subTest(args):
                self.ask("get it", use("jellyfin.add_movie", **args), "No change.")
                self.assertEqual(self.results()[0]["data"]["outcome"], outcome)
        self.assertEqual(self.added(), [])
        self.ask("get digger", use("jellyfin.add_movie", title="Digger", year="2025"), "Which one?")
        self.assertEqual(self.results()[0]["data"]["candidates"][0]["year"], 2026)

    def test_several_films_and_a_retry(self):
        steps = ("\n".join([
            use("jellyfin.add_movie", title="Digger", year="2026"),
            use("jellyfin.add_movie", title="The Hunger Games: Catching Fire", year="2013"),
            use("jellyfin.add_movie", title="Face/Off", year="1997"),
        ]), "All three are on their way.")
        request = secrets.token_hex(16)
        answer = self.ask("add digger, catching fire and face off", *steps, request=request)
        self.assertEqual(answer["reply"].count("✓ Requested"), 3)
        self.assertEqual([a["title"] for _, a in self.added()],
                         ["Digger", "The Hunger Games: Catching Fire", "Face Off"])
        tokens = [p["token"] for p in self.worker.calls if p["action"] == "add"]
        self.assertEqual(len(set(tokens)), 3)
        with patch.object(web, "saved_turn", return_value=False), closing(web.connect()) as db:
            db.execute("DELETE FROM chat.turns")
            db.commit()
            self.ask("add digger, catching fire and face off", *steps, request=request)
        self.assertEqual(len(self.added()), 3)

    def test_same_wording_finds_and_adds(self):
        answer = self.ask("get digger", use("jellyfin.find_movie", title="Digger"),
                          use("jellyfin.find_movie", title="Digger"),
                          use("jellyfin.add_movie", title="Digger", year="2026"), "On its way.")
        self.assertIn("✓ Requested · Digger (2026)", answer["reply"])
        self.assertEqual(sum(p["action"] == "lookup" for p in self.worker.calls), 1)
        # Repeating a change in the same turn still stops.
        self.ask("get it", use("jellyfin.add_movie", title="Digger", year="2026"),
                 use("jellyfin.add_movie", title="Digger", year="2026"), "On its way.")
        self.assertEqual(self.results()[-1]["data"]["outcome"], "limit")

    def test_busy_model_is_tried_again(self):
        replies = [({"error": "busy"}, 503), ({"reply": "Hello."}, 200)]
        with patch.object(web, "cloud_chat", side_effect=replies), patch.object(agent.time, "sleep") as sleep:
            body = {"message": "hello", "model": self.model, "requestId": secrets.token_hex(16)}
            self.assertEqual(self.call("chat", body).json["reply"], "Hello.")
        sleep.assert_called_once()

    def test_complete_command_needs_no_model(self):
        self.assertIn("✓ Requested · Digger (2026)", self.ask("Add the movie Digger (2026)")["reply"])
        self.assertIn("already in Jellyfin", self.ask("Add the movie The Hunger Games (2012)")["reply"])
        self.assertEqual(len(self.added()), 1)
        self.ask("/add-movie newest hunger games", use("jellyfin.find_movie", title="hunger games"), "Which one?")

    def test_unverified_submission_is_reported(self):
        self.worker.broken = True
        answer = self.ask("add digger", use("jellyfin.add_movie", title="Digger", year="2026"), "Added!")
        self.assertIn("couldn't confirm the library received Digger (2026)", answer["reply"])
        self.assertNotIn("✓", answer["reply"])
        self.assertNotIn("Added", answer["reply"])

    def test_claim_without_a_tool_is_challenged(self):
        answer = self.ask(
            "add digger please", "I've added Digger.",
            use("jellyfin.add_movie", title="Digger", year="2026"), "Digger is on its way.")
        self.assertEqual(self.prompts[1]["agent"]["results"][0]["data"]["outcome"], "nothing_happened")
        self.assertIn("✓ Requested", answer["reply"])
        self.assertEqual(self.ask("Tell me a story", "I opened the door.")["reply"], "I opened the door.")
        self.select("cloud:oss")
        stubborn = self.ask("add digger please", "Digger has been added.", "It is on its way!")
        self.assertIn("nothing was changed", stubborn["reply"])

    def test_other_requests_do_not_support_a_claim(self):
        listed = use("jellyfin.my_requests")
        self.ask("get arrival", use("jellyfin.add_movie", title="Arrival", year="2016"), "Coming.")
        self.select("cloud:oss")
        self.assertIn("on its way", self.ask("look at arrival please", listed, "Arrival is on its way.")["reply"])
        answer = self.ask("add digger please", listed, "I've added Digger.", "I've added Digger.")
        self.assertIn("nothing was changed", answer["reply"])

    def test_repeating_a_lookup_ends_the_turn_and_the_claim_is_checked(self):
        look = use("jellyfin.find_movie", title="digger")
        for model in ("cloud:oss", "cloud:claude"):
            self.select(model)
            answer = self.ask("add digger please", look, look, look, "I've added Digger.")
            self.assertEqual(self.prompts[3]["agent"]["tools"], [])
            self.assertIn("nothing was changed", answer["reply"])
        self.assertEqual(self.added(), [])

    def test_other_models_are_reminded_to_read_the_app(self):
        self.select("cloud:oss")
        self.ask("what's on my calendar tomorrow", "Dinner at 7.", "I can't tell.")
        self.assertEqual(self.results()[0]["tool"], "check")
        self.ask("tell me a joke", "Knock knock.")

    def test_shows_books_and_progress(self):
        self.ask("get severance", use("jellyfin.add_show", title="Severance", year="2022"), "You have season 1.")
        self.assertEqual(self.results()[0]["data"]["seasons"], [1])
        self.ask("next season then", use("jellyfin.add_show", title="Severance", year="2022", season="2"), "Coming.")
        self.ask("get me emma by jane austen",
                 use("folio.add_book", title="Emma", author="Jane Austen", category="fiction"), "Coming.")
        self.ask("and dune", use("folio.add_book", title="Dune", author="Frank Herbert", category="fiction"), "Have it.")
        self.assertEqual(self.results()[0]["data"]["outcome"], "already_in_library")
        self.assertEqual(self.added(), [("show", {"title": "Severance", "season": 2}),
                                        ("book", {"title": "Emma", "author": "Jane Austen", "category": "fiction"})])
        self.ask("how are my downloads?", use("jellyfin.my_requests") + "\n" + use("folio.my_requests"), "Digger is 41%.")
        films, books = (r["data"]["requests"] for r in self.results())
        self.assertEqual([f["status"] for f in films], ["Downloading, 41% done.", "Ready to watch."])
        self.assertEqual(films[1]["language"], "English audio confirmed")
        self.assertEqual(books[0]["status"], "Waiting in line behind 2 other request(s).")

    def test_download_stages_are_described(self):
        for job, status in (
            ({"stage": "searching"}, "Looking for a good copy. The download has not started."),
            ({"stage": "downloading", "percent": 1}, "Downloading, 1% done."),
            ({"stage": "downloading", "percent": 97, "minutes": 1},
             "Downloading, 97% done. About 1 minute left, then a few more to prepare it."),
            ({"stage": "finalizing"},
             "Downloaded. Preparing the file and checking it for English. Usually ready within minutes."),
            ({"stage": "new"}, "In progress."),
        ):
            self.worker.job = job
            self.ask("is digger ready", use("jellyfin.my_requests"), "See above.")
            self.assertEqual(self.results()[0]["data"]["requests"][0]["status"], status)

    def test_favourites_come_from_the_households_ratings(self):
        def films(**arguments):
            self.ask("find films like the ones we rated highest", use("jellyfin.list_movies", **arguments), "Try Heat.")
            return self.results()[0]["data"]

        found = films(min_stars="4")
        self.assertEqual([(r["title"], r["ratings"], r["about"]) for r in found["items"]], [
            ("Her", {"den": 2, "attic": 4.5}, "A voice."), ("Arrival", {"den": 4}, "Visitors.")])
        self.assertEqual(found["also_in_library"], ["The Hunger Games", "Cats"])
        self.assertEqual((found["total"], found["rated_in_all"]), (2, 3))
        self.assertNotIn("also_in_library", films(min_stars="4", search="drama"))
        everything = films()["items"]
        self.assertEqual([r.get("ratings") for r in everything], [None, {"den": 4}, {"den": 2, "attic": 4.5}, {"den": 0.5}])
        self.assertFalse(any("about" in r for r in everything))
        for wrong in ("lots", "0", "9", "nan"):
            self.assertEqual(films(min_stars=wrong)["outcome"], "invalid")
        self.worker.extra = {"items": [], "total": 0}
        self.assertIn("Try one distinctive word", films(search="arival")["message"])
        # A missing plugin leaves the list usable and is never read as "nothing rated".
        self.worker.extra = {"ratings": "unavailable"}
        self.assertEqual(films(min_stars="4")["outcome"], "unavailable")
        self.assertEqual(films()["outcome"], "ok")

    def test_model_sees_every_app_and_only_authorized_tools(self):
        self.call("settings", {"service": "tv", "enabled": False})
        self.ask("what can you do?", "Lots.")
        context = self.prompts[0]["agent"]
        states = {row["app"]: row["state"] for row in context["apps"]}
        self.assertEqual(set(states), set(apps.LABELS.values()))
        self.assertEqual(states["Living room TV"], "off")
        names = {tool["tool"] for tool in context["tools"]}
        self.assertIn("jellyfin.add_movie", names)
        self.assertNotIn("tv.control", names)
        # Requests-only members never gain the owner's library records.
        self.assertNotIn("folio.reading_progress", names)
        with patch.dict(os.environ, BOP_LIBRARY_MEMBERS="beta", BOP_LIBRARY_REQUEST_ONLY=""):
            self.ask("add digger", use("jellyfin.add_movie", title="Digger", year="2026"), "I can't.")
        self.assertEqual(self.results()[0]["data"]["outcome"], "unavailable")
        self.assertEqual(self.added(), [])

    def test_unlinked_app_is_explained_to_the_model(self):
        self.env.home.login("beta")
        self.select("cloud:claude")
        self.ask("save a memo", "Memos isn't linked.")
        states = {row["app"]: row["state"] for row in self.prompts[0]["agent"]["apps"]}
        self.assertEqual(states["Memos"], "not linked")
        self.assertFalse(any(t["tool"].startswith("memos.") for t in self.prompts[0]["agent"]["tools"]))

    def test_personal_records_end_web_search_and_stay_out_of_history(self):
        self.ask("is digger out?", use("jellyfin.find_movie", title="digger"), "Yes.")
        self.assertEqual([p["agent"]["web"] for p in self.prompts], [True, True])
        self.ask("when is my trip?", use("bopthere.trips"), "PRIVATE date.")
        self.assertEqual([p["agent"]["web"] for p in self.prompts], [True, False])
        self.assertEqual(self.results()[0]["data"]["trips"][0]["title"], "Trip")
        self.ask("thanks", "Any time.")
        self.assertEqual(self.prompts[0]["prior_chat"], [
            {"user": "is digger out?", "reply": "Yes."},
            {"user": "when is my trip?", "reply": "[Answered from BopThere. Read it again if it matters now.]"}])
        # Another provider starts without this model's turns.
        self.select("cloud:codex")
        self.ask("hello", "Hi.")
        self.assertEqual(self.prompts[0]["prior_chat"], [])

    def test_connection_change_stops_the_turn(self):
        def disconnect(prompt):
            with closing(web.connect()) as db:
                db.execute("UPDATE users SET disabled='[\"bopthere\"]'")
                db.commit()
            feed = json.loads((test_home.base / "feed").read_text())
            feed["asof"] = 1
            return "PRIVATE date"

        original = connected.build_task

        def build(*args, **kwargs):
            task = original(*args, **kwargs)
            allow = task.authorize
            task.authorize = lambda tool: allow(tool) and not (
                tool.app == "bopthere" and len(self.prompts) > 1)
            return task

        with patch.object(connected, "build_task", side_effect=build):
            answer = self.ask("when is my trip?", use("bopthere.trips"), disconnect)
        self.assertNotIn("PRIVATE", answer["reply"])

    def test_tv(self):
        state = {"power": False, "app": ""}
        commands = []

        def tv(route, body):
            self.assertEqual(route, "tv")
            if body["action"] != "status":
                commands.append((body["action"], body["name"]))
                state["power"] = body["action"] != "off"
                state["app"] = body["name"] if body["action"] == "launch" else "Home"
            return dict(state), 200

        self.env.bridge.side_effect = tv
        answer = self.ask("put netflix on the tv", use("tv.control", action="open", app="Netflix"), "Done.")
        self.assertEqual(commands, [("on", "TV"), ("launch", "Netflix")])
        self.assertIn("✓ TV · Opened Netflix", answer["reply"])

    def test_training(self):
        saved = [{"id": "w1", "name": "Leg Day"}, {"id": "w2", "name": "Push Day"}]
        day = str(datetime.now(apps.ZONE).date() + timedelta(days=1))

        def shredly(owner, app, name, args):
            self.assertEqual((owner, app), ("alpha", "shredly"))
            return {"workouts": saved} if name == "get_user_context" else dict(args, saved=True)

        self.env.connector.side_effect = shredly
        answer = self.ask("put legs on tomorrow", use("shredly.schedule_workout", workout="leg", date=day), "Done.")
        self.assertIn("✓ Scheduled in Shredly · Leg Day", answer["reply"])
        self.assertEqual(answer["appRefs"], {"shredly": "w1"})
        self.ask("and a day", use("shredly.schedule_workout", workout="day", date=day), "Which?")
        self.assertEqual(self.results()[0]["data"]["saved_workouts"], ["Leg Day", "Push Day"])
        self.ask("yesterday", use("shredly.schedule_workout", workout="leg", date="2020-01-01"), "Pick a day.")
        self.assertEqual(self.results()[0]["data"]["outcome"], "invalid")

    def test_event_without_write_access_becomes_a_card(self):
        start = (datetime.now(apps.ZONE) + timedelta(days=2)).strftime("%Y-%m-%dT18:00")
        answer = self.ask("dinner with sam friday at 6",
                          use("calendar.add_event", title="Dinner with Sam", start=start, minutes=90), "Review it below.")
        self.assertEqual(answer["draft"]["title"], "Dinner with Sam")
        self.assertTrue(answer["plain"])

    def test_exact_words_and_flag_off_keep_the_rules_path(self):
        self.env.connector.side_effect = lambda owner, app, name, args: {"private": True, "name": "memos/a", "url": ""}
        self.ask("Save a memo: Add the movie Digger")
        self.assertEqual(self.env.connector.call_args.args[3], {"content": "Add the movie Digger"})
        with patch.dict(os.environ, BOPBOP_HOME_ACTIONS="0"):
            self.assertIn("Queued", self.ask("Add the movie Digger (2026)")["reply"])

    def test_model_failure(self):
        with patch.object(web, "cloud_chat", return_value=({"error": "Plan unavailable."}, 503)), patch.object(
            agent.time, "sleep"
        ):
            body = {"message": "hello", "model": self.model, "requestId": secrets.token_hex(16)}
            response = self.call("chat", body)
        self.assertEqual((response.status_code, response.json["error"]), (503, "Plan unavailable."))
        self.assertEqual(self.call("history").json["turns"], [])

    def test_photo_and_file_chat_are_unchanged(self):
        with patch.object(agent, "respond", side_effect=AssertionError):
            self.ask("/search current time in Oslo", "Noon.")
        self.assertNotIn("agent", self.prompts[0])


class Plumbing(unittest.TestCase):
    def test_claims(self):
        for text in ("I've added it.", "I'll add Digger to Jellyfin.", "Got it! I’m adding *Digger* to Jellyfin."):
            self.assertTrue(agent.CLAIM.search(text), text)
        for text in ("Digger has been queued.", "It's on its way!"):
            self.assertTrue(agent.STATUS.search(text), text)
        for text in ("Tell me which one and I'll get it.", "Want me to add it?", "It isn't linked."):
            self.assertFalse(agent.CLAIM.search(text) or agent.STATUS.search(text), text)

    def body(self, **changes):
        context = {"now": "Tuesday", "apps": [], "results": [], "web": False,
                   "tools": [{"tool": "jellyfin.find_movie", "about": "Find", "arguments": {"title": "words"}, "changes": False},
                             {"tool": "jellyfin.add_movie", "about": "Add", "arguments": {"title": "exact"}, "changes": True}]}
        return {"message": "add digger", "prior_chat": [], "agent": context | changes}

    def test_requests_are_read_out_of_prose(self):
        self.assertEqual(agent.calls('Sure!\n```\nBOPBOP_TOOL: {"tool":"a","arguments":{"b":"}"}}\n```'), [("a", {"b": "}"})])
        self.assertEqual(agent.calls("BOPBOP_TOOL {broken"), [])
        self.assertEqual(len(agent.calls("BOPBOP_TOOL {\"tool\":\"a\"}\n" * 9)), agent.CALLS)

    def test_long_lists_shrink_and_say_so(self):
        rows = [{"tool": "x", "arguments": {}, "data": {"outcome": "ok", "items": [{"title": "t" * 50}] * 300}}]
        agent.shorten(rows, 4000)
        self.assertLessEqual(len(json.dumps(rows)), 4000)
        self.assertTrue(rows[0]["data"]["partial"])

    def test_cloud_contract(self):
        cloud.validate("claude", {"model": "cloud:claude", "prompt": self.body()})
        for bad in (self.body(extra=1), self.body(web="yes"), self.body(tools=[{"tool": "x"}]),
                    self.body(results=[{"a": "x" * 31000}]), self.body() | {"apps": {}}):
            with self.assertRaises((ValueError, KeyError)):
                cloud.validate("claude", {"model": "cloud:claude", "prompt": bad})

    def test_only_a_web_step_gets_native_search(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace

        for web_step in (True, False):
            with tempfile.TemporaryDirectory() as home, patch.object(cloud.subprocess, "run") as run:
                run.return_value = SimpleNamespace(stdout=json.dumps({"type": "result", "result": use("a")}))
                reply = cloud.plan("claude", self.body(web=web_step), Path(home) / "login", Path(home))
                args = run.call_args.args[0]
            self.assertEqual("WebSearch" in args, web_step)
            self.assertIn("BOPBOP_TOOL", args[args.index("--system-prompt") + 1])
            self.assertEqual(reply, use("a"))

    def local(self, *replies, **changes):
        """Play the local engine. A number is an HTTP status."""
        queue, sent = list(replies), []

        def post(url, **kwargs):
            sent.append(kwargs["json"])
            reply = queue.pop(0)
            request = httpx.Request("POST", url)
            if isinstance(reply, int):
                return httpx.Response(reply, request=request)
            return httpx.Response(200, json={"message": reply, "done_reason": "stop"}, request=request)

        body = self.body(**changes) | {"name": "", "connected_summaries": {}}
        with patch.object(bridge.httpx, "post", side_effect=post):
            response = bridge.app.test_client().post("/chat", json={
                "model": next(iter(models.MODELS)), "prompt": json.dumps(body)})
        self.addCleanup(bridge.PLAIN.clear)
        self.addCleanup(bridge.DIRECT.clear)
        return response.json, sent

    def test_local_model_calls_tools_natively(self):
        call = {"function": {"name": "jellyfin__find_movie", "arguments": {"title": "digger"}}}
        reply, sent = self.local({"content": "", "tool_calls": [call]})
        self.assertEqual(agent.calls(reply["reply"]), [("jellyfin.find_movie", {"title": "digger"})])
        self.assertEqual(sent[0]["tools"][0]["function"]["parameters"]["required"], ["title"])
        results = [{"tool": "jellyfin.find_movie", "arguments": {"title": "digger"}, "data": {"found": []}},
                   {"tool": "check", "arguments": {}, "data": {"message": "Nothing happened."}}]
        self.assertIs(sent[0]["think"], True)
        reply, sent = self.local({"content": "Okay, let me see.</think>Not found."}, results=results)
        self.assertEqual(reply["reply"], "Not found.")
        self.assertEqual([m["role"] for m in sent[0]["messages"]], ["system", "user", "assistant", "tool", "user"])

    def test_local_model_without_native_tools_uses_constrained_json(self):
        output = {"mood": "searching", "answer": "", "actions": [
            {"tool": "jellyfin.find_movie", "arguments": {"title": "digger"}}]}
        reply, sent = self.local(400, 400, {"content": json.dumps(output)}, results=[
            {"tool": "check", "arguments": {}, "data": {"outcome": "nothing_happened", "message": "Call it."}}])
        self.assertEqual(agent.calls(reply["reply"]), [("jellyfin.find_movie", {"title": "digger"})])
        self.assertEqual([body.get("think") for body in sent], [True, False, False])
        actions = sent[2]["format"]["properties"]["actions"]
        self.assertEqual(actions["items"]["properties"]["tool"]["enum"], ["jellyfin.find_movie"])
        self.assertNotIn("add_movie", json.dumps(sent[2]["messages"]))
        self.assertIn("can't make changes", sent[2]["messages"][0]["content"])
        self.assertIn("jellyfin__add_movie", [t["function"]["name"] for t in sent[0]["tools"]])

    def test_router_model_calls_tools_natively(self):
        import tempfile
        from pathlib import Path

        posted, invented = {}, []

        def handle(request):
            if request.method == "GET":
                return httpx.Response(200, json={"data": [{
                    "model_id": model, "tag": "groq", "status": 0, "safety_retention": False}
                    for model in models.ROUTER.values()]})
            posted.clear()
            posted.update(json.loads(request.content))
            if invented and "tools" in posted:
                return httpx.Response(400, json={"error": {"code": "tool_use_failed"}})
            if invented:
                return httpx.Response(200, json={"choices": [{"message": {"content": "Memos isn't linked."}}]})
            call = {"id": "a", "type": "function",
                    "function": {"name": "jellyfin__find_movie", "arguments": '{"title":"digger"}'}}
            return httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [call]}}]})

        real = httpx.Client
        results = [{"tool": "jellyfin.find_movie", "arguments": {"title": "x"}, "data": {"found": []}}]
        with tempfile.TemporaryDirectory() as home, patch.object(
            cloud.httpx, "Client", side_effect=lambda **_: real(transport=httpx.MockTransport(handle))
        ):
            key = Path(home) / "key"
            key.write_text("k")
            reply = cloud.openrouter("cloud:oss", self.body(results=results), key)
        self.assertEqual(agent.calls(reply), [("jellyfin.find_movie", {"title": "digger"})])
        call, answer = posted["messages"][-2:]
        self.assertEqual(call["tool_calls"][0]["id"], answer["tool_call_id"])
        self.assertTrue(posted["provider"]["zdr"])
        invented.append(True)
        with tempfile.TemporaryDirectory() as home, patch.object(
            cloud.httpx, "Client", side_effect=lambda **_: real(transport=httpx.MockTransport(handle))
        ):
            key = Path(home) / "key"
            key.write_text("k")
            self.assertEqual(cloud.openrouter("cloud:llama", self.body(), key), "Memos isn't linked.")


if __name__ == "__main__":
    unittest.main()
