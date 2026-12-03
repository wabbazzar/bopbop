"""Verified display settings, with an explicitly configured adapter.

Adapter protocol: executable read -> JSON state; executable apply SECONDS ->
{"ok": true}. State is {"off_after_seconds": integer, "suspend": boolean}.
No shell, fallback command discovery, automatic retry, or guessed backend.
"""
import json
import os
from pathlib import Path
import subprocess
import sys


def state(value):
    if not isinstance(value, dict) or type(value.get('off_after_seconds')) is not int:
        raise ValueError('adapter state lacks integer off_after_seconds')
    if value['off_after_seconds'] < 0 or type(value.get('suspend')) is not bool:
        raise ValueError('adapter state has invalid timeout or suspend flag')
    return {k: value[k] for k in ('off_after_seconds', 'suspend')}


def configure(minutes, read, apply):
    """Run the same verification logic for real adapters and isolated fixtures."""
    result = {'ok': False, 'state': 'invalid_request', 'write_attempted': False,
              'change_status': 'not_attempted', 'rollback_attempted': False}
    if type(minutes) is not int or not 1 <= minutes <= 1440:
        return {**result, 'error': 'minutes must be an integer from 1 to 1440'}
    seconds = minutes * 60
    result['requested_seconds'] = seconds
    try:
        before = state(read())
        result['before'] = before
    except (OSError, ValueError, RuntimeError) as exc:
        return {**result, 'state': 'read_failed', 'error': str(exc)}
    if before['suspend']:
        return {**result, 'state': 'precondition_failed',
                'error': 'server suspension is enabled; no setting was changed'}
    if before['off_after_seconds'] == seconds:
        return {**result, 'ok': True, 'state': 'already_set', 'after': before, 'change_status':'already_correct'}
    result['write_attempted'] = True
    result['change_status'] = 'unknown'
    result['notice'] = 'A write was attempted. Failure does not establish that settings are unchanged. No rollback was attempted.'
    try:
        response = apply(seconds)
        if not isinstance(response, dict) or response.get('ok') is not True:
            raise ValueError('adapter did not confirm the write')
    except (OSError, ValueError, RuntimeError) as exc:
        # A failed or timed-out write can still have effects. Never claim rollback.
        return {**result, 'state': 'write_failed', 'error': str(exc)}
    try:
        after = state(read())
        result['after'] = after
        result['change_status'] = 'observed_changed' if after != before else 'observed_unchanged'
    except (OSError, ValueError, RuntimeError) as exc:
        return {**result, 'state': 'verification_failed', 'error': str(exc)}
    if after['off_after_seconds'] != seconds or after['suspend']:
        return {**result, 'state': 'verification_failed',
                'error': 'observed timeout or suspension state does not match the request'}
    result.pop('notice', None)
    return {**result, 'ok': True, 'state': 'verified'}


def adapter_call(executable, *args):
    # Bound output while running. Inherit the registry-owned process group.
    import tempfile
    import time
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen([str(executable), *args], stdin=subprocess.DEVNULL,
                                stdout=out, stderr=err)
        try:
            deadline = time.monotonic() + 4
            while proc.poll() is None:
                if time.monotonic() >= deadline:
                    raise RuntimeError('adapter timed out; outcome may be unknown')
                if out.tell() > 4096 or err.tell() > 4096:
                    raise RuntimeError('adapter output exceeded 4096 bytes')
                time.sleep(.01)
            if out.tell() > 4096 or err.tell() > 4096:
                raise RuntimeError('adapter output exceeded 4096 bytes')
            if proc.returncode:
                raise RuntimeError(f'adapter exited with status {proc.returncode}')
            out.seek(0)
            raw = out.read(4097)
            if len(raw) > 4096:
                raise RuntimeError('adapter output exceeded 4096 bytes')
            return json.loads(raw)
        finally:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            proc.wait()


def main():
    try:
        request = json.loads(sys.stdin.read(65537))
        if request.get('tool') != 'set_display_timeout' or set(request.get('arguments', {})) != {'minutes'}:
            raise ValueError('unsupported tool or arguments')
        raw = os.environ.get('BOPBOP_DISPLAY_ADAPTER', '')
        executable = Path(raw)
        if not raw or not executable.is_absolute() or not executable.is_file() or not os.access(executable, os.X_OK):
            raise ValueError('BOPBOP_DISPLAY_ADAPTER must name an absolute executable path')
        result = configure(request['arguments']['minutes'],
                           lambda: adapter_call(executable, 'read'),
                           lambda seconds: adapter_call(executable, 'apply', str(seconds)))
    except (OSError, ValueError, TypeError) as exc:
        result = {'ok': False, 'state': 'unavailable', 'error': str(exc), 'write_attempted': False}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
