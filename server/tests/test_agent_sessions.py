"""agent-sessions: hook-reported state, roster, receipts and hook wiring.

No live agent and no user state: tmux, the process table and typing are faked,
and the state directory is a temporary folder.
"""
import io
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bin"))
import agent_sessions as core  # noqa: E402

PAYLOADS = json.loads((Path(__file__).parent / "fixtures" / "agent_hook_payloads.json").read_text())


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_SESSIONS_STATE", str(tmp_path / "state"))
    monkeypatch.delenv("TMUX_PANE", raising=False)
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("CLAUDE_NOTE_FROM", raising=False)
    monkeypatch.delenv("CLAUDE_NOTE_VIA", raising=False)
    return tmp_path / "state"


class FakeTmux:
    """Three panes: a Claude, a Codex and a Hermes session, plus a plain shell."""

    def __init__(self, monkeypatch, screens=None):
        self.screens = screens or {}
        self.typed = []
        self.panes = [("alpha", "0.0", "%1", 100, "/dev/pts/1", "/work/proj"),
                      ("beta", "0.0", "%2", 200, "/dev/pts/2", "/work/other"),
                      ("gamma", "0.0", "%3", 300, "/dev/pts/3", "/work/proj"),
                      ("shell", "0.0", "%4", 400, "/dev/pts/4", "/work/proj")]
        self.table = {100: (1, "pts/1", "claude --dangerously-skip-permissions"),
                      200: (1, "pts/2", "-bash"), 201: (200, "pts/2", "node /usr/bin/codex resume abc"),
                      300: (1, "pts/3", "/usr/bin/python3 /home/user/.local/bin/hermes --yolo"),
                      400: (1, "pts/4", "-bash"), 401: (400, "pts/4", "claude -p hello")}
        monkeypatch.setattr(core, "tmux", self.tmux)
        monkeypatch.setattr(core, "process_table", lambda: self.table)
        monkeypatch.setattr(core, "type_into", lambda pane, text: self.typed.append((pane, text)))

    def tmux(self, *argv, check=False):
        if argv[0] == "list-panes":
            return "".join("\t".join(map(str, pane)) + "\n" for pane in self.panes)
        if argv[0] == "capture-pane":
            return self.screens.get(argv[argv.index("-t") + 1], "")
        return ""


IDLE_CLAUDE = "❯ \n  ⏵⏵ bypass permissions on (shift+tab to cycle)\n"


def report(agent, event, pane, pid, **extra):
    payload = dict(next(p for p in PAYLOADS[agent] if p["hook_event_name"] == event), **extra)
    return core.apply_hook(agent, payload, pane, "", [pid, 1])


# ------------------------------------------------------------------ phase 1
@pytest.mark.parametrize("agent,event,expected", [
    ("claude", "SessionStart", "idle"), ("claude", "UserPromptSubmit", "working"),
    ("claude", "PreToolUse", "working"), ("claude", "PostToolUse", "working"), ("claude", "Stop", "idle"),
    ("claude", "SessionEnd", core.REMOVE),
    ("codex", "SessionStart", "idle"), ("codex", "UserPromptSubmit", "working"), ("codex", "PreToolUse", "working"),
    ("codex", "Stop", "idle"), ("codex", "SessionEnd", core.REMOVE),
    ("hermes", "on_session_start", "idle"), ("hermes", "pre_llm_call", "working"),
    ("hermes", "pre_tool_call", "working"), ("hermes", "post_llm_call", "idle"), ("hermes", "on_session_end", "idle"),
])
def test_real_hook_payloads_map_to_states(agent, event, expected):
    assert report(agent, event, "%9", 900) == expected


