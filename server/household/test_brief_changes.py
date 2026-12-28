"""Isolated Google projection, scheduled editions and authenticated personal cards."""

import hashlib
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from unittest.mock import patch

from . import daily, google_link, test_home

web = test_home.web


def event(key, title, day, hour=12):
    start = datetime.combine(day, datetime.min.time(), daily.ZONE).replace(hour=hour)
    return {
        "identity": hashlib.sha256(key.encode()).hexdigest(),
        "name": title,
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    }


class Editions(unittest.TestCase):
    def setUp(self):
        home = test_home.Home()
        home.setUp()
        self.addCleanup(home.doCleanups)
        home.login()
        self.call = home.call
        self.now = datetime.now(daily.ZONE)
        self.tomorrow = self.now.date() + timedelta(days=1)
        self.a = event("event-a", "One", self.tomorrow)
        self.b = event("event-b", "Two", self.tomorrow)
        self.google = {
            "linked": True,
            "binding": "member-a",
            "calendar": [self.a, self.b],
        }
        self.worker = self.enterContext(
            patch.object(web, "google_request", return_value=self.google)
        )
        self.db = self.enterContext(closing(web.connect()))
        self.addCleanup(self.clear_records)
        self.clear_records()

    def clear_records(self):
        self.db.execute("DELETE FROM chat.brief_changes")
        self.db.commit()

    def run_timer(self, hour):
        self.worker.reset_mock()
        self.assertEqual(web.prepare_briefs(self.now.replace(hour=hour)), 1)
        self.worker.assert_called_once_with("status")
        table = "briefs" if hour == 6 else "evenings"
        return self.db.execute(
            f"SELECT body FROM chat.{table} WHERE owner='alpha'"
        ).fetchone()[0]

    def test_timer_and_repeated_delivery(self):
        self.assertNotIn("Added", self.run_timer(6))
        moved = event("event-a", "One", self.tomorrow, 15)
        added = event("event-c", "Three", self.tomorrow, 16)
        self.google["calendar"] = [moved, added, added]
        result = self.run_timer(17)
        self.assertIn("Moved · One", result)
        self.assertIn("3:00 PM", result)
        self.assertEqual(result.count("Added · Three"), 1)
        self.assertIn("1 event no longer listed", result)
        self.assertNotIn("Two", result)
        self.assertEqual(self.run_timer(17), result)
        rows = self.db.execute("SELECT body FROM chat.brief_changes").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertNotIn("Two", str([r[0] for r in rows]))

    def test_partial_and_missing_projection_do_not_advance(self):
        self.run_timer(6)
        for bad in (
            {"calendar": [], "partial": True},
            {"calendar": None, "issue": "Offline"},
        ):
            self.worker.return_value = dict(self.google, **bad)
            response = self.call("profile")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("Calendar changes", response.text)
            self.assertEqual(web.prepare_briefs(self.now.replace(hour=17)), 0)
        for bad in (
            [dict(self.a, identity="")],
            [self.a, dict(self.a, name="conflict")],
        ):
            self.worker.return_value = dict(self.google, calendar=bad)
            self.assertNotIn("Calendar changes", self.run_timer(17))
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM chat.brief_changes").fetchone()[0], 1
        )
        self.worker.return_value = dict(
            self.google,
            calendar=[dict(self.a, name="Renamed"), dict(self.b, status="cancelled")],
        )
        result = self.run_timer(17)
        self.assertIn("Updated · Renamed", result)
        self.assertIn("1 event no longer listed", result)

    def test_end_time_and_per_edition_refresh(self):
        self.run_timer(6)
        longer = dict(self.a, end=event("event-a", "One", self.tomorrow, 14)["end"])
        self.google["calendar"] = [longer, self.b]
        evening = self.run_timer(17)
        self.assertIn("Updated · One", evening)
        self.assertIn("3:00 PM CT", evening)
        self.google["calendar"] = [self.a, self.b]
        self.assertNotIn("Calendar changes", self.run_timer(17))
        with web.app.app_context(), closing(web.connect()) as db:
            web.g.db = db
            web.g.user = {"name": "alpha"}
            web.g.google = web.brief_changes.extract(self.google)
            card = {"day": [], "date": str(self.tomorrow)}
            web.brief_changes.annotate(card, "morning", save=True)
            self.assertEqual(card["day"], [])
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM chat.brief_changes").fetchone()[0], 2
            )

    def test_binding_change_disconnect_and_delete(self):
        self.run_timer(6)
        self.google.update(binding="replacement", calendar=[])
        self.assertNotIn("Calendar changes", self.run_timer(17))
        self.assertEqual(
            self.db.execute("SELECT binding FROM chat.brief_changes").fetchone()[0],
            "replacement",
        )
        for action in ("disconnect", "finish", "delete"):
            self.assertTrue(
                self.db.execute("SELECT 1 FROM chat.brief_changes").fetchone()
            )
            if action == "delete":
                response = self.call(
                    "history",
                    {
                        "action": "delete",
                        "revision": self.call("history").json["revision"],
                    },
                )
            else:
                self.worker.return_value = {"ok": True}
                response = self.call("google", {"action": action})
            self.assertEqual(response.status_code, 200)
            self.assertFalse(
                self.db.execute("SELECT 1 FROM chat.brief_changes").fetchone()
            )
            self.worker.return_value = self.google
            self.assertNotIn("Calendar changes", self.run_timer(6))

    def test_new_day_window_and_owners(self):
        from . import brief_changes

        day = self.now.date()
        yesterday = day - timedelta(days=1)
        old = event("ended", "End", yesterday, 23)
        current = event("current", "Current", day, 14)
        trailing = event("future", "Future", day + timedelta(days=7))
        moved = event("current", "Current", day + timedelta(days=7))
        prior, _ = brief_changes.snapshot([old, current], yesterday)
        now, labels = brief_changes.snapshot([current, trailing], day)
        self.assertEqual(brief_changes.changes(yesterday, prior, day, now, labels), [])
        now, labels = brief_changes.snapshot([moved, trailing], day)
        lines = brief_changes.changes(yesterday, prior, day, now, labels)
        self.assertEqual(len(lines), 1)
        self.assertIn("Moved · Current", lines[0])
        self.db.execute(
            "INSERT INTO chat.brief_changes VALUES(?,?,?,?,?)",
            ("beta", str(yesterday), 1, "member-a", "{}"),
        )
        self.db.commit()
        self.assertNotIn("Calendar changes", self.run_timer(6))
        self.assertTrue(
            self.db.execute(
                "SELECT 1 FROM chat.brief_changes WHERE owner='beta'"
            ).fetchone()
        )

    def test_private_projection_in_profile_and_archive(self):
        self.db.execute(
            "INSERT INTO chat.brief_changes VALUES(?,?,?,?,?)",
            ("alpha", str(self.now.date() - timedelta(days=1)), 1, "member-a", "{}"),
        )
        self.db.commit()
        for _ in range(2):
            response = self.call("profile")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(self.a["identity"], response.text)
            self.assertNotIn("member-a", response.text)
            brief = response.json["brief"]
            field = "evening" if brief["showEvening"] else "day"
            self.assertIn("Added · One", "\n".join(brief[field]))
        prompt = (
            "Show me my evening brief"
            if brief["showEvening"]
            else "Show my morning brief"
        )
        with (
            patch.object(web, "bridge", side_effect=AssertionError),
            patch.object(web, "cloud_chat", side_effect=AssertionError),
        ):
            response = self.call("chat", {"message": prompt})
            self.assertEqual(response.status_code, 200)
            self.assertIn("Added · One", response.json["reply"])
            self.assertNotIn(self.a["identity"], response.text)
        with web.app.app_context():
            projection = web.brief_changes.extract(self.google)
            self.assertNotIn("identity", str(projection["calendar"]))
        self.assertIn("identity", self.google["calendar"][0])

    def test_expiry_and_revision_guard(self):
        from . import review

        self.run_timer(6)
        with web.app.app_context(), closing(web.connect()) as db:
            web.g.db = db
            web.g.user = {"name": "alpha"}
            web.g.google = web.brief_changes.extract(self.google)
            self.assertFalse(web.transcript.remember_brief({}, 99, "evening"))
        review.expire_chats(self.now.date() + timedelta(days=3))
        self.assertFalse(self.db.execute("SELECT 1 FROM chat.brief_changes").fetchone())
        self.assertTrue(self.db.execute("SELECT 1 FROM chat.briefs").fetchone())


class Worker(unittest.TestCase):
    def test_no_extra_reads_and_no_raw_event_key(self):
        event_data = {
            "id": "source-key",
            "summary": "Test",
            "start": {"date": "2031-01-03"},
            "end": {"date": "2031-01-04"},
        }
        response = {"items": [event_data, {"id": "gone", "status": "cancelled"}]}
        with patch.object(google_link, "get", side_effect=[{}, response, {}]) as get:
            data = google_link.read_google("fixture")
        self.assertEqual(get.call_count, 3)
        self.assertIn("items(id,", get.call_args_list[1].args[2]["fields"])
        self.assertNotIn("source-key", str(data))
        self.assertEqual(len(data["calendar"]), 1)
        self.assertEqual(
            data["calendar"][0]["identity"], hashlib.sha256(b"source-key").hexdigest()
        )
