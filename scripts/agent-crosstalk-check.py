#!/usr/bin/env python3
"""Live acceptance for agent-sessions: real Claude, Codex and Hermes sessions
message each other in every direction.

Starts one throwaway tmux session per agent in a temporary directory, with
state reporting wired into temporary copies of each agent's configuration (the
user's own configuration is read for credentials only and never modified).
For each of the six ordered pairs it asks the sending agent to run
`agent-sessions send <receiver> ...` itself, and passes only when the receiver's
prompt hook acknowledges that message with the correct sender.

Spends real model turns (about a dozen short ones). Exit 0 = all six delivered.
"""
import itertools
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
sys.path.insert(0, str(BIN))
import agent_sessions as core  # noqa: E402

AGENTS = ("claude", "codex", "hermes")
TURN_TIMEOUT = float(os.environ.get("CROSSTALK_TURN_TIMEOUT", "240"))


def tmux(*argv):
    return subprocess.run([core.tmux_bin(), *argv], capture_output=True, text=True, timeout=15)


def screen(name):
    return tmux("capture-pane", "-p", "-t", name + ":0.0").stdout


def prepare(root):
    project, state = root / "proj", root / "state"
    (project / ".claude").mkdir(parents=True)
    state.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    _, text = core.wire_claude(project / ".claude" / "settings.json", core.hook_command("claude"))
    (project / ".claude" / "settings.json").write_text(text)
    home = Path.home()
    codex_home, hermes_home = root / "codex", root / "hermes"
    codex_home.mkdir()
    hermes_home.mkdir()
    shutil.copy(Path(os.environ.get("CODEX_HOME") or home / ".codex") / "auth.json", codex_home / "auth.json")
    _, text = core.wire_codex(codex_home / "config.toml", core.hook_command("codex"))
    (codex_home / "config.toml").write_text(text)
    source = Path(os.environ.get("HERMES_HOME") or home / ".hermes")
    for name in ("config.yaml", "auth.json", ".env"):
        if (source / name).exists():
            shutil.copy(source / name, hermes_home / name)
    _, text = core.wire_hermes(hermes_home / "config.yaml", core.hook_command("hermes"))
    (hermes_home / "config.yaml").write_text(text)
    for path in root.rglob("*"):
        if path.name in ("auth.json", ".env"):
            path.chmod(0o600)
    env = f"env AGENT_SESSIONS_STATE={state} PATH={BIN}:{os.environ['PATH']}"
    commands = {
        "claude": f"{env} claude --dangerously-skip-permissions",
        "codex": f"{env} CODEX_HOME={codex_home} codex --dangerously-bypass-approvals-and-sandbox "
                 f"--dangerously-bypass-hook-trust",
        "hermes": f"{env} HERMES_HOME={hermes_home} hermes --accept-hooks --yolo",
    }
    return project, state, commands


def start(names, project, commands):
    for agent, name in names.items():
        done = tmux("new-session", "-d", "-s", name, "-x", "120", "-y", "45", "-c", str(project), commands[agent])
        if done.returncode:
            raise SystemExit(f"could not start {agent}: {done.stderr.strip()}")
    deadline = time.time() + 90
    while True:
        rows = {row["name"]: row for row in core.roster(include_untmuxed=False)}
        pending = []
        for agent, name in names.items():
            text = screen(name)
            # Throwaway folder: accept each agent's "trust this folder" dialog.
            if agent == "claude" and "Yes, I trust this folder" in text:
                tmux("send-keys", "-t", name, "Down")
                time.sleep(0.4)
                tmux("send-keys", "-t", name, "Enter")
            elif agent == "codex" and "Trust and continue" in text:
                tmux("send-keys", "-t", name, "Enter")
            if rows.get(name, {}).get("state") != "idle":
                pending.append(name)
        if not pending:
            return
        if time.time() > deadline:
            raise SystemExit("sessions never became idle: " + ", ".join(pending))
        time.sleep(2)


def messages(state):
    out = []
    for path in (state / "messages").glob("*.json"):
        try:
            out.append(json.loads(path.read_text()))
        except ValueError:
            pass
    return out


def main():
    missing = [a for a in AGENTS if not shutil.which(a)]
    if missing:
        raise SystemExit("not installed: " + ", ".join(missing))
    root = Path(tempfile.mkdtemp(prefix="agent-crosstalk-"))
    tag = secrets.token_hex(2)
    names = {agent: f"as-test-{agent}-{tag}" for agent in AGENTS}
    seen = {agent: set() for agent in AGENTS}
    results, failed = [], False
    try:
        project, state, commands = prepare(root)
        os.environ["AGENT_SESSIONS_STATE"] = str(state)
        start(names, project, commands)
        for sender, receiver in itertools.permutations(AGENTS, 2):
            word = "crosstalk-" + secrets.token_hex(3)
            ask = (f"Run this exact shell command once and then stop: "
                   f"agent-sessions send {names[receiver]} 'Reply with the single word ok. Token {word}.'")
            code, first = core.send(names[sender], ask, "crosstalk-check", "agent-crosstalk-check", 30)
            status, got_from = "not sent", ""
            deadline = time.time() + TURN_TIMEOUT
            while code == 0 and time.time() < deadline:
                for row in core.roster(include_untmuxed=False):
                    for agent, name in names.items():
                        if row["name"] == name and row["source"] == "hook":
                            seen[agent].add(row["state"])
                hit = [m for m in messages(state) if word in m.get("text", "") and m["to"]["name"] == names[receiver]]
                if hit:
                    status, got_from = hit[0]["state"], hit[0]["from"].get("session", "")
                    if status == "delivered":
                        break
                time.sleep(1)
            ok = status == "delivered" and got_from == names[sender]
            failed |= not ok
            results.append((sender, receiver, status, got_from == names[sender], first.get("status")))
            print(f"{sender:>6} -> {receiver:<6}  {status:<11} sender-identified={got_from == names[sender]}  "
                  f"(instruction to {sender}: {first.get('status')})", flush=True)
            # let both ends settle before the next pair
            for name in (names[sender], names[receiver]):
                wait_until = time.time() + 120
                while time.time() < wait_until:
                    row = next((r for r in core.roster(include_untmuxed=False) if r["name"] == name), None)
                    if row and row["state"] == "idle":
                        break
                    time.sleep(1)
        for agent in AGENTS:
            reported = sorted(seen[agent])
            good = {"working", "idle"} <= seen[agent]
            failed |= not good
            print(f"{agent}: hook-reported states seen: {', '.join(reported) or 'none'}{'' if good else '  <-- missing'}")
        if failed:
            for agent, name in names.items():
                tail = [line for line in screen(name).splitlines() if line.strip()][-12:]
                print(f"--- {agent} screen ---\n" + "\n".join(tail))
    finally:
        for name in names.values():
            tmux("kill-session", "-t", "=" + name)
        shutil.rmtree(root, ignore_errors=True)
    left = [line for line in tmux("list-sessions", "-F", "#{session_name}").stdout.split() if line in names.values()]
    if left:
        print("sessions left behind: " + ", ".join(left))
        failed = True
    print("PASS: all six directions delivered" if not failed else "FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
