"""One private tmux client per active phone view. No synthetic key injection."""

import asyncio
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import struct
import termios
import time
from pathlib import Path

from aiohttp import web

TMUX = [shutil.which("tmux")]
SOCKET = os.getenv("TERM_SOCKET")
if SOCKET:
    TMUX += ["-S", SOCKET, "-f", "/dev/null"]
BASE = Path(os.environ["TERM_PROJECTS"])
HOME = Path.home()
CLEAN = {
    k: v
    for k, v in os.environ.items()
    if k
    in (
        "HOME",
        "PATH",
        "USER",
        "LOGNAME",
        "LANG",
        "SHELL",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "SSH_AUTH_SOCK",
    )
}
CLEAN.update(TERM="xterm-256color", COLORTERM="truecolor", LANG="C.UTF-8")
MODELS = [
    "gemma3:12b",
    "qwen3:4b",
    "qwen3-coder:30b",
    "gpt-oss:20b",
    "qwen3:32b",
    "qwen3:30b",
    "phi4-mini:latest",
]
FIELDS = "pid session_id session_created window_id pane_id pane_pid window_active pane_active session_attached window_width window_height window_index pane_index session_activity pane_mode mouse_any_flag mouse_sgr_flag mouse pane_left pane_top pane_width pane_height @bopbop_worker pane_current_command session_name pane_current_path".split()
FORMAT = "\t".join("#{" + name + "}" for name in FIELDS)
last_states = {}
checked = 0


async def execute(command, timeout=3):
    p = await asyncio.create_subprocess_exec(
        *command,
        env=CLEAN,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        data, _ = await asyncio.wait_for(p.communicate(), timeout)
        # Keep trailing tabs. tmux has no path to report until a new program starts,
        # and stripping that empty last field would drop the session's row.
        return data.decode("utf8", "replace").strip("\n") if not p.returncode else ""
    finally:
        if p.returncode is None:
            p.kill()
            await p.wait()


async def tm(*args):
    return await execute([*TMUX, *args])


def rows(text):
    result = {}
    for line in text.splitlines():
        fields = line.split("\t", len(FIELDS) - 1)
        if len(fields) != len(FIELDS):
            continue
        d = dict(zip(FIELDS, fields))
        if not re.fullmatch(
            r"\$\d+@\d+%\d+", d["session_id"] + d["window_id"] + d["pane_id"]
        ):
            continue
        ref = hashlib.sha256(":".join(fields[:6]).encode()).hexdigest()[:32]
        result[ref] = d
    return result


async def panes():
    return rows(await tm("list-panes", "-a", "-F", FORMAT))


def projects():
    return {
        "Home": HOME,
        **{
            p.name: p
            for p in sorted(BASE.iterdir())
            if p.is_dir()
            and not p.is_symlink()
            and re.fullmatch(r"[A-Za-z0-9][\w.-]{0,64}", p.name)
            and p.name != "Home"
        },
    }


async def roster(req):
    global checked, last_states
    data = await panes()
    if not SOCKET and time.monotonic() - checked > 5:
        checked = time.monotonic()
        try:
            records = await execute([os.environ["TERM_REGISTRY"], "list", "--json"], 4)
            last_states = {r["pane"]: r for r in json.loads(records)}
        except (OSError, ValueError, TimeoutError, KeyError):
            last_states = {}
    listing = []
    for ref, d in data.items():
        command = d["pane_current_command"]
        report = last_states.get(d["pane_id"], {})
        state = "unknown"
        worker = d["@bopbop_worker"]
        if worker.isdecimal() and Path("/proc", worker).is_dir():
            state = "working"
        elif report.get("agent") == command and report.get("source") == "hook":
            state = report["state"]
        listing.append(
            dict(
                id=ref,
                name=d["session_name"],
                pane=d["window_index"] + "." + d["pane_index"],
                project=Path(d["pane_current_path"]).name,
                agent=command,
                status=state,
                attached=int(d["session_attached"]),
                activity=int(d["session_activity"]),
                active=d["window_active"] == d["pane_active"] == "1",
            )
        )
    import library
    return web.json_response(
        dict(rows=listing, projects=list(projects()), models=MODELS, latest=library.latest(),
             usage=library.usage.enabled(),
             usageReady=library.usage.enabled() and await asyncio.to_thread(library.usage.unread, library.access.STATE))
    )


async def create(req):
    body = await req.json()
    name = body["name"].strip()
    project = projects().get(body["project"])
    if not project or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,35}", name):
        raise web.HTTPBadRequest()
    cli = Path(__file__).resolve().parents[2] / "bin" / "bopbop"
    choices = {
        "shell": [], "codex": ["codex"], "claude": ["claude"],
        "bopbop": [str(cli), "local"],
    }
    if body["agent"] == "local" and body["model"] in MODELS:
        choices["local"] = ["ollama", "run", body["model"]]
    command = choices.get(body["agent"])
    if command is None or (command and not shutil.which(command[0])):
        raise web.HTTPBadRequest()
    if len(await panes()) >= 64:
        raise web.HTTPTooManyRequests()
    # Fixed executable choices. No text from the browser is evaluated as a command.
    created = await tm(
        "new-session",
        "-d",
        "-E",
        "-P",
        "-F",
        FORMAT,
        "-s",
        name,
        "-c",
        str(project),
        *command,
    )
    if not (ids := rows(created)):
        raise web.HTTPConflict()
    return web.json_response(dict(id=next(iter(ids))))


