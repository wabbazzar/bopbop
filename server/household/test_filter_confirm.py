"""Gmail filter review through the member API, with an isolated Google worker."""

import unittest
from contextlib import closing
from unittest.mock import patch

if __package__:
    from . import test_home as fixture
else:
    import test_home as fixture

web = fixture.web


class FilterConfirmation(unittest.TestCase):
    def setUp(self):
        home = fixture.Home()
        self.addCleanup(home.doCleanups)
        home.setUp()
        home.login()
        self.home = home
        self.call = home.call
        self.status = {"linked": True, "filters": True, "binding": "server-only"}
        self.writes = []
        self.reply = {"created": True}
        self.enterContext(patch.object(web, "google_request", side_effect=self.google))
        self.enterContext(patch.object(web, "bridge", side_effect=AssertionError))
        self.enterContext(patch.object(web, "cloud_chat", side_effect=AssertionError))

    def google(self, action, **kwargs):
        if action == "enable_filters":
            return {"url": "https://example.com/authorize"}
        if action == "status":
            return self.status.copy()
        self.assertEqual(action, "create_filter")
        self.writes.append(kwargs["draft"])
        return self.reply

    def review(self):
        answer = self.call("chat", {"message": "Create a Gmail filter"})
        self.assertEqual(answer.status_code, 200)
        self.assertNotIn("server-only", answer.text)
        self.assertEqual(answer.json["draft"]["kind"], "filter")
        return {
            "id": answer.json["draft"]["id"],
            "confirmed": True,
            "sender": "reports@example.org",
            "subject": "Report domain",
            "label": "Reports",
            "archive": True,
        }

    def test_review_and_replay(self):
        grant = self.call("google", {"action": "enable_filters"})
        self.assertEqual(grant.json["url"], "https://example.com/authorize")
        body = self.review()
        self.assertEqual(self.call("calendar", body).status_code, 404)
        self.assertFalse(self.writes)
        for _ in range(2):
            self.assertTrue(self.call("gmail-filter", body).json["ok"])
        changed = dict(body, archive=False)
        self.assertEqual(self.call("gmail-filter", changed).status_code, 409)
        expected = dict(body, kind="filter", binding="server-only")
        del expected["confirmed"]
        self.assertEqual(self.writes, [expected])
        history = self.call("history")
        self.assertNotIn("server-only", history.text)
        draft = history.json["turns"][-1]["draft"]
        self.assertTrue(draft["created"])
        self.assertEqual(draft["subject"], body["subject"])

    def test_explicit_review_only(self):
        body = self.review()
        for change in (
            {"confirmed": 1},
            {"binding": "forged"},
            {"archive": 1},
            {"sender": "", "subject": ""},
            {"label": []},
        ):
            with self.subTest(change=change):
                self.assertEqual(self.call("gmail-filter", dict(body, **change)).status_code, 400)
        del body["archive"]
        self.assertEqual(self.call("gmail-filter", body).status_code, 400)
        self.assertFalse(self.writes)

    def test_reject_non_object_json(self):
        for invalid in ([], True, "yes", 1):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.call("gmail-filter", invalid).status_code, 400)
        self.assertFalse(self.writes)

    def test_member_binding_and_permission(self):
        body = self.review()
        self.status["filters"] = False
        self.assertEqual(self.call("gmail-filter", body).status_code, 403)
        self.status.update(filters=True, binding="other-account")
        self.assertEqual(self.call("gmail-filter", body).status_code, 403)
        self.status["binding"] = "server-only"
        self.home.login("beta")
        self.assertEqual(self.call("gmail-filter", body).status_code, 404)
        self.assertFalse(self.writes)

    def test_expired_and_past_thread(self):
        expired = self.review()
        with closing(web.connect()) as db:
            db.execute("UPDATE chat.turns SET stamp=stamp-86400")
            db.commit()
        self.assertEqual(self.call("gmail-filter", expired).status_code, 404)
        old = self.review()
        revision = self.call("history").json["revision"]
        self.assertEqual(self.call("history", {"action": "new", "revision": revision}).status_code, 200)
        self.assertEqual(self.call("gmail-filter", old).status_code, 404)
        self.assertFalse(self.writes)

    def test_unknown_result_is_never_resent(self):
        body = self.review()
        self.reply = {"error": "timeout"}
        first = self.call("gmail-filter", body)
        self.assertIn("Check Gmail", first.json["error"])
        draft = self.call("history").json["turns"][-1]["draft"]
        self.assertTrue(draft["submitted"])
        self.assertFalse(draft.get("created"))
        self.assertEqual(self.call("gmail-filter", body).status_code, 409)
        self.assertEqual(len(self.writes), 1)

    def test_second_tab_during_worker_call(self):
        body = self.review()

        def competing_tab(action, **kwargs):
            if action == "create_filter":
                with web.app.app_context(), patch.object(web, "google_request", side_effect=self.google):
                    second = self.call("gmail-filter", body)
                    self.assertEqual(second.status_code, 409)
            return self.google(action, **kwargs)

        with patch.object(web, "google_request", side_effect=competing_tab):
            self.assertTrue(self.call("gmail-filter", body).json["ok"])
        self.assertEqual(len(self.writes), 1)
