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

    def test_brief_period(self):
        day = self.now.date()
        previous = date(2026, 12, 20)
        for request in (
            "yesterday’s brief",
            "show my brief from Dec 20",
            "last Sunday’s morning brief",
        ):
            self.assertEqual(daily.brief_period(request, day), (previous, previous))
        self.assertEqual(
            daily.brief_period("last week's briefs", day),
            (date(2026, 12, 14), previous),
        )
        self.assertEqual(daily.brief_period("my brief on 2026-13-45", day), ())
        self.assertIsNone(
            daily.brief_period("give me a brief summary of yesterday's news", day)
        )
        self.assertIsNone(daily.brief_period("yesterday?", day))
        self.assertEqual(
            daily.brief_period("yesterday?", day, True), (previous, previous)
        )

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

    def test_direct_app_summaries(self):
        for key, text in [
            ("shredly", "How many workouts have I logged in Shredly?"),
            ("bopthere", "When is my next BopThere trip?"),
            ("quizly", "Do I have any cards due on Quizly?"),
        ]:
            self.p["services"][key]["summary"] = "example"
            self.assertEqual(daily.direct(text,self.p),(key,"example"))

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

    def test_argument_diagnostics_exclude_user_values(self):
        from . import toolbox
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, STATE_DIRECTORY=root):
            job = toolbox.Task(None, "owner", None, "local", lambda tool: True)
            job.add(toolbox.Tool("bopthere", "find", "Find a trip", {"query": 4}, self.fail))
            for args in ({}, {"wrong": "secret"}, {"query": " "}, {"query": "secret"}):
                with self.assertRaises(toolbox.Stop) as exc:
                    job.call("bopthere.find", args, "model")
                self.assertEqual(exc.exception.outcome, "invalid")
            with closing(review.open_log()) as db:
                data = review.tool_review(db,"2000","2100")[0]
                self.assertEqual(data["argument_errors"], {"fields":2, "blank":1, "value":1})
                self.assertNotIn("secret", str(db.execute("SELECT * FROM operations").fetchall()))
                self.assertNotIn("wrong", str(data))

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

    def test_google_write_is_opt_in_and_verified(self):
        from datetime import timedelta
        from unittest.mock import Mock
        event = {"id":"abcd"*8,"title":"Practice","start":(datetime.now(daily.ZONE)+timedelta(days=1)).isoformat(),
                 "minutes":15}
        record={"sub":"mock","refresh":"test","writable":False}
        with patch.object(google,"token",return_value={"access_token":"test"}), patch.object(google.httpx,"post") as post:
            self.assertIn("error", google.create_event("one",record,event))
            record["writable"]=True
            self.assertIn("error",google.create_event("one",record,event))
            post.assert_not_called()
            event["binding"]=google.binding(record)
            response=Mock(status_code=200)
            response.json.side_effect=lambda:dict(post.call_args.kwargs["json"],status="confirmed")
            post.return_value=response
            self.assertTrue(google.create_event("one",record,event)["created"])
            self.assertTrue(post.call_args.args[0].endswith("/calendars/primary/events"))
            self.assertEqual(set(post.call_args.kwargs["json"]),{"summary","start","end","id"})
            response.status_code=409
            with patch.object(google,"get",return_value={"id":"other"}):
                self.assertIn("error",google.create_event("one",record,event))


class ConnectedApps(unittest.TestCase):
    def test_app_directory_and_references(self):
        if __package__:
            from . import apps
        else:
            import apps
        profile={"services":{key:{"summary":key+" data","state":"connected"} for key in daily.APPS[:-1]},
                 "disabled":[], "brief":{"google":{"linked":True}}}
        google={"mail":2, "calendar":[]}
        directory=apps.resolve("What apps can you use?",profile,[],google)["reply"]
        for key,label in apps.LABELS.items():
            self.assertIn(label,directory)
            result=apps.resolve("Check "+label,profile,[],google)
            self.assertIn(key,result["appRefs"])
            again=apps.resolve("Tell me more",profile,[],google,recent=[
                {"scope":"apps","user":"Check "+label,"appRefs":result["appRefs"]}])
            self.assertIn(key,again["appRefs"])
        recent=[{"user":"Roasted garden squash","scope":"local","thread":1}]
        self.assertEqual(list(apps.recent_turns({"turns":recent,"thread":2})),[])
        recent[0]["scope"]=""
        self.assertEqual(list(apps.recent_turns({"turns":recent,"thread":1})),[])

    def test_scheduling_accounts_for_prep_and_ambiguity(self):
        if __package__:
            from . import apps
        else:
            import apps
        now=datetime(2026,12,22,22,30,tzinfo=daily.ZONE)
        profile={"services":{"stirberry":{"state":"connected"}}}
        recipes=[{"name":"Wood smoked garden pumpkin","date":"2026-12-21",
                  "time":"12–24 hours to dry brine, then about 5–6 hours including rest"}]
        events=[{"name":"Garden party","start":"2026-12-23T14:35:00-06:00","end":"2026-12-23T16:00:00-06:00"}]
        q="Use the smoked pumpkin recipe I added yesterday, finish well before the garden party tomorrow. Add a Google calendar event."
        def resolve():
            return apps.resolve(q,profile,recipes,{"calendar":events},now=now)
        result=resolve()
        self.assertEqual(result["draft"]["start"],"2026-12-23T07:05:00-06:00")
        self.assertIn("7:05 PM",result["reply"])
        self.assertIn("isn’t enough time",result["reply"])
        events.append(dict(events[0]))
        self.assertNotIn("draft",resolve())
        events.pop()
        recipes[0]["time"]="until ready"
        self.assertNotIn("draft",resolve())
        self.assertEqual(apps.parse('BOPBOP_LOOKUP {"apps":["shredly"],"workoutCount":null}'),{"apps":["shredly"]})
        self.assertEqual(apps.parse('BOPBOP_LOOKUP {"apps":["shell"]}'),{})
        self.assertEqual(apps.parse('BOPBOP_LOOKUP {"apps":["calendar"],"create":true}'),{})
