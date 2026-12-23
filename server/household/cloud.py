"""One bounded chat request per socket activation, with one provider's credentials."""

import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

if __package__:
    from .apps import LABELS, SYSTEM
    from .models import CLOUD, ROUTER, provider
else:
    from apps import LABELS, SYSTEM
    from models import CLOUD, ROUTER, provider


API = "https://openrouter.ai/api/v1"


def validate(target, data):
    model = data["model"]
    body = data["prompt"]
    if model not in CLOUD or provider(model) != target or set(data) != {"model", "prompt"}:
        raise ValueError
    if "apps" in body:
        apps=body["apps"]
        if not isinstance(apps,dict) or set(apps)!={"enabled","today"} or not isinstance(apps["enabled"],list):
            raise ValueError
        from datetime import date
        date.fromisoformat(apps["today"])
        if len(apps["enabled"])>len(LABELS) or any(k not in LABELS for k in apps["enabled"]):
            raise ValueError
    if set(body)-{"apps"} != {"message", "prior_chat"}:
        raise ValueError
    text, prior = body["message"], body["prior_chat"]
    if not isinstance(text, str) or not text.strip() or len(text) > 3000:
        raise ValueError
    if not isinstance(prior, list) or len(prior) > 4 or len(json.dumps(prior, ensure_ascii=False, separators=(",", ":"))) > 6000:
        raise ValueError
    for turn in prior:
        if set(turn) != {"user", "reply"} or not all(isinstance(v, str) for v in turn.values()):
            raise ValueError
    return model, body


def openrouter(model, body, credential):
    # "only" prefix-matches provider variants. Refuse any unverified sibling.
    with httpx.Client(trust_env=False, timeout=60) as client:
        catalog = client.get(API + "/endpoints/zdr", timeout=8).raise_for_status().json()["data"]
        routes = [
            r for r in catalog if r["model_id"] == ROUTER[model]
            and r["tag"].split("/")[0] == "groq"
        ]
        if not any(r["tag"] == "groq" and r["status"] == 0 for r in routes) or any(
            r.get("safety_retention") is not False for r in routes
        ):
            raise ValueError
        messages = [{"role": "system", "content": SYSTEM}]
        for pair in body["prior_chat"]:
            messages.extend([
                {"role": "user", "content": pair["user"]},
                {"role": "assistant", "content": pair["reply"]},
            ])
        message = body["message"]
        if "apps" in body:
            message = json.dumps({"apps":body["apps"],"message":message},ensure_ascii=False)
        messages.append({"role": "user", "content": message})
        result = client.post(
            API + "/chat/completions",
            headers={"Authorization": "Bearer " + credential.read_text().strip()},
            json={
                "model": ROUTER[model], "messages": messages, "max_tokens": 1800,
                "store": False,
                "provider": {"only": ["groq"], "allow_fallbacks": False,
                             "zdr": True, "data_collection": "deny"},
            },
        ).raise_for_status().json()
        return result["choices"][0]["message"]["content"]


def plan(target, body, credential, home):
    # The child receives no inherited API keys, account settings or project files.
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8"}
    binary = "/run/bop-cli"
    if target == "claude":
        config = home / ".claude"
        config.mkdir()
        (config / ".credentials.json").symlink_to(credential)
        env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
        args = [binary, "-p", "--safe-mode", "--restricted", "--tools", "",
                "--strict-mcp-config", "--no-session-persistence", "--system-prompt", SYSTEM]
    elif target == "codex":
        config = home / ".codex"
        config.mkdir()
        (config / "auth.json").symlink_to(credential)
        args = [binary, "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                "--skip-git-repo-check", "--sandbox", "read-only", "--no-subagents",
                "-c", 'web_search="disabled"', "-c", 'forced_login_method="chatgpt"',
                "-c", "developer_instructions=" + json.dumps(SYSTEM)]
        for feature in ("shell_tool", "unified_exec", "apps", "plugins", "hooks", "browser_use",
                        "computer_use", "image_generation", "view_image", "multi_agent", "multi_agent_v2"):
            args.extend(["--disable", feature])
        args.append("-")
    else:
        raise ValueError
    work = home / "empty"
    work.mkdir()
    result = subprocess.run(
        args, input=json.dumps(body, ensure_ascii=False), text=True, cwd=work, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=72, check=True,
    )
    return result.stdout.strip()


def serve(target):
    with socket.socket(fileno=3) as listener:
        conn, _ = listener.accept()
    with conn, conn.makefile("rb") as stream:
        conn.settimeout(6)
        try:
            model, body = validate(target, json.loads(stream.readline(131072)))
            credential = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "login"
            if target == "openrouter":
                reply = openrouter(model, body, credential)
            else:
                with tempfile.TemporaryDirectory() as directory:
                    reply = plan(target, body, credential, Path(directory))
            if not isinstance(reply, str) or not reply.strip() or len(reply) > 16000:
                raise ValueError
            result = {"reply": reply.strip()}
        except Exception as error:
            # HTTP and CLI errors can contain prompts or credentials.
            print("Chat unavailable", type(error).__name__, file=sys.stderr)
            result = {}
        conn.sendall(json.dumps(result).encode() + b"\n")


if __name__ == "__main__":
    serve(sys.argv[1])
