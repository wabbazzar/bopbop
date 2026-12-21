import importlib.util
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

if __package__:
    from .enroll import enroll
else:
    from enroll import enroll

tmp = tempfile.TemporaryDirectory()
base = Path(tmp.name)
origin = "https://house.example.com"
env = {
    "ORIGIN": origin,
    "STATE_DIRECTORY": tmp.name,
    "FEED": str(base / "feed"),
    "WEB_ROOT": tmp.name,
}
(base / "index.html").write_text("<html></html>")
spec = importlib.util.spec_from_file_location(
    (__package__ + "." if __package__ else "") + "test_household_web",
    Path(__file__).with_name("web.py"),
)
web = importlib.util.module_from_spec(spec)
with patch.dict(os.environ, env):
    spec.loader.exec_module(web)


class Home(unittest.TestCase):
    def setUp(self):
        environ = patch.dict(os.environ, env)
        environ.start()
        self.addCleanup(environ.stop)
        self.assertEqual(web.STATE, base)
        web.limits.clear()
        with closing(web.connect()) as db:
            for table in ["sessions", "users", "requests", "nights"]:
                db.execute("DELETE FROM " + table)
            db.commit()
        for name in ("alpha", "beta"):
            codefile = base / name
            codefile.unlink(missing_ok=True)
            enroll(base / "accounts.db", name, codefile)
        (base / "feed").write_text(
            web.json.dumps(
                {
                    "asof": web.time.time(),
                    "profiles": {
                        "alpha": {
                            "shredly": "first",
                            "bopthere": "mine",
                            "quizly": None,
                        },
                        "beta": {
                            "shredly": "second",
                            "bopthere": "other",
                            "quizly": "studies",
                        },
                    },
                }
            )
        )
        self.client = web.app.test_client()
        self.headers = {"Origin": origin, "X-BopBop": "1"}

    def call(self, path, body=None):
        return self.client.open(
            "/api/" + path,
            base_url=origin,
            headers=self.headers,
            method="GET" if body is None else "POST",
            json=body,
        )

    def login(self, name="alpha"):
        data = {"name": name, "password": (base / name).read_text().strip()}
        assert self.call("login", data).json["setup"]
        response = self.call("login", dict(data, new="test password long enough"))
        for attr in ["HttpOnly", "Secure", "SameSite=Strict", "__Host-bop="]:
            self.assertIn(attr, response.headers["Set-Cookie"])
        self.headers["X-Session"] = response.json["csrf"]
        self.assertEqual(self.call("login", data).status_code, 401)

    def test_boundary(self):
        self.assertEqual(self.call("profile").status_code, 401)
        for path in ("chat", "tv", "settings", "test/signal-inject", "thread/record"):
            self.assertEqual(self.call(path, {}).status_code, 401)
        self.login()
        for path in ["health", "test/signal-inject", "thread/record", "settings"]:
            self.assertEqual(self.call(path).status_code, 404)
        self.headers["Origin"] = "https://other.example.com"
        self.assertEqual(self.call("tv", {"action": "on"}).status_code, 403)
        self.headers["Origin"] = origin
        self.assertEqual(self.call("tv", {"action": "shell"}).status_code, 400)
        self.assertEqual(self.call("logout", {}).status_code, 200)
        self.assertEqual(self.call("profile").status_code, 401)

    def test_profiles(self):
        self.login()
        old = self.headers["X-Session"]
        self.assertEqual(
            self.call("profile").json["services"]["quizly"]["state"], "unlinked"
        )
        self.assertEqual(
            self.call("settings", {"service": "quizly", "enabled": True}).status_code,
            403,
        )
        self.call("settings", {"service": "shredly", "enabled": False})
        with patch.object(web, "bridge", return_value=({"reply": "ok"}, 200)) as send:
            self.call("chat", {"message": "question", "name": "beta"})
            payload = send.call_args.args[1]["prompt"]
            self.assertNotIn("first", payload)
            self.assertNotIn("second", payload)
            self.assertIn("mine", payload)
        self.call("settings", {"service": "tv", "enabled": False})
        self.assertEqual(self.call("tv", {"action": "status"}).status_code, 403)
        self.login("beta")
        self.assertEqual(
            self.call("profile").json["services"]["shredly"]["summary"], "second"
        )
        self.headers["X-Session"] = old
        self.assertEqual(self.call("profile").status_code, 403)

    def test_requests_and_pins(self):
        self.login()
        with patch.object(web, "bridge", return_value=({"apps": ["YouTube"]}, 200)):
            self.call("tv", {"action": "pin", "name": "YouTube"})
            self.assertEqual(self.call("profile").json["pins"], ["YouTube"])
            self.call("tv", {"action": "request", "name": "VLC"})
            self.login("beta")
            self.assertFalse(self.call("profile").json["pins"])
            self.assertEqual(
                self.call("tv", {"action": "cancel", "name": "VLC"}).json["requests"],
                [{"name": "alpha", "title": "VLC"}],
            )

    def test_throttle(self):
        for _ in range(12):
            self.assertEqual(
                self.call(
                    "login", {"name": "unknown", "password": "invalid"}
                ).status_code,
                401,
            )
        self.assertEqual(self.call("login", {}).status_code, 429)

    def test_shared_night(self):
        self.login()
        day = self.call("profile").json["brief"]["date"]
        self.assertEqual(
            self.call(
                "night", {"action": "share", "day": "2000-01-01", "title": "Expired"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.call(
                "night", {"action": "share", "day": day, "title": "Walk together"}
            ).status_code,
            200,
        )
        self.assertTrue(self.call("profile").json["brief"]["shared"])
        self.login("beta")
        other = self.call("profile").json["brief"]
        self.assertFalse(other["shared"])
        self.assertIn("Walk together", other["night"])
        self.assertEqual(self.call("night", {"action": "remove"}).status_code, 403)
        self.assertEqual(
            self.call(
                "night", {"action": "share", "day": day, "title": "Clash"}
            ).status_code,
            409,
        )

    def test_example_is_explicit(self):
        self.login()
        self.assertEqual(
            self.call("example", {"example": "Never save this"}).status_code, 400
        )
        self.assertEqual(
            self.call(
                "example", {"example": "Edited test prompt", "submit": True}
            ).status_code,
            200,
        )
        import sqlite3

        with closing(sqlite3.connect(base / "review.db")) as conn:
            self.assertEqual(
                conn.execute("select example from examples").fetchall(),
                [("Edited test prompt",)],
            )
