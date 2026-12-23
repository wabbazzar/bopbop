#!/usr/bin/env python3
"""Bounded local Ollama completion transport for the optional Vim integration."""
import argparse
import json
import os
import sys
import time
import urllib.request

MODELS = ['gpt-oss:20b', 'qwen2.5-coder:1.5b-base', 'starcoder2:3b']
URL = os.environ.get('BOP_COMPLETION_URL', 'http://127.0.0.1:11434')


def api(path, body=None):
    request = urllib.request.Request(URL + '/api/' + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(request, timeout=180))


def payload(model, prefix, suffix):
    # Character caps leave room in a 2048-token context for ordinary source.
    # This is a bounded prototype, not a tokenizer-exact context allocator.
    prefix, suffix = prefix[-3000:], suffix[:1000]
    common = dict(model=model, stream=True, keep_alive='5m',
                  options=dict(num_ctx=2048, num_predict=64, temperature=0, seed=42))
    if model.startswith('gpt-oss'):
        return 'chat', dict(common, think='low', messages=[
            {'role': 'system', 'content': 'Fill the gap in source code. Return only the missing code, no fences or explanation. Do not repeat the prefix or suffix. Return empty if nothing is needed.'},
            {'role': 'user', 'content': json.dumps(dict(prefix=prefix, suffix=suffix))}])
    if model.startswith('qwen2.5-coder'):
        prompt = f'<|fim_prefix|>{prefix}<|fim_suffix|>{suffix}<|fim_middle|>'
        stops = ['<|fim_pad|>', '<|endoftext|>', '<|im_end|>']
    elif model.startswith('starcoder2'):
        # Raw FIM avoids appending the registry template's end-of-text token.
        prompt = f'<fim_prefix>{prefix}<fim_suffix>{suffix}<fim_middle>'
        stops = ['<file_sep>', '<|endoftext|>', '<|end_of_text|>', '<fim_suffix>', '<fim_prefix>', '<fim_middle>']
    else:
        raise ValueError('Unsupported research model')
    common['options']['stop'] = stops
    return 'generate', dict(common, prompt=prompt, raw=True)


def complete(model, prefix, suffix):
    start = time.perf_counter()
    endpoint, body = payload(model, prefix, suffix)
    prepared = time.perf_counter()
    req = urllib.request.Request(URL + '/api/' + endpoint,
        data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    output, first = '', None
    with urllib.request.urlopen(req, timeout=180) as response:
        for line in response:
            event = json.loads(line)
            if 'error' in event:
                raise RuntimeError(event['error'])
            chunk = event.get('response', event.get('message', {}).get('content', ''))
            if chunk and first is None:
                first = (time.perf_counter() - start) * 1000
            output += chunk
    elapsed = (time.perf_counter() - start) * 1000
    # Native Vim completion inserts one line. Never strip leading indentation.
    candidate = output.split('\n', 1)[0].rstrip('\r')
    return dict(output=output, candidate=candidate, first_token_ms=first,
        total_ms=elapsed, prepare_ms=(prepared-start)*1000,
        projected_auto_ms=elapsed+150,
        **{key: event.get(key) for key in ['load_duration','prompt_eval_count',
            'prompt_eval_duration','prompt_eval_cached_count','eval_count','eval_duration','done_reason']})



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--complete', choices=MODELS, default=MODELS[1])
    args = parser.parse_args()
    try:
        request = json.load(sys.stdin)
        result = complete(args.complete, request['prefix'], request['suffix'])
    except Exception as exc:
        result = {'error': str(exc)}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
