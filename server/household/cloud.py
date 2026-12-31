"""One bounded chat request per socket activation, with one provider's credentials."""

import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

if __package__:
    from . import search
    from .apps import (
        LABELS, SYSTEM, agent_calls, agent_context, agent_functions, agent_messages, agent_system,
        plan_system, private_context, private_system,
    )
    from .models import CLOUD, ROUTER, provider
else:
    import search
    from apps import (
        LABELS, SYSTEM, agent_calls, agent_context, agent_functions, agent_messages, agent_system,
        plan_system, private_context, private_system,
    )
    from models import CLOUD, ROUTER, provider


API = "https://openrouter.ai/api/v1"


def validate(target, data):
    model = data["model"]
    body = data["prompt"]
    if (
        model not in CLOUD
        or provider(model) != target
        or set(data) - {"model", "prompt", "image"}
    ):
        raise ValueError
    if "image" in data:
        image = data["image"]
        if (
            target not in ("claude", "codex")
            or not isinstance(image, str)
            or not 0 < len(image) <= 5000000
        ):
            raise ValueError
        raw = base64.b64decode(image, validate=True)
        if not raw.startswith(b"\xff\xd8\xff") or not raw.endswith(b"\xff\xd9"):
            raise ValueError
    if "apps" in body:
        apps = body["apps"]
        if (
            not isinstance(apps, dict)
            or set(apps) != {"enabled", "today"}
            or not isinstance(apps["enabled"], list)
        ):
            raise ValueError
        from datetime import date

        date.fromisoformat(apps["today"])
        if len(apps["enabled"]) > len(LABELS) + 1 or any(
            k not in LABELS and k != "web" for k in apps["enabled"]
        ):
            raise ValueError
    if "tool_context" in body:
        private_context(body)
        if "image" in data:
            raise ValueError
    if "agent" in body:
        agent_context(body)
        if "image" in data:
            raise ValueError
    if set(body) - {"apps","tool_context","agent"} != {"message", "prior_chat"}:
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


def openrouter(model, body, credential, usage=None):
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
        messages = [{"role": "system", "content": private_system(body["tool_context"]) if "tool_context" in body else SYSTEM}]
        for pair in body["prior_chat"]:
            messages.extend([
                {"role": "user", "content": pair["user"]},
                {"role": "assistant", "content": pair["reply"]},
            ])
        message = body["message"]
        if "tool_context" in body:
            message=json.dumps(body,ensure_ascii=False)
        elif "apps" in body:
            message = json.dumps({"apps":body["apps"],"message":message},ensure_ascii=False)
        messages.append({"role": "user", "content": message})
        functions = {}
        if "agent" in body:
            messages = agent_messages(body["agent"], body["prior_chat"], message, encoded=True)
            if body["agent"]["tools"]:
                functions = {"tools": agent_functions(body["agent"])}
        def send():
            return client.post(
                API + "/chat/completions",
                headers={"Authorization": "Bearer " + credential.read_text().strip()},
                json={
                    "model": ROUTER[model], "messages": messages, "max_tokens": 1800, **functions,
                    "store": False,
                    "provider": {"only": ["groq"], "allow_fallbacks": False,
                                 "zdr": True, "data_collection": "deny"},
                },
            )

        response = send()
        if functions and response.status_code == 400:
            # The model invented a tool. Let it answer in words. The web worker
            # still checks any claim against real results.
            functions = {}
            response = send()
        result = response.raise_for_status().json()
        # Keep only reported counters. Provider metadata can contain identifiers.
        if usage is not None and type(result.get("usage")) is dict:
            for field,key in (("prompt_tokens","in"),("completion_tokens","out"),("cost","cost")):
                n=result["usage"].get(field)
                if (type(n) is int or (key=="cost" and type(n) is float)) and 0<=n<10**9:
                    usage[key]=n
        answer = result["choices"][0]["message"]
        if functions and answer.get("tool_calls"):
            return agent_calls(answer["tool_calls"])
        return answer["content"]


def plan(target, body, credential, home, image=None):
    stdin = json.dumps(body, ensure_ascii=False)
    # The child receives no inherited API keys, account settings or project files.
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8"}
    binary = "/run/bop-cli"
    enabled = body.get("apps", {}).get("enabled", [])
    native = "web" in enabled
    if "agent" in body:
        native = body["agent"]["web"]
        instructions = agent_system(body["agent"])
    elif "tool_context" in body:
        instructions = private_system(body["tool_context"])
    else:
        instructions = plan_system(enabled)
    if target == "claude":
        config = home / ".claude"
        config.mkdir()
        (config / ".credentials.json").symlink_to(credential)
        env.update(
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1"
        )
        args = [
            binary,
            "-p",
            "--safe-mode",
            "--restricted",
            "--tools",
            "WebSearch" if native else "",
            "--output-format",
            "stream-json",
            "--verbose",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--system-prompt",
            instructions,
        ]
        if native:
            args.extend(["--allowedTools", "WebSearch"])
        if image:
            args.extend(["--input-format", "stream-json"])
            content = [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": image,
                    },
                },
                {"type": "text", "text": stdin},
            ]
            stdin = (
                json.dumps(
                    {"type": "user", "message": {"role": "user", "content": content}}
                )
                + "\n"
            )
    elif target == "codex":
        config = home / ".codex"
        config.mkdir()
        (config / "auth.json").symlink_to(credential)
        args = [
            binary,
            "exec",
            "--json",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--no-subagents",
            "-c",
            'web_search="live"' if native else 'web_search="disabled"',
            "-c",
            'forced_login_method="chatgpt"',
            "-c",
            "developer_instructions=" + json.dumps(instructions),
        ]
        for feature in (
            "shell_tool",
            "unified_exec",
            "apps",
            "plugins",
            "hooks",
            "browser_use",
            "computer_use",
            "image_generation",
            "view_image",
            "multi_agent",
            "multi_agent_v2",
        ):
            args.extend(["--disable", feature])
        if image:
            picture = home / "photo.jpg"
            picture.write_bytes(base64.b64decode(image, validate=True))
            args.extend(["--image", str(picture)])
        args.append("-")
    else:
        raise ValueError
    work = home / "empty"
    work.mkdir()
    result = subprocess.run(
        args,
        input=stdin,
        text=True,
        cwd=work,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=72,
        check=True,
    )
    return search.native_answer(target, result.stdout, native and bool(search.SLASH.match(body["message"])))


def serve(target):
    with socket.socket(fileno=3) as listener:
        conn, _ = listener.accept()
    with conn, conn.makefile("rb") as stream:
        conn.settimeout(6)
        try:
            data = json.loads(stream.readline(5300000))
            credential = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "login"
            model, body = validate(target, data)
            usage = {}
            if target == "openrouter":
                reply = openrouter(model, body, credential, usage)
            else:
                with tempfile.TemporaryDirectory() as directory:
                    reply = plan(
                        target, body, credential, Path(directory), data.get("image")
                    )
            if not isinstance(reply, str) or not reply.strip() or len(reply) > 16000:
                raise ValueError
            result = {"reply": reply.strip()}
            if usage:
                result["usage"] = usage
        except Exception as error:
            # HTTP and CLI errors can contain prompts or credentials.
            print("Chat unavailable", type(error).__name__, file=sys.stderr)
            result = {}
        conn.sendall(json.dumps(result).encode() + b"\n")


if __name__ == "__main__":
    serve(sys.argv[1])
