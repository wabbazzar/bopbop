"""Exercise trusted sibling app checkouts with disposable data only."""

import argparse
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.household import bridge, connector, test_tools


def cookbook(repo):
    sys.path.insert(0, str(repo))
    spec = importlib.util.spec_from_file_location("cookbook", repo / "server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)

    class Quiet(server.Handler):
        def log_message(self, *args):
            pass

    fixture = test_tools.Household()
    fixture.setUp()
    try:
        root = test_tools.fixture.base
        (root / "src").mkdir(exist_ok=True)
        titles = ["Garden squash", "Salted squash"] + [f"Bread {n}" for n in range(310)]
        rows = [
            {
                "id": "a" + str(n),
                "title": title,
                "ingredients": [{"item": "flour", "quantity": "1 cup"}],
                "steps": ["Beat"],
                "notes": ["same", "same"],
            }
            for n, title in enumerate(titles)
        ]
        (root / "src/field-data.json").write_text(json.dumps(rows))
        server.ROOT = root
        server.initialize(root / "test.db")
        with ThreadingHTTPServer(("127.0.0.1", 0), Quiet) as http:
            http.db_path = root / "test.db"
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                base = "http://127.0.0.1:" + str(http.server_port)
                os.environ["STIRBERRY_URL"] = base
                for path in ("/api/recipes", "/api/cookbook?id=a0&section=notes"):
                    start = time.perf_counter()
                    response = httpx.get(
                        base + path, trust_env=False
                    ).raise_for_status()
                    print(
                        path,
                        len(response.content),
                        "bytes",
                        round((time.perf_counter() - start) * 1000, 1),
                        "ms",
                    )

                def send(route, payload):
                    if route != "cookbook":
                        raise AssertionError("Only the isolated cookbook may be called")
                    response = bridge.app.test_client().post("/cookbook", json=payload)
                    return response.json, response.status_code

                fixture.bridge.side_effect = send
                feed = root / "feed"
                data = json.loads(feed.read_text())
                data["bindings"] = {"alpha": {"stirberry": "sample-cookbook"}}
                data["profiles"]["alpha"]["stirberry"]["recipes"] = [
                    {"id": row["id"], "name": row["title"]} for row in rows[:2]
                ]
                feed.write_text(json.dumps(data))
                for model in [*test_tools.models.MODELS, *test_tools.models.CLOUD]:
                    fixture.call("settings", {"service": "model", "model": model})
                    fixture.model = model
                    fixture.assertIn(
                        "Beat",
                        fixture.chat("Find my Stirberry recipe for garden squash"),
                    )
                    fixture.assertIn("1 cup flour", fixture.chat("Show ingredients"))
                    one = fixture.chat("Add a note: same")
                    two = fixture.chat("Add a note: same")
                    fixture.assertIn("Saved in Stirberry", one)
                    fixture.assertIn("Saved in Stirberry", two)
                    fixture.assertNotEqual(one, two)
                    fixture.assertEqual(
                        fixture.chat("Show the latest notes"),
                        "Garden squash · Kitchen notes\nsame",
                    )
                    fixture.assertIn(
                        "Which Stirberry recipe?",
                        fixture.chat("Add a note for squash: less salt"),
                    )
                    fixture.assertIn(
                        "Saved in Stirberry", fixture.chat("Garden squash")
                    )
                    fixture.assertIn(
                        "less salt", fixture.chat("What did we change last time?")
                    )
                    fixture.assertIn(
                        "Nothing saved",
                        fixture.chat("Draft a note for Stirberry: more salt"),
                    )
                    fixture.assertIn(
                        "less salt", fixture.chat("What did we change last time?")
                    )
                    fixture.call(
                        "history",
                        {
                            "action": "new",
                            "revision": fixture.call("history").json["revision"],
                        },
                    )
                    # Only the opening conversation is simulated. Every cookbook operation
                    # goes through the real HTTP interface and a disposable database.
                    with (
                        patch.object(
                            test_tools.web,
                            "bridge",
                            return_value=({"reply": "Sounds good."}, 200),
                        ),
                        patch.object(
                            test_tools.web,
                            "cloud_chat",
                            return_value=({"reply": "Sounds good."}, 200),
                        ),
                    ):
                        fixture.assertEqual(
                            fixture.chat("I cooked Salted squash for dinner."),
                            "Sounds good.",
                        )
                    fixture.chat("Gmail unread count")
                    fixture.chat("Quizly due by deck")
                    fixture.assertIn(
                        "Saved in Stirberry",
                        fixture.chat(
                            "Pull up the recipe and add a note that the crust needed another five minutes."
                        ),
                    )
                    fixture.assertIn(
                        "another five minutes",
                        fixture.chat("What did we change last time?"),
                    )
                    print(model, "cookbook workflow verified without inference")
                with closing(sqlite3.connect(root / "test.db")) as db:
                    expected = [
                        ("a0", "same"),
                        ("a0", "same"),
                        ("a0", "less salt"),
                        ("a1", "the crust needed another five minutes."),
                    ]
                    fixture.assertEqual(
                        db.execute(
                            "select recipe_id,text from notes order by rowid"
                        ).fetchall(),
                        expected
                        * (
                            len(test_tools.models.MODELS) + len(test_tools.models.CLOUD)
                        ),
                    )
            finally:
                http.shutdown()
                thread.join()
    finally:
        fixture.doCleanups()


def workouts(repo):
    src = repo / "mcp-server"
    with tempfile.TemporaryDirectory() as tmp:
        dbpath = Path(tmp) / "shred.db"
        with closing(sqlite3.connect(dbpath)) as db:
            schema = (
                (src / "tests/helpers/test-db.ts")
                .read_text()
                .split("db.exec(`")[1]
                .split("`")[0]
            )
            db.executescript(schema.split("CREATE TABLE reel_jobs")[0])
            db.execute(
                "insert into users values('user','alpha','x','user','Alpha',NULL,'','','',0)"
            )
            db.execute(
                "insert into schedules values('one','user',?,'',0,1,'',NULL)",
                (
                    json.dumps(
                        {
                            "name": "Hotel workout",
                            "kind": "workout",
                            "weeks": 1,
                            "days": {"1": {"exercises": []}},
                        }
                    ),
                ),
            )
            for n in (1, 2):
                db.execute(
                    """insert into history_rows(id,user_id,date,timestamp,workout_program_id,week_number,day_number,exercise_name,exercise_order,is_compound_parent,set_number,reps,completed,stored_at,synced_at)
                values(?,'user',date('now',?),datetime('now'),'one',1,1,'Squat',1,0,1,?,1,'','')""",
                    (n, "-" + str(n) + " days", 10 * n),
                )
            db.commit()
        config = {
            "alpha": {
                "shredly": {
                    "command": [shutil.which("node"), str(src / "dist/index.js")],
                    "env": {"SHREDLY_DB_PATH": str(dbpath), "SHREDLY_USER_ID": "user"},
                    "allow": [
                        "get_user_history",
                        "get_user_context",
                        "get_user_schedule",
                        "schedule_workout_on_date",
                    ],
                }
            }
        }

        def invoke(name, args=None):
            return connector.execute(
                config,
                {
                    "member": "alpha",
                    "app": "shredly",
                    "tool": name,
                    "arguments": args or {},
                },
            )

        assert [r["reps"] for r in invoke("get_user_history")["rows"]] == [10, 20]
        assert invoke("get_user_context")["workouts"] == [
            {"name": "Hotel workout", "id": "one"}
        ]
        today = invoke("get_user_context")["today"]
        invoke("schedule_workout_on_date", {"date": today, "scheduleId": "one"})
        assert [w["title"] for w in invoke("get_user_context")["todayWorkouts"]] == [
            "Hotel workout"
        ]
        for _ in range(2):
            result = invoke(
                "schedule_workout_on_date", {"date": "2035-01-02", "scheduleId": "one"}
            )
            assert result == {"date": "2035-01-02", "scheduleId": "one", "saved": True}
        fixture = test_tools.Household()
        fixture.setUp()
        try:

            def call(owner, app, name, args):
                assert (owner, app) == ("alpha", "shredly")
                return invoke(name, args)

            fixture.connector.side_effect = call
            trip = test_tools.fixture.base / "feed"
            before = trip.read_bytes()
            for model in [*test_tools.models.MODELS, *test_tools.models.CLOUD]:
                fixture.call("settings", {"service": "model", "model": model})
                fixture.model = model
                fixture.assertIn(
                    "Hotel workout", fixture.chat("What workout do I have today?")
                )
                fixture.assertIn(
                    "-10 reps", fixture.chat("Compare my last two workouts")
                )
                fixture.assertIn(
                    "Scheduled Hotel workout on 2035-05-03",
                    fixture.chat(
                        "Check when I get home from my trip and put my saved hotel workout on the next morning."
                    ),
                )
                assert trip.read_bytes() == before
                print(model, "trip fixture to Shredly MCP verified without inference")
        finally:
            fixture.doCleanups()
        with closing(sqlite3.connect(dbpath)) as db:
            saved = json.loads(
                db.execute("select schedule_json from schedules").fetchone()[0]
            )
            assert saved["scheduleMetadata"]["scheduledDates"] == [
                today,
                "2035-01-02",
                "2035-05-03",
            ]
        # Start the standalone app's context reader in a separate process.
        # Read only the synthetic file, with no operator credentials or model.
        model = subprocess.run(
            [
                shutil.which("node"),
                "-e",
                """
const assert = require("node:assert/strict");
require("tsx/cjs");
const db = new (require("better-sqlite3"))(process.argv[1], {readonly:true, fileMustExist:true});
const {readUserContext} = require("./src/lib/server/chat/userContextReader.ts");
const {buildSystemPrompt} = require("./src/lib/server/chat/systemPrompt.ts");
for (const date of ["2035-01-02","2035-05-03","2035-05-04"]) {
    const ctx = readUserContext(db,"user",new Date(date+"T12:00:00"));
    const hits = ctx.todayWorkouts.filter(w=>w.scheduleId==="one");
    assert.equal(hits.length, date==="2035-05-04" ? 0 : 1);
    if(hits.length) assert.ok(buildSystemPrompt(ctx).includes("schedule Hotel workout, id=one"));
}
db.close();
process.stdout.write(require("./src/lib/server/chat/deepseekRoute.ts").DEEPSEEK_MODEL);
""",
                str(dbpath),
            ],
            cwd=repo,
            env={"PATH": os.environ["PATH"], "HOME": tmp, "TZ": "America/Chicago"},
            timeout=15,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
        ).stdout
        print(
            "Shredly history, library, repeated scheduling and standalone prompt verified"
        )
        advice_guards(repo, dbpath, model)


def advice_guards(repo, dbpath, model):
    """Use the installed app's real router with no live account, CLI or key."""
    directory = dbpath.parent
    (directory / "members.json").write_text(json.dumps({"alpha": "user"}))
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(directory),
        "CREDENTIALS_DIRECTORY": str(directory),
        "SHREDLY_DB_PATH": str(dbpath),
        "SHREDLY_CHAT_SPEND_DIR": str(directory),
        "SHREDLY_CHAT_OPENROUTER_CAP_USD": "1",
        "SHREDLY_CHAT_MODEL": "deepseek",
        "SHREDLY_CLAUDE_BIN": shutil.which("false"),
        "ADVICE_MODEL_ID": model,
    }
    worker = Path(connector.__file__).with_name("shredly-advice.mjs")

    def blocked(stage, member="alpha", **overrides):
        request = {
            "member": member,
            "app": "shredly",
            "tool": "consult",
            "arguments": {"question": "What workout would you suggest?"},
        }
        result = subprocess.run(
            [shutil.which("node"), str(worker)],
            cwd=repo,
            env={**env, **overrides},
            input=json.dumps(request) + "\n",
            text=True,
            capture_output=True,
            timeout=15,
            check=True,
        )
        assert json.loads(result.stdout) == {}
        assert f"Consultation unavailable {stage} " in result.stderr, result.stderr

    blocked("scope", member="unlinked")
    blocked("policy", SHREDLY_CHAT_MODEL="sonnet")
    blocked("policy", ADVICE_MODEL_ID="unapproved")
    with closing(sqlite3.connect(dbpath)) as db:
        db.execute("alter table users add column chat_message_quota integer")
        db.commit()
        blocked("access")
        db.execute("update users set chat_enabled=1, chat_message_quota=1")
        db.commit()
        blocked("access")
        db.execute("update users set chat_message_quota=null")
        db.commit()
    blocked("route")
    (directory / "openrouter.key").write_text("fixture")
    month = time.strftime("%Y-%m", time.gmtime())
    (directory / f"openrouter-{month}.jsonl").write_text('{"costUsd":1}\n')
    blocked("route")
    print("Shredly mapping, model, access, quota, missing key and spend cap verified")


