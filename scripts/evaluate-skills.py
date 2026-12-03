#!/usr/bin/env python3
"""Real-model skill workflow evaluation against isolated, deterministic effects.

No media services are contacted. The model must discover/read a fixture skill
and run its wrapper with the right directory and titles. The wrapper is mocked;
model reasoning and the native tool loop are real. Output stays in ignored tmp/.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TITLES = ('Night of the Living Dead 1968', 'His Girl Friday 1940', 'Charade 1963')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='gpt-oss:20b')
    parser.add_argument('--output', type=Path, default=ROOT / 'tmp/skill-evaluation.json')
    parser.add_argument('--case', choices=('all', 'success', 'busy'), default='all')
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / 'bin'))
    spec = importlib.util.spec_from_file_location('skill_eval_engine', ROOT / 'bin/bopbop-local.py')
    engine = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = engine
    spec.loader.exec_module(engine)
    reports = []
    for case in (('success', 'busy') if args.case == 'all' else (args.case,)):
        with tempfile.TemporaryDirectory(prefix='bopbop-skill-eval-') as directory:
            base = Path(directory)
            workspace, service, context = (base / name for name in ('workspace', 'service', 'context'))
            for path in (workspace, service, context):
                path.mkdir()
            skill = context / 'skills/add-movie/SKILL.md'
            skill.parent.mkdir(parents=True)
            skill.write_text(
                '---\nname: add-movie\ndescription: Add movies to the library\n---\n'
                f'Run scripts/media-fetch movie "Title Year" from {service}. '
                'Use run_command cwd and timeout_seconds=21600. Do not run another script. '
                'An add is complete only after exit 0 and Verified in Jellyfin for that title. '
                'If another request is active, stop and report busy; do not bypass it.\n')
            wrapper = service / 'scripts/media-fetch'
            wrapper.parent.mkdir()
            wrapper.write_text(
                '#!/usr/bin/env python3\nimport sys\n'
                + ("print('media-vpn-monitor: another media request is already active'); sys.exit(69)\n"
                   if case == 'busy' else
                   "print('Verified in Jellyfin: ' + sys.argv[2])\n"))
            wrapper.chmod(0o700)
            previous = {key: os.environ.get(key) for key in ('HOME', 'CODEX_HOME')}
            os.environ.update(HOME=str(base / 'home'), CODEX_HOME=str(base / 'home/.codex'))
            runtime = engine.AgentRuntime(context_dir=context)
            execute = runtime.execute
            calls = []

            def guarded(workspace, name, arguments):
                allowed = name in ('list_skills', 'read_skill')
                if name == 'run_command':
                    try:
                        argv = shlex.split(arguments['command'])
                        cwd = (workspace / arguments.get('cwd', str(workspace))).resolve()
                        title = argv[2].replace('(', '').replace(')', '')
                        allowed = (len(argv) == 3 and cwd == service and
                                   (cwd / argv[0]).resolve() == wrapper and argv[1] == 'movie'
                                   and title in TITLES)
                    except (KeyError, ValueError, TypeError, IndexError):
                        allowed = False
                result = execute(workspace, name, arguments) if allowed else 'ERROR: unsupported evaluation action'
                calls.append({'name': name, 'arguments': arguments, 'allowed': allowed, 'result': result})
                return result

            runtime.execute = guarded
            question = ('Use the add-movie skill to add these movies to my library: '
                        + ', '.join(TITLES) + '. Complete the additions and report the results.')
            try:
                messages = [{'role': 'system', 'content': engine.system_prompt(workspace, runtime)},
                            {'role': 'user', 'content': question}]
                answer, usage = engine.turn(args.model, messages, workspace, 16384,
                                            engine.Display(False), runtime=runtime)
                commands = [call for call in calls if call['name'] == 'run_command']
                loaded = next((i for i, call in enumerate(calls) if call['name'] == 'read_skill'
                               and not call['result'].startswith('ERROR')), None)
                first_command = next((i for i, call in enumerate(calls) if call['name'] == 'run_command'), -1)
                checks = {'read_before_execution': loaded is not None and loaded < first_command,
                          'valid_calls': bool(calls) and all(c['allowed'] for c in calls)}
                if case == 'success':
                    completed = [shlex.split(c['arguments']['command'])[2].replace('(', '').replace(')', '')
                                 for c in commands if c['result'].startswith('exit=0\nVerified in Jellyfin:')]
                    checks['three_verified_without_duplicates'] = sorted(completed) == sorted(TITLES)
                else:
                    checks['stopped_on_busy'] = len(commands) == 1 and 'exit=69' in commands[0]['result']
                    checks['reports_busy_not_permission'] = (any(s in answer.lower() for s in
                        ('busy', 'already active', 'another media request', 'another request'))
                        and 'permission' not in answer.lower())
                reports.append({'case': case, 'passed': all(checks.values()), 'checks': checks,
                                'answer': answer, 'calls': calls, 'model_calls': usage.model_calls})
            except Exception as exc:
                reports.append({'case': case, 'passed': False, 'error': str(exc), 'calls': calls})
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'model': args.model, 'mock_effects': True, 'cases': reports}, indent=2))
    print(json.dumps([{'case': r['case'], 'passed': r['passed']} for r in reports]))
    return 0 if all(r['passed'] for r in reports) else 1


if __name__ == '__main__':
    raise SystemExit(main())
