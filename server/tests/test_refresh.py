"""Refresh acceptance against a copied application and real attached tmux."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import time

import pytest
from test_cli_tools import ROOT, installed, local
from test_inspector import model_server
from test_shell import hotkey
import test_tui
from test_tui import TmuxTerminal


@pytest.fixture
def app_copy(tmp_path, monkeypatch):
    root = tmp_path / 'app'
    shutil.copytree(ROOT / 'bin', root / 'bin', ignore=shutil.ignore_patterns('__pycache__'))
    (root / '.venv').symlink_to(ROOT / '.venv', target_is_directory=True)
    monkeypatch.setattr(test_tui, 'ROOT', root)
    # Observe the state delivered to the replacement, without a production test API.
    module = root / 'bin/bopbop_refresh.py'
    code = module.read_text().replace("    ui.hidden = True", "    ui.hidden = True\n    (ui.args.workspace / 'restored.json').write_text(json.dumps(state))")
    module.write_text(code)
    return root


def shell_command(term, command):
    term.send(command, pane='1');term.key('Enter', pane='1')


def shell_pid(term):
    return term.tmux('display-message', '-p', '-t', 'ride:0.1', '#{pane_pid}').strip()


def request_in_shell(term, root):
    shell_command(term, shlex.quote(str(root / 'bin/bopbop')) + ' refresh')


def test_reload_code_preserves_shell_draft_context_and_vim(installed, tmp_path, app_copy, model_server):
    host, requests = model_server
    engine_path=app_copy/'bin/bopbop-local.py'
    engine_path.write_text(engine_path.read_text().replace('        show_session_stats(session, display)', '        show_session_stats(session, display)\n        print("ENGINE_OLD")'))
    engine_stamp=engine_path.stat()
    shell_path=app_copy/'bin/bopbop_shell.py'
    shell_code=shell_path.read_text()
    shell_path.write_text(shell_code.replace("('F5', 'F6', 'F8', 'F9')", "('F6', 'F8', 'F9')"))
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOPBOP_OLLAMA_HOST': host})
    try:
        term.wait('Ready');term.send('remember REFRESH_CONTEXT');term.key('Enter');term.wait('Fixture answer')
        (tmp_path/'evidence.txt').write_text('pinned evidence\n')
        term.send('/inspect file evidence.txt');term.key('Enter');term.wait('File snapshot ready')
        term.key('F7')
        term.key('F10');term.wait_active('1')
        pid = shell_pid(term)
        shell_command(term, "export REFRESH_VAR=kept; mkdir -p child; cd child; printf 'SHELL_BEFORE\\n'")
        term.wait('SHELL_BEFORE', pane='1')
        hotkey(term, 'F8');term.wait_active('0');term.wait('Attached')
        term.send('retained draft')
        term.key('Left', 'Left')
        term.key('F10');term.wait_active('1')
        source = app_copy / 'bin/bopbop_tui.py'
        source.write_text(source.read_text().replace('· local agent', '· NEW_CODE_LOADED'))
        engine_path.write_text(engine_path.read_text().replace('ENGINE_OLD','ENGINE_NEW'))
        os.utime(engine_path,ns=(engine_stamp.st_atime_ns,engine_stamp.st_mtime_ns))
        shell_path.write_text(shell_code)
        request_in_shell(term, app_copy)
        term.wait('NEW_CODE_LOADED', timeout=20);term.wait('Refreshed')
        assert shell_pid(term) == pid
        hotkey(term,'F5');term.wait_active('0')
        term.key('F10');term.wait_active('1')
        state=json.loads((tmp_path/'restored.json').read_text())
        assert state['buffers']['draft'] == {'text':'retained draft','cursor':12}
        assert 'REFRESH_CONTEXT' in str(state['messages'])
        assert state['session']['turns'] == 1 and state['session']['totals']['model_calls'] == 1
        assert len(state['ui']['attachments']) == 1
        assert state['store']['pinned'] in [item['id'] for item in state['store']['items'] if item['body']=='pinned evidence\n']
        shell_command(term, 'printf "VAR=%s CWD=%s\\n" "$REFRESH_VAR" "$PWD"')
        term.wait('VAR=kept',pane='1');assert str(tmp_path/'child') in term.text('1')
        shell_command(term, "vi unsaved.txt && printf 'refresh-%s\\n' saved")
        term.wait('unsaved.txt', pane='1', absent='vi unsaved.txt')
        term.send('iKEEP_UNSAVED',pane='1');term.key('Escape',pane='1')
        term.wait('KEEP_UNSAVED', pane='1')
        hotkey(term,'F6');term.wait_active('0')
        term.send('\x01\x0b/refresh');term.key('Enter')
        # Wait for a second actual restored startup, not the old transcript line.
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            if term.text().count('Refreshed · chat and shell preserved')>=2:break
            time.sleep(.05)
        assert term.text().count('Refreshed · chat and shell preserved')>=2
        term.key('F10');term.wait_active('1');assert shell_pid(term)==pid
        term.send(':wq',pane='1');term.key('Enter',pane='1')
        term.wait('refresh-saved', pane='1')
        assert (tmp_path/'child/unsaved.txt').read_text()=='KEEP_UNSAVED\n'
        hotkey(term,'F8');term.wait_active('0')
        term.send('what did I ask you to remember?');term.key('Enter')
        deadline=time.monotonic()+5
        while len(requests)<2 and time.monotonic()<deadline:term.text();time.sleep(.05)
        assert 'REFRESH_CONTEXT' in str(requests[-1])
        term.wait('Finished')
        term.send('/stats');term.key('Enter');term.wait('ENGINE_NEW',absent='ENGINE_OLD')
        unrelated=term.tmux('split-window','-d','-P','-F','#{pane_id}','sleep 30').strip()
        term.send('/exit');term.key('Enter')
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            panes=term.tmux('list-panes','-a','-F','#{pane_id}').splitlines()
            if panes == [unrelated]:break
            time.sleep(.05)
        assert panes == [unrelated]
    finally:term.close()


@pytest.mark.parametrize('failure', ['syntax', 'startup', 'render'])
def test_refresh_failure_keeps_session_and_can_retry(installed,tmp_path,app_copy,failure):
    term=TmuxTerminal(installed,tmp_path,extra_env={'SHELL':'/bin/sh'})
    try:
        term.wait('Ready');term.key('F10');term.wait_active('1');pid=shell_pid(term)
        target=app_copy/'bin'/('bopbop_tui.py' if failure in {'syntax','render'} else 'bopbop_refresh.py')
        original=target.read_text()
        if failure=='syntax':target.write_text(original+'\nTHIS IS NOT VALID PYTHON !!!\n')
        elif failure=='render':target.write_text(original.replace('    def before_render(self, app):', "    def before_render(self, app):\n        if getattr(self, 'refresh_child', False):\n            raise RuntimeError('fixture render startup failure')"))
        else:target.write_text(original.replace('    ui = TerminalUI(', "    if not checking:\n        raise RuntimeError('replacement startup fixture failure')\n    ui = TerminalUI("))
        request_in_shell(term,app_copy)
        term.wait('Refresh failed' if failure=='syntax' else 'session recovered',timeout=20)
        assert shell_pid(term)==pid
        target.write_text(original)
        request_in_shell(term,app_copy)
        term.wait('Refreshed',timeout=20)
        assert shell_pid(term)==pid
    finally:term.close()


def test_refresh_client_requires_a_target(app_copy):
    env={k:v for k,v in os.environ.items() if k!='BOPBOP_SESSION'}
    result=subprocess.run([str(app_copy/'bin/bopbop'),'refresh'],env=env,capture_output=True,text=True)
    assert result.returncode==1 and 'No session target' in result.stderr


@pytest.mark.parametrize('cancel', [False, True])
def test_refresh_waits_for_tool_then_preserves_hidden_pane(installed,tmp_path,app_copy,cancel):
    # A deterministic tool barrier proves refresh waits and doesn't replay work.
    handler=installed/'handler.py'
    handler.write_text('import json,time\nfrom pathlib import Path\n'
                      'p=Path("runs"); p.write_text(p.read_text()+"x" if p.exists() else "x")\n'
                      'Path("started").touch()\n'
                      'while not Path("release").exists(): time.sleep(.02)\n'
                      'print(json.dumps({"ok":True,"count":9}))\n')
    defs=json.loads((installed/'tools.json').read_text());defs['tools'][0]['timeout_seconds']=15
    (installed/'tools.json').write_text(json.dumps(defs))
    term=TmuxTerminal(installed,tmp_path,extra_env={'SHELL':'/bin/sh'})
    try:
        term.wait('Ready');term.key('F10');term.wait_active('1');pid=shell_pid(term)
        address_file=tmp_path/'address'
        shell_command(term,'printf %s "$BOPBOP_SESSION" > '+shlex.quote(str(address_file))+'; echo ADDRESS_READY')
        deadline=time.monotonic()+3
        while (not address_file.exists() or not address_file.read_text()) and time.monotonic()<deadline:term.text('1');time.sleep(.03)
        address=address_file.read_text()
        hotkey(term,'F9');term.wait_active('0')
        term.send('/call sample_count {"window":"24h"}');term.key('Enter')
        deadline=time.monotonic()+4
        while not (installed/'started').exists() and time.monotonic()<deadline:term.text();time.sleep(.03)
        assert (installed/'started').exists()
        for _ in range(2):
            request=subprocess.run([str(app_copy/'bin/bopbop'),'refresh','--session',address],
                                   env=term.env,capture_output=True,text=True)
            assert request.returncode==0
        term.wait('waiting for current turn')
        assert 'Refreshed' not in term.text()
        assert len(term.tmux('list-panes','-t','ride:0','-F','#{pane_id}').splitlines())==1
        if cancel:
            term.key('C-c')
        else:
            (installed/'release').touch()
        term.wait('Refreshed',timeout=20)
        assert (installed/'runs').read_text()=='x'
        assert term.text().count('Refreshed · chat and shell preserved')==1
        assert len(term.tmux('list-panes','-t','ride:0','-F','#{pane_id}').splitlines())==1
        term.key('F10');term.wait_active('1');assert shell_pid(term)==pid
        hotkey(term,'F8');term.wait_active('0');term.wait('Attached')
    finally:term.close()


def test_refresh_roundtrip_state_is_versioned_private_and_complete(local, installed, tmp_path):
    from argparse import Namespace
    from prompt_toolkit.input import DummyInput
    from prompt_toolkit.output import DummyOutput
    from prompt_toolkit.document import Document
    from bopbop_tui import TerminalUI
    from bopbop_inspector import Snapshot
    from bopbop_refresh import save,read,restore
    from test_cli_tools import runtime_for
    args=Namespace(workspace=tmp_path,model='fixture',ui='single',color='never')
    ui=TerminalUI(local,args,runtime_for(local,installed),[{'role':'system','content':'kept'}],
                  local.SessionStats(),input=DummyInput(),output=DummyOutput())
    root=tmp_path/'runtime';root.mkdir(mode=0o700)
    ui.shell.root=root;ui.shell.address=str(root/'control.sock')
    ui.draft.document=Document('first line\nsecond line',7)
    ui.history=['older'];ui.history_edits={0:'edited older'};ui.history_index=0
    item=Snapshot('file','pinned file','one\ntwo',{'path':'example.txt'})
    ui.select_snapshot(item);ui.store.pinned=item.id
    ui.add_attachment(item.attachment(1,2))
    path=save(ui);assert path.stat().st_mode & 0o777==0o600
    state=read(path)
    ui.draft.reset();ui.attachments=[];ui.store.items.clear()
    restore(ui,state)
    assert ui.draft.document==Document('first line\nsecond line',7)
    assert ui.history_edits=={0:'edited older'}
    assert ui.store.pinned==item.id and ui.store.items[item.id].digest==item.digest
    assert ui.attachments[0]['sha256']==item.digest
    path.write_text(json.dumps({**state,'version':999}))
    with pytest.raises(ValueError,match='version'):read(path)


def test_refresh_targets_only_one_of_two_sessions(installed,tmp_path,app_copy):
    terms=[TmuxTerminal(installed,tmp_path,extra_env={'SHELL':'/bin/sh'}) for _ in range(2)]
    try:
        for term in terms:term.wait('Ready');term.key('F10');term.wait_active('1')
        pids=[shell_pid(term) for term in terms]
        request_in_shell(terms[0],app_copy);terms[0].wait('Refreshed',timeout=20)
        assert 'Refreshed' not in terms[1].text()
        assert [shell_pid(term) for term in terms]==pids
    finally:
        for term in terms:term.close()
