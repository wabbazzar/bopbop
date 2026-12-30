"""Google worker integration with disposable grants and an in-memory Gmail service."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet

from . import google_link as google


class Filters(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "key").write_bytes(Fernet.generate_key())
        (folder / "google.json").write_text(json.dumps({"web": {"client_id": "test"}}))
        self.enterContext(patch.multiple(google, STATE=folder, CREDS=folder, pending={}, cache={}))
        self.token = self.enterContext(patch.object(google, "token"))
        self.identity = {"sub": "one", "email": "alpha@example.com", "email_verified": True}
        self.enterContext(patch.object(google, "get", return_value=self.identity))
        self.enterContext(patch.object(google, "read_google", return_value={"mail": 0}))
        self.client = google.app.test_client()
        self.labels = []
        self.rules = []
        self.posts = []
        self.lose_response = False
        client = httpx.Client
        self.enterContext(patch.object(
            google.httpx, "Client",
            side_effect=lambda **kw: client(transport=httpx.MockTransport(self.gmail), **kw),
        ))

    def call(self, action, **values):
        return self.client.post(
            "/google", json={"name": "alpha", "session": "test", "action": action, **values}
        ).get_json()

    def grant(self, action, omit=None):
        query = parse_qs(urlsplit(self.call(action)["url"]).query)
        requested = query["scope"][0].split()
        self.token.return_value = {
            "scope": " ".join(s for s in requested if s != omit),
            "access_token": "fixture",
            "refresh_token": "fixture",
        }
        result = self.call("finish", state=query["state"][0], code="fixture")
        if omit or self.identity["sub"] != "one":
            self.assertIn("error", result)
        else:
            self.assertEqual(result, {"ok": True, "upgrade": action != "start"})
        return requested

    def gmail(self, request):
        self.assertEqual(request.url.host, "gmail.googleapis.com")
        path = request.url.path.removeprefix("/gmail/v1/users/me/")
        self.assertIn(path, {"labels", "settings/filters"})
        if request.method == "GET":
            payload = {"labels": self.labels} if path == "labels" else {"filter": self.rules}
            return httpx.Response(200, json=payload)
        self.assertEqual(request.method, "POST")
        body = json.loads(request.content)
        self.posts.append((path, body))
        if path == "labels":
            saved = dict(body, id="Label_1", type="user")
            self.labels.append(saved)
        else:
            saved = dict(body, id="rule")
            self.rules.append(saved)
            if self.lose_response:
                raise httpx.ReadTimeout("fixture")
        return httpx.Response(200, json=saved)

    def draft(self):
        return {
            "kind": "filter",
            "id": "a" * 32,
            "binding": self.call("status")["binding"],
            "sender": "reports@example.com",
            "subject": "Domain report",
            "label": "Reports",
            "archive": True,
        }

    def test_grants_are_independent_and_preserved_in_either_order(self):
        self.assertIn("error", self.call("enable_filters"))
        for first, second in [("enable", "enable_filters"), ("enable_filters", "enable")]:
            scopes = self.grant("start")
            self.assertNotIn(google.WRITE, scopes)
            self.assertTrue(set(google.FILTER_SCOPES.split()).isdisjoint(scopes))
            self.assertFalse(self.call("status")["filters"])
            scopes = self.grant(first)
            self.assertEqual(google.WRITE in scopes, first == "enable")
            for scope in google.FILTER_SCOPES.split():
                self.assertEqual(scope in scopes, first == "enable_filters")
            self.assertEqual(self.call("status")["writable"], first == "enable")
            self.assertEqual(self.call("status")["filters"], first == "enable_filters")
            scopes = self.grant(second)
            self.assertIn(google.WRITE, scopes)
            self.assertTrue(set(google.FILTER_SCOPES.split()) <= set(scopes))
            self.assertTrue(self.call("status")["writable"])
            self.assertTrue(self.call("status")["filters"])
            self.call("disconnect")

    def test_failed_upgrade_keeps_original_grant(self):
        self.grant("start")
        self.grant("enable")
        original = (google.STATE / "alpha.token").read_bytes()
        for missing in [google.WRITE, *google.FILTER_SCOPES.split()]:
            self.grant("enable_filters", omit=missing)
        self.identity["sub"] = "different"
        self.grant("enable_filters")
        self.assertEqual(original, (google.STATE / "alpha.token").read_bytes())
        self.assertIn("error", self.call("create_filter", draft=self.draft()))
        self.assertFalse(self.posts)

    def test_only_the_reviewed_fields_and_same_account(self):
        self.grant("start")
        self.grant("enable_filters")
        draft = self.draft()
        self.token.reset_mock()
        for change in (
            {"kind": "note"}, {"id": "bad"}, {"binding": "other"},
            {"sender": "", "subject": ""}, {"label": ""}, {"archive": 1},
            {"forward": "other@example.com"}, {"query": "is:unread"}, {"delete": True},
        ):
            self.assertIn("error", self.call("create_filter", draft=draft | change))
        self.token.assert_not_called()
        self.token.return_value["scope"] = google.SCOPES
        self.assertIn("error", self.call("create_filter", draft=draft))
        self.assertFalse(self.posts)

    def test_lost_response_retry_reuses_exact_label_and_filter(self):
        self.grant("start")
        self.grant("enable_filters")
        draft = self.draft()
        self.lose_response = True
        self.assertIn("unconfirmed", self.call("create_filter", draft=draft)["error"])
        self.assertEqual(self.call("create_filter", draft=draft), {"created": True})
        self.assertEqual(self.posts, [
            ("labels", {"name": "Reports"}),
            ("settings/filters", {
                "criteria": {"from": draft["sender"], "subject": draft["subject"]},
                "action": {"addLabelIds": ["Label_1"], "removeLabelIds": ["INBOX"]},
            }),
        ])
        self.lose_response = False
        for field in ["sender", "subject"]:
            self.assertEqual(
                self.call("create_filter", draft=draft | {field: "", "archive": False}),
                {"created": True},
            )
            self.assertEqual(self.posts[-1][1]["action"], {"addLabelIds": ["Label_1"]})
            key = "subject" if field == "sender" else "from"
            self.assertEqual(set(self.posts[-1][1]["criteria"]), {key})
        self.assertEqual(len(self.posts), 4)

    def test_system_label_and_unverified_filter_never_accepted(self):
        self.grant("start")
        self.grant("enable_filters")
        draft = self.draft()
        self.labels.append({"id": "INBOX", "name": "Reports", "type": "system"})
        self.assertIn("error", self.call("create_filter", draft=draft))
        self.assertFalse(self.posts)
        self.labels.clear()
        send = self.gmail

        def wrong_response(request):
            if request.method == "POST" and request.url.path.endswith("/filters"):
                return httpx.Response(200, json=dict(json.loads(request.content), id="rule", action={}))
            return send(request)

        self.gmail = wrong_response
        self.assertIn("unconfirmed", self.call("create_filter", draft=draft)["error"])

    def test_incomplete_duplicate_evidence_stops_before_post(self):
        self.grant("start")
        self.grant("enable_filters")
        draft = self.draft()
        self.labels.append({"id": "Label_1", "name": "Reports", "type": "user"})
        self.rules.append({
            "criteria": {"from": draft["sender"], "subject": draft["subject"]},
            "action": {"addLabelIds": ["Label_1"], "removeLabelIds": ["INBOX"]},
        })
        self.assertIn("unconfirmed", self.call("create_filter", draft=draft)["error"])
        self.assertFalse(self.posts)
