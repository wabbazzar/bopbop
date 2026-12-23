"""Native Vim installation works without BopBop or the source working directory."""
import fcntl
import json
import os
import pty
from pathlib import Path
import subprocess
import sys
import termios
import time

import pyte
import pytest
from test_cli_tools import ROOT
from test_tui import ManagedTerminal
from test_completion_research import completion_server

INSTALLER = ROOT/'scripts/install-vim-completion.py'


class StandaloneVim(ManagedTerminal):
    def __init__(self, home, directory, host):
        self.master, self.slave = pty.openpty()
        self.screen = pyte.Screen(120, 35)
        self.screen.report_device_status = lambda *args, **kwargs: None
        sgr = self.screen.select_graphic_rendition
        self.screen.select_graphic_rendition = lambda *attrs, **kw: None if kw.get('private') else sgr(*attrs)
        self.stream = pyte.Stream(self.screen)
        self.resize(120, 35)
        self.original = termios.tcgetattr(self.slave)
        env = dict(os.environ, HOME=str(home), TERM='xterm-256color', BOP_COMPLETION_URL=host)
        env.pop('VIMINIT', None); env.pop('EXINIT', None)
        self.process = subprocess.Popen(['vim', '-n', 'first.py'], cwd=directory,
            env=env, stdin=self.slave, stdout=self.slave, stderr=self.slave)


def test_native_package_outside_repo_and_second_file(tmp_path, completion_server):
    host, requests = completion_server
    home = tmp_path/'home with spaces'; home.mkdir()
    (home/'.vimrc').write_text('set nocompatible\nset noswapfile\n')
    package = home/'.vim/pack/bopbop/start/bopbop-completion'
    subprocess.run([sys.executable, str(INSTALLER), '--destination', str(package)], check=True, capture_output=True)
    workspace = tmp_path/'elsewhere'; workspace.mkdir()
    (workspace/'first.py').write_text('def add(a, b):\n    return \n')
    (workspace/'second.py').write_text('def add(a, b):\n    return \n')
    term = StandaloneVim(home, workspace, host)
    try:
        term.wait('NORMAL: press i')
        assert not requests  # Installation/opening does not query Ollama.
        term.send('GA\x18\x15'); term.wait('INSERT+')
        term.send('\x19\x1b:w\r'); time.sleep(.2)
        assert (workspace/'first.py').read_text() == 'def add(a, b):\n    return a + b\n'
        term.send(':edit second.py\r'); term.wait('NORMAL: press i')
        term.send('GA\x18\x15'); term.wait('INSERT+')
        term.send('\x05\x1b:BopCompleteOff\r:echo "DISABLED"\r'); term.wait('DISABLED')
        term.send(':edit first.py | echo "FIRST AGAIN"\r'); term.wait('FIRST AGAIN')
        term.send(':edit second.py | echo "SECOND AGAIN"\r'); term.wait('SECOND AGAIN')
        term.send(':call writefile([string(exists("b:bop_completion"))], "disabled.txt") | echo "STATE SAVED"\r'); term.wait('STATE SAVED')
        assert (workspace/'disabled.txt').read_text() == '0\n'
        term.send(':BopCompleteOn\r'); term.wait('NORMAL: press i')
        term.send('GA\x18\x15'); term.wait('INSERT+')
        term.send('\x19\x1b:wq\r'); term.process.wait(timeout=5)
        assert (workspace/'second.py').read_text() == 'def add(a, b):\n    return a + b\n'
    finally:
        term.close()


def test_installer_update_remove_and_preserve_edits(tmp_path):
    package = tmp_path/'package'
    cmd = [sys.executable, str(INSTALLER), '--destination', str(package)]
    subprocess.run(cmd, check=True, capture_output=True)
    subprocess.run(cmd, check=True, capture_output=True)
    helper = package/'completion/bopbop_completion.py'
    original = helper.read_bytes()
    helper.write_bytes(original+b'\n# local edit\n')
    refused = subprocess.run(cmd+['--uninstall'], capture_output=True, text=True)
    assert refused.returncode != 0 and 'Preserving' in refused.stderr
    assert helper.read_bytes().endswith(b'# local edit\n')
    helper.write_bytes(original)
    subprocess.run(cmd+['--uninstall'], check=True, capture_output=True)
    assert not package.exists()