def test_permission_and_question_events_are_blocked():
    assert core.apply_hook("claude", {"hook_event_name": "PermissionRequest", "tool_name": "Bash"}, "%9") == "blocked"
    assert core.apply_hook("codex", {"hook_event_name": "PermissionRequest"}, "%9") == "blocked"
    assert core.apply_hook("hermes", {"hook_event_name": "pre_approval_request"}, "%9") == "blocked"
    assert core.apply_hook("claude", {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion"}, "%9") == "blocked"
    assert core.apply_hook("claude", {"hook_event_name": "Notification", "notification_type": "permission_prompt"}, "%9") == "blocked"
    assert core.apply_hook("claude", {"hook_event_name": "Notification", "notification_type": "auth_success"}, "%9") is None


def test_state_file_counts_up_and_an_older_report_is_ignored(state):
    core.apply_hook("claude", {"hook_event_name": "UserPromptSubmit"}, "%9", now=100.0)
    core.apply_hook("claude", {"hook_event_name": "Stop"}, "%9", now=200.0)
    assert core.apply_hook("claude", {"hook_event_name": "PreToolUse"}, "%9", now=150.0) is None
    saved = json.loads((state / "panes" / "9.json").read_text())
    assert (saved["state"], saved["seq"]) == ("idle", 2)


def test_session_end_removes_the_report(state):
    core.apply_hook("claude", {"hook_event_name": "Stop"}, "%9")
    core.apply_hook("claude", {"hook_event_name": "SessionEnd"}, "%9")
    assert not (state / "panes" / "9.json").exists()


def test_reporter_survives_garbage_and_prints_nothing(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("{not json"))
    assert core.main(["hook", "claude"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO('["a list"]'))
    assert core.main(["hook", "codex"]) == 0
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_reporter_is_fast():
    started = time.perf_counter()
    for _ in range(50):
        core.apply_hook("claude", {"hook_event_name": "PostToolUse", "tool_name": "Bash"}, "%9", "", [1])
    assert (time.perf_counter() - started) / 50 < 0.02


# ------------------------------------------------------------------ phase 2
def test_roster_finds_all_three_agents_and_skips_headless_runs(monkeypatch):
    FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE})
    rows = core.roster(include_untmuxed=False)
    assert [(r["name"], r["agent"]) for r in rows] == [("alpha", "claude"), ("beta", "codex"), ("gamma", "hermes")]


def test_hook_report_wins_over_the_screen(monkeypatch):
    FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE})
    report("claude", "UserPromptSubmit", "%1", 100)
    row = core.roster(include_untmuxed=False)[0]
    assert (row["state"], row["source"]) == ("working", "hook")


def test_report_from_an_earlier_process_in_the_pane_is_not_trusted(monkeypatch):
    FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE})
    report("claude", "UserPromptSubmit", "%1", 999)  # some other, older agent process
    row = core.roster(include_untmuxed=False)[0]
    assert (row["state"], row["source"]) == ("idle", "screen")


def test_unrecognised_screen_is_unknown_not_idle(monkeypatch):
    FakeTmux(monkeypatch, {"%1": "Some new dialog nobody has seen\n  (a) do it   (b) cancel\n"})
    assert core.roster(include_untmuxed=False)[0]["state"] == "unknown"


@pytest.mark.parametrize("screen,expected", [
    ("Do you want to proceed?\n❯ 1. Yes\n", "blocked"),
    ("  Trust this folder? Codex can read\n› 1. Trust and continue\n", "blocked"),
    ("✻ Thinking… (esc to interrupt)\n❯ \n", "working"),
    ("Update available\n› 1. Update now\n  enter continue · esc skip\n" + "\n" * 40, "blocked"),
    (IDLE_CLAUDE, "idle"),
])
def test_screen_fallback_states(screen, expected):
    assert core.screen_state("claude", screen) == expected


def test_legacy_roster_keeps_the_old_columns(monkeypatch):
    FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE, "%2": "esc to interrupt"})
    lines = core.legacy_rows(core.roster(include_untmuxed=False))
    assert lines[0] == "alpha\tidle\t/work/proj\ttmux:alpha:0.0 (claude)"
    assert lines[1].split("\t")[:3] == ["beta", "busy", "/work/other"]


# ------------------------------------------------------------------ phase 3
def test_send_types_a_note_with_id_and_is_delivered_only_after_the_prompt_hook(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE})
    code, result = core.send("alpha", "please rebase", "tester", "pytest", wait=0)
    assert code == 0 and result["status"] == "unconfirmed"
    pane, typed = fake.typed[0]
    assert pane == "%1" and typed.startswith("[note from tester via pytest] please rebase [msg " + result["id"])
    assert core.main(["receipt", result["id"]]) == 4
    core.apply_hook("claude", {"hook_event_name": "UserPromptSubmit", "prompt": typed, "session_id": "s1"}, "%1")
    saved = json.loads(core._msg_file(result["id"]).read_text())
    assert saved["state"] == "delivered" and saved["ack_session_id"] == "s1"
    assert core.main(["receipt", result["id"]]) == 0


def test_hermes_receipt_comes_from_its_own_prompt_event(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%3": "❯ \n"})
    _, result = core.send("gamma", "hello", "tester", wait=0)
    core.apply_hook("hermes", {"hook_event_name": "pre_llm_call", "extra": {"user_message": fake.typed[0][1]}}, "%3")
    assert json.loads(core._msg_file(result["id"]).read_text())["state"] == "delivered"


def test_a_message_quoted_in_another_session_is_not_a_receipt(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE})
    _, result = core.send("alpha", "hello", "tester", wait=0)
    core.apply_hook("codex", {"hook_event_name": "UserPromptSubmit", "prompt": fake.typed[0][1]}, "%2")
    assert json.loads(core._msg_file(result["id"]).read_text())["state"] == "typed"


