"""Display changes are verified by code, not a model's remembered checklist."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'bin'))
from bopbop_packs import Pack, Registry
spec = importlib.util.spec_from_file_location('display_settings', ROOT/'packs/display-settings/scripts/display.py')
display = importlib.util.module_from_spec(spec)
spec.loader.exec_module(display)


def run(before, after=None, write=None, minutes=90):
    calls = []
    states = iter([before, after])
    def read():
        calls.append('read')
        value = next(states)
        if isinstance(value, Exception): raise value
        return value
    def apply(seconds):
        calls.append(('apply', seconds))
        if isinstance(write, Exception): raise write
        return {'ok': True} if write is None else write
    return display.configure(minutes, read, apply), calls


def test_success_requires_ordered_read_write_read_and_preserves_server():
    result, calls = run({'off_after_seconds':0,'suspend':False},
                        {'off_after_seconds':5400,'suspend':False})
    assert result['ok'] and result['state']=='verified'
    assert calls == ['read', ('apply',5400), 'read']


def test_already_set_is_idempotent():
    result, calls = run({'off_after_seconds':5400,'suspend':False})
    assert result['ok'] and result['state']=='already_set'
    assert not result['write_attempted'] and calls==['read']


@pytest.mark.parametrize('after', [
    {'off_after_seconds':0,'suspend':False},
    {'off_after_seconds':5400,'suspend':True},
    {'off_after_seconds':'5400','suspend':False},
    RuntimeError('readback unavailable'),
])
def test_successful_write_cannot_mask_bad_readback(after):
    result, calls = run({'off_after_seconds':0,'suspend':False}, after)
    assert not result['ok'] and result['state']=='verification_failed'
    assert result['write_attempted'] and len(calls)==3


@pytest.mark.parametrize('write', [RuntimeError('write failed'), {'ok':False}, {'ok':'true'}])
def test_failed_write_never_retries_or_claims_rollback(write):
    result, calls = run({'off_after_seconds':0,'suspend':False},write=write)
    assert not result['ok'] and result['state']=='write_failed'
    assert result['write_attempted'] and len(calls)==2 and 'after' not in result


@pytest.mark.parametrize('before', [RuntimeError('unavailable'), {},
                                    {'off_after_seconds':0,'suspend':True}])
def test_failed_preconditions_never_write(before):
    result, calls = run(before)
    assert not result['ok'] and not result['write_attempted'] and calls==['read']


@pytest.mark.parametrize('minutes', [0, -1, True, 1.5, '90', 1441])
def test_invalid_request_never_reads_or_writes(minutes):
    result, calls = run({},minutes=minutes)
    assert not result['ok'] and calls==[]


def test_real_pack_transport_with_stateful_adapter(tmp_path, monkeypatch):
    context = tmp_path/'context'
    shutil.copytree(ROOT/'packs/display-settings', context/'packs/display-settings')
    adapter = tmp_path/'adapter'
    adapter.write_text(f'''#!{sys.executable}
import json,sys
from pathlib import Path
p=Path(__file__).with_suffix('.json')
s=json.loads(p.read_text()) if p.exists() else {{'off_after_seconds':0,'suspend':False}}
if sys.argv[1]=='apply':
 s['off_after_seconds']=int(sys.argv[2]);p.write_text(json.dumps(s));print(json.dumps({{'ok':True}}))
else: print(json.dumps(s))
''')
    adapter.chmod(0o700)
    monkeypatch.setenv('BOPBOP_DISPLAY_ADAPTER',str(adapter))
    registry = Registry(context,['display-settings'])
    assert Pack(context/'packs/display-settings').definitions
    result=registry.call('set_display_timeout',{'minutes':90})
    assert result['ok'] and result['state']=='verified'
    result=registry.call('set_display_timeout',{'minutes':90})
    assert result['state']=='already_set' and not result['write_attempted']
    monkeypatch.delenv('BOPBOP_DISPLAY_ADAPTER')
    assert not registry.call('set_display_timeout',{'minutes':90})['ok']


@pytest.mark.parametrize('body, message', [
    ('import time; time.sleep(30)', 'timed out'),
    ('print("x"*5000)', 'output exceeded'),
    ('raise SystemExit(7)', 'status 7'),
])
def test_adapter_transport_is_bounded(tmp_path, body, message):
    adapter=tmp_path/'adapter'
    adapter.write_text(f'#!{sys.executable}\n'+body+'\n')
    adapter.chmod(0o700)
    with pytest.raises(RuntimeError,match=message):
        display.adapter_call(adapter,'read')


def test_failed_verification_reports_observed_changes_without_claiming_rollback():
    result,_=run({'off_after_seconds':0,'suspend':False},
                 {'off_after_seconds':5400,'suspend':True})
    assert result['change_status']=='observed_changed'
    assert result['rollback_attempted'] is False
    result,_=run({'off_after_seconds':0,'suspend':False},write=RuntimeError('timeout'))
    assert result['change_status']=='unknown'
    assert result['write_attempted'] is True
