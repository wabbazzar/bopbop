"""Direct household memo reads against a disposable MCP boundary."""

import os
import unittest
from unittest.mock import patch

from . import connector, models, test_tools


class MemoQueries(unittest.TestCase):
    def setUp(self):
        self.env = test_tools.Household()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.config = {
            "alpha": {"memos": {"creator": "7", "allow": ["search_memos", "get_memo"]}}
        }
        self.env.connector.side_effect = lambda owner, app, op, args: connector.execute(
            self.config, {"member": owner, "app": app, "tool": op, "arguments": args}
        )
        self.invoke = self.enterContext(patch.object(connector, "invoke"))
        self.chat, self.call = self.env.chat, self.env.call
        self.old = {
            "name": "memos/old",
            "creator": "users/7",
            "content": "Garden plans",
            "pinned": True,
            "createTime": "2026-05-01T12:00:00Z",
            "attachments": ["secret"],
        }
        self.new = dict(
            self.old,
            name="memos/new",
            content="New entry",
            pinned=False,
            createTime="2026-05-02T12:00:00Z",
        )
        self.other = dict(self.old, creator="users/8", content="private")
        self.invoke.return_value = {"memos": [self.old, self.other, self.new]}

    def test_views(self):
        for model in [*models.MODELS, *models.CLOUD]:
            self.env.model = model
            self.call("settings", {"service": "model", "model": model})
            result = self.chat("Show my latest memos")
            self.assertIn("1. New entry", result)
            self.assertIn("2. Garden plans", result)
            for hidden in ["private", "secret", "memos/old"]:
                self.assertNotIn(hidden, result)
            self.invoke.assert_called_with(
                self.config["alpha"]["memos"],
                "search_memos",
                {"creator_id": 7, "limit": 25},
            )
            self.assertIn("New entry", self.chat("What is my last memo?"))
            self.assertNotIn("Garden plans", self.chat("Read my latest memo"))
            self.assertEqual("Garden plans", self.chat("Show my pinned memos"))
        self.env.cloud.assert_not_called()
        self.env.bridge.assert_not_called()

    def test_tag_search_then_number(self):
        self.invoke.return_value = {
            "memos": [self.old, self.other, self.new],
            "nextPageToken": "next",
        }
        for q in ["Find my memos tagged garden", "Show my memos tagged #garden?"]:
            result = self.chat(q)
            self.assertIn("2. New entry", result)
            self.assertNotIn("private", result)
            self.assertIn("More matches", result)
            self.invoke.assert_called_with(
                self.config["alpha"]["memos"],
                "search_memos",
                {"creator_id": 7, "tag": "garden", "limit": 5},
            )
        self.invoke.return_value = self.new
        self.assertEqual("Memos · New entry", self.chat("Read memo 2"))
        self.invoke.assert_called_with(
            self.config["alpha"]["memos"], "get_memo", {"memo_uid": "new"}
        )

    def test_partial_and_disabled(self):
        self.invoke.return_value = {
            "memos": [self.new, self.other],
            "nextPageToken": "next",
        }
        result = self.chat("Show my pinned memos")
        self.assertIn("Partial", result)
        self.assertNotIn("private", result)
        self.invoke.reset_mock()
        for text in [
            "Find my memos tagged",
            "Find my memos tagged #",
            "Find my memos tagged garden or travel",
        ]:
            self.assertIn("one tag", self.chat(text))
        with patch.dict(os.environ, BOPBOP_HOME_TOOLS="memos -memos.search_memos"):
            self.assertIn("isn't connected", self.chat("Show my latest memos"))
        self.call("settings", {"service": "memos", "enabled": False})
        self.assertIn("unavailable", self.chat("Find my memos tagged garden"))
        self.invoke.assert_not_called()

    def test_invalid_scopes(self):
        packet = {"member": "alpha", "app": "memos", "tool": "search_memos"}
        for args in [
            {},
            {"tag": ""},
            {"tag": "a b"},
            {"view": "all"},
            {"view": "latest", "creator_id": "8"},
            {"query": " "},
            {"tag": "blue", "query": "sun"},
        ]:
            with self.assertRaises(ValueError):
                connector.execute(self.config, dict(packet, arguments=args))
        for owner in ["", 0, True, "7 or 8", "8.2"]:
            self.config["alpha"]["memos"]["creator"] = owner
            with self.assertRaises(ValueError):
                connector.execute(
                    self.config, dict(packet, arguments={"view": "latest"})
                )
        self.invoke.assert_not_called()
