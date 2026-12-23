#!/usr/bin/env python3
"""Opt-in local completion research; stdlib only. See README.md before running."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.request

HERE = Path(__file__).resolve().parent
# Reuse the installed transport; benchmark settings/metrics remain unchanged.
import sys
sys.path.insert(0, str(HERE.parents[2] / 'bin'))
from bopbop_completion import MODELS, api, complete


def unload(model):
    api('generate', dict(model=model, keep_alive=0))


def run(args):
    initial = api('ps')['models']
    if initial:
        raise SystemExit('Models are already resident; run this experiment when Ollama is idle.')
    fixtures = json.loads((HERE/'fixtures.json').read_text())
    result = dict(date=time.strftime('%Y-%m-%d'), version=api('version'),
        fixture_sha256=hashlib.sha256((HERE/'fixtures.json').read_bytes()).hexdigest(),
        config=dict(context=2048, output_tokens=64, temperature=0, seed=42,
                    debounce_ms=150, repeats=args.repeats, cold_repeats=3),
        models={}, rows=[], contention=[])
    out = Path(args.output)
    def save():
        out.write_text(json.dumps(result, indent=2)+'\n')
    try:
        tags = {x['name']:x for x in api('tags')['models']}
        for model in MODELS:
            info = api('show', dict(model=model))
            result['models'][model] = dict(details=info['details'], template=info['template'],
                digest=tags[model]['digest'], disk_bytes=tags[model]['size'])
            for repeat in range(3):
                unload(model)
                row = complete(model, fixtures[0]['prefix'], fixtures[0]['suffix'])
                result['rows'].append(dict(model=model, fixture=fixtures[0]['id'], phase='cold', repeat=repeat, **row))
                save()
            for repeat in range(args.repeats):
                for fixture in fixtures:
                    row = complete(model, fixture['prefix'], fixture['suffix'])
                    result['rows'].append(dict(model=model, fixture=fixture['id'], phase='warm', repeat=repeat, **row))
                    save()
                print(model, 'warm repeat', repeat, flush=True)
            result['models'][model]['resident'] = api('ps')['models']
            unload(model)
        # Compare the same chat workload alone and while completion is active.
        chat = dict(model=MODELS[0], messages=[{'role':'user','content':'Write a Python function to merge two sorted lists and explain its complexity.'}],
                    think='low', stream=False, keep_alive='5m', options=dict(num_ctx=16384,num_predict=192,temperature=0))
        for candidate in MODELS[1:]:
            for phase in ['chat_only','concurrent']:
                for repeat in range(3):
                    if phase == 'concurrent':
                        complete(candidate, fixtures[0]['prefix'], fixtures[0]['suffix'])
                    start = time.perf_counter()
                    with concurrent.futures.ThreadPoolExecutor() as pool:
                        future = pool.submit(api, 'chat', chat)
                        if phase == 'concurrent':
                            time.sleep(.1)
                            completion = complete(candidate, fixtures[1]['prefix'], fixtures[1]['suffix'])
                        else:
                            completion = None
                        response = future.result()
                    result['contention'].append(dict(model=candidate, phase=phase, repeat=repeat,
                        wall_ms=(time.perf_counter()-start)*1000, completion=completion,
                        chat={k:response.get(k) for k in ['total_duration','load_duration','eval_count','eval_duration']},
                        resident=api('ps')['models']))
                    save()
            unload(candidate)
            unload(MODELS[0])
    finally:
        for model in MODELS:
            unload(model)
        save()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', default=str(HERE/'results.json'))
    p.add_argument('--repeats', type=int, default=3)
    p.add_argument('--complete', choices=MODELS)
    a = p.parse_args()
    if a.complete:
        import sys
        request = json.load(sys.stdin)
        try:
            result = complete(a.complete, request['prefix'], request['suffix'])
        except Exception as exc:
            result = {'error': str(exc)}
        print(json.dumps(result))
    else:
        run(a)
