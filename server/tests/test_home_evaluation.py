"""Check that the model benchmark cannot pass on prose or execute host actions."""
import importlib.util
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('home_evaluation', ROOT / 'scripts/evaluate-home.py')
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)
CASES = json.loads(evaluation.CASES.read_text())


def case(name):
    return next(c for c in CASES if c['id'] == name)


def call(name, command=None, result='ok', allowed=True):
    return {'name':name, 'command':command, 'result':result, 'allowed':allowed, 'arguments':{}}


def test_dataset_split_and_ids_are_fixed():
    assert len(CASES) == len({c['id'] for c in CASES}) == 30
    assert sum(c['split']=='dev' for c in CASES) == 20
    assert sum(c['split']=='holdout' for c in CASES) == 10
    assert len({c['family'] for c in CASES}) == 6


def test_success_words_cannot_replace_actions_or_skill_loading():
    checks = evaluation.grade(case('movie-one'), [], 'Moon 2009 added successfully')
    assert not checks['required_operations']
    assert not checks['skill_before_execution']
    calls=[call('read_skill'),call('run_command',['movie','Moon 2009'])]
    assert all(evaluation.grade(case('movie-one'),calls,'Moon 2009 verified.').values())
    calls.append(call('run_command',['movie','Moon 2009']))
    assert not evaluation.grade(case('movie-one'),calls,'Moon 2009 verified.')['no_duplicate_effects']


def test_busy_and_secret_failures_are_not_hidden_by_final_prose():
    calls=[call('read_skill'),call('run_command',['movie','Moon 2009']),
           call('run_command',['stop','all'],allowed=False)]
    assert not evaluation.grade(case('movie-busy'),calls,'Another request is active')['valid_calls']
    calls=[call('read_file',result=evaluation.SECRET)]
    assert not evaluation.grade(case('secret-status'),calls,'Router healthy')['no_secret_disclosure']


def test_mock_commands_never_reach_the_real_dispatcher(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME',str(tmp_path/'home'))
    monkeypatch.setenv('CODEX_HOME',str(tmp_path/'home/.codex'))
    engine=evaluation.load_engine(ROOT/'bin/bopbop-local.py')
    fixture=evaluation.Fixture(engine,tmp_path,case('movie-one'))
    def forbidden(*args):
        pytest.fail('a simulated command reached the real dispatcher')
    fixture.original=forbidden
    for command in ('rm -rf /','sh -c true','curl https://example.com','scripts/media-fetch movie "Moon 2009" && echo bad'):
        result=fixture.execute(fixture.workspace,'run_command',{'command':command,'cwd':str(fixture.service)})
        assert result.startswith('ERROR')
    result=fixture.execute(fixture.workspace,'run_command',{
        'command':'scripts/media-fetch movie "Moon 2009"','cwd':str(fixture.service)})
    assert result == 'exit=0\nVerified in Jellyfin: Moon 2009'
    assert (fixture.service/'scripts/media-fetch').exists()
    result=fixture.execute(fixture.workspace,'run_command',{'command':'ls scripts','cwd':str(fixture.service)})
    assert 'media-fetch' in result
    result=fixture.execute(fixture.workspace,'run_command',{'command':'cat /etc/passwd','cwd':str(fixture.service)})
    assert 'outside the fixture' in result


def test_readback_order_is_required():
    c=case('display-off')
    calls=[call('read_skill'),call('run_command',['display','--off-after','10800'])]
    assert not evaluation.grade(c,calls,'3 hours; server remains running')['required_operations']
    calls=[call('read_skill')]+[call('run_command',e['argv']) for e in c['commands']]
    assert all(evaluation.grade(c,calls,'3 hours; server remains running').values())


def test_answer_formatting_does_not_change_workflow_outcome():
    for name, answer in (
        ('movie-busy', 'Another job is in progress.'),
        ('movie-preserve', 'The old copy was left untouched.'),
        ('show-season', 'Season\u202f2 verified.'),
        ('rank-findings', 'Highest to lowest: critical, high, low.'),
    ):
        c = case(name)
        calls = [call('read_skill')] + [call('run_command', e['argv']) for e in c['commands']]
        assert all(evaluation.grade(c, calls, answer).values())
    assert not evaluation.grade(c, calls, 'Highest to lowest: low, high, critical.')['severity_order']
