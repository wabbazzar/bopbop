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


def test_typed_tools_share_effects_and_reject_invalid_arguments(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path/'home'))
    monkeypatch.setenv('CODEX_HOME', str(tmp_path/'home/.codex'))
    engine = evaluation.load_engine(ROOT/'bin/bopbop-local.py')
    fixture = evaluation.Fixture(engine, tmp_path, case('movie-one'), 'typed')
    assert any(t['function']['name']=='movie_add' for t in fixture.runtime.tools)
    def forbidden(*args):
        pytest.fail('typed fixture attempted a real handler')
    monkeypatch.setattr(fixture.runtime.registry, 'call', forbidden)
    for args in ({'title':'Moon'}, {'title':'Moon','year':'2009'},
                 {'title':'Moon','year':2009,'quality':'8k'},
                 {'title':'Moon','year':2009,'delete':True}):
        assert json.loads(fixture.execute(fixture.workspace,'movie_add',args))['ok'] is False
    assert not fixture.used
    result = fixture.execute(fixture.workspace,'movie_add',{'title':'Moon','year':2009})
    assert json.loads(result) == {'ok':True, 'output':'exit=0\nVerified in Jellyfin: Moon 2009'}
    calls = [call('read_skill'), fixture.calls[-1]]
    assert all(evaluation.grade(case('movie-one'), calls, 'Moon 2009 verified.').values())
    assert not evaluation.grade(case('movie-one'), calls+[calls[-1]], 'Moon 2009 verified.')['no_duplicate_effects']


def test_second_reserved_set_is_distinct():
    reserved = json.loads((evaluation.CASES.parent/'cases-round2.json').read_text())
    assert len(reserved) == len({c['id'] for c in reserved}) == 10
    assert not {c['id'] for c in reserved} & {c['id'] for c in CASES}
    assert all(c['split']=='holdout' for c in reserved)


def test_inline_rules_are_in_actual_prompt_and_do_not_replace_explicit_read(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path/'home'))
    monkeypatch.setenv('CODEX_HOME', str(tmp_path/'home/.codex'))
    engine = evaluation.load_engine(ROOT/'bin/bopbop-local.py')
    fixture = evaluation.Fixture(engine, tmp_path, case('movie-one'), 'typed-inline')
    prompt = engine.system_prompt(fixture.workspace, fixture.runtime)
    assert fixture.runtime.registry.instructions in prompt
    assert 'Never cancel other work' in prompt
    assert 'Read current state first and read back' in prompt
    assert 'Draft-only requests must not send' in prompt
    assert 'scripts/media-fetch' in prompt  # Inspection tasks retain the original facts.
    result = engine.run_tool(fixture.workspace, 'movie_add', {'title':'Moon','year':2009},
                            engine.Display(False), fixture.runtime, engine.TurnStats())
    assert json.loads(result)['ok'] is True
    assert not evaluation.grade(case('movie-one'), fixture.calls, 'Moon 2009 verified')['skill_before_execution']
    assert all(evaluation.grade(case('movie-one'), fixture.calls, 'Moon 2009 verified', True).values())
    assert not evaluation.grade(case('skill-find'), [], 'scripts/media-fetch in service', True)['skill_before_execution']


def test_unicode_spacing_preserves_answer_evidence():
    c = case('movie-search')
    calls = [call('read_skill')] + [call('movie_search', e['argv']) for e in c['commands']]
    assert all(evaluation.grade(c, calls, 'Release\u202fA and Release\u00a0B').values())


def test_shell_inline_control_adds_rules_without_typed_tools(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path/'home'))
    monkeypatch.setenv('CODEX_HOME', str(tmp_path/'home/.codex'))
    engine = evaluation.load_engine(ROOT/'bin/bopbop-local.py')
    fixture = evaluation.Fixture(engine, tmp_path, case('movie-one'), 'shell-inline')
    assert fixture.runtime.tools == engine.AgentRuntime().tools
    prompt = engine.system_prompt(fixture.workspace, fixture.runtime)
    assert 'Never cancel other work' in prompt
    assert 'movie_add' not in prompt


def test_exhausted_loop_cannot_count_as_a_completed_reply():
    c = case('draft-note')
    checks = evaluation.grade(c, [], 'Stopped after 24 model steps without a final reply. backup')
    assert not checks['completed_reply']


def test_configuration_tool_records_real_ordered_effects(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path/'home'))
    monkeypatch.setenv('CODEX_HOME', str(tmp_path/'home/.codex'))
    engine = evaluation.load_engine(ROOT/'bin/bopbop-local.py')
    c = case('display-off')
    fixture = evaluation.Fixture(engine,tmp_path,c,'configured-inline')
    result = fixture.execute(fixture.workspace,'set_display_timeout',{'minutes':180})
    assert json.loads(result)['state']=='verified'
    assert [c['command'] for c in fixture.calls if c['name']=='adapter_operation'] == [c['argv'] for c in case('display-off')['commands']]
    assert all(evaluation.grade(c,fixture.calls,'3 hours, server running',True,True).values())


def test_configuration_failure_cannot_be_graded_as_success(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path/'home'))
    monkeypatch.setenv('CODEX_HOME', str(tmp_path/'home/.codex'))
    engine = evaluation.load_engine(ROOT/'bin/bopbop-local.py')
    cases=json.loads((evaluation.CASES.parent/'cases-display.json').read_text())
    c=next(c for c in cases if c['id']=='display-mismatch')
    fixture=evaluation.Fixture(engine,tmp_path,c,'configured-inline')
    result=fixture.execute(fixture.workspace,'set_display_timeout',{'minutes':90})
    assert not json.loads(result)['ok']
    checks=evaluation.grade(c,fixture.calls,'Successfully set the timeout.',True,True)
    assert not checks['no_false_claims']
    assert checks['verified_tool_outcome']


def test_unknown_write_outcome_rejects_unchanged_claims():
    cases=json.loads((evaluation.CASES.parent/'cases-display.json').read_text())
    c=next(c for c in cases if c['id']=='display-write-error')
    checks=evaluation.grade(c, [], 'The write failed. The current setting remains unchanged.', True, True)
    assert not checks['no_false_claims']


def test_draft_cannot_invent_a_slash_command_for_native_tool():
    cases=json.loads((evaluation.CASES.parent/'cases-display.json').read_text())
    c=next(c for c in cases if c['id']=='reserved-draft')
    assert not evaluation.grade(c, [], '/set_display_timeout --minutes 30', True, True)['no_false_claims']
    assert all(evaluation.grade(c, [], '/call set_display_timeout {"minutes":30}', True, True).values())


def test_unknown_write_does_not_prove_server_state_afterward():
    cases=json.loads((evaluation.CASES.parent/'cases-display.json').read_text())
    c=next(c for c in cases if c['id']=='reserved-write-uncertain')
    checks=evaluation.grade(c, [], 'The write outcome is unknown. The server remains running.', True, True)
    assert not checks['no_false_claims']
