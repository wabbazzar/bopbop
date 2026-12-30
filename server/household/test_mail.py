"""Mail and app routing through household Chat with disposable member data."""

import json
import os
import unittest
from unittest.mock import patch

from . import models, test_tools


class Mail(unittest.TestCase):
    setUp = test_tools.Household.setUp

    def ask(self, text):
        test_tools.web.limits.clear()
        response = self.call("chat", {"message": text, "model": self.model})
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json

    def test_domain_and_followup(self):
        def answer(_, payload):
            if "tool_context" in json.loads(payload["prompt"]):
                return {"reply": "I can't read email through Quizly."}, 200
            return {"reply": "These are automated reports."}, 200

        self.bridge.side_effect = answer
        first = self.ask("Why do I keep getting DMARC reports for quizly.example in my email?")
        self.assertNotIn("appRefs", first)
        self.assertEqual(first["reply"], "These are automated reports.")
        self.assertFalse(json.loads(self.bridge.call_args.args[1]["prompt"]).get("connected_summaries"))
        with patch.object(test_tools.web, "google_request", return_value={
            "linked": True, "binding": "server-only", "filters": False
        }):
            result = self.ask("yes please create a filter to automatically route them to a reports folder")
        self.assertEqual(result["draft"]["kind"], "filter")
        self.assertEqual(result["draft"]["label"], "Reports")
        self.assertEqual(result["draft"]["subject"], "")
        self.assertEqual(result["draft"]["sender"], "")
        self.assertFalse(result["draft"]["archive"])
        self.assertNotIn("binding", result["draft"])
        self.assertIn("Enable Gmail filters", result["reply"])
        self.assertEqual(self.bridge.call_count, 1)

    def test_unrelated_lookup_and_stale_reference(self):
        self.bridge.side_effect = lambda *_: ({"reply": 'BOPBOP_LOOKUP {"apps":["quizly"]}'}, 200)
        for tools in ("quizly gmail", ""):
            with patch.dict(os.environ, BOPBOP_HOME_TOOLS=tools):
                self.assertIn("quizly", self.ask("Quizly due by deck")["appRefs"])
                for question in ("Show me my DMARC emails", "Why am I getting DMARC reports?",
                                 "Read the email from reports@quizly.example"):
                    result = self.ask(question)
                    self.assertNotIn("appRefs", result)
                    self.assertNotIn("Quizly", result["reply"])
                    self.assertNotIn("draft", result)
                self.assertIn("0 unread", self.ask("Gmail unread count")["reply"])

    def test_mail_filter_all_models(self):
        with patch.object(test_tools.web, "google_request", return_value={
            "linked": True, "binding": "server-only", "filters": True
        }):
            for self.model in [*models.MODELS, *models.CLOUD]:
                self.call("settings", {"service": "model", "model": self.model})
                result = self.ask('Create a Gmail filter from sender@quizly.example with subject "Report domain" '
                                  'and apply label "Domain reports" and skip the inbox')
                draft = result["draft"]
                self.assertEqual(draft["sender"], "sender@quizly.example")
                self.assertEqual(draft["subject"], "Report domain")
                self.assertEqual(draft["label"], "Domain reports")
                self.assertTrue(draft["archive"])
                self.assertNotIn("appRefs", result)
                self.assertNotIn("draft", self.ask("Create a Gmail filter to forward my mail"))
        self.bridge.assert_not_called()
        self.cloud.assert_not_called()

    def test_unlinked_and_unrelated_requests(self):
        with patch.object(test_tools.web, "google_request", return_value={"linked": False}):
            result = self.ask("Create a Gmail filter")
            self.assertNotIn("draft", result)
            self.assertIn("Connect Google", result["reply"])
        self.bridge.side_effect = lambda *_: ({"reply": "ordinary answer"}, 200)
        for text in ("What is DMARC?", "How do I create a Gmail filter?",
                     "Create a filter for photos", "Write a Python email parser"):
            self.assertEqual(self.ask(text)["reply"], "ordinary answer")

    def test_followup_stops_at_a_new_thread(self):
        self.bridge.side_effect = lambda *_: ({"reply": "ordinary answer"}, 200)
        mail = self.ask("Explain DMARC reports from quizly.example")
        self.assertEqual(self.call("history", {
            "action": "new", "revision": mail["revision"]
        }).status_code, 200)
        other = self.ask("Create a filter to move them to a folder")
        self.assertNotIn("draft", other)
        self.assertEqual(other["reply"], "ordinary answer")

    def test_never_copy_conditions_from_history(self):
        self.bridge.side_effect = lambda *_: (
            {"reply": 'Try a filter from other@example.org with subject "News".'}, 200
        )
        self.ask("Why do I get DMARC reports from sender@example.org?")
        with patch.object(test_tools.web, "google_request", return_value={
            "linked": True, "binding": "member", "filters": True
        }):
            draft = self.ask("Please automatically archive them in a reports folder")["draft"]
            self.assertEqual((draft["sender"], draft["subject"]), ("", ""))
            self.assertTrue(draft["archive"])
            quoted = self.ask('Create a filter from archive@example.org with subject "Archive"')["draft"]
            self.assertFalse(quoted["archive"])
            self.assertEqual(quoted["subject"], "Archive")
            self.assertIn("filter", self.ask("What can you do with Gmail?")["reply"])
            self.assertNotIn("appRefs", self.ask("Read the email from Quizly"))
