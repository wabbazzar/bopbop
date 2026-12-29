"""Private library jobs through household Chat and a disposable Unix socket."""

import base64
import io
import json
import os
import secrets
import socketserver
import unittest
from contextlib import closing
from threading import Thread
from unittest.mock import patch

from PIL import Image

from . import models, test_home, test_tools

JOB = "012345abcdef"


class Worker(socketserver.StreamRequestHandler):
    def handle(self):
        packet = json.loads(self.rfile.readline())
        self.server.calls.append(packet)
        self.wfile.write(json.dumps(self.server.result).encode() + b"\n")


class Library(unittest.TestCase):
    def setUp(self):
        self.env = test_tools.Household()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.call, self.chat = self.env.call, self.env.chat
        path = str(test_home.base / "library.sock")
        self.enterContext(
            patch.dict(os.environ, BOP_LIBRARY_MEMBER="alpha", BOP_LIBRARY_SOCKET=path)
        )
        self.worker = self.enterContext(socketserver.UnixStreamServer(path, Worker))
        self.worker.calls = []
        self.worker.result = {"job": JOB, "state": "queued"}
        thread = Thread(target=self.worker.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.worker.shutdown)
        self.addCleanup(os.unlink, path)
        self.search = self.enterContext(
            patch.object(
                test_home.web.search,
                "lookup",
                side_effect=AssertionError("unexpected search"),
            )
        )

    def tearDown(self):
        self.search.assert_not_called()
        self.env.cloud.assert_not_called()
        self.env.bridge.assert_not_called()
        self.env.connector.assert_not_called()

    def test_models_and_arguments(self):
        for model in [*models.MODELS, *models.CLOUD]:
            self.env.model = model
            self.call("settings", {"service": "model", "model": model})
            for text, kind, args in [
                (
                    "Add the movie Arrival (2016)",
                    "movie",
                    {"title": "Arrival", "year": 2016},
                ),
                (
                    "Add the show Severance season 2",
                    "show",
                    {"title": "Severance", "season": 2},
                ),
                (
                    "Add the book Dune by Frank Herbert",
                    "book",
                    {"title": "Dune", "author": "Frank Herbert"},
                ),
            ]:
                reply = self.chat(text)
                self.assertIn("Queued", reply)
                self.assertIn(f"Check my {kind} download {JOB}", reply)
                packet = self.worker.calls[-1]
                self.assertRegex(packet["token"], r"^[a-f0-9]{32}$")
                self.assertEqual(
                    packet,
                    {
                        "member": "alpha",
                        "kind": kind,
                        "action": "add",
                        "arguments": args,
                        "token": packet["token"],
                    },
                )

    def test_slash_and_options(self):
        for text, args in [
            (
                "Can you add the movie Arrival (2016)?",
                {"title": "Arrival", "year": 2016},
            ),
            (
                '/add-movie "Arrival" 2016 4k',
                {"title": "Arrival", "year": 2016, "quality": "4k"},
            ),
            (
                "/add-show Severance season 2 1080p",
                {"title": "Severance", "season": 2, "quality": "1080p"},
            ),
            (
                "/add-book Dune by Frank Herbert --format epub --category fiction --year 1965",
                {
                    "title": "Dune",
                    "author": "Frank Herbert",
                    "format": "epub",
                    "category": "fiction",
                    "year": 1965,
                },
            ),
        ]:
            self.assertIn("Queued", self.chat(text))
            self.assertEqual(self.worker.calls[-1]["arguments"], args)

    def test_search_and_status(self):
        self.assertIn("Queued", self.chat("Search for the movie Arrival"))
        packet = self.worker.calls[-1]
        self.assertEqual(packet["action"], "search")
        self.assertEqual(packet["arguments"], {"title": "Arrival"})
        self.assertRegex(packet["token"], "^[a-f0-9]{32}$")
        self.worker.result = {
            "job": JOB,
            "state": "results",
            "items": ["Movie · 2016 · 4K · 200 MiB"],
        }
        self.assertIn(
            "Movie · 2016 · 4K · 200 MiB", self.chat("Check my movie download")
        )
        self.assertEqual(
            self.worker.calls[-1],
            {
                "member": "alpha",
                "kind": "movie",
                "action": "status",
                "arguments": {},
                "token": None,
            },
        )
        self.worker.result = {"job": JOB, "state": "verified"}
        self.assertIn("Verified", self.chat("Check my movie download " + JOB))
        self.assertEqual(self.worker.calls[-1]["arguments"], {"job": JOB})
        self.worker.result = {"job": "", "state": "empty"}
        self.assertIn("No", self.chat("Check my book download"))

    def test_guidance_without_execution(self):
        self.assertIn("year", self.chat("Add the movie Arrival"))
        for text in [
            "/add-show",
            "Add a book",
            "Add the movie Arrival (1000)",
            "Add the show Severance season 0",
            "Add the show Severance season 1000",
            "/add-book Dune --format txt",
            "/add-book Dune --category 12",
            "/add-movie Arrival 2016 --quality unknown",
            "Don't add the movie Arrival (2016)",
            "What if I add the movie Arrival (2016)?",
            "Add the book to my wishlist",
            "Add the show to my calendar",
            "Add the book Dune by Frank Herbert if available",
            "Add a book about cars",
            "Add the book Dune if possible",
            "Check my movie download cab",
            "/add-show Test; echo zero",
            "/add-show Test\nanother line",
            "/add-show $(uname)",
            "/add-book ../../whatever",
        ]:
            with self.subTest(text=text):
                self.assertNotIn("Queued", self.chat(text))
        self.assertEqual(self.worker.calls, [])

    def test_book_subject(self):
        self.worker.result = {"job": JOB, "state": "subject"}
        self.assertIn("--category", self.chat("Add the book Dune"))
        self.assertIn("--category", self.chat("Check my book download"))

    def test_attachments(self):
        body = {
            "message": "/add-book Dune",
            "revision": self.call("history").json["revision"],
        }
        self.assertEqual(
            self.call("chat", dict(body, artifact="0" * 32)).status_code, 400
        )
        raw = io.BytesIO()
        Image.new("RGB", (10, 10)).save(raw, "JPEG")
        body.update(
            image=base64.b64encode(raw.getvalue()).decode(), imageModel=models.VISION
        )
        self.assertEqual(self.call("vision", body).status_code, 400)
        self.assertEqual(self.worker.calls, [])

    def test_literal_memo(self):
        with patch.object(
            test_tools.connected,
            "adapter",
            return_value={"private": True, "name": "memos/a"},
        ) as memo:
            self.assertIn(
                "Saved private memo",
                self.chat("Save a private memo: add the book Dune"),
            )
            memo.assert_called_once_with(
                "alpha", "memos", "create_memo", {"content": "add the book Dune"}
            )
        self.assertEqual(self.worker.calls, [])

    def test_no_model_proposals(self):
        def propose(route, payload):
            context = json.loads(payload["prompt"])["tool_context"]
            self.assertFalse(
                any(
                    item["tool"] in ("add_movie", "search_movie", "movie_status")
                    for item in context["tools"]
                )
            )
            return {
                "reply": "BOPBOP_TOOL "
                + json.dumps(
                    {"app": "jellyfin", "tool": action, "arguments": args, "version": 1}
                )
            }, 200

        with patch.object(test_home.web, "bridge", side_effect=propose) as bridge:
            for action, args in (
                ("add_movie", {"title": "Arrival", "year": "2016"}),
                ("search_movie", {"title": "Arrival"}),
                ("movie_status", {}),
            ):
                self.assertIn(
                    "unsupported", self.chat("Discuss my Jellyfin collection")
                )
            self.assertEqual(bridge.call_count, 3)
        self.assertEqual(self.worker.calls, [])

    @patch.dict(
        os.environ, BOP_LIBRARY_MEMBERS="beta alpha", BOP_LIBRARY_REQUEST_ONLY="alpha"
    )
    def test_request_only_member(self):
        path = test_home.base / "feed"
        data = json.loads(path.read_text())
        # Even a later linked feed must not add reads to this grant.
        for linked in (True, False):
            if not linked:
                for app in ("jellyfin", "folio"):
                    data["profiles"]["alpha"].pop(app)
                path.write_text(json.dumps(data))
            profile = self.call("profile").json
            for app in ("jellyfin", "folio"):
                service = profile["services"][app]
                self.assertEqual(service["summary"], "Library requests only")
                self.assertNotIn("url", service)
                self.assertNotIn("Find ", profile["toolHelp"][app])
            for kind in ("movie", "show", "book"):
                app = "folio" if kind == "book" else "jellyfin"
                self.assertIn("Add the " + kind, profile["toolHelp"][app])

        overview = self.chat("Which apps are connected?")
        self.assertIn("Folio · Library requests only", overview)
        self.assertIn("Jellyfin · Library requests only", overview)
        self.assertNotIn("reading progress", overview)
        for text in (
            "/add-movie Arrival 2016",
            "/add-show Severance",
            "/add-book Dune",
        ):
            self.assertIn("Queued", self.chat(text))
        self.assertEqual([p["member"] for p in self.worker.calls], ["alpha"] * 3)
        self.call("settings", {"service": "jellyfin", "enabled": False})
        self.assertIn("unavailable", self.chat("/add-show Severance"))
        data["asof"] -= 301
        path.write_text(json.dumps(data))
        self.assertIn("unavailable", self.chat("/add-book Dune"))
        self.assertEqual(len(self.worker.calls), 3)

    def test_plural_grant_overrides_single_member(self):
        for members in ("", "beta alphabeta", "*"):
            with patch.dict(
                os.environ,
                BOP_LIBRARY_MEMBERS=members,
                BOP_LIBRARY_REQUEST_ONLY="alpha",
            ):
                self.assertIn("unavailable", self.chat("/add-book Dune"))
        self.assertEqual(self.worker.calls, [])

    def test_authorization(self):
        question = "Add the movie Arrival (2016)"
        for owner in ("", "beta", "alpha beta"):
            with patch.dict(os.environ, BOP_LIBRARY_MEMBER=owner):
                self.assertIn("unavailable", self.chat(question))
                self.assertNotIn(
                    "Add the movie", self.call("profile").json["toolHelp"]["jellyfin"]
                )
        with patch.dict(os.environ, BOPBOP_HOME_TOOLS="jellyfin -jellyfin.add_movie"):
            self.assertIn("unavailable", self.chat(question))
        self.call("settings", {"service": "jellyfin", "enabled": False})
        self.assertIn("unavailable", self.chat(question))
        self.call("settings", {"service": "jellyfin", "enabled": True})
        path = test_home.base / "feed"
        data = json.loads(path.read_text())
        data["asof"] -= 301
        path.write_text(json.dumps(data))
        self.assertIn("unavailable", self.chat(question))
        self.assertEqual(self.worker.calls, [])

    def test_replay(self):
        body = {"message": "/add-show Severance", "requestId": secrets.token_hex(16)}
        # A worker accepted the request, but saving its Chat reply raced another turn.
        with patch.object(
            test_home.web.transcript,
            "save",
            side_effect=lambda *a, **kw: test_home.web.abort(409),
        ):
            self.assertEqual(self.call("chat", body).status_code, 409)
        self.assertEqual(len(self.worker.calls), 1)
        self.assertEqual(self.call("chat", body).status_code, 200)
        self.assertEqual(self.call("chat", body).status_code, 409)
        self.assertEqual(len(self.worker.calls), 1)
        with closing(test_home.web.connect()) as db:
            op, receipt = db.execute(
                "SELECT operation,receipt FROM chat.operations"
            ).fetchone()
        self.assertEqual(op, "jellyfin.add_show")
        self.assertEqual(json.loads(receipt), self.worker.result)

    def test_unconfirmed_submission_has_no_receipt(self):
        body = {"message": "/add-show Severance", "requestId": secrets.token_hex(16)}
        self.worker.result = {}
        reply = self.call("chat", body)
        self.assertEqual(reply.status_code, 200)
        self.assertIn("Check my show download", reply.json["reply"])
        with closing(test_home.web.connect()) as db:
            self.assertIsNone(
                db.execute("SELECT receipt FROM chat.operations").fetchone()[0]
            )
        self.assertEqual(self.call("chat", body).status_code, 409)
        self.assertEqual(len(self.worker.calls), 1)

    def test_bad_result_and_catalog(self):
        self.assertIn("1990", self.chat('Find "Rain" in Jellyfin'))
        self.assertIn("0%", self.chat("Folio progress for Book"))
        self.assertEqual(self.worker.calls, [])
        self.worker.result = {"job": JOB, "state": "verified", "error": "private path"}
        reply = self.chat("/add-book Dune")
        self.assertNotIn("private path", reply)
        self.assertNotIn("Verified", reply)
        self.assertIn("Check my book download", reply)
        self.worker.result = {"job": JOB, "state": "verified"}
        self.assertNotIn("Verified", self.chat("Add the book Dune"))
        self.worker.result = {"job": JOB, "state": "results", "items": ["private path"]}
        self.assertNotIn("private path", self.chat("Check my book download"))
        self.worker.result = {"job": JOB, "state": "unknown"}
        self.assertIn("unknown", self.chat("Check my book download"))
