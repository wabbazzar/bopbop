"""Quizly's study day and review counts through the household Chat route."""

import json
import os
import unittest
from unittest.mock import patch

from . import models, snapshot, test_home, test_tools


def activity():
    return {
        "streakDays": 2,
        "reviewedYesterday": 3,
        "week": [
            {"key": f"2026-05-{day:02}", "studied": day in (1, 5, 6)}
            for day in range(1, 8)
        ],
    }


class Study(unittest.TestCase):
    def setUp(self):
        self.env = test_tools.Household()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.chat = self.env.chat
        self.path = test_home.base / "feed"

    def publish(self, report):
        feed = json.loads(self.path.read_text())
        feed["details"]["alpha"]["quizly_activity"] = report
        self.path.write_text(json.dumps(feed))

    def test_study_activity(self):
        self.publish(activity())
        for model in [*models.MODELS, *models.CLOUD]:
            self.env.model = model
            self.env.call("settings", {"service": "model", "model": model})
            self.assertIn("2 study days", self.chat("What's my Quizly streak?"))
            reply = self.chat("How many cards did I review yesterday on Quizly?")
            self.assertIn("Yesterday (2026-05-06) · 3 reviews", reply)
            answer = self.chat("Which days did I study on Quizly in the last 7 days?")
            self.assertIn("2026-05-01, 2026-05-05, 2026-05-06", answer)
            self.assertIn("3 of 7 study days through 2026-05-07", answer)
            self.assertIn("3 due", self.chat("Quizly due by deck"))
        self.env.cloud.assert_not_called()
        self.env.bridge.assert_not_called()

    def test_disabled_or_missing(self):
        question = "Did I study yesterday in Quizly?"
        self.assertIn("unavailable", self.chat(question))
        self.assertNotIn("streak", self.env.call("profile").json["toolHelp"]["quizly"])
        self.publish(activity())
        self.assertIn("streak", self.env.call("profile").json["toolHelp"]["quizly"])
        with patch.dict(os.environ, BOPBOP_HOME_TOOLS="quizly -quizly.activity"):
            self.assertIn("unavailable", self.chat(question))
        self.env.call("settings", {"service": "quizly", "enabled": False})
        self.assertIn("unavailable", self.chat(question))
        self.env.cloud.assert_not_called()
        self.env.bridge.assert_not_called()

    def test_empty_and_incomplete(self):
        report = activity()
        report.update(streakDays=0, reviewedYesterday=0)
        for day in report["week"]:
            day["studied"] = False
        self.publish(report)
        self.assertIn("0 reviews", self.chat("Quizly reviews yesterday"))
        self.assertIn("0 study days", self.chat("How long is my study streak?"))
        report["week"].pop()
        self.publish(report)
        self.assertIn("verified result", self.chat("Quizly streak"))

    def test_only_detailed_members_get_activity(self):
        config = {
            "sources": {"quizly": "db", "quizly_server": "server"},
            "profiles": {"alpha": {"quizly": "a"}, "beta": {"quizly": "b"}},
            "details": {"alpha": ["quizly"]},
        }
        payload = {
            "decks": [], "active": 0, "ready": 0, "due": 0, "fresh": 0,
            "activity": activity(),
        }
        with patch.object(snapshot.subprocess, "run") as worker:
            worker.return_value.stdout = json.dumps(payload)
            snapshot.export(config, self.path)
        feed = json.loads(self.path.read_text())
        self.assertEqual(feed["details"]["alpha"]["quizly_activity"], activity())
        self.assertNotIn("quizly_activity", feed["details"]["beta"])
        self.assertNotIn("streakDays", json.dumps(feed["profiles"]))
