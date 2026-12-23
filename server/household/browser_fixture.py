"""Exercise the public build over loopback TLS with disposable users and a fake bridge."""

import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from enroll import enroll
from werkzeug.serving import make_server


def bridge(route, body):
    if route == "chat":
        mood = "winking" if json.loads(body["prompt"])["message"] == "Wink" else "alert"
        return {"reply": f"<emote>{mood}</emote>Local answer"}, 200
    return {"apps": ["YouTube"], "app": "Home", "power": True}, 200


def main():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        os.environ.update(
            TERM_OWNER="alpha",
            BOPBOP_HOME_CLOUD_MEMBERS="alpha beta",
            BOPBOP_HOME_CLOUD="claude codex openrouter",
            BOPBOP_BUTTON_USAGE="1", TERM_ORIGIN="https://terminal.example.com",
            TERM_GRANTS=tmp,
            STATE_DIRECTORY=tmp,
            WEB_ROOT=str(root / "server/household/build"),
            ORIGIN="https://localhost",
            FEED=str(dest / "feed"),
        )
        import web

        web.bridge = bridge

        def cloud(model, prompt):
            assert set(json.loads(prompt)) == {"message", "prior_chat","apps"}
            return {"reply": "Cloud answer"}, 200

        web.cloud_chat = cloud
        # Exercise callback state without using real OAuth, TV or chat credentials.
        linked = set()

        def fake(action, **args):
            name = web.g.user["name"]
            if (
                action == "finish"
                and args.get("state") == "test-state"
                and args.get("code") == "fixture"
            ):
                linked.add(name)
                return {"ok": True}
            if action == "disconnect":
                linked.discard(name)
                return {"ok": True}
            if name in linked:
                from datetime import datetime,timedelta
                from zoneinfo import ZoneInfo
                event=(datetime.now(ZoneInfo("America/Chicago"))+timedelta(days=1)).replace(hour=18,minute=0,second=0,microsecond=0)
                if action=="create":
                    assert args["draft"]["title"]=="Start Potato gratin"
                    return {"created":True}
                return {
                    "ready": True,
                    "linked": True,
                    "account": name + "@example.com",
                    "mail": 3,
                    "calendar": [{"name":"Gallery evening","start":event.isoformat(),"end":(event+timedelta(hours=2)).isoformat()}],
                    "writable":name=="alpha","binding":"fixture",
                }
            return {"ready": True}

        web.google_request = fake
        profiles = {}
        for name in ("alpha", "beta"):
            enroll(dest / "accounts.db", name, dest / name)
            profiles[name] = {
                "jellyfin": "123 movies · Latest addition: Sample Movie (2026), added 2026-12-20"
                if name == "alpha"
                else None,
                "immich": "111 photos · 3 videos" if name == "alpha" else None,
                "memos": "25 active memos · 1 pinned" if name == "alpha" else None,
                "signal": "Signal bridge online" if name == "alpha" else None,
                "folio": "42 books · Last opened: Sample Novel (5%)"
                if name == "alpha"
                else None,
                "outing": {"idea": "Dinner at the garden"} if name == "alpha" else {},
                "stirberry":{"recipes":[{"name":"Potato gratin","time":"1 hour","date":"2026-01-01"}]} if name=="alpha" else None,
                "shredly": "Workout",
                "bopthere": "Travel",
                "quizly": None if name == "beta" else "Study",
            }
        (dest / "feed").write_text(
            json.dumps({"asof": int(time.time()), "profiles": profiles})
        )
        with make_server(
            "127.0.0.1", 0, web.app, threaded=True, ssl_context="adhoc"
        ) as server:
            web.ORIGIN = "https://127.0.0.1:" + str(server.server_port)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                subprocess.run(
                    ["node", "tests/household.mjs", web.ORIGIN, tmp],
                    cwd=root,
                    check=True,
                    timeout=90,
                )
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
