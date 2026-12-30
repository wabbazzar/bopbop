"""Topic changes and references using synthetic Chat turns only."""

import json
import os
import unittest
from unittest.mock import patch

from . import apps, test_tools


class AppContext(unittest.TestCase):
    setUp = test_tools.Household.setUp

    def ask(self, text):
        test_tools.web.limits.clear()
        response = self.call("chat", {"message": text, "model": self.model})
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json

    def test_topic_change_for_every_app(self):
        profile = dict(disabled=[], services={
            k: dict(summary=k + " data", state="connected") for k in apps.LABELS
        })
        for key in apps.LABELS:
            turn = dict(scope="apps", user="Check " + key, appRefs={key: ""})
            for question in ("How many planets orbit the Sun?", "Show me how to tie my shoes",
                             "What about the weather?", "When was the moon landing?",
                             "Tell me more about rainbows", "What time is it in Tokyo?",
                             "What can you do about hiccups?", "Use 2 cups of water",
                             "Put it in the documents folder"):
                with self.subTest(key=key, question=question):
                    self.assertIsNone(apps.resolve(question, profile, [], {}, recent=[turn]))
            with self.subTest(key=key):
                self.assertIsNone(apps.resolve("Why do leaves change color?", profile, [], {},
                                               {"apps": [key]}))
                self.assertEqual(apps.named_apps("explain https://example.org/" + key), set())
                self.assertEqual(apps.named_apps(key + "@example.org"), set())
                self.assertIn(key, apps.resolve("Tell me more", profile, [], {},
                                                 recent=[turn])["appRefs"])

    def test_addresses_and_generic_terms_do_not_invoke_apps(self):
        self.bridge.side_effect = lambda *_: ({"reply": "General answer"}, 200)
        aliases = {"shredly": {"name": "Fitness", "members": ["alpha"],
                               "model": "Test model", "route": "app-zdr"}}
        with patch.dict(os.environ, BOPBOP_HOME_AGENTS=json.dumps(aliases)):
            for question in ("What does fitness.example.org mean?", "Ask fitness@example.org about DNS",
                             "Is my Wi-Fi signal working?", "Is signal.example.org online?",
                             "Why is the deck on quizly.example.org slow?",
                             "Are photos on immich.example.org private?",
                             "Explain https://example.org/calendar?item=stirberry",
                             "What is naughtybot.example.org?", "How many days in a calendar year?",
                             "How many pages are on gmail.example.org?"):
                with self.subTest(question=question):
                    self.assertEqual(self.ask(question)["reply"], "General answer")
        self.connector.assert_not_called()

    def test_older_recipe_does_not_override_current_topic(self):
        recent = [dict(scope="apps", user="Check Quizly", appRefs={"quizly": ""}),
                  dict(scope="apps", user="My recipe", appRefs={"stirberry": "one"})]
        with patch.object(apps, "recent_turns", return_value=recent):
            self.assertEqual(self.ask("Tell me more")["appRefs"], {"quizly": ""})
        self.bridge.assert_not_called()
        self.connector.assert_not_called()

    def test_cloud_retry_is_bounded(self):
        self.model = "cloud:claude"
        self.call("settings", {"service": "model", "model": self.model})
        self.cloud.side_effect = lambda *_: ({"reply": 'BOPBOP_LOOKUP {"apps":["signal"]}'}, 200)
        result = self.ask("When was the moon landing?")
        self.assertNotIn("appRefs", result)
        self.assertNotIn("LOOKUP", result["reply"])
        self.assertEqual(self.cloud.call_count, 2)
        self.assertNotIn("apps", json.loads(self.cloud.call_args.args[1]))
        self.bridge.assert_not_called()

    def test_wrong_suggestion_cannot_reopen_an_app(self):
        for tools in ("quizly shredly", ""):
            with patch.dict(os.environ, BOPBOP_HOME_TOOLS=tools):
                self.assertIn("quizly", self.ask("Quizly due by deck")["appRefs"])
                self.bridge.side_effect = [
                    ({"reply": 'BOPBOP_LOOKUP {"apps":["quizly","shredly"]}'}, 200),
                    ({"reply": "Eight."}, 200),
                ]
                result = self.ask("How many planets orbit the Sun?")
                self.assertEqual(result["reply"], "Eight.")
                self.assertNotIn("appRefs", result)
                for call in self.bridge.call_args_list[-2:]:
                    prompt = json.loads(call.args[1]["prompt"])
                    self.assertFalse(prompt.get("connected_summaries"))
                    self.assertNotIn("tool_context", prompt)
                self.assertNotIn("apps", prompt)
        self.connector.assert_not_called()