def test_blocked_and_unknown_targets_get_nothing_typed(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%1": "Do you want to proceed?\n", "%2": "mystery screen"})
    assert core.send("alpha", "x")[0] == 3
    code, result = core.send("beta", "x")
    assert (code, result["status"]) == (3, "unknown")
    assert fake.typed == []
    assert core.send("beta", "x", wait=0, force=True)[0] == 0 and len(fake.typed) == 1


def test_working_target_is_queued(monkeypatch):
    FakeTmux(monkeypatch)
    report("claude", "UserPromptSubmit", "%1", 100)
    assert core.send("alpha", "x", wait=0)[1]["status"] == "queued"


def test_ambiguous_project_name_is_refused_but_session_name_wins(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE, "%3": "❯ \n"})
    code, result = core.send("proj", "x")
    assert code == 2 and {m["name"] for m in result["matches"]} == {"alpha", "gamma"}
    assert fake.typed == []
    assert core.send("gamma", "x", wait=0)[0] == 0


def test_sender_is_the_calling_session_and_the_note_says_how_to_reply(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE})
    monkeypatch.setenv("TMUX_PANE", "%3")
    _, result = core.send("alpha", "ping", wait=0)
    assert result["from"] == "gamma (hermes session)"
    assert f'reply: {core.cli_name()} send gamma "…"]' in fake.typed[0][1]


def test_note_wrapper_keeps_words_and_exit_codes(monkeypatch, capsys):
    FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE, "%2": "Do you want to proceed?\n"})
    monkeypatch.setenv("AGENT_SESSIONS_ENTER_DELAY", "0")
    real_send = core.send
    monkeypatch.setattr(core, "send", lambda target, text, who, via, wait, force: real_send(target, text, who, via, 0, force))
    assert core.main(["note", "alpha", "hello", "there"]) == 0
    assert capsys.readouterr().out.startswith("SUBMITTED to tmux session 'alpha' (/work/proj)")
    assert core.main(["note", "beta", "hello"]) == 3
    assert capsys.readouterr().err.startswith("BLOCKED on tmux session 'beta'")
    assert core.main(["note", "proj", "hello"]) == 2
    assert "ambiguous target 'proj'" in capsys.readouterr().err


# ------------------------------------------------------------------ phase 4
CLAUDE_BEFORE = {"model": "x", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "/opt/other.sh"}]}]}}
CODEX_BEFORE = 'model = "m"\n\n[[hooks.Stop]]\nmatcher = "*"\n[[hooks.Stop.hooks]]\ntype = "command"\ncommand = "/opt/other.sh"\n\n[hooks.state]\n'
HERMES_WITH = "model: k\nhooks:\n  post_tool_call:\n    - matcher: \"write_file\"\n      command: \"/opt/other.sh\"\nafter: 1\n"
HERMES_WITHOUT = "model: k\nafter: 1\n"


@pytest.mark.parametrize("wire,before", [
    (core.wire_codex, CODEX_BEFORE), (core.wire_hermes, HERMES_WITH), (core.wire_hermes, HERMES_WITHOUT),
    (core.wire_claude, json.dumps(CLAUDE_BEFORE, indent=2) + "\n"),
])
def test_wiring_is_idempotent_keeps_other_hooks_and_uninstalls_cleanly(tmp_path, wire, before):
    path = tmp_path / "config"
    path.write_text(before)
    changed, text = wire(path, "/x/agent-sessions hook a")
    assert changed and "/opt/other.sh" in text or "/opt/other.sh" not in before
    assert before.rstrip("\n").split("\n")[0] in text
    path.write_text(text)
    assert wire(path, "/x/agent-sessions hook a") == (False, text) or wire(path, "/x/agent-sessions hook a")[0] is False
    changed, restored = wire(path, "/x/agent-sessions hook a", remove=True)
    assert changed and "/x/agent-sessions" not in restored
    if wire is core.wire_claude:
        assert json.loads(restored) == CLAUDE_BEFORE
    else:
        assert restored.strip() == before.strip()


def test_claude_wiring_covers_every_event_with_matchers_where_needed(tmp_path):
    _, text = core.wire_claude(tmp_path / "missing.json", "/x/agent-sessions hook claude")
    hooks = json.loads(text)["hooks"]
    assert set(hooks) == set(core.HOOK_EVENTS["claude"])
    assert hooks["PreToolUse"][0]["matcher"] == "*" and "matcher" not in hooks["Stop"][0]


