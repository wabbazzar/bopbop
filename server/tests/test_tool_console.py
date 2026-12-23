"""Console boundaries: actual PTY keys, candidate-only inference, direct dispatch."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from test_cli_tools import ROOT, installed, local, runtime_for
from test_tui import ManagedTerminal
import bopbop_suggestions as proposals


def test_suggestions_have_no_execution_protocol(monkeypatch):
    seen = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit):
            return json.dumps({'message': {'content': json.dumps({'candidates': [
                {'name':'status','arguments':{}}, {'name':'invented','arguments':{}}]})}}).encode()
    def request(req, **kwargs):
        seen.append(json.loads(req.data)); return Response()
    monkeypatch.setattr(proposals.urllib.request, 'urlopen', request)
    definitions = [({'name':'status','description':'Read status','parameters':{
        'type':'object','properties':{},'required':[]}}, None)]
    assert proposals.suggest_calls('model','status please',definitions) == [{'name':'status','arguments':{}}]
    assert 'tools' not in seen[0]
    assert seen[0]['stream'] is False


def test_console_direct_call_and_no_inline_model(installed, tmp_path):
    terminal = ManagedTerminal(installed, tmp_path, mode='console')
    try:
        terminal.wait('tool console')
        terminal.send('/call sample_count {"window":"24h","limit":17}\r')
        terminal.wait('Tool result')
        assert '"count": 17' in terminal.text
        assert (installed / 'called').exists()
        (installed / 'called').unlink()
        terminal.send('/call sample_count {"window":"24h"} :: explain\r')
        terminal.wait('remove the :: question')
        assert '◆ answer' not in terminal.text
        assert not (installed / 'called').exists()
    finally:
        terminal.close()


def test_media_adapter_cannot_download():
    spec=importlib.util.spec_from_file_location('media',ROOT/'packs/media-discovery/scripts/media.py')
    media=importlib.util.module_from_spec(spec);spec.loader.exec_module(media)
    argv=media.command('movie_search',{'title':'The Matrix','year':1999,'limit':3})
    assert '--dry-run' in argv and '--candidates' in argv
    broad = media.command('movie_search', {'title':'Lost Eden','limit':3})
    assert '--year' not in broad and '--dry-run' in broad and '--candidates' in broad
    assert media.command('movie_library',{}) == ['movie','--list']
    for name,args in [('movie_download',{}),('movie_search',{'title':'--force','year':1999,'limit':3}),
                      ('movie_search',{'title':'Matrix','year':True,'limit':3})]:
        with pytest.raises(ValueError):media.command(name,args)


def test_real_keys_select_edit_dismiss_and_execute_once(installed, tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append(body)
            result={'message':{'content':json.dumps({'candidates':[
                {'name':'sample_count','arguments':{'window':'24h','limit':7}},
                {'name':'sample_count','arguments':{'window':'7d','limit':9}}]})}}
            raw=json.dumps(result).encode();self.send_response(200);self.end_headers();self.wfile.write(raw)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    (installed/'handler.py').write_text('import json,sys\nfrom pathlib import Path\nr=json.load(sys.stdin)\nwith Path("calls").open("a") as f:f.write(json.dumps(r)+"\\n")\nprint(json.dumps({"ok":True,"count":r["arguments"]["limit"]}))\n')
    terminal=ManagedTerminal(installed,tmp_path,mode='console',extra_env={
        'BOPBOP_OLLAMA_HOST':f'http://127.0.0.1:{server.server_port}'})
    try:
        terminal.wait('tool console');terminal.send('show counts')
        terminal.wait('2 suggestions')
        assert not (installed/'calls').exists()
        terminal.send('\x1b[B\t')  # Down, Tab: edit second candidate, not execute.
        terminal.wait('"limit": 9')
        assert not (installed/'calls').exists()
        terminal.send('\r\r')
        terminal.wait('"count": 9')
        assert len((installed/'calls').read_text().splitlines())==1
        terminal.send('show counts');terminal.wait('2 suggestions')
        terminal.send('\x1b');terminal.wait('tool console')
        assert len((installed/'calls').read_text().splitlines())==1
        assert all('tools' not in request for request in requests)
    finally:
        terminal.close();server.shutdown();server.server_close()


def test_editing_invalidates_inflight_suggestions(installed, tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading,time
    old_started=threading.Event();release=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            old=body['messages'][-1]['content']=='old intent'
            if old:old_started.set();release.wait(3)
            raw=json.dumps({'message':{'content':json.dumps({'candidates':[
                {'name':'sample_count','arguments':{'window':'24h','limit':3 if old else 19}}]})}}).encode()
            try:self.send_response(200);self.end_headers();self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    terminal=ManagedTerminal(installed,tmp_path,mode='console',extra_env={
        'BOPBOP_OLLAMA_HOST':f'http://127.0.0.1:{server.server_port}'})
    try:
        terminal.wait('tool console');terminal.send('old intent');terminal.wait('Finding tool calls')
        assert old_started.wait(2)
        if terminal.tmux:
            import subprocess
            def busy_marker():
                return subprocess.check_output([
                    terminal.tmux, '-L', f'bopbop-{terminal.process.pid}',
                    'display-message', '-p', '#{@bopbop_worker}'
                ], text=True).strip()
            assert busy_marker().isdigit()
        terminal.send('\x15new intent');release.set()
        terminal.wait('"limit": 19')
        terminal.send('\r');terminal.wait('"count": 19')
        assert '"count": 3' not in terminal.text
        if terminal.tmux:
            deadline=time.monotonic()+2
            while busy_marker() and time.monotonic()<deadline:
                time.sleep(.05)
            assert not busy_marker()
    finally:
        release.set();terminal.close();server.shutdown();server.server_close()


def test_console_exposes_only_selected_pack_tools(local, installed, tmp_path):
    runtime=runtime_for(local,installed,profile=None)
    runtime.tool_console=True
    assert [d['name'] for d,_ in runtime.tool_definitions]==['sample_count']
    assert runtime.execute(tmp_path,'run_command',{'command':'touch should-not-exist'}).startswith('ERROR:')
    assert not (tmp_path/'should-not-exist').exists()


def test_candidate_cannot_invent_declared_user_value(monkeypatch):
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,limit):
            return json.dumps({'message':{'content':json.dumps({'candidates':[
                {'name':'search','arguments':{'year':1999}}]})}}).encode()
    monkeypatch.setattr(proposals.urllib.request,'urlopen',lambda *a,**kw:Response())
    definitions=[({'name':'search','description':'Search with user year','require_user_fields':['year'],
                  'parameters':{'type':'object','properties':{'year':{'type':'integer'}},'required':['year']}},None)]
    assert proposals.suggest_calls('model','search The Matrix',definitions)==[]
    assert proposals.suggest_calls('model','search The Matrix 1999',definitions)==[{'name':'search','arguments':{'year':1999}}]


def test_tool_owned_console_labels_validate(installed):
    from bopbop_packs import Pack
    path=installed/'tools.json';doc=json.loads(path.read_text())
    doc['tools'][0].update(display_name='Count observations',effects='Read-only fixture',
                          display_variants={'window':{'24h':'One day of observations'}},require_user_fields=['window'])
    path.write_text(json.dumps(doc));assert Pack(installed).definitions[0]['display_name']=='Count observations'
    doc['tools'][0]['display_variants']['window']['invented']='No such enum'
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='declared enum'):Pack(installed)


def test_console_failure_and_cancellation_are_not_success(installed,tmp_path):
    (installed/'handler.py').write_text('import time\nfrom pathlib import Path\nPath("started").touch()\ntime.sleep(8)\nprint("{}")\n')
    path=installed/'tools.json';doc=json.loads(path.read_text());doc['tools'][0]['timeout_seconds']=10;path.write_text(json.dumps(doc))
    terminal=ManagedTerminal(installed,tmp_path,mode='console')
    try:
        terminal.wait('tool console')
        terminal.send('/call sample_count {"window":"invalid"}\r')
        terminal.wait('must be one of');assert not (installed/'started').exists()
        terminal.send('\x15/call sample_count {"window":"24h"}\r')
        terminal.wait('Running')
        terminal.send('\x03');terminal.wait('Completed tool actions are not undone')
        assert '◆ Tool result' not in terminal.text
        (installed/'handler.py').write_text('raise SystemExit(3)\n')
        terminal.send('/call sample_count {"window":"24h"}\r')
        terminal.wait('handler exited with status 3')
        assert '"ok": false' in terminal.text
    finally:terminal.close()


def test_console_preserves_partial_flag_and_escapes_controls(installed,tmp_path):
    (installed/'handler.py').write_text('import json\nprint(json.dumps({"ok":True,"truncated":True,"output":"partial tail\\n\\x1b[2Jliteral control"}))\n')
    terminal=ManagedTerminal(installed,tmp_path,mode='console')
    try:
        terminal.wait('tool console');terminal.send('/call sample_count {"window":"24h"}\r')
        terminal.wait('literal control')
        assert '"truncated": true' in terminal.text
        assert '\\x1b[2J' in terminal.text
        assert 'Tool result' in terminal.text
    finally:terminal.close()
