"""Real shell, ordinary vi saves, explicit capture and owned-pane cleanup."""
import os
import time
import pytest
from test_cli_tools import installed
from test_tui import TmuxTerminal
from test_inspector import model_server


def hotkey(term, key):
    # Send through the attached client: tmux send-keys bypasses root bindings.
    os.write(term.master, {'F5': b'\x1b[15~', 'F6': b'\x1b[17~', 'F8': b'\x1b[19~',
                          'F9': b'\x1b[20~'}[key])
    time.sleep(.2)


def test_shell_vi_save_capture_and_return(installed, tmp_path, model_server):
    host, requests = model_server
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOPBOP_OLLAMA_HOST': host})
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vi ticket005.txt', pane='1'); term.key('Enter', pane='1')
        term.wait('ticket005.txt', pane='1', absent='vi ticket005.txt')
        term.send('iREAL_SAVED_TICKET', pane='1'); term.key('Escape', pane='1')
        term.send(':wq', pane='1'); term.key('Enter', pane='1')
        deadline = time.monotonic() + 4
        while not (tmp_path / 'ticket005.txt').exists() and time.monotonic() < deadline:
            term.text('1'); time.sleep(.05)
        assert (tmp_path / 'ticket005.txt').read_text() == 'REAL_SAVED_TICKET\n'
        term.send("printf 'OLD_SCROLLBACK\\n'; clear; cat ticket005.txt", pane='1');term.key('Enter', pane='1')
        term.wait('REAL_SAVED_TICKET', pane='1', absent='OLD_SCROLLBACK')
        hotkey(term, 'F8'); term.wait_active('0');term.wait('Attached')
        term.send('explain captured text');term.key('Enter');term.wait('Fixture answer')
        payload = str(requests[-1])
        assert 'REAL_SAVED_TICKET' in payload and 'OLD_SCROLLBACK' not in payload
        assert 'F5 Chat' in term.text()
        term.key('F10');term.wait_active('1')
        hotkey(term, 'F8');term.wait_active('0');term.wait('Shell screen')
        assert 'F11' not in term.text()
    finally:
        term.close()


@pytest.mark.parametrize('parked', [False, True])
@pytest.mark.parametrize('refresh', [False, True])
def test_exit_removes_only_owned_shell_and_restores_keys(installed, tmp_path, parked, refresh):
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh'})
    try:
        term.wait('Ready')
        term.tmux('bind-key', '-T', 'root', 'F6', 'display-message', 'original')
        original = term.tmux('list-keys', '-T', 'root', 'F6')
        term.tmux('set-option', 'mouse', 'off')
        term.key('F10');term.wait_active('1')
        if refresh:
            hotkey(term, 'F6');term.wait_active('0')
            term.send('/refresh');term.key('Enter');term.wait('Refreshed', timeout=20)
            term.key('F10');term.wait_active('1')
        owned = term.tmux('display-message', '-p', '-t', 'ride:0.1', '#{pane_id}').strip()
        unrelated = term.tmux('split-window', '-d', '-P', '-F', '#{pane_id}', '-t', 'ride:0.0', 'sleep 30').strip()
        hotkey(term, 'F9' if parked else 'F6');term.wait_active('0')
        term.send('/exit');term.key('Enter')
        deadline = time.monotonic()+5
        while time.monotonic()<deadline:
            panes=term.tmux('list-panes','-a','-F','#{pane_id}').splitlines()
            if owned not in panes:break
            time.sleep(.05)
        assert owned not in panes and unrelated in panes
        assert term.tmux('list-keys','-T','root','F6') == original
        assert term.tmux('show-options','-v','mouse').strip() == 'off'
    finally:
        term.close()


def test_launch_outside_tmux_opens_shell_without_losing_chat(installed, tmp_path):
    import subprocess
    from test_tui import ManagedTerminal
    (tmp_path / '.tmux.conf').write_text('set -w history-limit 12345\n')
    term = ManagedTerminal(installed, tmp_path, extra_env={'TMUX': '', 'TMUX_PANE': '', 'SHELL': '/bin/sh', 'HOME': str(tmp_path)})
    server = f'bopbop-{term.process.pid}'
    try:
        term.wait('Ready')
        term.send('retained draft')
        term.send(b'\x1b[21~')
        term.wait('F10 shell')
        panes = subprocess.check_output(['tmux', '-L', server, 'list-panes', '-F', '#{pane_id}'], text=True).splitlines()
        assert len(panes) == 2
        assert subprocess.check_output(['tmux', '-L', server, 'show-options', '-wv', 'history-limit'], text=True).strip() == '12345'
        term.send('printf BOOTSTRAP_OK\r');term.wait('BOOTSTRAP_OK')
        term.send(b'\x1b[17~')
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            active = subprocess.check_output(['tmux', '-L', server, 'display-message', '-p', '#{pane_index}'], text=True).strip()
            if active == '0': break
            time.sleep(.05)
        assert active == '0'
        term.wait('bopbop> retained draft')
        term.send('\x15/exit\r');term.process.wait(timeout=5)
    finally:
        subprocess.run(['tmux', '-L', server, 'kill-server'], capture_output=True)
        term.close()


