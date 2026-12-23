#!/usr/bin/env python3
"""Validate the recorded synthetic benchmark (never point at unreviewed code)."""
import ast
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys

HERE = Path(__file__).resolve().parent

def quantile(values, p):
    values = sorted(v for v in values if v is not None)
    return round(values[max(0, math.ceil(len(values)*p)-1)], 2) if values else None


def main():
    result = json.loads((HERE/'results.json').read_text())
    fixtures = {f['id']:f for f in json.loads((HERE/'fixtures.json').read_text())}
    evaluated = []
    for row in result['rows']:
        if row['phase'] != 'warm' or row['repeat'] != 0:
            continue
        f = fixtures[row['fixture']]
        code = f['prefix'] + row['candidate'] + f['suffix']
        evaluated.append(dict(model=row['model'], fixture=f['id'], language=f['language'], split=f['split'],
            candidate=row['candidate'], expected=f['expected'], code=code, check=f['check']))
    jsrows = [x for x in evaluated if x['language'] != 'python']
    checked = subprocess.run(['node', str(HERE/'validate.mjs')], input=json.dumps(jsrows), text=True,
                             capture_output=True, check=True, timeout=120)
    for row, verdict in zip(jsrows, json.loads(checked.stdout)):
        row.update(verdict)
    for row in evaluated:
        if row['language'] == 'python':
            try:
                ast.parse(row['code'])
                row['syntax'] = True
                tested = subprocess.run([sys.executable, '-I', '-c', row['code']+'\n'+row['check']],
                    capture_output=True, timeout=2)
                row['behavior'] = tested.returncode == 0
            except (SyntaxError, subprocess.TimeoutExpired):
                row.update(syntax=False, behavior=False)
        row['exact'] = row['candidate'] == row['expected']
        # Conservative automatic proposal, reviewed manually in report.md.
        row['accept'] = row['exact'] or (row['syntax'] and row['behavior'] is True
            and bool(row['expected']) and row['fixture'] not in ['ts_trim'])
        row['useful_chars'] = len(row['candidate']) if row['accept'] and row['expected'] else 0
        f = fixtures[row['fixture']]
        first_suffix = f['suffix'].split('\n')[0].strip()
        row['suffix_duplicate'] = bool(first_suffix and first_suffix in row['candidate'])
        del row['code'], row['check']
    summary = {'quality': evaluated, 'latency': []}
    for model in result['models']:
        for phase in ['warm','cold']:
            rows = [x for x in result['rows'] if x['model']==model and x['phase']==phase]
            entry = dict(model=model,phase=phase,n=len(rows))
            for key in ['first_token_ms','total_ms','projected_auto_ms','load_duration','prompt_eval_duration']:
                entry[key] = {name:quantile([x[key] for x in rows],q) for name,q in [('p50',.5),('p95',.95)]}
            speeds = [x['eval_count']*1e9/x['eval_duration'] for x in rows if x['eval_duration']]
            entry['tokens_per_second_p50'] = quantile(speeds,.5)
            accepted = {x['fixture'] for x in evaluated if x['model']==model and x['accept'] and x['expected']}
            entry['useful_suggestion_auto_ms'] = {name:quantile([x['projected_auto_ms'] for x in rows if x['fixture'] in accepted],q) for name,q in [('p50',.5),('p95',.95)]}
            summary['latency'].append(entry)
    (HERE/'analysis.json').write_text(json.dumps(summary,indent=2)+'\n')
    for x in summary['latency']: print(x['model'], x['phase'],x['total_ms'],x['projected_auto_ms'])
    for model in result['models']:
        rows = [x for x in evaluated if x['model']==model]
        print(model, 'syntax',sum(x['syntax'] for x in rows),'accept',sum(x['accept'] for x in rows),'chars',sum(x['useful_chars'] for x in rows))

if __name__ == '__main__': main()
