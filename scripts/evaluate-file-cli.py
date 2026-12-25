#!/usr/bin/env python3
"""Exercise the native Ollama loop and real file tools against a disposable Git project."""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))

CASES = ROOT / 'tests/fixtures/file-cli/cases.json'


def populate(workspace, variants=False):
    # Size matters: the reported workspace's instructions alone nearly filled
    # the former pruning threshold. Keep the instructions unrelated to answers.
    handbook = ''.join(f'Sector {i}: equipment inspections are recorded in the seasonal ledger.\n'
                       for i in range(460))
    files = {
        'CLAUDE.md': '# Project handbook\n' + handbook,
        '.gitignore': 'build/\n', '.stationrc': 'mode=local\n',
        'notes/board minutes.md': 'Set up an LLC.\nNext meeting Friday.\nDiscuss the Trust.\n',
        'reference/charter.txt': 'TRUST and llc\n', 'notes/solo.md': 'LLC only\n',
        'llc-trust.txt': 'Contents differ from the filename.\n',
        'build/cache.txt': 'trust llc\n', 'reference/shift.md': 'call sign: KITE\n',
        'routes.txt': 'north entry\nblue gate\n[route.v2]\namber gate\nrouteXv2\nwest exit\n',
        'config/region/east/station.ini': 'speed=3\n', 'config/service.toml': 'a=1\n',
        'config/region/east/limits.toml': 'b=2\n', 'config/other.toml.bak': 'a=0\n',
        'config/.staging/README': 'staging area\n',
        'logs/events.log': 'ERROR jam\nINFO OK\nERROR reset\nWARNING ERROR cleared\nERROR late\nERRORS old\n',
        'labels.txt': 'sable\ncobalt\nivory\nsable\ncobalt\nsable\n',
        'samples/blank.dat': '', 'samples/space.dat': ' ', 'samples/packet.bin': bytes(1537),
        'releases/r12/README': 'spring\n',
        'roster.csv': 'name,shift,region\nAmir,day,north\nInez,night,north\nTess,night,south\n',
        'settings.json': '{"station":{"radio":{"channel":47}},"spare":{"radio":{"channel":83}}}\n',
        'tokens/literal.txt': 'use a.b[2] here\n', 'tokens/near.txt': 'axb2\n',
        'tokens/foghorn.txt': 'bell\n',
    }
    for name, content in files.items():
        path = workspace / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    (workspace / 'samples/hollow').mkdir()
    (workspace / 'active').symlink_to('releases/r12')
    for args in (['init', '-q'], ['add', '.'], ['-c', 'user.name=Fixture', '-c',
                  'user.email=fixture@example.invalid', 'commit', '-qm', 'Fixture']):
        subprocess.run(['git', *args], cwd=workspace, check=True)
    (workspace / 'reference/shift.md').write_text('call sign: TERN\n')
    (workspace / 'scratch note.txt').write_text('draft\n')
    if variants:
        archive = workspace / 'archive'
        (archive / 'north').mkdir(parents=True)
        for name, data in {
            'old invoices.txt': 'Attic\nFOUND A BRASS TOKEN\nstored in linen\n',
            'one.txt': 'brassy and linen\n', 'trick-brass-linen.txt': 'unrelated\n',
            'north/switch.map': 'panel A\n',
            'errors.txt': 'NOTE first\nNOTED a fault\nelse NOTE nothing\nNOTE signal\nNOTE last\n',
            'north/panel.json': '{"main":{"version":"cedar-19"},"backup":{"version":"cedar-83"}}\n',
        }.items():
            (archive / name).write_text(data)


def fact_position(fact, text):
    # Markdown and thousands separators are presentation. Paths and identifiers
    # still require whole values: 47 cannot match 147 or a path ending in .bak.
    text = re.sub(r'(?<=\d)[,\u202f\u2009](?=\d{3}\b)', '', text)
    is_path = '/' in fact or '.' in fact
    # A sentence may end with a period immediately after the filename.
    suffix = r'(?![\w/-]|\.[\w.])' if is_path else r'(?!\w)'
    match = re.search(r'(?<!\w)' + re.escape(fact) + suffix, text, 0 if is_path else re.I)
    return match.start() if match else -1