async def manage(req):
    body = await req.json()
    d = await target(body["id"])
    name = d["session_name"]
    if body.get("confirm") != name:
        raise web.HTTPConflict()
    if body["action"] == "rename":
        new = body["name"].strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,35}", new):
            raise web.HTTPBadRequest()
        await tm("rename-session", "-t", d["session_id"], new)
        if (await target(body["id"]))["session_name"] != new:
            raise web.HTTPConflict()
    elif body["action"] == "end":
        await tm("kill-session", "-t", d["session_id"])
        if body["id"] in await panes():
            raise web.HTTPConflict()
    else:
        raise web.HTTPBadRequest()
    return web.json_response({})


async def target(ref, active=False):
    d = (await panes()).get(ref)
    if not d or (active and d["window_active"] + d["pane_active"] != "11"):
        raise web.HTTPGone()
    return d


def size(fd, cols, lines):
    fcntl.ioctl(
        fd,
        termios.TIOCSWINSZ,
        struct.pack(
            "HHHH", max(2, min(140, int(lines))), max(2, min(420, int(cols))), 0, 0
        ),
    )


class Client:
    def __init__(self, ref):
        self.ref = ref
        self.proc = None
        self.fd = None

    async def open(self, d, cols, lines):
        self.fd, slave = os.openpty()
        try:
            os.set_blocking(self.fd, False)
            size(slave, cols, lines)
            self.tty = os.ttyname(slave)
            dest = d["session_id"] + ":" + d["window_id"] + "." + d["pane_id"]
            self.proc = await asyncio.create_subprocess_exec(
                *TMUX,
                "attach-session",
                "-E",
                "-t",
                dest,
                env=CLEAN,
                start_new_session=True,
                stdin=slave,
                stdout=slave,
                stderr=slave,
            )
        finally:
            os.close(slave)

    async def scroll(self, d, delta):
        """Use the foreground application's wheel, or the tmux history for shells."""
        pane = d["pane_id"]
        mode = d["pane_mode"]
        if mode and mode != "copy-mode":
            return
        if not delta:
            if mode == "copy-mode":
                await tm("send-keys", "-t", pane, "-X", "cancel")
            return
        if (
            not mode
            and d["mouse_any_flag"] == "1"
            and d["mouse_sgr_flag"] == "1"
            and d["mouse"] in ("1", "on")
        ):
            # Let tmux dispatch real wheel events within the selected pane.
            x = int(d["pane_left"]) + max(1, int(d["pane_width"]) // 2)
            y = int(d["pane_top"]) + max(1, int(d["pane_height"]) // 2)
            button = 64 if delta > 0 else 65
            await self.write(f"\x1b[<{button};{x};{y}M".encode() * min(100, abs(delta)))
            return
        if not mode:
            if delta < 0:
                return
            await tm("copy-mode", "-e", "-t", pane)
        await tm(
            "send-keys",
            "-t",
            pane,
            "-X",
            "-N",
            str(min(300, abs(delta) * 3)),
            "scroll-up" if delta > 0 else "scroll-down",
        )

    def resize(self, cols, lines):
        size(self.fd, cols, lines)
        # The isolated client starts a session with no controlling tty, so
        # TIOCSWINSZ alone does not notify its foreground process group.
        if self.proc.returncode is None:
            self.proc.send_signal(signal.SIGWINCH)

    async def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.proc and self.proc.returncode is None:
            try:
                await asyncio.wait_for(self.proc.wait(), 1)
            except TimeoutError:
                self.proc.send_signal(signal.SIGHUP)
                await self.proc.wait()

    async def read(self):
        loop = asyncio.get_running_loop()
        while True:
            try:
                return os.read(self.fd, 32768)
            except BlockingIOError:
                ready = asyncio.Event()
                loop.add_reader(self.fd, ready.set)
                try:
                    await ready.wait()
                finally:
                    loop.remove_reader(self.fd)
            except OSError:
                return b""

    async def write(self, data):
        loop = asyncio.get_running_loop()
        while data:
            try:
                data = data[os.write(self.fd, data) :]
            except BlockingIOError:
                ready = asyncio.Event()
                loop.add_writer(self.fd, ready.set)
                try:
                    await asyncio.wait_for(ready.wait(), 2)
                finally:
                    loop.remove_writer(self.fd)
