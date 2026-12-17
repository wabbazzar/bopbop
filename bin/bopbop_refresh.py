"""Versioned session handover and a local refresh client; no persistent daemon."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

VERSION = 1
RELOAD = 75
UI_FIELDS = ('history', 'history_edits', 'history_index', 'evicted_lines',
             'inspector_visible', 'inspector_mode', 'inspector_id', 'inspector_ratio',
             'attachments', 'last_request_id', 'doc_name', 'docs_picking', 'docs_selected')
SHELL_FIELDS = ('pane', 'parked', 'bindings', 'mouse_setting', 'session', 'address')


def checkpoint(ui):
    return Path(ui.shell.root) / 'session.json'


def snapshot(ui):
    focus = next((name for name in ('input_control', 'inspector', 'transcript', 'docs_input')
                  if ui.app.layout.has_focus(getattr(ui, name))), 'input_control')
    return {'version': VERSION, 'args': {k: str(v) if isinstance(v, Path) else v
                                       for k, v in vars(ui.args).items()},
            'runtime': {k: getattr(ui.runtime, k) for k in (
                'profile', 'thinking', 'max_output_tokens', 'pruned', 'workspace_base_tokens')},
            'messages': ui.messages, 'session': asdict(ui.session),
            'ui': {k: getattr(ui, k) for k in UI_FIELDS},
            'buffers': {name: {'text': getattr(ui, name).text,
                               'cursor': getattr(ui, name).buffer.cursor_position
                               if name in ('transcript', 'inspector') else getattr(ui, name).cursor_position}
                        for name in ('draft', 'transcript', 'inspector', 'docs_query')},
            'focus': focus, 'store': {'items': [asdict(x) for x in ui.store.items.values()],
                                    'pinned': ui.store.pinned, 'evictions': ui.store.evictions},
            'shell': {k: getattr(ui.shell, k) for k in SHELL_FIELDS},
            'root': str(ui.shell.root)}


def save(ui):
    path = checkpoint(ui)
    tmp = path.with_suffix('.new')
    data = json.dumps(snapshot(ui), ensure_ascii=False).encode()
    if len(data) > 32 * 1024 * 1024:
        raise ValueError('Session exceeds the 32 MiB refresh checkpoint limit')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
    tmp.replace(path)
    return path


def read(path):
    path = Path(path)
    if path.is_symlink() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError('Refresh checkpoint must be private and owned by this user')
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('Refresh checkpoint exceeds 32 MiB')
    state = json.loads(path.read_text())
    if state.get('version') != VERSION:
        raise ValueError('Unsupported refresh checkpoint version')
    if Path(state['root']).resolve() != path.parent.resolve():
        raise ValueError('Checkpoint runtime directory mismatch')
    if state['shell']['address'] != str(path.parent / 'control.sock'):
        raise ValueError('Checkpoint control socket mismatch')
    return state


def restore(ui, state):
    from bopbop_inspector import InspectorStore, Snapshot
    from prompt_toolkit.document import Document
    for key, value in state['args'].items():
        setattr(ui.args, key, Path(value) if key in {'workspace', 'context_dir'} else value)
    ui.messages = state['messages']
    stats = state['session']
    ui.session = ui.engine.SessionStats(turns=stats['turns'], **{
        k: ui.engine.TurnStats(**stats[k]) if stats[k] else None for k in ('last', 'totals')})
    for k, v in state['ui'].items():
        if k in UI_FIELDS:
            setattr(ui, k, v)
    ui.history_edits = {int(k): v for k, v in ui.history_edits.items()}
    ui.store = InspectorStore()
    ui.store.pinned = state['store']['pinned']
    for item in state['store']['items']:
        ui.store.add(Snapshot(**item))
    ui.store.evictions = state['store']['evictions']
    ui.render_inspector()
    for name, data in state['buffers'].items():
        obj = getattr(ui, name)
        buffer = obj.buffer if name in ('transcript', 'inspector') else obj
        buffer.set_document(Document(data['text'], data['cursor']), bypass_readonly=True)
    ui.shell.root = Path(state['root'])
    for k in SHELL_FIELDS:
        setattr(ui.shell, k, state['shell'][k])
    ui.app.layout.focus(getattr(ui, state['focus']))
    for k, v in state['runtime'].items():
        setattr(ui.runtime, k, v)
    ui.refresh_pending = ui.refresh_preparing = False
    ui.hidden = True


def build(path, checking=False):
    # A fresh cache directory prevents timestamp/size-matched stale .pyc files
    # from making a code refresh silently run the old implementation.
    state = read(path)
    spec = importlib.util.spec_from_file_location('bopbop_local', Path(__file__).with_name('bopbop-local.py'))
    engine = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = engine
    spec.loader.exec_module(engine)
    from bopbop_tui import TerminalUI
    args = argparse.Namespace(**state['args'])
    args.workspace, args.context_dir = Path(args.workspace), Path(args.context_dir)
    selected = [p for p in args.packs.split(',') if p]
    if args.profile:
        selected.insert(0, args.profile)
    registry = engine.Registry(args.context_dir, selected) if selected else None
    runtime = engine.AgentRuntime(registry=registry, context_dir=args.context_dir)
    kwargs = {}
    if checking:
        from prompt_toolkit.input import DummyInput
        from prompt_toolkit.output import DummyOutput
        kwargs = {'input': DummyInput(), 'output': DummyOutput()}
    ui = TerminalUI(engine, args, runtime, [], engine.SessionStats(), **kwargs)
    restore(ui, state)
    return ui


def command(path, mode):
    return [sys.executable, '-B', '-X', f'pycache_prefix={path.parent / "unused-pycache"}',
            str(Path(__file__).resolve()), mode, str(path)]


async def prepare(ui):
    ui.refresh_preparing = True
    ui.notice = 'Checking updated BopBop code'
    ui.app.invalidate()
    try:
        path = save(ui)
        proc = await asyncio.create_subprocess_exec(*command(path, '--check'),
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), 15)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise ValueError('Updated code startup check timed out')
        if proc.returncode:
            raise ValueError(stderr.decode(errors='replace').strip()[-2000:] or 'Updated code check failed')
        # Capture edits made while validation ran. No new turn can start then.
        save(ui)
        ui.notice = 'Reloading BopBop'
        ui.app.exit(result='refresh')
    except (OSError, ValueError) as exc:
        ui.refresh_pending = ui.refresh_preparing = False
        ui.notice = 'Refresh failed; current session kept'
        ui.append(f'\nRefresh failed: {exc}\nFix the code, then retry /refresh.\n')
        ui.app.invalidate()


def supervise(ui):
    """One original parent launches successive children, retaining a fallback UI."""
    path = checkpoint(ui)
    state = read(path)
    ready = path.parent / 'ready'
    log = path.parent / 'startup-error.txt'
    while True:
        ready.unlink(missing_ok=True)
        error = ''
        try:
            with log.open('w') as errors:
                os.chmod(log, 0o600)
                child = subprocess.Popen(command(path, '--resume'), stderr=errors)
                deadline = time.monotonic() + 15
                while child.poll() is None and not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.03)
                if not ready.exists() and child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        child.kill()
                started = ready.exists()
                code = child.wait()
            if code == RELOAD and path.exists():
                state = read(path)
                continue
            if code == 0 and (started or not path.parent.exists()):
                return True
            error = log.read_text(errors='replace')[-2000:] if log.exists() else ''
        except (OSError, ValueError) as exc:
            code, error = -1, str(exc)
        restore(ui, state)
        ui.notice = 'Refresh startup failed; session recovered'
        ui.append(f'\nRefresh startup failed (status {code}): {error}\n'
                  f'Session recovered. Fix the code and retry /refresh. Checkpoint: {path}\n')
        # Keep recovery state even if a child removed its successful-start checkpoint.
        save(ui)
        return False


def run(ui):
    child = getattr(ui, 'refresh_child', False)
    handover = False
    normal_exit = False
    try:
        while True:
            result = ui.app.run(pre_run=lambda: ui.app.create_background_task(ui.pump()))
            if result != 'refresh':
                normal_exit = True
                return
            ui.shell.disconnect()
            if child:
                handover = True
                raise SystemExit(RELOAD)
            if supervise(ui):
                handover = True  # The child performed final exit cleanup.
                return
    finally:
        if ui.worker:
            ui.cancel()
        if not handover and (not child or normal_exit):
            ui.shell.close()


def client(address):
    if not address:
        raise ValueError('No session target. Run bopbop refresh in F10, or use --session SOCKET.')
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(4)
        conn.connect(address)
        conn.sendall(b'{"action":"refresh"}\n')
        response = json.loads(conn.makefile('rb').readline(8192))
    if not response['ok']:
        raise ValueError(response['message'])
    print(response['message'])


def main():
    parser = argparse.ArgumentParser(description='Reload the selected BopBop session without losing chat or shell.')
    parser.add_argument('--session', default=os.environ.get('BOPBOP_SESSION'), metavar='SOCKET')
    parser.add_argument('--check', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--resume', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            build(args.check, checking=True)
        elif args.resume:
            ui = build(args.resume)
            ui.refresh_child = True
            ui.run()
        else:
            client(args.session)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Refresh: {exc}\n')


if __name__ == '__main__':
    main()
