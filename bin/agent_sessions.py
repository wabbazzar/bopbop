"""Live agent sessions: reported state, roster, and messages with receipts.

Claude Code, Codex and Hermes sessions running in tmux report their own state
through each agent's command hooks (``agent-sessions hook <agent>``). The
roster prefers that report and falls back to reading the screen, labelled as
such, for sessions started before the hooks were installed. Messages are typed
into the target pane with a short id; the target's prompt-submit hook writes
the receipt, so "delivered" means the agent actually received the prompt.

Standard library only. State lives under ``$XDG_STATE_HOME/bopbop/sessions``.
See docs/agent-sessions.md.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

AGENTS = ("claude", "codex", "hermes")
STATES = ("working", "idle", "blocked", "unknown")
MSG_RE = re.compile(r"\[msg ([0-9a-f]{8})\b")
RECEIPT_TTL = 7 * 86400
REMOVE = "gone"

# ---------------------------------------------------------------- hook events
# event name -> state, per agent. A callable gets the payload for the cases
# where the event alone is not enough.
_QUESTION_TOOLS = {"AskUserQuestion", "ExitPlanMode", "clarify"}


def _tool_pre(payload):
    return "blocked" if payload.get("tool_name") in _QUESTION_TOOLS else "working"


def _claude_notification(payload):
    kind = str(payload.get("notification_type") or "")
    if kind in ("permission_prompt", "elicitation_dialog"):
        return "blocked"
    if kind == "idle_prompt":
        return "idle"
    return None


_COMMON = {
    "SessionStart": "idle",
    "UserPromptSubmit": "working",
    "PreToolUse": _tool_pre,
    "PostToolUse": "working",
    "PermissionRequest": "blocked",
    "Stop": "idle",
    "StopFailure": "idle",
    "Interrupt": "idle",
    "SessionEnd": REMOVE,
}
EVENT_STATE = {
    "claude": dict(_COMMON, Notification=_claude_notification),
    "codex": dict(_COMMON),
    "hermes": {
        "on_session_start": "idle",
        "pre_llm_call": "working",
        "pre_tool_call": _tool_pre,
        "post_tool_call": "working",
        "pre_approval_request": "blocked",
        "post_approval_response": "working",
        "post_llm_call": "idle",
        "on_session_end": "idle",
        "on_session_finalize": REMOVE,
    },
}
# Which events carry the text the user (or a note) submitted, and where.
PROMPT_EVENTS = {"claude": "UserPromptSubmit", "codex": "UserPromptSubmit", "hermes": "pre_llm_call"}
# Events each agent is asked to report (matcher-style events take "*").
HOOK_EVENTS = {
    "claude": ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PermissionRequest",
               "Notification", "Stop", "SessionEnd"],
    "codex": ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PermissionRequest",
              "Stop", "SessionEnd"],
    "hermes": ["on_session_start", "pre_llm_call", "pre_tool_call", "post_tool_call",
               "pre_approval_request", "post_approval_response", "post_llm_call", "on_session_end",
               "on_session_finalize"],
}
MATCHER_EVENTS = {"PreToolUse", "PostToolUse", "PermissionRequest", "Notification"}

# ------------------------------------------------------------ screen fallback
# Used only when a pane has no fresh hook report. Anything unmatched is
# "unknown": never assume a screen we do not recognise is safe to type into.
SCREEN_BLOCKED = re.compile(
    r"Enter to select|Do you want to proceed|Would you like to proceed|Press enter to (confirm|continue)"
    r"|Allow command|Do you trust the contents|Yes, I trust this folder|Allow this command"
    r"|Approve\?|\[y/N\]|\(y/n\)|Hooks need review|Choice \["
    r"|Trust this folder\?|Trust and continue|enter to confirm|esc to cancel|enter continue", re.I)
SCREEN_WORKING = re.compile(r"esc to interrupt|Esc to interrupt|ctrl\+c to interrupt|⏳", re.I)
SCREEN_IDLE = {
    "claude": re.compile(r"bypass permissions|shift\+tab to cycle|\? for shortcuts|accept edits on|plan mode on|^\s*❯", re.M),
    "codex": re.compile(r"^\s*›|context left|\? for shortcuts|send\s+⏎|⏎ send", re.M),
    "hermes": re.compile(r"^\s*(❯|>|›)\s|ctrl\+d|/help", re.M | re.I),
}


def screen_state(agent, screen):
    tail = "\n".join([line for line in screen.splitlines() if line.strip()][-25:])
    if SCREEN_BLOCKED.search(tail):
        return "blocked"
    if SCREEN_WORKING.search(tail):
        return "working"
    if SCREEN_IDLE.get(agent, SCREEN_IDLE["claude"]).search(tail):
        return "idle"
    return "unknown"


# ------------------------------------------------------------------- storage
def state_root():
    override = os.environ.get("AGENT_SESSIONS_STATE")
    if override:
        return Path(override)
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "bopbop" / "sessions"


def _pane_file(pane_id):
    return state_root() / "panes" / (re.sub(r"[^0-9A-Za-z]", "", pane_id) + ".json")


def _thread_file(session_id):
    """Codex runs every session's hooks in one shared background server, so a
    Codex hook cannot name its pane. Its state is kept per thread id instead."""
    return state_root() / "threads" / (re.sub(r"[^0-9A-Za-z-]", "", session_id) + ".json")


def _binding_file(session_id):
    return state_root() / "bindings" / (re.sub(r"[^0-9A-Za-z-]", "", session_id) + ".json")


def bind_thread(session_id, pane_id, pid):
    if session_id and pane_id:
        _write_json(_binding_file(session_id), {"pane": pane_id, "pid": pid, "ts": time.time()})


def _msg_file(msg_id):
    return state_root() / "messages" / (msg_id + ".json")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, separators=(",", ":"))
    os.replace(tmp, path)


class _Lock:
    def __init__(self, name):
        self.path = state_root() / (name + ".lock")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.path, "a+")
        fcntl.flock(self.handle, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.handle, fcntl.LOCK_UN)
        self.handle.close()


def _ancestors(limit=8):
    """PIDs above this process: the agent that ran the hook is one of them."""
    out, pid = [], os.getppid()
    for _ in range(limit):
        if pid <= 1:
            break
        out.append(pid)
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
                pid = int(handle.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            try:
                pid = int(subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True,
                                         text=True, timeout=2).stdout.strip() or 0)
            except (OSError, ValueError, subprocess.SubprocessError):
                break
    return out


# ---------------------------------------------------------------------- hook
def hook_prompt_text(agent, payload):
    if agent == "hermes":
        return str((payload.get("extra") or {}).get("user_message") or "")
    return str(payload.get("prompt") or "")


def apply_hook(agent, payload, pane_id, socket="", ancestors=None, now=None):
    """Record one hook event. Returns the new state name, REMOVE, or None."""
    now = time.time() if now is None else now
    event = str(payload.get("hook_event_name") or "")
    rule = EVENT_STATE.get(agent, {}).get(event)
    state = rule(payload) if callable(rule) else rule
    session_id = str(payload.get("session_id") or "")
    if agent == "codex":
        pane_id = ""  # inherited from the shared server, not from this session
    if event == PROMPT_EVENTS.get(agent):
        acknowledge(agent, hook_prompt_text(agent, payload), pane_id, session_id, now)
    if state is None or not (pane_id or (agent == "codex" and session_id)):
        return state
    path = _pane_file(pane_id) if pane_id else _thread_file(session_id)
    with _Lock("panes"):
        if state == REMOVE:
            for gone in [path] + ([_binding_file(session_id)] if not pane_id else []):
                try:
                    gone.unlink()
                except OSError:
                    pass
            return state
        old = _read_json(path) or {}
        if float(old.get("ts") or 0) > now:
            return None  # a newer report is already recorded
        same = old.get("state") == state and old.get("session_id") == payload.get("session_id")
        _write_json(path, {
            "v": 1, "agent": agent, "state": state, "event": event,
            "seq": int(old.get("seq") or 0) + 1, "ts": now,
            "since": old.get("since") if same and old.get("since") else now,
            "session_id": payload.get("session_id") or "", "cwd": payload.get("cwd") or "",
            "pane": pane_id, "socket": socket, "pids": ancestors or [],
            "detail": str(payload.get("tool_name") or payload.get("notification_type") or "")[:60],
        })
    return state


def acknowledge(agent, text, pane_id, session_id, now):
    for msg_id in set(MSG_RE.findall(text or "")):
        path = _msg_file(msg_id)
        with _Lock("messages"):
            msg = _read_json(path)
            if not msg or msg.get("state") == "delivered":
                continue
            to = msg.get("to") or {}
            target_pane = to.get("pane")
            if to.get("agent") != agent or (target_pane and pane_id and target_pane != pane_id):
                continue  # quoted in another session's prompt; not a receipt
            if agent == "codex":
                # The note was typed into a known pane and came back under this
                # thread id: that ties the thread to the pane from now on.
                bind_thread(session_id, target_pane, to.get("pid") or 0)
                pane_id = target_pane
            msg.update(state="delivered", delivered_at=now, ack_session_id=session_id, ack_pane=pane_id)
            _write_json(path, msg)


def cmd_hook(args):
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return 0
        if args.event and not payload.get("hook_event_name"):
            payload["hook_event_name"] = args.event
        socket = (os.environ.get("TMUX") or "").split(",")[0]
        apply_hook(args.agent, payload, os.environ.get("TMUX_PANE", ""), socket, _ancestors())
    except Exception:  # a reporter must never disturb the agent's turn
        pass
    return 0


# ---------------------------------------------------------------------- tmux
def tmux_bin():
    explicit = os.environ.get("AGENT_SESSIONS_TMUX")
    if explicit:
        return explicit
    brew = "/home/linuxbrew/.linuxbrew/bin/tmux"  # leak-allow: standard optional linuxbrew path
    return brew if os.access(brew, os.X_OK) else (shutil.which("tmux") or "tmux")


def tmux(*argv, check=False):
    try:
        done = subprocess.run([tmux_bin(), *argv], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    if check and done.returncode:
        raise RuntimeError(done.stderr.strip() or "tmux failed")
    return done.stdout if done.returncode == 0 else ""


def has_session(name):
    try:
        return subprocess.run([tmux_bin(), "has-session", "-t", "=" + name], capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def process_table():
    try:
        out = subprocess.run(["ps", "-eo", "pid=,ppid=,tty=,args="], capture_output=True, text=True,
                             timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    table = {}
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), parts[2], parts[3])
    return table


_HEADLESS = re.compile(r"\s(-p|--print|exec|-z|--version|hooks|mcp|gateway|serve|doctor)(\s|$)")


def agent_of(args):
    """Which interactive agent a command line is, or ''."""
    words = args.split()
    if not words:
        return ""
    names = [os.path.basename(word) for word in words[:3]]
    for agent in AGENTS:
        if names[0] == agent or (names[0].startswith(("python", "node", "bun")) and agent in names[1:3]):
            return "" if _HEADLESS.search(" " + " ".join(words[1:6]) + " ") else agent
    return ""


def find_agent(pane_pid, table):
    """(agent, pid) for the agent running in a pane: the pane process or a descendant."""
    children = {}
    for pid, (ppid, _tty, _args) in table.items():
        children.setdefault(ppid, []).append(pid)
    queue, seen = [pane_pid], set()
    while queue:
        pid = queue.pop(0)
        if pid in seen or pid not in table:
            continue
        seen.add(pid)
        agent = agent_of(table[pid][2])
        if agent:
            return agent, pid
        queue.extend(sorted(children.get(pid, [])))
    return "", 0


PANE_FMT = "#{session_name}\t#{window_index}.#{pane_index}\t#{pane_id}\t#{pane_pid}\t#{pane_tty}\t#{pane_current_path}"


def roster(include_untmuxed=True, now=None):
    now = time.time() if now is None else now
    table = process_table()
    socket = tmux("display-message", "-p", "#{socket_path}").strip()
    rows, tmux_ttys, codex_panes = [], set(), []
    for line in tmux("list-panes", "-a", "-F", PANE_FMT).splitlines():
        parts = line.split("\t")
        if len(parts) != 6 or not parts[3].isdigit():
            continue
        name, index, pane_id, pane_pid, tty, cwd = parts
        agent, pid = find_agent(int(pane_pid), table)
        if not agent:
            continue
        tmux_ttys.add(tty.replace("/dev/", ""))
        if agent == "codex":
            codex_panes.append((pane_id, pid, cwd))
            report = codex_report(pane_id, pid)
            fresh = bool(report)
        else:
            report = _read_json(_pane_file(pane_id)) or {}
            fresh = (report.get("agent") == agent and pid in (report.get("pids") or [])
                     and (not report.get("socket") or not socket or report.get("socket") == socket))
        row = {"name": name, "agent": agent, "pane": pane_id, "target": f"{name}:{index}", "cwd": cwd,
               "pid": pid, "session_id": report.get("session_id", "") if fresh else ""}
        if fresh and report.get("state") in STATES:
            row.update(state=report["state"], source="hook", since=report.get("since") or report.get("ts"),
                       event=report.get("event", ""), detail=report.get("detail", ""))
        else:
            row.update(state=screen_state(agent, tmux("capture-pane", "-p", "-t", pane_id)), source="screen",
                       since=None, event="", detail="")
        rows.append(row)
    infer_codex_bindings(rows, codex_panes, now)
    if include_untmuxed:
        for pid, (_ppid, tty, args) in sorted(table.items()):
            agent = agent_of(args)
            if not agent or not tty.startswith("pts/") or tty in tmux_ttys:
                continue
            try:
                cwd = os.readlink(f"/proc/{pid}/cwd")
            except OSError:
                cwd = "?"
            rows.append({"name": os.path.basename(cwd), "agent": agent, "pane": "", "target": "", "cwd": cwd,
                         "pid": pid, "session_id": "", "state": "untmuxed", "source": "process", "since": None,
                         "event": "", "detail": "not in tmux"})
    return rows


def codex_report(pane_id, pid):
    folder = state_root() / "bindings"
    for path in folder.glob("*.json") if folder.is_dir() else []:
        bound = _read_json(path) or {}
        if bound.get("pane") == pane_id and bound.get("pid") in (pid, 0):
            report = _read_json(_thread_file(path.stem))
            if report:
                return report
    return {}


def _started(pid):
    try:
        elapsed = subprocess.run(["ps", "-o", "etimes=", "-p", str(pid)], capture_output=True, text=True,
                                 timeout=2).stdout.strip()
        return time.time() - int(elapsed)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def infer_codex_bindings(rows, codex_panes, now):
    """A Codex pane with no bound thread adopts the one unbound thread reporting
    from the same directory, when exactly one pane and one thread fit."""
    unbound_rows = [row for row in rows if row["agent"] == "codex" and row["source"] == "screen"]
    if not unbound_rows:
        return
    folder = state_root() / "threads"
    bound = {p.stem for p in (state_root() / "bindings").glob("*.json")} if (state_root() / "bindings").is_dir() else set()
    threads = {}
    for path in folder.glob("*.json") if folder.is_dir() else []:
        report = _read_json(path)
        if report and path.stem not in bound and now - float(report.get("ts") or 0) < 7 * 86400:
            threads.setdefault(report.get("cwd", ""), []).append(report)
    by_cwd = {}
    for row in unbound_rows:
        by_cwd.setdefault(row["cwd"], []).append(row)
    for cwd, group in by_cwd.items():
        candidates = threads.get(cwd, [])
        if len(group) != 1 or len(candidates) != 1:
            continue
        row, report = group[0], candidates[0]
        if float(report.get("ts") or 0) < _started(row["pid"]):
            continue  # that thread last reported before this session existed
        bind_thread(report["session_id"], row["pane"], row["pid"])
        row.update(state=report["state"], source="hook", since=report.get("since") or report.get("ts"),
                   event=report.get("event", ""), detail=report.get("detail", ""), session_id=report["session_id"])


class Ambiguous(Exception):
    def __init__(self, rows):
        super().__init__("ambiguous")
        self.rows = rows


def resolve(target, rows):
    live = [row for row in rows if row["pane"]]
    if target.startswith("%"):
        named = [row for row in live if row["pane"] == target]
    else:
        named = [row for row in live if row["name"] == target]
    if len(named) == 1:
        return named[0]
    matches = named or [row for row in live if os.path.basename(row["cwd"].rstrip("/")) == target]
    if len(matches) > 1:
        raise Ambiguous(matches)
    return matches[0] if matches else None


def age(since, now=None):
    if not since:
        return ""
    seconds = int((time.time() if now is None else now) - float(since))
    if seconds < 90:
        return f"{max(seconds, 0)}s"
    if seconds < 5400:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h"


# ------------------------------------------------------------------ messages
def sender(explicit, rows):
    if explicit:
        return {"name": explicit, "session": ""}
    thread = os.environ.get("CODEX_THREAD_ID", "")
    if thread:  # inside Codex the pane variable belongs to its shared server
        pane = (_read_json(_binding_file(thread)) or {}).get("pane", "")
        for row in rows:
            if row["agent"] == "codex" and (row["session_id"] == thread or (pane and row["pane"] == pane)):
                return {"name": f"{row['name']} (codex session)", "session": row["name"]}
        return {"name": "a Codex session", "session": ""}
    pane = os.environ.get("TMUX_PANE", "")
    if pane:
        for row in rows:
            if row["pane"] == pane:
                return {"name": f"{row['name']} ({row['agent']} session)", "session": row["name"]}
    return {"name": os.environ.get("CLAUDE_NOTE_FROM") or "the owner", "session": ""}


def cli_name():
    """How another session should invoke this tool: by name when the name on
    PATH is this tool, otherwise by full path."""
    mine = Path(__file__).resolve().with_name("agent-sessions")
    found = shutil.which("agent-sessions")
    return "agent-sessions" if found and Path(found).resolve() == mine else str(mine)


def link_path():
    return Path(os.environ.get("AGENT_SESSIONS_LINK_DIR") or Path.home() / ".local" / "bin") / "agent-sessions"


def link_cli(remove=False, dry_run=False, out=sys.stdout):
    link, mine = link_path(), Path(__file__).resolve().with_name("agent-sessions")
    ours = link.is_symlink() and link.resolve() == mine
    if remove:
        if ours:
            print(f"link: {'would remove' if dry_run else 'removed'} {link}", file=out)
            if not dry_run:
                link.unlink()
        return
    if ours:
        print(f"link: unchanged {link}", file=out)
    elif link.exists() or link.is_symlink():
        print(f"link: {link} exists and is something else; sessions will be told the full path instead", file=out)
    elif not link.parent.is_dir():
        print(f"link: {link.parent} does not exist; sessions will be told the full path instead", file=out)
    else:
        print(f"link: {'would create' if dry_run else 'created'} {link}", file=out)
        if not dry_run:
            link.symlink_to(mine)


def compose(msg_id, text, who, via):
    reply = f' · reply: {cli_name()} send {shlex.quote(who["session"])} "…"' if who.get("session") else ""
    return f"[note from {who['name']} via {via}] {text} [msg {msg_id}{reply}]"


def type_into(pane, text):
    buffer = f"agent-sessions-{os.getpid()}"
    tmux("set-buffer", "-b", buffer, "--", text, check=True)
    tmux("paste-buffer", "-d", "-p", "-b", buffer, "-t", pane, check=True)
    time.sleep(float(os.environ.get("AGENT_SESSIONS_ENTER_DELAY", "0.4")))
    tmux("send-keys", "-t", pane, "Enter", check=True)


def prune_messages(now=None):
    now = time.time() if now is None else now
    folder = state_root() / "messages"
    if not folder.is_dir():
        return
    for path in folder.glob("*.json"):
        try:
            if now - path.stat().st_mtime > RECEIPT_TTL:
                path.unlink()
        except OSError:
            pass


def send(target, text, from_name="", via="", wait=None, force=False, rows=None):
    """Deliver one message. Returns (exit_code, receipt dict)."""
    rows = roster(include_untmuxed=False) if rows is None else rows
    try:
        row = resolve(target, rows)
    except Ambiguous as err:
        return 2, {"status": "ambiguous", "target": target,
                   "matches": [{"name": r["name"], "cwd": r["cwd"], "state": r["state"]} for r in err.rows]}
    if not row:
        return 1, {"status": "no_session", "target": target}
    base = {"target": row["name"], "agent": row["agent"], "cwd": row["cwd"], "pane": row["pane"],
            "target_state": row["state"], "source": row["source"]}
    if row["state"] == "blocked":
        return 3, dict(base, status="blocked")
    if row["state"] == "unknown" and not force:
        return 3, dict(base, status="unknown")
    who = sender(from_name, rows)
    msg_id = secrets.token_hex(4)
    now = time.time()
    record = {"v": 1, "id": msg_id, "from": who, "via": via or os.environ.get("CLAUDE_NOTE_VIA") or "agent-sessions",
              "to": {"name": row["name"], "agent": row["agent"], "pane": row["pane"], "cwd": row["cwd"],
                     "pid": row["pid"]},
              "text": text, "created": now, "state": "typed", "target_state": row["state"]}
    prune_messages(now)
    _write_json(_msg_file(msg_id), record)
    try:
        type_into(row["pane"], compose(msg_id, text, who, record["via"]))
    except RuntimeError as err:
        record.update(state="failed", error=str(err))
        _write_json(_msg_file(msg_id), record)
        return 1, dict(base, status="failed", id=msg_id, error=str(err))
    if wait is None:
        wait = 8.0 if row["state"] in ("idle", "unknown") else 0.0
    deadline = time.time() + wait
    while True:
        current = _read_json(_msg_file(msg_id)) or record
        if current.get("state") == "delivered" or time.time() >= deadline:
            break
        time.sleep(0.2)
    if current.get("state") == "delivered":
        status = "delivered"
    elif row["state"] == "working":
        status = "queued"
    else:
        status = "unconfirmed"
    return 0, dict(base, status=status, id=msg_id, **{"from": who["name"]})


def resume(target, harness="auto", code_dir=None, timeout=45):
    """Start the project's most recent Claude/Codex (or Hermes) session in a new
    tmux session and wait until it can take input. Returns (session, harness, sid)."""
    code_dir = Path(code_dir or os.environ.get("AGENT_SESSIONS_CODE_DIR") or Path.home() / "code")
    project = code_dir / target
    if not project.is_dir():
        raise LookupError(f"no live agent session named '{target}' and no project at {project}")
    munged = re.sub(r"[^0-9A-Za-z]", "-", str(project))
    claude_latest = max((Path.home() / ".claude" / "projects" / munged).glob("*.jsonl"),
                        key=lambda p: p.stat().st_mtime, default=None)
    codex_latest = None
    sessions = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    if sessions.is_dir():
        for rollout in sessions.rglob("*.jsonl"):
            try:
                with open(rollout, "rb") as handle:
                    meta = handle.read(2048).decode("utf-8", "replace")
            except OSError:
                continue
            if f'"cwd":"{project}"' in meta and '"originator":"codex-tui"' in meta:
                if codex_latest is None or rollout.stat().st_mtime > codex_latest.stat().st_mtime:
                    codex_latest = rollout
    if harness == "auto":
        harness = "codex" if codex_latest and (not claude_latest or
                                               codex_latest.stat().st_mtime > claude_latest.stat().st_mtime) else "claude"
    if harness == "claude":
        if not claude_latest:
            raise LookupError(f"no prior Claude session found for {project}")
        sid = claude_latest.stem
        command = ["claude", "--resume", sid, "--dangerously-skip-permissions"]
    elif harness == "codex":
        if not codex_latest:
            raise LookupError(f"no prior interactive Codex session found for {project}")
        with open(codex_latest, encoding="utf-8", errors="replace") as handle:
            found = re.search(r'"session_id":"([^"]+)"', handle.readline())
        if not found:
            raise LookupError(f"could not read Codex session id from {codex_latest}")
        sid = found.group(1)
        command = ["codex", "resume", sid, "--dangerously-bypass-approvals-and-sandbox", "-C", str(project)]
    elif harness == "hermes":
        sid = "latest"
        command = ["hermes", "--continue", "--yolo"]
    else:
        raise ValueError(f"unsupported BOPBOP_NOTE_HARNESS '{harness}' (expected auto, claude, codex, or hermes)")
    session, n = target, 2
    while has_session(session):
        session, n = f"{target}-{n}", n + 1
    tmux("new-session", "-d", "-s", session, "-c", str(project), " ".join(shlex.quote(c) for c in command), check=True)
    deadline = time.time() + timeout
    pane = session + ":0.0"
    while True:
        screen = tmux("capture-pane", "-p", "-t", pane)
        if re.search(r"Yes, I trust this folder|Do you trust the contents of this directory", screen):
            tmux("send-keys", "-t", pane, "Enter")
            time.sleep(2)
            continue
        rows = [row for row in roster(include_untmuxed=False) if row["name"] == session]
        if rows and rows[0]["state"] == "idle":
            break
        if time.time() > deadline:
            raise TimeoutError(f"resumed session '{session}' but its prompt never appeared within {timeout}s — "
                               f"note NOT delivered. Check: tmux attach -t {session}")
        time.sleep(1)
    time.sleep(1)
    return session, harness, sid


# --------------------------------------------------------------- hook wiring
def hook_command(agent):
    return f"{Path(__file__).resolve().with_name('agent-sessions')} hook {agent}"


def _backup(path):
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak-agent-sessions-" + time.strftime("%Y%m%d")))


def wire_claude(path, command, remove=False):
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    hooks = data.setdefault("hooks", {}) if not remove else data.get("hooks", {})
    changed = False
    for event in HOOK_EVENTS["claude"]:
        groups = hooks.get(event, [])
        has = any(h.get("command") == command for g in groups for h in g.get("hooks", []))
        if remove:
            kept = []
            for group in groups:
                inner = [h for h in group.get("hooks", []) if h.get("command") != command]
                if inner:
                    kept.append(dict(group, hooks=inner))
            if kept != groups:
                changed = True
                if kept:
                    hooks[event] = kept
                else:
                    hooks.pop(event, None)
        elif not has:
            group = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
            if event in MATCHER_EVENTS:
                group = dict(matcher="*", **group)
            hooks.setdefault(event, []).append(group)
            changed = True
    if remove and not hooks and "hooks" in data:
        data.pop("hooks")
    return changed, json.dumps(data, indent=2, ensure_ascii=False) + "\n"


_CODEX_MARK = "# agent-sessions state reporting (agent-sessions install-hooks)"


def wire_codex(path, command, remove=False):
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    block = re.compile(r"\n?" + re.escape(_CODEX_MARK) + r"\n\[\[hooks\.\w+\]\]\nmatcher = \"\*\"\n\[\[hooks\.\w+\.hooks\]\]\n"
                       r"type = \"command\"\ncommand = " + re.escape(json.dumps(command)) + r"\n")
    if remove:
        new = block.sub("", text)
        return new != text, new
    present = {m.group(1) for m in re.finditer(
        re.escape(_CODEX_MARK) + r"\n\[\[hooks\.(\w+)\]\]\nmatcher = \"\*\"\n\[\[hooks\.\w+\.hooks\]\]\n"
        r"type = \"command\"\ncommand = " + re.escape(json.dumps(command)) + r"\n", text)}
    added = ""
    for event in HOOK_EVENTS["codex"]:
        if event not in present:
            added += (f"\n{_CODEX_MARK}\n[[hooks.{event}]]\nmatcher = \"*\"\n[[hooks.{event}.hooks]]\n"
                      f"type = \"command\"\ncommand = {json.dumps(command)}\n")
    if not added:
        return False, text
    # Array-of-tables entries must come before any later [table] that is not a
    # hooks table would capture them; appending at end of file is always valid
    # TOML because each entry opens its own table.
    return True, text.rstrip("\n") + "\n" + added if text else added.lstrip("\n")


def wire_hermes(path, command, remove=False):
    lines = path.read_text(encoding="utf-8").split("\n") if path.exists() else []
    entry = [f'    - command: "{command}"', "      timeout: 5"]
    if remove:
        out, i, changed = [], 0, False
        while i < len(lines):
            if lines[i] == entry[0]:
                i += 2 if i + 1 < len(lines) and lines[i + 1] == entry[1] else 1
                changed = True
                continue
            out.append(lines[i])
            i += 1
        # drop events and a hooks block left empty by the removal
        cleaned = []
        for j, line in enumerate(out):
            nxt = out[j + 1] if j + 1 < len(out) else ""
            if re.fullmatch(r"  [a-z_]+:", line) and not nxt.startswith("    "):
                continue
            cleaned.append(line)
        final = []
        for j, line in enumerate(cleaned):
            nxt = cleaned[j + 1] if j + 1 < len(cleaned) else ""
            if line == "hooks:" and not nxt.startswith("  "):
                continue
            final.append(line)
        return changed, "\n".join(final)
    try:
        start = lines.index("hooks:")
    except ValueError:
        start = None
    if start is None:
        body = lines[:-1] if lines and lines[-1] == "" else lines
        block = ["hooks:"]
        for event in HOOK_EVENTS["hermes"]:
            block += [f"  {event}:"] + entry
        return True, "\n".join(body + ([""] if body else []) + block + [""])
    end = start + 1
    while end < len(lines) and (lines[end].startswith((" ", "#")) or lines[end] == ""):
        end += 1
    while end > start + 1 and lines[end - 1] == "":
        end -= 1
    section, changed = lines[start + 1:end], False
    for event in HOOK_EVENTS["hermes"]:
        header = f"  {event}:"
        if header in section:
            at = section.index(header)
            stop = at + 1
            while stop < len(section) and section[stop].startswith("    "):
                stop += 1
            if entry[0] not in section[at + 1:stop]:
                section[stop:stop] = entry
                changed = True
        else:
            section += [header] + entry
            changed = True
    return changed, "\n".join(lines[:start + 1] + section + lines[end:])


def hermes_allow(path, command, remove=False):
    data = _read_json(path) or {}
    approvals = [a for a in data.get("approvals", []) if isinstance(a, dict)]
    kept = [a for a in approvals if a.get("command") != command]
    if not remove:
        have = {a.get("event") for a in approvals if a.get("command") == command}
        if have >= set(HOOK_EVENTS["hermes"]):
            return False, ""
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        script = Path(command.split()[0])
        mtime = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(script.stat().st_mtime)) if script.exists() else None
        kept += [{"event": e, "command": command, "approved_at": stamp, "script_mtime_at_approval": mtime}
                 for e in HOOK_EVENTS["hermes"]]
    elif len(kept) == len(approvals):
        return False, ""
    data["approvals"] = kept
    return True, json.dumps(data, indent=2) + "\n"


def config_paths():
    home = Path.home()
    return {
        "claude": Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "settings.json",
        "codex": Path(os.environ.get("CODEX_HOME") or home / ".codex") / "config.toml",
        "hermes": Path(os.environ.get("HERMES_HOME") or home / ".hermes") / "config.yaml",
    }


def wire(agents, remove=False, dry_run=False, out=sys.stdout):
    paths = config_paths()
    codex_changed = False
    for agent in agents:
        path, command = paths[agent], hook_command(agent)
        changed, text = {"claude": wire_claude, "codex": wire_codex, "hermes": wire_hermes}[agent](path, command, remove)
        steps = [(path, changed, text)]
        if agent == "hermes":
            allow = path.with_name("shell-hooks-allowlist.json")
            steps.append((allow, *hermes_allow(allow, command, remove)))
        for target, did, body in steps:
            codex_changed |= did and agent == "codex"
            verb = "unchanged" if not did else ("would update" if dry_run else "updated")
            print(f"{agent}: {verb} {target}", file=out)
            if did and not dry_run:
                _backup(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".agent-sessions.tmp")
                tmp.write_text(body, encoding="utf-8")
                if target.exists():
                    shutil.copymode(target, tmp)
                os.replace(tmp, target)
    link_cli(remove, dry_run, out)
    if not remove and codex_changed and not dry_run:
        print("codex: new hooks run only after you approve them once in Codex (it asks on the next start).", file=out)
    return 0


def doctor(out=sys.stdout):
    paths, bad = config_paths(), 0
    for agent in AGENTS:
        command, path = hook_command(agent), paths[agent]
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        missing = [e for e in HOOK_EVENTS[agent] if command not in text or (agent == "hermes" and f"  {e}:" not in text)]
        wired = command in text and not (agent == "hermes" and missing)
        note = ""
        if wired and agent == "codex":
            trusted = len(re.findall(r"^trusted_hash", text, re.M))
            note = f" ({trusted} hooks approved in Codex; unapproved hooks do not run)"
        print(f"{agent}: {'wired' if wired else 'NOT wired'} in {path}{note}", file=out)
        bad += 0 if wired else 1
    rows = [row for row in roster(include_untmuxed=False)]
    for row in rows:
        if row["source"] != "hook":
            print(f"session {row['name']} ({row['agent']}): no hook report yet; state read from screen "
                  f"({row['state']}). It reports after its next event, or after a restart if it predates the hooks.", file=out)
    return 1 if bad else 0


# ----------------------------------------------------------------------- CLI
LEGACY_STATE = {"working": "busy", "blocked": "prompt", "idle": "idle", "unknown": "unknown", "untmuxed": "untmuxed"}


def legacy_rows(rows):
    out = []
    for row in rows:
        if row["state"] == "untmuxed":
            detail = f"pid:{row['pid']} (not injectable — not in tmux)"
        else:
            detail = f"tmux:{row['target']} ({row['agent']})"
        out.append("\t".join([row["name"], LEGACY_STATE[row["state"]], row["cwd"], detail]))
    return out


def peek(pane, lines=6):
    text = tmux("capture-pane", "-p", "-t", pane)
    return "\n".join([line for line in text.splitlines() if line.strip()][-lines:])


def cmd_list(args):
    rows = roster()
    if args.json:
        print(json.dumps(rows, indent=1))
    elif args.legacy:
        print("\n".join(legacy_rows(rows)), end="\n" if rows else "")
    else:
        for row in rows:
            print("\t".join([row["name"], row["agent"], row["state"], row["source"], age(row["since"]), row["cwd"]]))
    return 0


def cmd_explain(args):
    rows = roster(include_untmuxed=False)
    try:
        row = resolve(args.target, rows)
    except Ambiguous as err:
        print("ambiguous: " + ", ".join(r["name"] for r in err.rows), file=sys.stderr)
        return 2
    if not row:
        print(f"no live agent session '{args.target}'", file=sys.stderr)
        return 1
    if row["source"] == "hook":
        print(f"{row['name']} ({row['agent']}): {row['state']} for {age(row['since'])}, reported by the agent's "
              f"{row['event']} hook{' (' + row['detail'] + ')' if row['detail'] else ''}.")
    else:
        print(f"{row['name']} ({row['agent']}): {row['state']}, read from the screen because this session has not "
              f"reported through a hook.")
    return 0


def cmd_send(args):
    code, result = send(args.target, " ".join(args.text), args.sender or "", args.via or "", args.wait, args.force)
    if args.json:
        print(json.dumps(result))
        return code
    status = result["status"]
    stream = sys.stdout if code == 0 else sys.stderr
    if status == "delivered":
        print(f"delivered to {result['target']} ({result['agent']}) — receipt {result['id']}")
    elif status == "queued":
        print(f"queued for {result['target']} ({result['agent']}), which is working — receipt {result['id']} "
              f"confirms when it is read")
    elif status == "unconfirmed":
        print(f"typed into {result['target']} ({result['agent']}) but not yet confirmed — check: "
              f"agent-sessions receipt {result['id']}")
    elif status == "blocked":
        print(f"{result['target']} is waiting at a prompt; nothing was sent. Answer it, then send again.", file=stream)
    elif status == "unknown":
        print(f"{result['target']} shows a screen that is not recognised; nothing was sent. "
              f"Look at it, then use --force if it is safe.", file=stream)
    elif status == "ambiguous":
        print(f"ambiguous target '{args.target}': " + ", ".join(m["name"] for m in result["matches"]), file=stream)
    elif status == "no_session":
        print(f"no live agent session '{args.target}'", file=stream)
    else:
        print(f"send failed: {result.get('error', status)}", file=stream)
    return code


def cmd_note(args):
    """claude-note.sh compatibility: same words, exit codes and resume fallback."""
    target, text = args.target, " ".join(args.text)
    via = os.environ.get("CLAUDE_NOTE_VIA") or "claude-note"
    who = os.environ.get("CLAUDE_NOTE_FROM") or "the owner"
    code, result = send(target, text, who, via, None, False)
    status = result["status"]
    if status == "ambiguous":
        print(f"ambiguous target '{target}' — matching sessions:", file=sys.stderr)
        for match in result["matches"]:
            print(f"  {match['name']} ({match['cwd']}) [{LEGACY_STATE.get(match['state'], match['state'])}]", file=sys.stderr)
        return 2
    if status in ("blocked", "unknown"):
        why = ("the agent is waiting at an interactive prompt/menu; a note would be read as a menu selection"
               if status == "blocked" else "its screen is not recognised, so typing into it is not safe")
        print(f"BLOCKED on tmux session '{result['target']}' ({result['cwd']}) — {why}, so it was NOT delivered. "
              f"Answer the prompt (tmux attach -t {result['target']}), then retry.", file=sys.stderr)
        print("--- pane tail ---", file=sys.stderr)
        print(peek(result["pane"]), file=sys.stderr)
        return 3
    if status == "no_session":
        try:
            session, harness, sid = resume(target, os.environ.get("BOPBOP_NOTE_HARNESS", "auto"))
        except (LookupError, ValueError, TimeoutError, RuntimeError) as err:
            print(str(err), file=sys.stderr)
            return 1
        code, result = send(session, text, who, via, None, True)
        if code:
            print(f"resumed session '{session}' but the note was not delivered ({result['status']})", file=sys.stderr)
            return 1
        print(f"WOKE UP project '{target}': resumed {harness} session {sid[:8]}… in new tmux session '{session}' "
              f"and submitted the note. Attach later with: tmux attach -t {session}")
        print("--- pane tail ---")
        print(peek(result["pane"]))
        return 0
    if code:
        print(f"note not delivered: {result.get('error', status)}", file=sys.stderr)
        return 1
    where = f"tmux session '{result['target']}' ({result['cwd']})"
    receipt = {"delivered": "receipt confirmed", "queued": "receipt pending", "unconfirmed": "receipt unconfirmed"}[status]
    if result["target_state"] == "working":
        print(f"QUEUED on {where} — the agent is mid-task and received the note as steering/queued input "
              f"[{receipt}, msg {result['id']}].")
    else:
        print(f"SUBMITTED to {where} — the agent was idle and is now working on the note [{receipt}, msg {result['id']}].")
    print("--- pane tail ---")
    print(peek(result["pane"]))
    return 0


def cmd_peek(args):
    rows = [row for row in roster(include_untmuxed=False) if row["name"] == args.name]
    if not rows:
        print(f"no Claude/Codex/Hermes pane in tmux session '{args.name}'", file=sys.stderr)
        return 1
    row = rows[0]
    print(f"[{row['target']} — {LEGACY_STATE[row['state']]}]")
    print(peek(row["pane"], 30))
    return 0


def cmd_receipt(args):
    msg = _read_json(_msg_file(args.id))
    if not msg:
        print(f"no message {args.id}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(msg))
    else:
        when = time.strftime("%H:%M:%S", time.localtime(msg["delivered_at"])) if msg.get("delivered_at") else "—"
        print(f"{msg['id']}: {msg['state']} · from {msg['from']['name']} · to {msg['to']['name']} "
              f"({msg['to']['agent']}) · read {when}")
    return 0 if msg.get("state") == "delivered" else 4


def cmd_inbox(args):
    pane = os.environ.get("TMUX_PANE", "")
    if os.environ.get("CODEX_THREAD_ID"):
        pane = (_read_json(_binding_file(os.environ["CODEX_THREAD_ID"])) or {}).get("pane", "")
    folder = state_root() / "messages"
    found = []
    for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime) if folder.is_dir() else []:
        msg = _read_json(path)
        if msg and (args.all or (pane and (msg.get("to") or {}).get("pane") == pane)):
            found.append(msg)
    if args.json:
        print(json.dumps(found))
    else:
        for msg in found:
            print(f"{msg['id']}\t{msg['state']}\tfrom {msg['from']['name']}\t{msg['text'][:100]}")
    return 0


def cmd_wait(args):
    deadline = time.time() + args.timeout
    while True:
        try:
            row = resolve(args.target, roster(include_untmuxed=False))
        except Ambiguous:
            print(f"ambiguous target '{args.target}'", file=sys.stderr)
            return 2
        if row and row["state"] == args.state:
            return 0
        if time.time() >= deadline:
            print(f"{args.target} is {row['state'] if row else 'gone'}, not {args.state}", file=sys.stderr)
            return 4
        time.sleep(0.5)


def build_parser():
    parser = argparse.ArgumentParser(prog="agent-sessions", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("hook", help="record a hook event (called by the agents)")
    p.add_argument("agent", choices=AGENTS)
    p.add_argument("event", nargs="?")
    p.set_defaults(func=cmd_hook)
    p = sub.add_parser("list", help="live sessions and their state")
    p.add_argument("--json", action="store_true")
    p.add_argument("--legacy", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("explain", help="why a session has the state it shows")
    p.add_argument("target")
    p.set_defaults(func=cmd_explain)
    p = sub.add_parser("send", help="send a message and get a receipt")
    p.add_argument("target")
    p.add_argument("text", nargs="+")
    p.add_argument("--from", dest="sender")
    p.add_argument("--via")
    p.add_argument("--wait", type=float)
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_send)
    p = sub.add_parser("note", help=argparse.SUPPRESS)
    p.add_argument("target")
    p.add_argument("text", nargs="+")
    p.set_defaults(func=cmd_note)
    p = sub.add_parser("peek", help=argparse.SUPPRESS)
    p.add_argument("name")
    p.set_defaults(func=cmd_peek)
    p = sub.add_parser("receipt", help="whether a message was read")
    p.add_argument("id")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_receipt)
    p = sub.add_parser("inbox", help="messages addressed to this session")
    p.add_argument("--all", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_inbox)
    p = sub.add_parser("wait", help="wait until a session reaches a state")
    p.add_argument("target")
    p.add_argument("--state", choices=STATES, default="idle")
    p.add_argument("--timeout", type=float, default=120)
    p.set_defaults(func=cmd_wait)
    for name, remove in (("install-hooks", False), ("uninstall-hooks", True)):
        p = sub.add_parser(name, help=("remove" if remove else "add") + " state reporting in each agent's configuration")
        p.add_argument("--agent", choices=AGENTS, action="append")
        p.add_argument("--dry-run", action="store_true")
        p.set_defaults(func=lambda a, r=remove: wire(a.agent or list(AGENTS), r, a.dry_run))
    p = sub.add_parser("doctor", help="check hook wiring and which sessions report")
    p.set_defaults(func=lambda a: doctor())
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
