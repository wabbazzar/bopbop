import importlib.util
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import bridge, cloud, models
    from .enroll import enroll
else:
    import bridge
    import cloud
    import models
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
            for table in [
                "sessions",
                "users",
                "requests",
                "nights",
                "chat.turns",
                "chat.head",
            ]:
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
        if path == "chat" and body and "revision" not in body:
            body = dict(body, revision=self.call("history").json["revision"])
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

    def test_configurable_model_selection(self):
        self.login()
        with patch.object(web, "MODELS", {"example/model": "Local model"}), patch.object(web, "VISION", ""):
            profile = self.call("profile").json
            self.assertEqual(profile["models"], {"example/model": "Local model"})
            self.assertEqual(profile["model"], "example/model")
            self.assertEqual(self.call("vision", {}).status_code, 400)
            self.assertEqual(self.call("settings", {"service": "model", "model": "other"}).status_code, 400)
            self.assertEqual(self.call("settings", {"service": "model", "model": "example/model"}).status_code, 200)
            with patch.object(web, "bridge", return_value=({"reply": "ok"}, 200)) as send:
                self.call("chat", {"message": "hi"})
                self.assertEqual(send.call_args.args[1]["model"], "example/model")

    def test_gpt_oss_is_local_text_only(self):
        self.login()
        model = "gpt-oss:20b"
        self.assertEqual(self.call("profile").json["models"][model], "GPT-OSS · 20B")
        self.assertEqual(self.call("settings", {"service": "model", "model": model}).status_code, 200)
        self.assertEqual(self.call("profile").json["vision"], "gemma3:12b")
        def local(route, body):
            answer = bridge.app.test_client().post("/" + route, json=body)
            return answer.json, answer.status_code
        with patch.object(bridge.httpx, "post") as post, patch.object(web, "bridge", local), patch.object(
            web, "cloud_chat", side_effect=AssertionError("unexpected cloud call")
        ):
            post.return_value.json.return_value = {"message": {"content": '{"mood":"happy","answer":"45"}'}}
            response = self.call("chat", {"message": "5 times 9?", "model": model})
            self.assertEqual(response.status_code, 200)
            body = post.call_args.kwargs["json"]
            self.assertEqual(body["model"], model)
            self.assertEqual(body["think"], "low")
            self.assertNotIn("tools", body)

    def test_bridge_local_protocols(self):
        client = bridge.app.test_client()
        prompt = web.json.dumps({"name": "alpha", "message": "hi", "connected_summaries": {}, "prior_chat": []})
        data = {"prompt": prompt, "model": "custom", "image": "abc"}
        reply = {"content": '{"mood":"happy","answer":"ok"}'}
        with patch.dict(os.environ, {
            "BOPBOP_HOME_MODELS": '{"custom":"My model"}',
            "BOPBOP_HOME_VISION_MODEL": "custom",
            "BOPBOP_OLLAMA_HOST": "https://unused.example.com",
            "BOPBOP_OPENAI_PORT": "1234",
        }), patch.object(bridge.httpx, "post") as post:
            choices, vision = models.configuration()
            with patch.object(bridge, "MODELS", choices), patch.object(bridge, "VISION", vision):
                self.assertEqual(client.post("/chat", json=dict(data, model="unknown")).status_code, 400)
                post.assert_not_called()
                for provider in ("ollama", "openai"):
                    os.environ["BOPBOP_LOCAL_PROVIDER"] = provider
                    post.return_value.json.return_value = (
                        {"message": reply} if provider == "ollama"
                        else {"choices": [{"message": reply, "finish_reason": "stop"}]}
                    )
                    result = client.post("/chat", json=data)
                    self.assertEqual(result.json["reply"], "<emote>happy</emote>ok")
                    body = post.call_args.kwargs["json"]
                    self.assertNotIn("tools", body)
                    self.assertFalse(post.call_args.kwargs["trust_env"])
                    if provider == "ollama":
                        self.assertEqual(post.call_args.args[0], "http://127.0.0.1:11434/api/chat")
                        self.assertEqual(body["messages"][-1]["images"], ["abc"])
                    else:
                        self.assertEqual(post.call_args.args[0], "http://127.0.0.1:1234/v1/chat/completions")
                        self.assertEqual(body["messages"][-1]["content"][1]["image_url"]["url"], "data:image/jpeg;base64,abc")
                        self.assertIn("response_format", body)
            os.environ["BOPBOP_HOME_VISION_MODEL"] = "unknown"
            with self.assertRaises(ValueError):
                models.configuration()

    def test_follow_up_uses_roles_and_retries_an_echo_once(self):
        client = bridge.app.test_client()
        question = "How do I switch only those windows?"
        history = [
            {"user": "Switch windows?", "reply": "Try the window switcher."},
            {"user": "Only in one app", "reply": "ONLY in one app."},
        ]
        prompt = web.json.dumps({
            "message": question, "prior_chat": history, "name": "alpha",
            "connected_summaries": {"memos": "sample data"},
        })
        data = {"prompt": prompt, "model": "gemma3:12b", "image": "abc"}

        def response(text):
            return {"message": {"content": web.json.dumps({"mood": "happy", "answer": text})},
                    "prompt_eval_count": 9, "eval_count": 4}

        with patch.object(bridge.httpx, "post") as post:
            post.return_value.json.side_effect = [
                response(question.upper().rstrip("?")), response("Use the group switcher.")
            ]
            result = client.post("/chat", json=data)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json["reply"], "<emote>happy</emote>Use the group switcher.")
            self.assertEqual(result.json["usage"], {"in": 18, "out": 8})
            first, retry = [c.kwargs["json"]["messages"] for c in post.call_args_list]
            self.assertEqual([m["role"] for m in first], ["system", "user", "assistant", "user"])
            self.assertNotIn("sample data", first[0]["content"])
            self.assertIn("sample data", first[1]["content"])
            self.assertEqual(first[2]["content"], history[0]["reply"])
            self.assertEqual(first[-1], {"role": "user", "content": question, "images": ["abc"]})
            self.assertEqual(retry[1:], first[1:])
            self.assertNotEqual(retry[0], first[0])
            self.assertLessEqual(post.call_args.kwargs["timeout"], 75)

    def test_persistent_echo_never_enters_history(self):
        self.login()
        client = bridge.app.test_client()
        question = "How do I switch windows?"

        def forward(route, data):
            result = client.post("/" + route, json=data)
            return result.json, result.status_code

        with patch.object(web, "bridge", side_effect=forward), patch.object(bridge.httpx, "post") as post:
            post.return_value.json.return_value = {"message": {"content": web.json.dumps(
                {"mood": "happy", "answer": question}
            )}}
            self.assertEqual(self.call("chat", {"message": question}).status_code, 503)
            self.assertEqual(post.call_count, 2)
            self.assertEqual(self.call("history").json["turns"], [])
            self.assertEqual(self.call("history").json["revision"], 0)

    def test_invalid_chat_envelope_rejected_before_inference(self):
        client = bridge.app.test_client()
        with patch.object(bridge.httpx, "post") as post:
            for prompt in ("invalid", "{}", "x" * 14001):
                result = client.post("/chat", json={"prompt": prompt, "model": "qwen3:4b"})
                self.assertEqual(result.status_code, 400)
            post.assert_not_called()
        self.assertFalse(bridge.echoes("Hello", "Hello!"))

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

    def test_personal_history_and_context(self):
        self.assertEqual(self.call("history").status_code, 401)
        self.login()
        with patch.object(
            web, "bridge", return_value=({"reply": "<emote>happy</emote>ok"}, 200)
        ) as send:
            for i in range(5):
                self.call("chat", {"message": f"test-{i}"})
            self.call("chat", {"message": "How many unread in Gmail?"})
            self.call("chat", {"message": "last", "history": "forged context"})
            prompt = web.json.loads(send.call_args.args[1]["prompt"])
            self.assertEqual(
                prompt["prior_chat"],
                [{"user": f"test-{i}", "reply": "ok"} for i in range(1, 5)],
            )
            history = self.call("history").json
            self.assertEqual(len(history["turns"]), 7)
            self.assertTrue(history["turns"][-2]["plain"])
            self.assertEqual(
                self.call("history", {"action": "delete", "revision": 1}).status_code,
                409,
            )
            new = self.call("history", {"action": "new", "revision": 7}).json
            self.assertEqual(new["turns"], history["turns"])
            self.assertEqual(
                self.call("chat", {"message": "old", "revision": 7}).status_code, 409
            )
            self.call("chat", {"message": "fresh"})
            self.assertEqual(
                web.json.loads(send.call_args.args[1]["prompt"])["prior_chat"], []
            )
            self.call("settings", {"service": "model", "model": "gemma3:12b"})
            self.call("chat", {"message": "fresh model"})
            self.assertEqual(
                web.json.loads(send.call_args.args[1]["prompt"])["prior_chat"],
                [{"user": "fresh", "reply": "ok"}],
            )
            self.assertEqual(self.call("history").json["thread"], new["thread"])
        with patch.object(web, "google_request", return_value={"ok": True}):
            self.assertEqual(
                self.call("google", {"action": "disconnect"}).status_code, 200
            )
        self.assertFalse(any(t["plain"] for t in self.call("history").json["turns"]))
        self.login("beta")
        self.assertEqual(self.call("history?name=alpha").json["turns"], [])
        self.call("history", {"name": "alpha", "action": "delete", "revision": 0})
        with closing(web.connect()) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM chat.turns WHERE owner='alpha'"
                ).fetchone()[0],
                8,
            )

    @patch.dict(os.environ, BOPBOP_HOME_CLOUD_OWNER="alpha", BOPBOP_HOME_CLOUD="claude codex openrouter")
    def test_cloud_scope_and_history(self):
        self.login()
        def choose(model):
            return self.call("settings", {"service": "model", "model": model})

        self.assertEqual(self.call("profile").json["cloud"], models.CLOUD)
        with patch.object(web, "bridge", return_value=({"reply": "private answer"}, 200)), patch.object(
            web, "cloud_chat", return_value=({"reply": "text"}, 200)
        ) as send:
            self.call("chat", {"message": "private prompt"})
            choose("cloud:claude")
            self.assertFalse(self.call("profile").json["vision"])
            self.assertEqual(self.call("chat", {"message": "old tab"}).status_code, 409)
            self.assertEqual(self.call("chat", {"message": "old tab", "model": "qwen3:4b"}).status_code, 409)
            self.call("chat", {"message": "How many unread in Gmail?", "model": "cloud:claude"})
            send.assert_not_called()
            web.limits[("chat", "alpha")].clear()  # Begin a new rate-limit window.
            for model in ("cloud:claude", "cloud:codex", "cloud:oss", "cloud:llama", "cloud:claude"):
                choose(model)
                self.assertEqual(self.call("chat", {"message": "hello", "model": model}).status_code, 200)
                self.assertEqual(send.call_args.args[0], model)
                body=web.json.loads(send.call_args.args[1])
                self.assertEqual(set(body.pop("apps")),{"today","enabled"})
                self.assertEqual(body, {"message":"hello","prior_chat":[]})
            self.call("chat", {"message": "continue", "model": "cloud:claude"})
            self.assertEqual(web.json.loads(send.call_args.args[1])["prior_chat"], [{"user": "hello", "reply": "text"}])
            self.call("settings", {"service": "shredly", "enabled": False})
            self.assertEqual(self.call("chat", {"message": "after", "model": "cloud:claude"}).status_code, 200)
            self.assertEqual(web.json.loads(send.call_args.args[1])["prior_chat"], [])
            saved = self.call("history").json
            self.assertEqual({t["thread"] for t in saved["turns"]}, {0})
            self.assertEqual(len(saved["turns"]), 9)
            self.assertEqual(saved["turns"][0]["user"], "private prompt")
            self.assertNotIn("scope", saved["turns"][0])
            choose("gemma3:12b")
            self.assertEqual(self.call("chat", {"message": "stale", "model": "cloud:claude"}).status_code, 409)
        self.login("beta")
        self.assertEqual(self.call("profile").json["cloud"], {})
        self.assertEqual(choose("cloud:codex").status_code, 400)

    @patch.dict(os.environ, BOPBOP_HOME_CLOUD_MEMBERS="alpha beta", BOPBOP_HOME_CLOUD="claude codex openrouter",
                TERM_OWNER="alpha", TERM_ORIGIN="https://terminal.example.com")
    def test_shared_cloud_access_keeps_member_history_and_terminal_separate(self):
        self.assertEqual(models.choices("bet"), {})
        self.assertEqual(models.choices("gamma"), {})
        with patch.dict(os.environ, BOPBOP_HOME_CLOUD_MEMBERS="", BOPBOP_HOME_CLOUD_OWNER="alpha"):
            self.assertEqual(models.choices("alpha"), {})
        self.login("alpha")
        with patch.object(web, "cloud_chat", return_value=({"reply": "ok"}, 200)) as send:
            for member in ("alpha", "beta"):
                if member == "beta":
                    self.login(member)
                profile = self.call("profile").json
                self.assertEqual(profile["cloud"], models.CLOUD)
                self.assertIn(profile["model"], models.MODELS)
                self.assertEqual(profile["terminal"], member == "alpha")
                self.assertEqual(self.call("history").json["turns"], [])
                for model in models.CLOUD:
                    setting = self.call("settings", {"service": "model", "model": model})
                    self.assertEqual(setting.status_code, 200)
                    reply = self.call("chat", {"model": model, "message": "hello"})
                    self.assertEqual(reply.status_code, 200)
                    self.assertEqual(send.call_args.args[0], model)
                    self.assertEqual(web.json.loads(send.call_args.args[1])["prior_chat"], [])
        self.assertEqual(self.call("terminal", {}).status_code, 403)

    def test_fixed_cloud_destinations(self):
        message = {"message": "hi", "prior_chat": []}
        for model in models.CLOUD:
            target = models.provider(model)
            payload = {"model": model, "prompt": message}
            self.assertEqual(cloud.validate(target, payload), (model, message))
            for bad in (dict(payload, image="extra"), dict(payload, model="unknown"),
                        dict(payload, prompt=dict(message, connected_summaries={})),
                        dict(payload, prompt=dict(message, prior_chat=[{}] * 5))):
                with self.assertRaises(ValueError):
                    cloud.validate(target, bad)
            with self.assertRaises(ValueError):
                cloud.validate("wrong", payload)

    def test_router_requires_strict_zero_retention(self):
        entry = {"model_id": models.ROUTER["cloud:oss"], "tag": "groq", "status": 0, "safety_retention": False}
        body = {"message": "hi", "prior_chat": []}
        with patch.object(cloud.httpx, "Client") as factory, patch.object(Path, "read_text", return_value="fixture"):
            client = factory.return_value.__enter__.return_value
            catalog = client.get.return_value.raise_for_status.return_value.json
            for bad in ([], [dict(entry, safety_retention=True)], [dict(entry, status=-1)],
                        [dict(entry, safety_retention=None)], [dict(entry, tag="other")],
                        [entry, dict(entry, tag="groq/fast", safety_retention=True)]):
                catalog.return_value = {"data": bad}
                with self.assertRaises(ValueError):
                    cloud.openrouter("cloud:oss", body, Path("fixture"))
                client.post.assert_not_called()
            catalog.return_value = {"data": [entry]}
            client.post.return_value.raise_for_status.return_value.json.return_value = {
                "choices": [{"message": {"content": "ok"}}]
            }
            self.assertEqual(cloud.openrouter("cloud:oss", body, Path("fixture")), "ok")
            data = client.post.call_args.kwargs["json"]
            self.assertEqual(data["provider"], {
                "zdr": True, "data_collection": "deny", "allow_fallbacks": False, "only": ["groq"]
            })
            self.assertFalse(data["store"])

    def test_delete_during_inference(self):
        self.login()

        def slow(route, body):
            with closing(web.connect()) as db:
                db.execute("INSERT INTO chat.head VALUES('alpha',1,1)")
                db.commit()
            return {"reply": "late"}, 200

        with patch.object(web, "bridge", side_effect=slow):
            self.assertEqual(self.call("chat", {"message": "test"}).status_code, 409)
        self.assertEqual(self.call("history").json["turns"], [])
        with patch.object(web, "bridge", return_value=({"error": "offline"}, 503)):
            self.assertEqual(self.call("chat", {"message": "test"}).status_code, 503)
        self.assertEqual(self.call("history").json["turns"], [])

    def test_bounded_history(self):
        self.login()
        with patch.object(
            web, "bridge", return_value=({"reply": "x" * 6001}, 200)
        ) as send:
            for i in range(31):
                web.limits.clear()
                self.assertEqual(
                    self.call("chat", {"message": str(i)}).status_code, 200
                )
            self.assertEqual(
                web.json.loads(send.call_args.args[1]["prompt"])["prior_chat"], []
            )
        history = self.call("history").json["turns"]
        self.assertEqual(len(history), 30)
        self.assertEqual(history[0]["user"], "1")
        with closing(web.connect()) as db:
            db.execute("UPDATE chat.turns SET stamp=0")
            db.commit()
        self.assertEqual(self.call("history").json["turns"], [])
        if __package__:
            from .review import expire_chats
        else:
            from review import expire_chats
        expire_chats(web.date.today())
        with closing(web.connect()) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM chat.turns").fetchone()[0], 0
            )

    @patch.dict(
        os.environ,
        TERM_OWNER="alpha",
        TERM_ORIGIN="https://terminal.example.com",
        BOPBOP_BUTTON_USAGE="1",
        TERM_GRANTS=str(base),
    )
    def test_usage_boundary(self):
        self.assertEqual(self.call("usage", {"report": True}).status_code, 401)
        self.login()
        self.assertTrue(self.call("profile").json["usage"])
        for row in (
            ["phone", "term.send", 1, 0],
            ["wide", "/help private", 1, 0],
            ["wide", "chat.send", True, 0],
            ["phone", "chat.send", 1, 2],
            ["phone", "chat.send", 1, 0, "extra"],
        ):
            self.assertEqual(self.call("usage", {"batch": [row]}).status_code, 400)
        self.assertEqual(
            self.call("usage", {"batch": [["phone", "chat.send", 2, 1]]}).status_code,
            200,
        )
        data = self.call("usage", {"report": True}).json["periods"][0]
        self.assertEqual(data["phone"]["counts"]["chat.send"], [2, 1, 1])
        # A different browser signs in independently, without shared cookies.
        first, headers = self.client, self.headers.copy()
        self.client = web.app.test_client()
        login = self.call("login", {"name": "alpha", "password": "test password long enough"})
        self.headers["X-Session"] = login.json["csrf"]
        self.assertNotEqual(self.headers["X-Session"], headers["X-Session"])
        batch = [["phone", "chat.send", 3, 0], ["wide", "chat.send", 7, 2]]
        self.assertEqual(self.call("usage", {"batch": batch}).status_code, 200)
        self.client, self.headers = first, headers
        data = self.call("usage", {"report": True}).json["periods"][0]
        self.assertEqual(data["phone"]["counts"]["chat.send"], [5, 1, 1])
        self.assertEqual(data["wide"]["counts"]["chat.send"], [7, 1, 2])
        self.call("logout", {})
        self.login("beta")
        self.assertFalse(self.call("profile").json["usage"])
        for payload in ({"report": True}, {"batch": [["wide", "chat.send", 1, 0]]}):
            self.assertEqual(self.call("usage", payload).status_code, 403)

    def test_completed_layout_reviews(self):
        from datetime import date, timedelta

        usage = web.usage
        monday = date(2026, 12, 28)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for n in range(1, 5):
                with patch.object(
                    usage, "day", return_value=monday - timedelta(days=n)
                ):
                    usage.save(
                        root,
                        True,
                        [
                            ["phone", "term.links", 5, 5],
                            ["phone", "term.larger", 0, 0],
                            ["phone", "term.lock", 0, 0],
                            ["phone", "term.direct", 100, 100],
                            ["phone", "usage.layout", 100, 100],
                            ["wide", "key.dollar", 0, 0],
                            ["wide", "key.slash", 5, 0],
                            ["phone", "/compact", 1, 0],
                            ["phone", "pair.termRecent", 1, 0],
                        ],
                    )
            for _ in range(2):
                usage.weekly(root, monday)
            self.assertTrue(usage.unread(root))
            with patch.object(usage, "day", return_value=monday):
                usage.save(root, True, [["phone", "term.links", 1, 0]])
                live, previous = usage.handle(root, True, {"report": True})["periods"]
            self.assertFalse(usage.unread(root))
            self.assertEqual(previous["start"], "2026-12-21")
            self.assertEqual(previous["phone"]["counts"]["term.links"], [20, 4, 20])
            self.assertEqual(live["phone"]["counts"]["term.links"], [21, 5, 20])
            tips = " ".join(previous["phone"]["tips"])
            self.assertIn("/compact", tips)
            self.assertIn("hold + to open Recent", tips)
            self.assertIn("Larger text", tips)
            self.assertNotIn("Lock", tips)
            self.assertNotIn("Direct input", tips)
            self.assertNotIn("Layout", tips)
            self.assertIn("Links", tips)
            self.assertNotIn("Dollar sign", tips)
            wide = " ".join(previous["wide"]["tips"])
            self.assertIn("Dollar sign", wide)
            self.assertIn("Slash", wide)
            usage.weekly(root, monday + timedelta(days=36))
            with usage.database(root) as db:
                for table in ("weeks", "counts"):
                    self.assertEqual(
                        db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0
                    )

    def test_terminal_entry_and_lock(self):
        with patch.dict(
            os.environ,
            {
                "TERM_OWNER": "alpha",
                "TERM_ORIGIN": "https://terminal.example.com",
                "TERM_GRANTS": str(base),
            },
        ):
            self.login()
            self.assertTrue(self.call("profile").json["terminal"])
            launch = self.call("terminal", {}).json["url"].split("#")[1]
            self.assertTrue((base / web.digest(launch)).exists())
            second = self.call("terminal", {}).json["url"].split("#")[1]
            self.assertEqual(launch.split(".")[0], second.split(".")[0])
            self.assertNotEqual(launch, second)
            self.assertNotIn(self.headers["X-Session"], launch)
            self.call("logout", {})
            self.assertTrue((base / "locked").exists())
            self.login("beta")
            self.assertFalse(self.call("profile").json["terminal"])
            self.assertEqual(self.call("terminal", {"name": "alpha"}).status_code, 403)

    def test_artifact_isolation_retention_and_attachment(self):
        self.login()

        def upload(content, **headers):
            return self.client.post(
                "/api/artifacts/upload", base_url=origin,
                headers={**self.headers, "X-Filename": "budget.txt", **headers},
                content_type="application/octet-stream", data=content,
            )

        def library(action="list", **data):
            return self.call("artifacts", {"action": action, **data})

        self.assertEqual(upload(b"", **{"X-Revision": "42"}).status_code, 409)
        self.assertEqual(upload(b"", **{"X-Session": "other"}).status_code, 403)
        self.assertEqual(upload(b"").status_code, 400)
        ref = upload(b"attachment only").json["id"]
        self.assertEqual(upload(b"attachment only", **{"X-Revision": "0"}).json["id"], ref)
        item, = library().json["items"]
        self.assertEqual({r["source"] for r in item["uses"]}, {"Chat 1", "Upload"})
        self.assertEqual(library("get", id=ref).data, b"attachment only")
        self.assertEqual(library("thumbnails", ids=[ref]).json[ref], {"text": "attachment only"})
        self.assertEqual(library("thumbnails", ids=[ref] * 9).status_code, 400)
        self.assertEqual(library("thumbnails", ids=["invalid"]).status_code, 400)
        broken = upload(b"broken", **{"X-Filename": "invalid.jpg"}).json["id"]
        self.assertEqual(library("thumbnails", ids=[broken, ref]).json, {ref: {"text": "attachment only"}})
        with patch.object(web, "bridge", return_value=({"reply": "ok"}, 200)) as send:
            self.call("chat", {"message": "Read this", "artifact": ref})
            self.assertIn("attachment only", send.call_args.args[1]["prompt"])
            self.call("chat", {"message": "And now?"})
            self.assertNotIn("attachment only", send.call_args.args[1]["prompt"])
            self.assertNotIn("attachment only", self.call("history").text)
        self.assertTrue(library("save", id=ref, saved=True).json["ok"])
        library("rename", id=ref, title="New title")
        upload(b"expires")
        with web.artifacts.library(web.artifacts.member_path(web.STATE, "alpha")) as db:
            db.execute("UPDATE files SET stamp=0")
        saved, = library().json["items"]
        self.assertEqual(saved["title"], "New title")
        self.call("logout", {})
        self.assertEqual(library("get", id=ref).status_code, 401)
        self.login("beta")
        self.assertFalse(library(name="alpha").json["items"])
        self.assertEqual(library("thumbnails", ids=[ref], name="alpha").json, {})
        for action in ("get", "delete", "save"):
            self.assertEqual(library(action, id=ref, saved=True, name="alpha").status_code, 404)
        self.assertEqual(self.call("chat", {"message":"read", "artifact":ref}).status_code, 404)
        other = upload(b"attachment only").json["id"]
        self.assertNotEqual(other, ref)
        self.assertTrue(library("delete", id=other).json["ok"])
        self.assertEqual(library("get", id=other).status_code, 404)

    @patch.dict(os.environ, BOPBOP_HOME_CLOUD_MEMBERS="alpha", BOPBOP_HOME_CLOUD="codex")
    def test_image_with_cloud_selection_stays_local(self):
        self.login()
        self.call("settings", {"service": "model", "model": "cloud:codex"})
        image = web.io.BytesIO()
        web.Image.new("RGB", (8,8)).save(image, format="JPEG")
        body = {"message": "test", "model": "cloud:codex", "revision": 1,
                "image": web.base64.b64encode(image.getvalue()).decode()}
        with patch.object(web, "bridge", return_value=({"reply": "local"}, 200)) as local, patch.object(
                web, "cloud_chat", return_value=({"reply":"cloud"}, 200)) as cloud:
            self.assertEqual(self.call("vision", body).status_code, 400)
            self.assertEqual(self.call("vision", dict(body, localVision=web.VISION)).json["reply"], "local")
            self.assertEqual(local.call_args.args[1]["model"], web.VISION)
            cloud.assert_not_called()
            self.call("chat", {"message":"hello", "model":"cloud:codex"})
            self.assertNotIn("local", cloud.call_args.args[1])
            self.assertEqual(self.call("profile").json["model"], "cloud:codex")

    @patch.dict(os.environ, BOPBOP_HOME_CLOUD_MEMBERS="alpha beta", BOPBOP_HOME_CLOUD="claude")
    def test_connected_lookup_draft_and_member_boundary(self):
        self.login()
        feed = web.json.loads((base / "feed").read_text())
        feed["profiles"]["alpha"]["stirberry"] = {"recipes":[
            {"name":"Smoked garden squash", "time":"1–2 hours including rest", "date":"2026-01-02"}
        ]}
        (base/"feed").write_text(web.json.dumps(feed))
        tomorrow = (web.datetime.now(web.apps.ZONE)+web.timedelta(days=1)).date()
        events = [{"name":"Gallery opening","start":f"{tomorrow}T17:00:00","end":f"{tomorrow}T18:00:00"}]
        def connector(action, **kwargs):
            if action=="create":
                self.assertEqual(kwargs["draft"]["title"], "Start Smoked garden squash")
                self.assertEqual(kwargs["draft"]["binding"], "server-only")
                return {"created":True}
            return {"linked":True, "writable":True, "binding":"server-only","calendar":events}

        with patch.object(web,"google_request",side_effect=connector) as google, patch.object(
            web,"cloud_chat",return_value=({"reply":'BOPBOP_LOOKUP {"apps":["shredly"]}'},200)
        ) as send:
            model="cloud:claude"
            self.call("settings",{"service":"model","model":model})
            self.assertNotIn("garden squash",self.call("profile").text)
            question="Use my garden squash recipe tomorrow well before Gallery opening. Can you add a calendar event?"
            answer=self.call("chat",{"message":question,"model":model})
            send.assert_not_called()
            self.assertNotIn("server-only",answer.text)
            self.assertNotIn("server-only",self.call("history").text)
            self.assertIn("1:30 PM",answer.json["reply"])
            ref=answer.json["draft"]["id"]
            self.assertFalse(any(c.args[0]=="create" for c in google.call_args_list))
            self.assertEqual(self.call("calendar",{"id":ref}).status_code,400)
            result=self.call("chat",{"message":"How am I doing with my training?","model":model})
            self.assertTrue(result.json["plain"])
            self.assertIn("first",result.json["reply"])
            payload=send.call_args.args[1]
            for secret in ("garden squash","Gallery opening","first","server-only"):
                self.assertNotIn(secret,payload)
            self.assertIn("stirberry",web.json.loads(payload)["apps"]["enabled"])
            for _ in range(2):
                self.assertTrue(self.call("calendar",{"id":ref,"confirmed":True,"title":"tampered"}).json["ok"])
            self.assertEqual(sum(c.args[0]=="create" for c in google.call_args_list),1)
            self.call("settings",{"service":"stirberry","enabled":False})
            self.assertIn("unavailable",self.call("chat",{"message":question,"model":model}).json["reply"])
            self.login("beta")
            self.assertEqual(self.call("calendar",{"id":ref,"confirmed":True}).status_code,404)
            self.assertIn("unavailable",self.call("chat",{"message":question}).json["reply"])
