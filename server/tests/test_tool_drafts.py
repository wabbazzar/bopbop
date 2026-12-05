"""Partial drafts and explicit resolution, independent of any movie-specific UI."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import contextmanager
import pytest
from test_cli_tools import installed, ROOT
from test_tui import ManagedTerminal
from bopbop_suggestions import build_draft, resolved_choices, suggest_drafts
from bopbop_packs import Pack, Registry


@contextmanager
def candidate_server(candidate):
    requests=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            raw=json.dumps({'message':{'content':json.dumps({'candidates':[candidate]})}}).encode()
            self.send_response(200);self.end_headers();self.wfile.write(raw)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:yield f'http://127.0.0.1:{server.server_port}',requests
    finally:server.shutdown();server.server_close()


def test_partial_draft_retains_input_and_declared_defaults():
    pack=Pack(ROOT/'packs/media-discovery')
    defs=[(d,pack) for d in pack.definitions]
    d=build_draft({'name':'movie_search','arguments':{'title':'Lost Eden','year':1999}},defs,'search movies for lost eden')
    assert d['state']=='needs_input' and d['missing']==['year']
    assert d['arguments']=={'title':'Lost Eden','limit':3}
    assert d['provenance']['limit']=={'kind':'declared_default'}


def test_field_entry_never_executes_until_ready_confirmed(installed,tmp_path):
    with candidate_server({'name':'sample_count','arguments':{'limit':7}}) as (host,requests):
        term=ManagedTerminal(installed,tmp_path,mode='console',extra_env={'BOPBOP_OLLAMA_HOST':host})
        try:
            term.wait('tool console');term.send('count observations')
            term.wait('Needs: window');assert not (installed/'called').exists()
            term.send('\r');term.wait('window>')
            term.send('bad\r');term.wait('must be one of')
            assert not (installed/'called').exists()
            term.send('\x1524h\r');term.wait('Ready · inspect the call')
            assert not (installed/'called').exists()
            term.send('\r');term.wait('"count": 7');assert (installed/'called').exists()
            assert len(requests)==1  # Field collection and execution never call the model.
        finally:term.close()


def resolver_fixture(installed):
    path=installed/'tools.json';doc=json.loads(path.read_text())
    doc['tools'][0]['require_user_fields']=['window']
    doc['tools'][0]['resolvers']={'window':{'tool':'sample_options','arguments':{},'items':'items',
                                         'fill':{'window':'window'},'label':['label']}}
    doc['tools'].append({'name':'sample_options','description':'List supported observation windows',
        'parameters':{'type':'object','properties':{},'required':[]},'handler':'handler.py'})
    path.write_text(json.dumps(doc))
    (installed/'handler.py').write_text('''import json,sys
from pathlib import Path
r=json.load(sys.stdin)
with Path('calls').open('a') as f:f.write(r['tool']+'\\n')
result={'ok':True,'items':[{'window':'24h','label':'Last day'},{'window':'7d','label':'Last week'}]}
if r['tool']=='sample_count':result={'ok':True,'window':r['arguments']['window']}
print(json.dumps(result))
''')
    return [(d,p) for p,d in Registry(installed.parents[1],['test']).handlers.values()]


def test_lookup_selection_and_execution_are_separate_confirmations(installed,tmp_path):
    resolver_fixture(installed)
    with candidate_server({'name':'sample_count','arguments':{}}) as (host,requests):
        term=ManagedTerminal(installed,tmp_path,mode='console',extra_env={'BOPBOP_OLLAMA_HOST':host})
        try:
            term.wait('tool console');term.send('count observations')
            term.wait('Enter offers lookup');assert not (installed/'calls').exists()
            term.send('\r');term.wait('Lookup available');assert not (installed/'calls').exists()
            term.send('\r');term.wait('returned choices')
            assert (installed/'calls').read_text().splitlines()==['sample_options']
            term.send('\x1b[B');term.wait('› Use Last week')
            term.send('\r');term.wait('Filled from selected tool evidence')
            assert (installed/'calls').read_text().splitlines()==['sample_options']
            term.send('\r');term.wait('◆ Tool result · sample_count')
            term.wait('Finished in')
            assert 'Values · window: tool result' not in term.text
            term.send('\r');term.wait('Finished in')
            assert (installed/'calls').read_text().splitlines()==['sample_options','sample_count']
            assert len(requests)==1
        finally:term.close()


def test_resolver_values_must_come_from_successful_matching_result(installed):
    defs=resolver_fixture(installed)
    draft=build_draft({'name':'sample_count','arguments':{}},defs)
    event={'name':'sample_options','arguments':{},'call_id':'test-call','result':json.dumps({
        'ok':True,'items':[{'window':'7d','label':'Last week'},{'window':'invalid','label':'Bogus'}]})}
    choices=resolved_choices(draft,defs,event)
    assert len(choices)==1
    assert choices[0]['provenance']['window']['kind']=='tool_result'
    assert choices[0]['provenance']['window']['call_id']=='test-call'
    for change in [{'result':'{"ok":false,"items":[]}'},{'name':'other'},{'arguments':{'unexpected':True}}]:
        with pytest.raises(ValueError):resolved_choices(draft,defs,{**event,**change})


def test_large_catalog_loads_only_selected_detailed_schemas(monkeypatch):
    import bopbop_suggestions as module
    definitions=[({'name':f'capability_{i}','description':f'Capability number {i}',
                   'parameters':{'type':'object','properties':{},'required':[]}},None) for i in range(100)]
    seen=[]
    def request(model,messages,schema,context):
        seen.append(messages)
        return {'tools':['capability_77']} if len(seen)==1 else {'candidates':[{'name':'capability_77','arguments':{}}]}
    monkeypatch.setattr(module,'_request',request)
    assert suggest_drafts('model','request',definitions)[0]['name']=='capability_77'
    assert '"parameters"' not in seen[0][0]['content']
    assert '"name": "capability_77"' in seen[1][0]['content']
    assert '"name": "capability_76"' not in seen[1][0]['content']


def test_console_catalog_can_exceed_autonomous_tool_limit(tmp_path):
    for group in range(2):
        p=tmp_path/'packs'/f'group{group}';p.mkdir(parents=True)
        (p/'pack.toml').write_text(f'name="group{group}"\ntools="tools.json"\n')
        (p/'handler.py').write_text('print("{}")\n')
        tools=[{'name':f'tool_{group}_{i}','description':'Read a fixture value',
                'parameters':{'type':'object','properties':{},'required':[]},'handler':'handler.py'} for i in range(14)]
        (p/'tools.json').write_text(json.dumps({'schema_version':1,'tools':tools}))
    with pytest.raises(ValueError,match='24-tool'):
        Registry(tmp_path,['group0','group1'])
    assert len(Registry(tmp_path,['group0','group1'],max_tools=128).handlers)==28


def test_invalid_model_output_is_not_reported_as_missing_capability(monkeypatch):
    import bopbop_suggestions as module
    defs=[({'name':'known','description':'Known capability','parameters':{'properties':{},'required':[]}},None)]
    monkeypatch.setattr(module,'_request',lambda *args:{'candidates':[{'name':'invented','arguments':{}}]})
    with pytest.raises(ValueError,match='could not be validated'):
        suggest_drafts('model','please help',defs)


def test_lookup_choice_not_reinserted_after_user_changes_request(installed,tmp_path):
    resolver_fixture(installed)
    # Slow actual handler makes it possible to edit while the lookup is in flight.
    p=installed/'handler.py';p.write_text('import time\ntime.sleep(.6)\n'+p.read_text())
    with candidate_server({'name':'sample_count','arguments':{}}) as (host,requests):
        term=ManagedTerminal(installed,tmp_path,mode='console',extra_env={'BOPBOP_OLLAMA_HOST':host})
        try:
            term.wait('tool console');term.send('count observations');term.wait('Enter offers lookup')
            term.send('\r');term.wait('Lookup available');term.send('\r');term.wait('Running')
            term.send('/tools');term.wait('Finished in')
            assert 'returned choices' not in term.text
            assert 'bopbop> /tools' in term.text
        finally:term.close()