@pytest.mark.parametrize('refresh', [False, True])
def test_native_mouse_drag_copies_and_keeps_user_binding(installed, tmp_path, refresh):
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh'})
    try:
        term.wait('Ready')
        term.tmux('set-option', 'mouse', 'off')
        original = term.tmux('list-keys', '-T', 'copy-mode', 'MouseDragEnd1Pane')
        term.key('F10');term.wait_active('1')
        if refresh:
            hotkey(term, 'F6');term.wait_active('0')
            term.send('/refresh');term.key('Enter');term.wait('Refreshed', timeout=20)
            term.key('F10');term.wait_active('1')
        term.send("clear; printf 'COPY_ME_NATIVE\\n'", pane='1');term.key('Enter', pane='1')
        term.wait('COPY_ME_NATIVE', pane='1')
        screen = term.text('1').splitlines()
        row = next(i for i,line in enumerate(screen) if line.strip() == 'COPY_ME_NATIVE')
        left, top = map(int, term.tmux('display-message','-p','-t','ride:0.1','#{pane_left} #{pane_top}').split())
        x,y=left+1,top+row+1
        for event in [f'\x1b[<0;{x};{y}M', f'\x1b[<32;{x+14};{y}M',f'\x1b[<0;{x+14};{y}m']:
            os.write(term.master,event.encode());time.sleep(.1)
        assert term.tmux('show-buffer').strip() == 'COPY_ME_NATIVE'
        assert term.tmux('list-keys','-T','copy-mode','MouseDragEnd1Pane') == original
        assert 'attachments' not in term.text('0')
    finally:
        term.close()


def test_f8_captures_vim_without_changing_yank_or_unsaved_buffer(installed, tmp_path, model_server):
    host, requests = model_server
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOPBOP_OLLAMA_HOST': host})
    try:
        term.wait('Ready');term.key('F10');term.wait_active('1')
        term.send('vi unsaved.txt', pane='1');term.key('Enter', pane='1')
        term.wait('unsaved.txt', pane='1', absent='vi unsaved.txt')
        term.send('iUNSAVED_YANK', pane='1');term.key('Escape', pane='1')
        term.send('yy', pane='1')
        term.wait('UNSAVED_YANK', pane='1')
        assert not requests
        assert not (tmp_path / 'unsaved.txt').exists()
        hotkey(term, 'F8');term.wait_active('0');term.wait('Attached')
        term.send('explain the editor screen');term.key('Enter');term.wait('Fixture answer')
        assert 'UNSAVED_YANK' in str(requests[-1])
        term.key('F10');term.wait_active('1')
        term.send('p:wq', pane='1');term.key('Enter', pane='1')
        deadline=time.monotonic()+4
        while not (tmp_path / 'unsaved.txt').exists() and time.monotonic()<deadline:
            term.text('1');time.sleep(.05)
        assert (tmp_path / 'unsaved.txt').read_text() == 'UNSAVED_YANK\nUNSAVED_YANK\n'
    finally:
        term.close()


def test_f9_then_f10_never_stacks_inspector_and_shell(installed, tmp_path):
    term = TmuxTerminal(installed, tmp_path, columns=300, extra_env={'SHELL': '/bin/sh'})
    try:
        term.wait('Ready')
        hotkey(term, 'F9');term.wait('DOCS')
        term.key('F10');term.wait_active('1')
        term.wait('F10 shell', absent='DOCS')
        owned = term.tmux('display-message', '-p', '-t', 'ride:0.1', '#{pane_id}').strip()
        for _ in range(3):
            hotkey(term, 'F9');term.wait_active('0')
            term.key('F10');term.wait_active('1')
            panes = term.tmux('list-panes', '-a', '-F', '#{pane_id}').splitlines()
            assert len(panes) == 2 and owned in panes
            assert 'DOCS' not in term.text('0')
        hotkey(term, 'F6');term.wait_active('0')
        term.key('F2');term.wait('Find tool:')
        # Inspector replaces chat in its existing pane while shell is visible.
        assert 'Type / for commands.' not in term.text('0')
        term.key('F10');term.wait_active('1')
        term.wait('Type / for commands.', absent='Find tool:')
    finally:
        term.close()


@pytest.mark.parametrize('with_shell', [False, True])
def test_f5_returns_each_inspector_view_to_chat_without_changing_shell(installed,tmp_path,with_shell):
    term=TmuxTerminal(installed,tmp_path,extra_env={'SHELL':'/bin/sh'})
    try:
        term.wait('Ready')
        if with_shell:
            term.key('F10');term.wait_active('1')
            hotkey(term,'F6');term.wait_active('0')
        panes=term.tmux('list-panes','-a','-F','#{pane_id} #{pane_pid}')
        term.send('draft stays')
        for key,label in [('F2','Find tool:'),('F3','No result snapshot yet'),('F4','No context snapshot yet')]:
            term.key(key);term.wait(label)
            term.key('F5');term.wait('Type / for commands.',absent=label)
            assert 'bopbop> draft stays' in term.text()
            assert 'F5 Chat' in term.text()
            assert term.tmux('list-panes','-a','-F','#{pane_id} #{pane_pid}')==panes
        if with_shell:
            term.key('F10');term.wait_active('1')
            hotkey(term,'F5');term.wait_active('0')
            term.wait('bopbop> draft stays')
            hotkey(term,'F9')
            hidden=term.tmux('list-panes','-a','-F','#{pane_id} #{pane_pid}')
            term.key('F2');term.wait('Find tool:')
            term.key('F5');term.wait('Type / for commands.',absent='Find tool:')
            assert len(term.tmux('list-panes','-t','ride:0','-F','#{pane_id}').splitlines())==1
            assert term.tmux('list-panes','-a','-F','#{pane_id} #{pane_pid}')==hidden
    finally:term.close()
