"""Native shell pane lifecycle and explicit, bounded terminal capture."""
import asyncio
import json
import os
import pathlib
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile

from bopbop_inspector import Snapshot


def ensure_tmux():
    """Start a private tmux session before chat starts, when needed."""
    if not os.environ.get('TMUX') and shutil.which('tmux'):
        command = shlex.join([sys.executable, *sys.argv])
        home = pathlib.Path.home()
        config_home = pathlib.Path(os.environ.get('XDG_CONFIG_HOME', str(home / '.config')))
        candidates = [home / '.tmux.conf', config_home / 'tmux/tmux.conf']
        config = next((path for path in candidates if path.is_file()), None)
        # Some normal user configs set window options. Source them only once
        # the initial window exists, avoiding tmux's startup error view.
        argv = ['tmux', '-L', f'bopbop-{os.getpid()}', '-f', '/dev/null',
                'new-session', '-s', 'bopbop', command]
        for path in [pathlib.Path('/etc/tmux.conf'), config]:
            if path and path.is_file():
                argv += [';', 'source-file', str(path)]
        argv += [';', 'set-option', 'status', 'off']
        os.execvp('tmux', argv)



class ShellPane:
    def __init__(self, ui):
        self.ui = ui
        self.pane = None
        self.parked = False
        self.bindings = []
        self.mouse_setting = None
        self.session = None
        self.root = None
        self.address = None
        self.server = None

    def tmux(self, *args, check=True):
        return subprocess.run(['tmux', *args], capture_output=True, text=True,
                              timeout=3, check=check)

    async def start(self):
        if self.root is None:
            self.root = pathlib.Path(tempfile.mkdtemp(prefix='bopbop-shell-'))
        self.address = str(self.root / 'control.sock')
        pathlib.Path(self.address).unlink(missing_ok=True)
        self.server = await asyncio.start_unix_server(self.receive, self.address, limit=65536)
        if self.pane and self.alive():
            self.restore_bindings()
            self.bind_controls()

    async def receive(self, reader, writer):
        try:
            data = json.loads(await asyncio.wait_for(reader.readline(), 3))
            action = data['action']
            if action == 'refresh':
                self.ui.request_refresh()
            elif action == 'f8':
                self.capture(self.tmux('capture-pane', '-p', '-t', self.pane).stdout, 'screen')
            elif action == 'f9':
                self.toggle()
            elif action == 'f5':
                self.ui.shortcut('f5')
                self.tmux('select-pane', '-t', os.environ['TMUX_PANE'])
            elif action == 'f6':
                self.tmux('select-pane', '-t', os.environ['TMUX_PANE'])
            self.ui.app.invalidate()
            writer.write(json.dumps({'ok': True, 'message': self.ui.notice}).encode() + b'\n')
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
            self.ui.notice = str(exc)
            self.ui.app.invalidate()
            writer.write(json.dumps({'ok': False, 'message': str(exc)}).encode() + b'\n')
        finally:
            await writer.drain()
            writer.close()
            await writer.wait_closed()

    def capture(self, text, scope):
        if not isinstance(text, str) or not text.strip() or len(text.encode()) > 32000:
            raise ValueError('Select nonempty output within the 32 KB attachment limit')
        item = Snapshot('terminal', f'Shell {scope}', text,
                        {'scope': scope, 'workspace': str(self.ui.args.workspace)})
        self.ui.add_attachment(item.attachment(1, len(item.content().splitlines())))
        self.ui.store.add(item)
        self.ui.app.layout.focus(self.ui.input_control)
        self.tmux('select-pane', '-t', os.environ['TMUX_PANE'])

    def alive(self):
        if self.pane and self.tmux('display-message', '-p', '-t', self.pane,
                                  '#{pane_id}', check=False).stdout.strip() == self.pane:
            return True
        self.pane = None
        self.parked = False
        return False

    def reveal(self):
        if not self.alive():
            return False
        if self.parked:
            self.tmux('join-pane', '-h', '-s', self.pane, '-t', os.environ['TMUX_PANE'])
            self.parked = False
        self.show_chat()
        self.tmux('select-pane', '-t', self.pane)
        return True

    def show_chat(self):
        self.ui.inspector_visible = False
        self.ui.docs_picking = False
        self.ui.app.layout.focus(self.ui.input_control)
        self.ui.app.invalidate()

    def bind(self, table, key, command):
        previous = self.tmux('list-keys', '-T', table, key, check=False).stdout.strip()
        tokens = shlex.split(previous) if previous else []
        fallback = shlex.join(tokens[tokens.index(key) + 1:]) if key in tokens else f'send-keys {key}'
        self.tmux('bind-key', '-T', table, key, 'if-shell', '-F',
                  f'#{{==:#{{pane_id}},{self.pane}}}', command, fallback)
        installed = self.tmux('list-keys', '-T', table, key).stdout.strip()
        self.bindings.append((table, key, previous, installed))

    def open(self):
        if self.reveal():
            return
        if not os.environ.get('TMUX_PANE'):
            raise ValueError('F10 needs tmux. Install tmux and restart BopBop.')
        self.show_chat()
        self.restore_bindings()
        if self.session is None:
            self.session = self.tmux('display-message', '-p', '-t', os.environ['TMUX_PANE'], '#{session_id}').stdout.strip()
            self.mouse_setting = self.tmux('show-options', '-v', '-t', self.session, 'mouse').stdout.strip()
            self.tmux('set-option', '-t', self.session, 'mouse', 'on')
        shell = os.environ.get('SHELL') or '/bin/sh'
        command = shlex.join(['env', f'PATH={os.environ.get("PATH", "")}', f'BOPBOP_SESSION={self.address}', shell, '-i'])
        # Give the shell focus only after its keys are ready for input.
        self.pane = self.tmux('split-window', '-d', '-h', '-P', '-F', '#{pane_id}',
                              '-t', os.environ['TMUX_PANE'], '-c',
                              str(self.ui.args.workspace), command).stdout.strip()
        self.bind_controls()
        self.tmux('select-pane', '-t', self.pane)
        self.ui.notice = 'F10 shell · F8 attach screen to chat · F6 switch focus'

    def bind_controls(self):
        helper = shlex.join([sys.executable, str(pathlib.Path(__file__).resolve()), self.address])
        for key in ('F5', 'F6', 'F8', 'F9'):
            self.bind('root', key, 'run-shell -b ' + shlex.quote(helper + ' ' + key.lower()))
        self.bind('root', 'F10', 'select-pane -t ' + self.pane)

    def toggle(self):
        if not self.alive():
            return False
        if self.parked:
            self.reveal()
        else:
            self.tmux('break-pane', '-d', '-s', self.pane, '-n', 'bopbop-shell')
            self.parked = True
            self.tmux('select-pane', '-t', os.environ['TMUX_PANE'])
        return True

    def restore_bindings(self):
        for table, key, previous, installed in reversed(self.bindings):
            if self.tmux('list-keys', '-T', table, key, check=False).stdout.strip() == installed:
                if previous:
                    self.tmux(*shlex.split(previous), check=False)
                else:
                    self.tmux('unbind-key', '-T', table, key, check=False)
        self.bindings.clear()

    def disconnect(self):
        if self.server:
            self.server.close()
            self.server = None

    def close(self):
        try:
            self.restore_bindings()
            if self.session and self.tmux('show-options', '-v', '-t', self.session, 'mouse', check=False).stdout.strip() == 'on':
                if self.mouse_setting:
                    self.tmux('set-option', '-t', self.session, 'mouse', self.mouse_setting, check=False)
                else:
                    self.tmux('set-option', '-u', '-t', self.session, 'mouse', check=False)
            if self.pane:
                self.tmux('kill-pane', '-t', self.pane, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
        self.disconnect()
        if self.root:
            shutil.rmtree(self.root, ignore_errors=True)


if __name__ == '__main__':
    data = {'action': sys.argv[2]}
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(4)
        client.connect(sys.argv[1])
        client.sendall(json.dumps(data).encode() + b'\n')
        client.recv(64)