def memos(repo):
    """Start the actual stdio server with an isolated, loopback-only test API."""
    saved = []

    class Store(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, data):
            if self.headers.get("Authorization") != "Bearer fixture":
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path != "/api/v1/memos" or body != {
                "content": "Plant basil",
                "visibility": "PRIVATE",
            }:
                self.send_error(400)
                return
            saved.append(dict(body, creator="users/7", name="memos/one"))
            self.respond(saved[-1])

        def do_GET(self):
            url = urlsplit(self.path)
            params = parse_qs(url.query)
            if url.path == "/api/v1/memos/one":
                return self.respond(saved[0])
            if url.path != "/api/v1/memos" or params.get("filter") != [
                'creator_id == 7 && content.contains("basil")'
            ]:
                self.send_error(400)
                return
            self.respond(
                {
                    "memos": [
                        *saved,
                        {
                            "creator": "users/8",
                            "name": "memos/two",
                            "content": "Another member",
                        },
                    ]
                }
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Store) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        fixture = test_tools.Household()
        fixture.setUp()
        try:
            config = {
                "alpha": {
                    "memos": {
                        "command": [
                            str(repo / ".venv/bin/fastmcp"),
                            "run",
                            str(repo / "server.py"),
                        ],
                        "env": {
                            "MEMOS_BASE_URL": "http://127.0.0.1:"
                            + str(http.server_port),
                            "MEMOS_API_TOKEN": "fixture",
                            "HOME": str(test_tools.fixture.base),
                        },
                        "creator": "7",
                        "allow": ["create_memo", "search_memos", "get_memo"],
                    }
                }
            }

            def call(owner, app, name, args):
                return connector.execute(
                    config,
                    {"member": owner, "app": app, "tool": name, "arguments": args},
                )

            fixture.connector.side_effect = call
            fixture.assertIn(
                "Saved private memo", fixture.chat("Save a private memo: Plant basil")
            )
            fixture.assertEqual(fixture.chat("Search Memos for basil"), "Plant basil")
            fixture.assertEqual(
                fixture.chat("Read the first memo"), "Memos · Plant basil"
            )
            fixture.assertEqual(len(saved), 1)
            print("Memos MCP private save and filtered search verified on test API")
        finally:
            fixture.doCleanups()
            http.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stirberry", type=Path, required=True)
    parser.add_argument("--shredly", type=Path, required=True)
    parser.add_argument("--memos", type=Path)
    options = parser.parse_args()
    if options.memos:
        memos(options.memos.resolve())
    cookbook(options.stirberry.resolve())
    workouts(options.shredly.resolve())
