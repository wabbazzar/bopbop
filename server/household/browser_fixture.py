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
        return {"reply": "<emote>happy</emote>Local answer"}, 200
    return {"apps": ["YouTube"], "app": "Home", "power": True}, 200


def main():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        os.environ.update(
            STATE_DIRECTORY=tmp,
            WEB_ROOT=str(root / "build"),
            ORIGIN="https://localhost",
            FEED=str(dest / "feed"),
        )
        import web

        web.bridge = bridge
        profiles = {}
        for name in ("alpha", "beta"):
            enroll(dest / "accounts.db", name, dest / name)
            profiles[name] = {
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