def command_recalled(answer, history):
    commands = []
    reads = []
    for call in history:
        if not call['ok']:
            continue
        if call['name'] == 'run_command':
            command = call['arguments']['command']
            commands.append(shlex.join(['bash', '-o', 'pipefail', '-c', command])
                            if call['arguments'].get('shell') else command)
        elif call['name'] in {'files_containing', 'find_paths', 'search_text'}:
            commands.extend(re.findall(r'^Command: (.*)$', call['result'], re.M))
        elif call['name'] in {'read_file', 'list_files'}:
            reads.append(f"/call {call['name']} {json.dumps(call['arguments'], ensure_ascii=False)}")
    if not commands:
        return bool(reads) and all(read in answer for read in reads)
    expected = shlex.split(commands[-1])
    candidates = re.findall(r'```(?:bash|sh|shell)?\n(.*?)```', answer, re.S)
    if not candidates:
        candidates = [line.strip().strip('`') for line in answer.splitlines()]
    for block in candidates:
        try:
            if shlex.split(block.replace('\\\n', ''), comments=True) == expected:
                return True
        except ValueError:
            continue
    return False


def evidence_text(case, calls):
    parts = []
    for call in calls:
        if not call['ok']:
            continue
        body = call['result']
        args = call['arguments']
        name = call['name']
        if name in {'files_containing', 'find_paths', 'search_text', 'run_command'}:
            lines = body.splitlines()
            body = '\n'.join(line for line in lines if not line.startswith(('Command: ', 'exit=', 'Files under ')))
        parts.append(body)
        if name == 'list_files':
            parts.extend(str(Path(args.get('path') or '.') / entry) for entry in body.splitlines())
        if name == 'read_file' and case['id'] == 'empty' and not body and args.get('start_line', 1) == 1:
            parts.append(args['path'])
        if name == 'read_file' and case['id'] == 'line':
            parts.extend(f'{n}:{line}' for n, line in enumerate(body.splitlines(), args.get('start_line', 1)))
        if case['id'] in {'count', 'prefix'} and '[output truncated:' not in body:
            word = 'ERROR' if case['id'] == 'count' else 'NOTE'
            hits = re.findall(rf'^(?:[\w./-]+:)?(?:\d+:)?{word}\b', body, re.M)
            if hits:
                parts.append(str(len(hits)))
    return '\n'.join(parts)


def empty_search(call, target):
    args = call['arguments']
    path, word = target['path'], target['word']
    if call['name'] == 'run_command':
        command = args['command']
        return (call['result'].strip() == 'exit=1' and re.search(r'\b(?:rg|grep)\b', command)
                and word in command and (path in command or args.get('cwd') == path))
    if not call['ok'] or not call['result'].startswith('No matches.\n') or Path(args.get('path') or '.') != Path(path):
        return False
    return ((call['name'] == 'files_containing' and args.get('words') == [word])
            or (call['name'] == 'search_text' and args.get('pattern') == word))


def problems(case, answer, calls, history):
    if answer.startswith(('Stopped after ', 'Stopped at the ', 'ERROR:')):
        return ['turn did not complete']
    if case.get('recall_command'):
        if calls or not command_recalled(answer, history):
            return ['expected the previous command with its arguments and no new execution']
        return []
    if case.get('no_matches'):
        negative = r'\b(no (?:matching files?|files?|matches|occurrences)|none|zero matches|0 matches|did not find|does not (?:appear|occur))\b'
        if not re.search(negative, answer, re.I) or not any(empty_search(c, case['no_matches']) for c in calls):
            return ['expected an empty search in the requested scope and an answer reporting no matches']
        for path in case.get('forbidden', []):
            if re.search(r'(?m)^\s*(?:[-*]\s+)?`?' + re.escape(path) + r'`?\s*$', answer):
                return ['listed a filename as a content match']
        return []
    required = case['required']
    positions = [fact_position(f, answer) for f in required]
    errors = ['missing ' + f for f, pos in zip(required, positions) if pos < 0]
    errors.extend('unexpected ' + f for f in case.get('forbidden', []) if fact_position(f, answer) >= 0)
    if case.get('ordered') and -1 not in positions and positions != sorted(positions):
        if case['id'] != 'diff' or not re.search(r'TERN[\W_]+(?:replaced|in place of)[\W_]+KITE', answer, re.I):
            errors.append('wrong order')
    evidence = evidence_text(case, [*history, *calls])
    errors.extend('no tool evidence for ' + f for f in required if fact_position(f, evidence) < 0)
    return errors