def test_hermes_events_are_added_under_the_existing_hooks_block():
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "config.yaml"
        path.write_text(HERMES_WITH)
        _, text = core.wire_hermes(path, "/x/agent-sessions hook hermes")
    lines = text.split("\n")
    assert lines.count("hooks:") == 1 and lines[-2] == "after: 1"
    at = lines.index("  post_tool_call:")
    assert lines[at + 1:at + 5] == ['    - matcher: "write_file"', '      command: "/opt/other.sh"',
                                    '    - command: "/x/agent-sessions hook hermes"', "      timeout: 5"]


def test_hermes_consent_is_recorded_once(tmp_path):
    path = tmp_path / "allow.json"
    changed, text = core.hermes_allow(path, "/x/agent-sessions hook hermes")
    path.write_text(text)
    assert changed and len(json.loads(text)["approvals"]) == len(core.HOOK_EVENTS["hermes"])
    assert core.hermes_allow(path, "/x/agent-sessions hook hermes")[0] is False
    assert json.loads(core.hermes_allow(path, "/x/agent-sessions hook hermes", remove=True)[1])["approvals"] == []


# ------------------------------------------------- codex: shared hook server
def test_codex_state_is_kept_per_thread_and_ignores_the_inherited_pane(monkeypatch, state):
    FakeTmux(monkeypatch, {"%2": "› Ask Codex to do anything\n"})
    core.apply_hook("codex", {"hook_event_name": "UserPromptSubmit", "session_id": "t-1", "cwd": "/elsewhere"}, "%1")
    assert not (state / "panes" / "1.json").exists()
    assert json.loads((state / "threads" / "t-1.json").read_text())["state"] == "working"
    assert core.roster(include_untmuxed=False)[1]["source"] == "screen"  # nothing ties t-1 to this pane


def test_codex_receipt_binds_the_thread_to_the_pane_it_was_typed_into(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%2": "› Ask Codex to do anything\n"})
    _, result = core.send("beta", "hello", "tester", wait=0)
    core.apply_hook("codex", {"hook_event_name": "UserPromptSubmit", "session_id": "t-9", "cwd": "/x",
                              "prompt": fake.typed[0][1]}, "%1")
    assert json.loads(core._msg_file(result["id"]).read_text())["state"] == "delivered"
    row = core.roster(include_untmuxed=False)[1]
    assert (row["name"], row["state"], row["source"], row["session_id"]) == ("beta", "working", "hook", "t-9")
    core.apply_hook("codex", {"hook_event_name": "Stop", "session_id": "t-9"}, "")
    assert core.roster(include_untmuxed=False)[1]["state"] == "idle"


def test_codex_thread_is_adopted_only_when_one_pane_and_one_thread_share_a_directory(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%2": "› Ask Codex to do anything\n"})
    monkeypatch.setattr(core, "_started", lambda pid: 0.0)
    core.apply_hook("codex", {"hook_event_name": "UserPromptSubmit", "session_id": "t-a", "cwd": "/work/other"}, "")
    core.apply_hook("codex", {"hook_event_name": "UserPromptSubmit", "session_id": "t-b", "cwd": "/work/other"}, "")
    assert core.roster(include_untmuxed=False)[1]["source"] == "screen"  # two threads: no guess
    core._thread_file("t-b").unlink()
    row = core.roster(include_untmuxed=False)[1]
    assert (row["source"], row["state"], row["session_id"]) == ("hook", "working", "t-a")
    assert fake.typed == []


def test_sender_inside_codex_is_found_by_thread_id_not_the_inherited_pane(monkeypatch):
    fake = FakeTmux(monkeypatch, {"%1": IDLE_CLAUDE, "%2": "› Ask Codex to do anything\n"})
    core.apply_hook("codex", {"hook_event_name": "Stop", "session_id": "t-9", "cwd": "/work/other"}, "")
    core.bind_thread("t-9", "%2", 201)
    monkeypatch.setenv("TMUX_PANE", "%3")  # the shared server's pane, which is someone else's
    monkeypatch.setenv("CODEX_THREAD_ID", "t-9")
    _, result = core.send("alpha", "ping", wait=0)
    assert result["from"] == "beta (codex session)"
    monkeypatch.setenv("CODEX_THREAD_ID", "t-unknown")
    _, result = core.send("alpha", "ping", wait=0)
    assert result["from"] == "a Codex session" and "reply:" not in fake.typed[-1][1]


def test_cli_link_is_created_once_and_never_replaces_something_else(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_SESSIONS_LINK_DIR", str(tmp_path))
    out = io.StringIO()
    core.link_cli(out=out)
    link = tmp_path / "agent-sessions"
    assert link.is_symlink() and link.resolve().name == "agent-sessions"
    core.link_cli(out=out)
    assert "unchanged" in out.getvalue()
    core.link_cli(remove=True, out=out)
    assert not link.exists()
    link.write_text("someone else's file")
    core.link_cli(out=out)
    core.link_cli(remove=True, out=out)
    assert link.read_text() == "someone else's file"
