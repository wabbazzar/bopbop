"""Opt-in research prototype in real Vim inside F10; no live model required."""
import json
import os
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_cli_tools import ROOT, installed
from test_tui import TmuxTerminal


@pytest.fixture
def completion_server(request):
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append(body)
            time.sleep(.35)
            data = (json.dumps(getattr(request, 'param', {'response': 'a + b', 'done': True}))+'\n').encode()
            self.send_response(200)
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}', requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_vim_completion_accept_dismiss_stale_debounce_and_save(installed, tmp_path, completion_server):
    if not shutil.which('vim'):
        pytest.skip('Full Vim with jobs required for research prototype')
    host, requests = completion_server
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOP_COMPLETION_URL': host})
    path = tmp_path/'completion.py'
    path.write_text('def add(a, b):\n    return \n')
    prototype = ROOT/'docs/research/code-completion/prototype.vim'
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send(f'vim -Nu NONE -n completion.py', pane='1'); term.key('Enter', pane='1')
        term.wait('completion.py', pane='1')
        term.send(f':source {prototype}', pane='1'); term.key('Enter', pane='1')
        term.wait('Research completion:', pane='1')
        term.send('GA', pane='1')
        term.key('C-x', 'C-u', pane='1')
        term.wait('INSERT+', pane='1')
        term.key('C-e', 'Escape', pane='1')
        term.send(':w', pane='1'); term.key('Enter', pane='1')
        time.sleep(.2)
        assert path.read_text() == 'def add(a, b):\n    return \n'
        term.send('A', pane='1'); term.key('C-x', 'C-u', pane='1')
        term.wait('INSERT+', pane='1')
        term.key('C-y', 'Escape', pane='1')
        term.send(':w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text() == 'def add(a, b):\n    return a + b\n'
        # Yank/paste are still Vim operations, no extra model request.
        before = len(requests)
        term.send('yyp', pane='1'); term.send(':w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text().endswith('    return a + b\n    return a + b\n')
        assert len(requests) == before
        # Undo paste and accepted completion; request then edit while pending.
        term.send('uuA', pane='1'); term.key('C-x', 'C-u', pane='1'); time.sleep(.15)
        term.send('CHANGED', pane='1'); time.sleep(.6)
        assert 'INSERT+' not in term.text('1')
        term.key('Escape', pane='1')
        term.send(':w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert 'CHANGED' in path.read_text() and 'a + b' not in path.read_text()
        # Buffer-local automatic mode, rapid typing must coalesce.
        term.send(':BopCompleteAuto', pane='1'); term.key('Enter', pane='1')
        term.send('A', pane='1'); before = len(requests)
        for char in 'xyz':
            term.send(char, pane='1'); time.sleep(.03)
        term.wait('INSERT+', pane='1')
        assert len(requests) == before+1
        term.key('C-e', 'Escape', pane='1')
        term.send(':BopCompleteOff', pane='1'); term.key('Enter', pane='1')
        term.send(':wq', pane='1'); term.key('Enter', pane='1')
        term.send('printf SAVED_AND_EXITED', pane='1'); term.key('Enter', pane='1')
        term.wait('SAVED_AND_EXITED', pane='1')
        assert len(term.tmux('list-panes', '-F', '#{pane_id}').splitlines()) == 2
    finally:
        term.close()


def test_vim_completion_rejects_cursor_move_and_preserves_suffix(installed, tmp_path, completion_server):
    host, requests = completion_server
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOP_COMPLETION_URL': host})
    path = tmp_path/'suffix.py'
    path.write_text('def add(a, b):\n    return ()  # keep\n')
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vim -Nu NONE -n suffix.py', pane='1'); term.key('Enter', pane='1')
        term.wait('suffix.py', pane='1')
        term.send(f':source {ROOT}/docs/research/code-completion/prototype.vim', pane='1')
        term.key('Enter', pane='1'); term.wait('Research completion:', pane='1')
        term.send('G0f)i', pane='1'); term.key('C-x', 'C-u', pane='1'); time.sleep(.15)
        term.key('Left', pane='1'); time.sleep(.6)
        assert len(requests) == 1 and 'INSERT+' not in term.text('1')
        term.key('Right', 'C-x', 'C-u', pane='1')
        term.wait('INSERT+', pane='1'); term.key('C-y', 'Escape', pane='1')
        term.send(':wq', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text() == 'def add(a, b):\n    return (a + b)  # keep\n'
    finally:
        term.close()


@pytest.mark.skipif(os.environ.get('BOP_RESEARCH_LIVE') != '1', reason='opt-in live Ollama experiment')
def test_vim_live_qwen_completion(installed, tmp_path):
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location('completion_benchmark', ROOT/'docs/research/code-completion/benchmark.py')
    benchmark = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(benchmark)
    assert not benchmark.api('ps')['models'], 'Run only while Ollama is idle'
    model = 'qwen2.5-coder:1.5b-base'
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh'})
    path = tmp_path/'live.py'
    path.write_text('def add(a, b):\n    return \n')
    timings = tmp_path/'timings.jsonl'
    try:
        benchmark.complete(model, 'def add(a, b):\n    return ', '')
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vim -Nu NONE -n live.py', pane='1'); term.key('Enter', pane='1')
        term.wait('live.py', pane='1')
        term.send(f':source {ROOT}/docs/research/code-completion/prototype.vim', pane='1')
        term.key('Enter', pane='1'); term.wait('Research completion:', pane='1')
        for repeat in range(6):
            term.send('GA', pane='1'); term.key('C-x', 'C-u', pane='1')
            term.wait('INSERT+', pane='1')
            term.key('C-e', 'Escape', pane='1')
            command = ":call writefile([json_encode({'visible_ms': b:bop_completion.visible_ms, 'request_ms': b:bop_completion.last_ms})], '"+str(timings)+"', 'a')"
            term.send(command, pane='1'); term.key('Enter', pane='1'); time.sleep(.1)
        term.send('GA', pane='1'); term.key('C-x', 'C-u', pane='1')
        term.wait('INSERT+', pane='1'); term.key('C-y', 'Escape', pane='1')
        term.send(':wq', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text().startswith('def add(a, b):\n    return a + b\n')
        assert len(path.read_text().splitlines()) > 2
        records = [json.loads(line) for line in timings.read_text().splitlines()]
        assert len(records) == 6
        from pathlib import Path
        Path(os.environ['BOP_RESEARCH_TIMINGS']).write_text(json.dumps(records, indent=2)+'\n')
    finally:
        term.close()
        benchmark.unload(model)


@pytest.mark.parametrize("columns", [100, 160, 240])
@pytest.mark.parametrize("definition", ["def add(a, b):", "def add*(a, b):"])
def test_vim_new_file_typed_example(installed, tmp_path, completion_server, columns, definition):
    host, requests = completion_server
    if os.environ.get('BOP_RESEARCH_LIVE') == '1':
        host = 'http://127.0.0.1:11434'
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOP_COMPLETION_URL': host}, columns=columns)
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vi typed.py', pane='1'); term.key('Enter', pane='1')
        term.wait('typed.py', pane='1')
        term.send(f':source {ROOT}/docs/research/code-completion/prototype.vim', pane='1')
        term.key('Enter', pane='1'); term.wait('Research completion:', pane='1')
        term.send('i'+definition, pane='1'); term.key('Enter', pane='1')
        term.send('    return ', pane='1')
        time.sleep(.2)
        os.write(term.master, b'\x18'); time.sleep(.2); os.write(term.master, b'\x15')
        term.wait('INSERT+', pane='1')
        term.key('C-y', 'Escape', pane='1')
        term.send(':wq', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert (tmp_path/'typed.py').read_text().splitlines()[1].strip() == 'return a + b'
        if os.environ.get('BOP_RESEARCH_LIVE') == '1':
            assert len((tmp_path/'typed.py').read_text().splitlines()) > 2
    finally:
        term.close()


@pytest.mark.parametrize('completion_server, message', [
    ({'response': '', 'done': True}, 'No suggestion returned'),
    ({'error': 'model missing'}, 'Completion failed: model missing'),
], indirect=['completion_server'])
def test_vim_completion_reports_empty_or_failed_request(installed, tmp_path, completion_server, message):
    host, _ = completion_server
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOP_COMPLETION_URL': host})
    (tmp_path/'feedback.py').write_text('return \n')
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vim -Nu NONE -n feedback.py', pane='1'); term.key('Enter', pane='1')
        term.wait('feedback.py', pane='1')
        term.send(f':source {ROOT}/docs/research/code-completion/prototype.vim', pane='1')
        term.key('Enter', pane='1'); term.wait('Research completion:', pane='1')
        term.send('A', pane='1'); term.key('C-x', 'C-u', pane='1')
        term.wait('Requesting local completion', pane='1')
        term.wait(message, pane='1')
        term.key('Escape', pane='1')
        term.send(':BopCompleteStatus', pane='1'); term.key('Enter', pane='1')
        term.wait(message, pane='1')
    finally:
        term.close()


@pytest.mark.parametrize('completion_server', [
    {'response': 'a + b\n    # second suggestion line\n    # third suggestion line', 'done': True}
], indirect=True)
def test_multiline_ghost_auto_dismiss_undo_and_restore(installed, tmp_path, completion_server):
    host, requests = completion_server
    path = tmp_path/'ghost.py'
    original = 'def add(a, b):\n    return \n'
    path.write_text(original)
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOP_COMPLETION_URL': host})
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vim -Nu NONE -n ghost.py', pane='1'); term.key('Enter', pane='1')
        term.wait('ghost.py', pane='1')
        # Existing local keys/options must return when the experiment is disabled.
        term.send(':setlocal statusline=ORIGINAL | set laststatus=2 | inoremap <buffer> <C-y> ORIGINAL_Y', pane='1')
        term.key('Enter', pane='1')
        term.send(f':source {ROOT}/docs/research/code-completion/prototype.vim', pane='1')
        term.key('Enter', pane='1'); term.wait('NORMAL: press i', pane='1')
        term.send('GA', pane='1'); term.key('C-g', pane='1'); term.send('a', pane='1')
        term.wait('Auto:ON', pane='1'); term.wait('INSERT+', pane='1')
        screen = term.text('1')
        assert '38;5;242' in term.tmux('capture-pane', '-p', '-e', '-t', 'ride:0.1')
        assert screen.index('second suggestion line') < screen.index('third suggestion line')
        assert path.read_text() == original
        # Preview stays put while idle; there is no timeout or repeated request.
        before = len(requests); time.sleep(.7)
        assert 'third suggestion line' in term.text('1') and len(requests) == before
        term.key('C-e', pane='1'); term.wait('INSERT |', pane='1', absent='suggestion line')
        term.key('Escape', pane='1'); term.send('A', pane='1'); time.sleep(.5)
        assert len(requests) == before and 'suggestion line' not in term.text('1')
        # Explicit request overrides dismissal without editing the file.
        term.key('C-x', 'C-u', pane='1'); term.wait('INSERT+', pane='1')
        term.key('C-y', 'Escape', pane='1')
        term.send(':w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text() == 'def add(a, b):\n    return a + b\n    # second suggestion line\n    # third suggestion line\n'
        term.send('u:w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text() == original
        term.send(':BopCompleteOff', pane='1'); term.key('Enter', pane='1'); term.wait('ORIGINAL', pane='1')
        term.send('GA', pane='1'); term.key('C-y', 'Escape', pane='1')
        term.send(':wq', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert 'return ORIGINAL_Y' in path.read_text()
        assert len(term.tmux('list-panes', '-F', '#{pane_id}').splitlines()) == 2
    finally:
        term.close()


@pytest.mark.parametrize('completion_server, original, position, expected', [
    ({'response': '"a"\n    + "b"', 'done': True},
     'text = "é" + () # keep\n', '0f)i', 'text = "é" + ("a"\n    + "b") # keep\n'),
    ({'response': '\n    return 42', 'done': True},
     'def answer():\n', 'A', 'def answer():\n    return 42\n'),
], indirect=['completion_server'])
def test_ghost_multiline_unicode_suffix_and_buffer_switch(installed, tmp_path, completion_server, original, position, expected):
    host, _ = completion_server
    path = tmp_path/'unicode.py'; path.write_text(original)
    term = TmuxTerminal(installed, tmp_path, extra_env={'SHELL': '/bin/sh', 'BOP_COMPLETION_URL': host})
    try:
        term.wait('Ready'); term.key('F10'); term.wait_active('1')
        term.send('vim -Nu NONE -n unicode.py', pane='1'); term.key('Enter', pane='1'); term.wait('unicode.py', pane='1')
        term.send(f':source {ROOT}/docs/research/code-completion/prototype.vim', pane='1')
        term.key('Enter', pane='1'); term.wait('Research completion:', pane='1')
        term.send(position, pane='1'); term.key('C-x', 'C-u', pane='1'); term.wait('INSERT+', pane='1')
        assert path.read_text() == original
        term.key('C-y', 'Escape', pane='1'); term.send(':w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text() == expected
        term.send('u:w', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert path.read_text() == original
        term.send(position, pane='1'); term.key('C-x', 'C-u', pane='1'); time.sleep(.1)
        term.key('Escape', pane='1'); term.send(':enew', pane='1'); term.key('Enter', pane='1'); time.sleep(.6)
        assert 'INSERT+' not in term.text('1') and 'Auto:' not in term.text('1')
        term.send(':w switched.txt', pane='1'); term.key('Enter', pane='1'); time.sleep(.2)
        assert (tmp_path/'switched.txt').read_text() in ('', '\n')
    finally:
        term.close()
