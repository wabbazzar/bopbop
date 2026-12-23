#!/usr/bin/env python3
"""Repeated-prefix cache and helper overhead probes; run only while Ollama idle."""
import json
import subprocess
import sys
import time
from benchmark import HERE, MODELS, api, complete, unload

if __name__ == '__main__':
    if api('ps')['models']:
        raise SystemExit('Run when Ollama is idle')
    fixtures = json.loads((HERE/'fixtures.json').read_text())
    model = MODELS[1]
    rows = []
    try:
        for context in ['tiny', 'bounded']:
            prefix = fixtures[0]['prefix']
            if context == 'bounded':
                prefix = ''.join(f'# Existing source context line {i}: ordinary documentation.\n' for i in range(80)) + prefix
            body = dict(prefix=prefix, suffix=fixtures[0]['suffix'])
            for repeat in range(6):
                start = time.perf_counter()
                process = subprocess.run([sys.executable, str(HERE/'benchmark.py'), '--complete',model],
                    input=json.dumps(body), text=True, capture_output=True, check=True, timeout=180)
                wall = (time.perf_counter()-start)*1000
                response = json.loads(process.stdout)
                rows.append(dict(context=context,repeat=repeat,process_ms=wall,
                    process_and_debounce_ms=wall+150,response=response))
    finally:
        unload(model)
    (HERE/'supplement.json').write_text(json.dumps(rows,indent=2)+'\n')
    for row in rows:
        print(row['context'], row['repeat'], round(row['process_ms']), row['response'].get('prompt_eval_cached_count'))
