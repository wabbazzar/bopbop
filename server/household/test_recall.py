"""Explicit app receipt recall through household Chat with disposable records."""

import json
import time
import unittest
from contextlib import closing

from . import recall, test_tools


class Recall(unittest.TestCase):
    memo = "What did I last save in Memos?"
    note = "What was the last note I saved in Stirberry?"

    def setUp(self):
        self.env = test_tools.Household()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.chat, self.call = self.env.chat, self.env.call
        self.feed = test_tools.fixture.base / "feed"
        self.data = json.loads(self.feed.read_text())
        self.data["bindings"] = {
            owner: {"memos": "sample-owner", "stirberry": "sample-cookbook"}
            for owner in ("alpha", "beta")
        }
        self.data["profiles"]["beta"]["memos"] = "memo count"
        self.feed.write_text(json.dumps(self.data))

    def reset(self, action="new"):
        self.assertEqual(
            self.call(
                "history",
                {"action": action, "revision": self.call("history").json["revision"]},
            ).status_code,
            200,
        )

    def save_memo(self):
        self.env.connector.side_effect = [{"private": True, "name": "memos/test"}]
        self.assertIn(
            "Saved private memo", self.chat("Save a private memo: first version")
        )
        self.env.connector.reset_mock()
        self.env.connector.side_effect = AssertionError("unexpected connector")

    def test_new_chat_model_and_clarification(self):
        self.save_memo()
        self.reset()
        self.env.model = "cloud:codex"
        self.call("settings", {"service": "model", "model": self.env.model})
        self.assertIn("Which save", self.chat("What did I last save?"))
        self.env.connector.side_effect = [{"text": "edited version", "partial": False}]
        self.assertIn("edited version", self.chat("Memos"))
        self.env.connector.assert_called_once_with(
            "alpha", "memos", "get_memo", {"memo_uid": "test"}
        )
        self.env.bridge.assert_not_called()
        self.env.cloud.assert_not_called()
        with closing(test_tools.web.connect()) as db:
            saved = db.execute("SELECT receipt FROM chat.operations").fetchone()[0]
            self.assertNotIn("first version", saved)
            self.assertNotIn("edited version", saved)
            self.assertNotIn("sample-owner", saved)
        self.assertNotIn("_scope", self.call("history").text)
        self.assertNotIn("sample-owner", self.call("profile").text)

    def test_relink_disable_and_delete(self):
        self.save_memo()
        self.data["bindings"]["alpha"]["memos"] = "new-account"
        self.feed.write_text(json.dumps(self.data))
        self.assertIn("connection changed", self.chat(self.memo))
        self.data["bindings"]["alpha"]["memos"] = "sample-owner"
        self.feed.write_text(json.dumps(self.data))
        for flag in (False, True):
            self.assertEqual(
                self.call(
                    "settings", {"service": "memos", "enabled": flag}
                ).status_code,
                200,
            )
            self.assertIn(
                "unavailable" if not flag else "original connection",
                self.chat(self.memo),
            )
        self.reset("delete")
        self.assertIn("no verified", self.chat(self.memo))
        self.env.connector.assert_not_called()

    def test_unknown_expired_and_other_member(self):
        self.save_memo()
        self.env.connector.side_effect = TimeoutError()
        self.assertIn("verify", self.chat("Save a private memo: unknown"))
        self.env.connector.reset_mock()
        self.assertIn("couldn't verify the latest save", self.chat(self.memo))
        with closing(test_tools.web.connect()) as db:
            db.execute(
                "UPDATE chat.operations SET stamp=?", (int(time.time()) - 36 * 86400,)
            )
            db.commit()
        self.assertIn("no verified", self.chat(self.memo))
        self.save_memo()
        self.env.home.login("beta")
        self.assertIn("no verified", self.chat(self.memo))
        self.env.connector.assert_not_called()

    def test_stirberry_note_and_combined_current_reads(self):
        self.assertFalse(recall.matches("what was the last note?", {}))
        self.assertFalse(recall.matches("read my latest memo", {}))
        self.save_memo()
        catalog = {
            "app": "stirberry",
            "version": 1,
            "tools": [
                {
                    "name": "stirberry_" + name,
                    "effect": effect,
                    "fields": fields,
                    "help": "Cookbook",
                }
                for name, effect, fields in [
                    ("find_recipes", "read", {"query": 160}),
                    (
                        "get_recipe",
                        "read",
                        {"id": 160, "section": ["steps", "summary"]},
                    ),
                    ("list_notes", "read", {"id": 160}),
                    (
                        "append_note",
                        "append",
                        {"id": 160, "text": 1000, "revision": 16},
                    ),
                ]
            ],
        }
        items = [
            {"id": "other", "text": "unrelated"},
            {"id": "n1", "text": "current advice"},
        ]
        dish = {"id": "r1", "title": "Garden squash", "revision": 1}

        def app(route, arg):
            self.assertEqual(route, "cookbook")
            if "catalog" in arg:
                return catalog, 200
            if "query" in arg:
                return {"items": [dish]}, 200
            if "token" in arg:
                return {"id": "r1", "note_id": "n1", "disposition": "created"}, 200
            return {**dish, "items": items, "steps": ["Mix"]}, 200

        self.env.bridge.side_effect = app
        self.assertIn("Mix", self.chat("Show my Stirberry recipe for garden squash"))
        self.assertIn("Saved in Stirberry", self.chat("Add a note: old advice"))
        self.assertIn(
            "Nothing saved", self.chat("Draft a note for Stirberry: never saved")
        )
        self.reset()
        result = self.chat(self.note)
        self.assertIn("current advice", result)
        self.assertNotIn("unrelated", result)
        self.assertNotIn("never saved", result)
        self.env.connector.side_effect = [{"text": "current memo", "partial": False}]
        result = self.chat("What did I last save in Memos and Stirberry?")
        self.assertIn("current advice", result)
        self.assertIn("current memo", result)
        self.env.connector.assert_called_once_with(
            "alpha", "memos", "get_memo", {"memo_uid": "test"}
        )
        self.data["bindings"]["alpha"]["stirberry"] = "replacement"
        self.feed.write_text(json.dumps(self.data))
        self.assertIn("connection changed", self.chat("What did we change last time?"))
        self.data["bindings"]["alpha"]["stirberry"] = "sample-cookbook"
        self.feed.write_text(json.dumps(self.data))
        items.pop()
        self.assertIn("no longer", self.chat(self.note))
        self.assertEqual(
            sum("token" in c.args[1] for c in self.env.bridge.call_args_list), 1
        )
