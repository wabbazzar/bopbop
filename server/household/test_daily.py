"""User wording, auth isolation, data minimization and Central time."""

import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet

if __package__:
    from . import daily, review
    from . import google_link as google
else:
    import daily
    import google_link as google
    import review


class Brief(unittest.TestCase):
    def setUp(self):
        self.p = {"services": {k: {"summary": ""} for k in daily.APPS}}
        self.p["services"]["jellyfin"]["summary"] = (
            "Latest addition: The Example (2026)"
        )
        self.now = datetime(2026, 12, 21, 7, tzinfo=daily.ZONE)
        self.p["brief"] = daily.digest(self.p, {"idea": "Gallery"}, {}, self.now)

    def test_lookup(self):
        for q in [
            "whats our latest movie added to jellyfin?",
            "What film was most recently added to Jellyfin?",
            "newest movie on jellyfin",
        ]:
            self.assertEqual(
                daily.direct(q, self.p),
                ("jellyfin", "Latest addition: The Example (2026)"),
            )
        for q in [
            "What did I watch last?",
            "Add a movie to Jellyfin",
            "latest movie on Jellyfin and download it",
            "When is the next release?",
            "Delete date night",
        ]:
            self.assertIsNone(daily.direct(q, self.p))
        self.p["services"]["jellyfin"]["summary"] = ""
        self.assertIn(
            "unavailable", daily.direct("latest movie in jellyfin", self.p)[1]
        )

    def test_time_and_priorities(self):
        self.assertIn("Gallery", self.p["brief"]["night"])
        past = {
            "name": "Date night at the museum",
            "start": "2026-12-01",
            "end": "2026-12-02",
        }
        tonight = {
            "name": "Date night",
            "start": "2026-12-22T01:00:00+00:00",
            "end": "2026-12-22T02:30:00+00:00",
        }
        fri = {"name": "Lunch", "start": "2026-12-25", "end": "2026-12-26"}
        data = daily.digest(
            self.p,
            {"idea": "Cafe"},
            {"calendar": [past, tonight, fri], "mail": 0},
            self.now,
        )
        self.assertTrue(data["monday"])
        self.assertEqual(data["until"], "2026-12-27")
        self.assertIn("7:00 PM", data["day"][0])
        self.assertIn("Lunch", data["week"][0])
        self.assertIn("On your calendar", data["night"])
        self.assertNotIn("museum", str(data))
        self.assertIn(
            "museum", daily.digest(self.p, {}, {"calendar": [past]}, self.now)["night"]
        )
        self.assertIn("Gmail · 0", str(data["day"]))

    def test_review_expiry(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, {"STATE_DIRECTORY": folder}),
        ):
            with closing(review.open_log()) as db:
                db.executemany(
                    "insert into usage values(?,'chat','local',100,1,5,2)",
                    [("2026-11-27",), ("2026-12-31",), ("2027-01-01",)],
                )
                db.commit()
            result = review.report(date(2027, 1, 1))
            self.assertEqual(result["month"], "2026-12")
            self.assertEqual(result["routes"][0]["attempts"], 1)
            self.assertEqual(result["routes"][0]["measured_tokens"], 7)
            with closing(review.open_log()) as db:
                self.assertEqual(
                    db.execute("select count(*) from usage").fetchone()[0], 2
                )


class Connector(unittest.TestCase):
    def test_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "key").write_bytes(Fernet.generate_key())
            (folder / "google.json").write_text(
                json.dumps({"web": {"client_id": "test"}})
            )
            with (
                patch.multiple(
                    google, STATE=folder, CREDS=folder, pending={}, cache={}
                ),
                patch.object(
                    google,
                    "token",
                    return_value={
                        "access_token": "fixture",
                        "refresh_token": "private-refresh-example",
                        "scope": google.SCOPES,
                    },
                ) as token,
                patch.object(
                    google,
                    "get",
                    return_value={
                        "sub": "example",
                        "email": "alpha@example.com",
                        "email_verified": True,
                    },
                ),
                patch.object(
                    google, "read_google", return_value={"mail": 0, "calendar": []}
                ),
            ):
                start = google.operate("one", "session1", "start", {})
                params = parse_qs(urlsplit(start["url"]).query)
                self.assertEqual(params["code_challenge_method"], ["S256"])
                data = {"state": params["state"][0], "code": "example"}
                for name, sess in [("one", "other"), ("two", "session1")]:
                    self.assertIn("error", google.operate(name, sess, "finish", data))
                token.assert_not_called()
                self.assertTrue(google.operate("one", "session1", "finish", data)["ok"])
                self.assertNotIn(
                    b"private-refresh-example", (folder / "one.token").read_bytes()
                )
                self.assertIn(
                    "error", google.operate("one", "session1", "finish", data)
                )
                self.assertEqual(
                    google.operate("one", "other", "status", {})["mail"], 0
                )
                self.assertFalse(google.operate("two", "other", "status", {})["linked"])
                google.operate("one", "session1", "disconnect", {})
                self.assertFalse((folder / "one.token").exists())
                self.assertFalse(google.cache)

    def test_headers_and_dates_only(self):
        seen = []

        def get(url, access, params):
            seen.append((url, params))
            if url.endswith("INBOX"):
                return {"messagesUnread": 5}
            return {
                "items": [
                    {"summary": "Skip", "status": "cancelled"},
                    {
                        "summary": "Skip",
                        "attendees": [{"self": True, "responseStatus": "declined"}],
                    },
                ]
            }

        with patch.object(google, "get", side_effect=get):
            self.assertEqual(google.read_google("example"), {"mail": 5, "calendar": []})
        self.assertEqual(seen[0][1]["fields"], "messagesUnread")
        self.assertNotIn("description", str(seen))
