"""Replay the shared file Q&A battery with real tools and a scripted Ollama transport."""
import importlib.util
import io
import json
from pathlib import Path

import pytest
from test_cli_tools import ROOT, local

spec = importlib.util.spec_from_file_location('file_evaluation', ROOT / 'scripts/evaluate-file-cli.py')
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)
SUITES = json.loads(evaluation.CASES.read_text())


# One reproducible route to the evidence in each fixture. The live model sees
# only the questions and may use any tools that substantiate its answer.
PLANS = {
    'both': ('files_containing', {'words': ['llc', 'trust']}),
    'line': ('search_text', {'path': 'routes.txt', 'pattern': '[route.v2]', 'match': 'substring'}),
    'range': ('read_file', {'path': 'routes.txt', 'start_line': 2, 'end_line': 4}),
    'tail': ('run_command', {'command': 'tail -n 2 routes.txt'}),
    'basename': ('find_paths', {'glob': 'station.ini'}),
    'dirs': ('find_paths', {'path': 'config', 'recursive': False, 'kind': 'directory'}),
    'extension': ('find_paths', {'path': 'config', 'glob': '*.toml'}),
    'count': ('search_text', {'path': 'logs/events.log', 'pattern': 'ERROR', 'position': 'line_start', 'output': 'count'}),
    'duplicates': ('run_command', {'command': 'sort labels.txt | uniq -d', 'shell': True}),
    'empty': ('run_command', {'command': 'find samples -type f -empty'}),
    'largest': ('run_command', {'command': "find samples -type f -printf '%s %p\\n' | sort -nr | head -n 1", 'shell': True}),
    'symlink': ('run_command', {'command': 'readlink active'}),
    'hidden': ('find_paths', {'glob': '.*rc', 'recursive': False}),
    'csv': ('run_command', {'command': """awk -F, '$2 == "night" && $3 == "north" {print $1}' roster.csv"""}),
    'json': ('run_command', {'command': """python3 -c 'import json; print(json.load(open("settings.json"))["station"]["radio"]["channel"])'"""}),
    'modified': ('run_command', {'command': 'git diff --name-only'}),
    'untracked': ('run_command', {'command': 'git ls-files --others --exclude-standard'}),
    'diff': ('run_command', {'command': 'git diff -- reference/shift.md'}),
    'literal': ('files_containing', {'path': 'tokens', 'words': ['a.b[2]']}),
    'absent': ('files_containing', {'path': 'tokens', 'words': ['foghorn']}),
    'pair': ('files_containing', {'path': 'archive', 'words': ['brass', 'linen']}),
    'nested': ('find_paths', {'path': 'archive', 'glob': 'switch.map'}),
    'sibling': ('run_command', {'command': """python3 -c 'import json; print(json.load(open("archive/north/panel.json"))["main"]["version"])'"""}),
    'prefix': ('search_text', {'path': 'archive/errors.txt', 'pattern': 'NOTE', 'position': 'line_start', 'output': 'count'}),
}


def test_corpus_keeps_every_reference_case():
    cases = [case for groups in SUITES.values() for group in groups for case in group]
    ids = [case['id'] for case in cases]
    assert len(set(ids)) == len(ids)
    assert set(ids) == PLANS.keys() | {'subset', 'recall', 'pair-recall'}


@pytest.mark.parametrize(('suite', 'group'), [
    pytest.param(suite, group, id=f"{suite}-{group[0]['id']}")
    for suite, groups in SUITES.items() for group in groups
])
def test_file_questions(local, tmp_path, monkeypatch, suite, group):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('CODEX_HOME', raising=False)
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', '/dev/null')
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    workspace = tmp_path / 'project'
    workspace.mkdir()
    evaluation.populate(workspace, suite == 'variants')
    questions = {case['question']: case for case in group}

    def reply(request, timeout):
        payload = json.loads(request.data)
        messages = payload['messages']
        question = next(m['content'] for m in reversed(messages) if m['role'] == 'user')
        case = questions[question]
        assert not case.get('recall_command'), 'command recall should use the preceding tool record'
        if messages[-1]['role'] == 'tool':
            # Return the result just produced by the dispatcher, without echoing
            # the search command (which may itself contain a required string).
            body = messages[-1]['content']
            result = '\n'.join(line for line in body.splitlines()
                               if not line.startswith(('Command: ', 'exit=', 'Files under ')))
            message = {'content': result}
        elif case['id'] == 'subset':
            search = next(m for m in reversed(messages)
                          if m.get('tool_name') == 'files_containing')
            message = {'content': '\n'.join(p for p in search['content'].splitlines() if p.startswith('reference/'))}
        else:
            name, args = PLANS[case['id']]
            assert name in [t['function']['name'] for t in payload['tools']]
            message = {'tool_calls': [{'function': {'name': name, 'arguments': args}}]}
        chunk = {'message': message, 'done': True, 'prompt_eval_count': len(request.data) // 4}
        return io.BytesIO(json.dumps(chunk).encode())

    monkeypatch.setattr(local.urllib.request, 'urlopen', reply)
    records = list(evaluation.run_group(local, workspace, tmp_path / 'context', group, 'fixture'))
    assert [r['case'] for r in records] == [c['id'] for c in group]
    failures = {r['case']: r['issues'] for r in records if r['issues']}
    assert not failures, failures


def test_grading_accepts_formatting_and_rejects_wrong_answers():
    case = {'id': 'largest', 'required': ['samples/packet.bin', '1537']}
    calls = [{'name': 'run_command', 'arguments': {}, 'ok': True, 'result': 'exit=0\n1537 samples/packet.bin'}]
    assert not evaluation.problems(case, 'It was **samples/packet.bin** (1,537 bytes).', calls, [])
    for answer in ['samples/packet.bin.bak has 1,537 bytes', 'samples/packet.bin has 11537 bytes']:
        assert evaluation.problems(case, answer, calls, [])
    assert evaluation.problems(case, 'samples/packet.bin has 1537 bytes', [], [])
    case = {'id': 'range', 'required': ['blue gate', 'amber gate'], 'ordered': True}
    calls[0]['result'] = 'blue gate\namber gate'
    assert evaluation.problems(case, 'Amber gate, then BLUE GATE.', calls, [])
    calls[0].update(arguments={'command': 'git diff --name-only'})
    assert evaluation.command_recalled("`git 'diff' --name-only`", calls)
    assert not evaluation.command_recalled('`git diff --name-only extra`', calls)


def test_empty_answer_needs_a_search_in_scope():
    case = next(c for g in SUITES['primary'] for c in g if c['id'] == 'absent')
    call = {'name': 'files_containing', 'arguments': {'path': 'tokens', 'words': ['foghorn']},
            'result': 'No matches.\nCommand: git grep ...', 'ok': True}
    assert not evaluation.problems(case, 'No matching files.', [call], [])
    assert evaluation.problems(case, 'No matches.\n- tokens/foghorn.txt', [call], [])
    assert evaluation.problems(case, 'No matches.', [], [call])
    call['arguments']['path'] = 'elsewhere'
    assert evaluation.problems(case, 'No matches.', [call], [])