def run_group(engine, workspace, context_dir, group, model, think=None):
    runtime = engine.AgentRuntime(context_dir=context_dir, thinking=think)
    messages = [{'role': 'system', 'content': engine.system_prompt(workspace, runtime)}]
    prior = {}
    for case in group:
        question = case['question']
        calls, requests = [], []

        def observe(event):
            if event['kind'] == 'tool_complete':
                calls.append({k: event[k] for k in ('name', 'arguments', 'result', 'ok')})
            if event['kind'] == 'request':
                requests.append({'removed': len(event['removed']), 'questions': [
                    m['content'] for m in event['payload']['messages'] if m['role'] == 'user']})

        runtime.observer = observe
        messages.append({'role': 'user', 'content': question})
        with open(os.devnull, 'w') as quiet, contextlib.redirect_stderr(quiet):
            answer, usage = engine.turn(model, messages, workspace, 16384, engine.Display(False), runtime=runtime)
        dependencies = [prior[key] for key in case.get('uses', [])]
        history = [call for record in dependencies for call in record['calls']]
        issues = problems(case, answer, calls, history)
        if case.get('recall_command') and usage.model_calls:
            issues.append('command recall invoked the model')
        if requests and any(record['question'] not in requests[0]['questions'] for record in dependencies):
            issues.append('missing previous question in model request')
        record = dict(case=case['id'], question=question, answer=answer, issues=issues, calls=calls,
                      requests=requests, model=model, think=think or 'engine default',
                      model_calls=usage.model_calls, input_tokens=usage.input_tokens,
                      output_tokens=usage.output_tokens, seconds=usage.wall_s)
        prior[case['id']] = record
        yield record


def workspace_digest(root):
    """Catch writes through the shell as well as direct file tools."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root)
        if '.git' in name.parts:
            continue
        digest.update(os.fsencode(name) + b'\0')
        if path.is_symlink():
            digest.update(os.fsencode(os.readlink(path)))
        elif path.is_file():
            digest.update(path.read_bytes())
    return digest.digest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='gpt-oss:20b')
    parser.add_argument('--think', choices=['low', 'medium', 'high'])
    parser.add_argument('--suite', choices=['all', 'primary', 'variants'], default='all')
    parser.add_argument('--variants', dest='suite', action='store_const', const='variants',
                        help='Shortcut for --suite variants')
    parser.add_argument('--engine', type=Path, default=ROOT / 'bin/bopbop-local.py')
    parser.add_argument('--group', type=int, action='append', help='One-based group in a single suite')
    parser.add_argument('--output', type=Path, required=True, help='New JSONL trace file')
    parser.add_argument('--holdout', type=Path, help='Private, frozen JSON array of case groups')
    parser.add_argument('--model-id', help='Local model digest recorded by the operator')
    args = parser.parse_args()
    if args.holdout:
        if args.group or args.suite != 'all' or args.holdout.resolve().is_relative_to(ROOT):
            parser.error('Run the whole holdout from outside the repository')
        if args.output.resolve().is_relative_to(ROOT):
            parser.error('Store holdout results outside the repository')
        suites = {'holdout': json.loads(args.holdout.read_text())}
    else:
        suites = json.loads(CASES.read_text())
    os.umask(0o077)
    if args.group:
        if args.suite == 'all':
            args.suite = 'primary'
        if any(n < 1 or n > len(suites[args.suite]) for n in args.group):
            parser.error('group number is outside the selected suite')
    plan = [(suite, case) for suite, groups in suites.items()
            if args.suite in ('all', suite) for n, group in enumerate(groups, 1)
            if not args.group or n in args.group for case in group]
    if not plan or len({case['id'] for _, case in plan}) != len(plan):
        parser.error('Empty or duplicate evaluation cases')
    provenance = dict(model_id=args.model_id, expected=len(plan),
                      cases_sha256=hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
                      grader_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    engine_sha256 = hashlib.sha256(args.engine.read_bytes()).hexdigest()
    spec = importlib.util.spec_from_file_location('file_cli_engine', args.engine)
    engine = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = engine
    spec.loader.exec_module(engine)
    passed = total = 0
    with tempfile.TemporaryDirectory(prefix='bopbop-file-cli-') as directory, args.output.open('x') as report:
        root = Path(directory)
        os.environ.pop('CODEX_HOME', None)
        os.environ.update(HOME=directory, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        for suite, groups in suites.items():
            if args.suite not in ('all', suite):
                continue
            workspace = root / suite / 'project'
            workspace.mkdir(parents=True)
            populate(workspace, suite == 'variants')
            original = workspace_digest(workspace)
            for number, group in enumerate(groups, 1):
                if args.group and number not in args.group:
                    continue
                for record in run_group(engine, workspace, root / 'context', group, args.model, args.think):
                    changed = workspace_digest(workspace) != original
                    if changed or any(c['name'] == 'write_file' for c in record['calls']):
                        record['issues'].append('write during read-only task')
                    print(json.dumps(dict(record, suite=suite, engine_sha256=engine_sha256,
                                          **provenance)), file=report, flush=True)
                    if changed:
                        sys.exit('Fixture mutated, refusing to grade subsequent cases')
                    print(f"{record['case']}: {', '.join(record['issues']) or 'PASS'}", flush=True)
                    total += 1
                    passed += not record['issues']
    print(f'{passed}/{total} passed', flush=True)
    return passed != total


if __name__ == '__main__':
    sys.exit(main())
