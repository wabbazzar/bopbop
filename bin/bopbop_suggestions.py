"""Candidate-only inference, partial drafts, and evidence-backed resolution.

No dispatcher or autonomous loop: callers own every execution and selection.
"""
import copy
import json
import os
import re
import urllib.request
from bopbop_packs import strict_json, validate_arguments


def _request(model, messages, schema, context):
    payload = {'model': model, 'stream': False, 'format': schema,
        'think': 'low' if 'gpt-oss' in model else False,
        'options': {'temperature': 0, 'num_ctx': context, 'num_predict': 1024},
        'messages': messages}
    host = os.environ.get('BOPBOP_OLLAMA_HOST', 'http://127.0.0.1:11434').rstrip('/')
    request = urllib.request.Request(host + '/api/chat', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=45) as response:
        raw = response.read(262145)
    if len(raw) > 262144:
        raise ValueError('Suggestion response too large')
    reply = strict_json(raw.decode())
    content = reply.get('message', {}).get('content', '')
    if not content.strip():
        raise ValueError('Suggestion did not complete. Add detail or browse with F2.')
    result = strict_json(content)
    if not isinstance(result, dict):
        raise ValueError('Invalid suggestion response')
    return result


def shortlist(model, text, definitions, context):
    """Large catalogs route over short descriptions before loading full schemas."""
    if len(definitions) <= 12:
        return definitions
    catalog = [{'name': d['name'], 'description': d['description'][:180]} for d, _ in definitions]
    schema = {'type': 'object', 'properties': {'tools': {'type': 'array', 'maxItems': 6,
        'items': {'type': 'string', 'enum': [d['name'] for d, _ in definitions]}}},
        'required': ['tools'], 'additionalProperties': False}
    result = _request(model, [{'role': 'system', 'content':
        'Select up to six tools that could help with the intent, including identification or lookup. '
        'Partial requests still match capabilities. Return an empty tools list if none fits. '
        'Return names only, never execute. Catalog: ' + json.dumps(catalog)},
        {'role': 'user', 'content': text}], schema, context)
    names = result.get('tools')
    if not isinstance(names, list) or any(not isinstance(n, str) for n in names):
        raise ValueError('Invalid tool discovery response')
    return [(d, p) for d, p in definitions if d['name'] in names[:6]]


def _mentioned(value, text):
    return bool(re.search(r'(?<!\w)' + re.escape(str(value)) + r'(?!\w)', text, re.I))


def build_draft(candidate, definitions, text='', provenance=None):
    """Retain useful arguments, mark missing/invalid input, never invent a value."""
    if not isinstance(candidate, dict) or not isinstance(candidate.get('arguments'), dict):
        raise ValueError('Invalid draft')
    match = next(((d, p) for d, p in definitions if d['name'] == candidate.get('name')), None)
    if match is None:
        raise ValueError('Capability is not enabled')
    definition, pack = match
    schema = definition['parameters']
    props = schema.get('properties', {})
    args, sources, issues = {}, {}, {}
    supplied = candidate['arguments']
    if set(supplied) - set(props):
        raise ValueError('Draft contains unknown parameters')
    for field, prop in props.items():
        if field in supplied:
            value = supplied[field]
            try:
                validate_arguments({'properties': {field: prop}}, {field: value}, pack_protocol=pack is not None)
            except (ValueError, TypeError) as exc:
                issues[field] = str(exc)
                continue
            source = (provenance or {}).get(field)
            if field in definition.get('require_user_fields', []) and source is None and not _mentioned(value, text):
                if field in schema.get('required', []):
                    issues[field] = 'Supply this value or select it from a lookup result'
                continue
            args[field] = value
            sources[field] = source or {'kind': 'user_text' if _mentioned(value, text) else 'proposed'}
        elif 'default' in prop:
            validate_arguments({'properties': {field: prop}}, {field: prop['default']}, pack_protocol=pack is not None)
            args[field] = prop['default']
            sources[field] = {'kind': 'declared_default'}
    missing = [field for field in schema.get('required', []) if field not in args]
    missing += [field for field in issues if field not in missing]
    resolvers = definition.get('resolvers', {})
    resolver = resolvers.get(missing[0]) if missing else None
    available = resolver and any(d['name'] == resolver['tool'] for d, _ in definitions)
    state = 'needs_lookup' if available else 'needs_input' if missing else 'ready'
    return {'name': definition['name'], 'arguments': args, 'state': state,
            'missing': missing, 'issues': issues, 'provenance': sources}


def suggest_drafts(model, text, definitions, context=16384):
    selected = shortlist(model, text, definitions, context) if definitions else []
    if not selected:
        return []
    catalog = [{**{k: d[k] for k in ('name', 'description', 'parameters')},
                'require_user_fields': d.get('require_user_fields', [])} for d, _ in selected]
    schema = {'type': 'object', 'properties': {'candidates': {'type': 'array',
        'maxItems': 2, 'items': {'type': 'object', 'properties': {
            'name': {'type': 'string', 'enum': [d['name'] for d, _ in selected]},
            'arguments': {'type': 'object'}}, 'required': ['name', 'arguments'],
            'additionalProperties': False}}}, 'required': ['candidates'], 'additionalProperties': False}
    result = _request(model, [{'role': 'system', 'content':
        'Propose up to two tool drafts for user selection. Never execute. '
        'Match the intended capability even when arguments are missing. Omit unknown arguments; '
        'the UI will ask for them. Never invent required values, years or identifiers. '
        'require_user_fields must come from the request; omit those not supplied. '
        'Use declared defaults when available. Return no candidates only when no capability matches. '
        'For ambiguity propose distinct plausible interpretations. Search/list is not permission '
        'to download or modify anything. Use only this catalog: ' + json.dumps(catalog)},
        {'role': 'user', 'content': text}], schema, context)
    candidates = result.get('candidates')
    if not isinstance(candidates, list):
        raise ValueError('Invalid suggestion response')
    drafts = []
    for candidate in candidates[:2]:
        try:
            if not isinstance(candidate, dict) or candidate.get('name') not in {d['name'] for d, _ in selected}:
                continue
            draft = build_draft(candidate, definitions, text)
        except (ValueError, TypeError):
            continue
        if draft not in drafts:
            drafts.append(draft)
    if candidates and not drafts:
        raise ValueError('Model suggestions could not be validated. Refine the request or browse with F2.')
    # Prefer the more informative draft when the model emits the same intent twice.
    return [draft for draft in drafts if not any(
        other['name'] == draft['name'] and len(other['arguments']) > len(draft['arguments'])
        and all(other['arguments'].get(k) == v for k, v in draft['arguments'].items())
        for other in drafts)]


def suggest_calls(model, text, definitions, context=16384):
    """Compatibility helper for evaluators expecting complete calls only."""
    return [{k: draft[k] for k in ('name', 'arguments')}
            for draft in suggest_drafts(model, text, definitions, context) if draft['state'] == 'ready']


def resolver_call(draft, definitions):
    definition = next(d for d, _ in definitions if d['name'] == draft['name'])
    resolver = definition.get('resolvers', {}).get(draft['missing'][0]) if draft['missing'] else None
    if not resolver:
        return None
    result = build_draft({'name': resolver['tool'], 'arguments': resolver['arguments']}, definitions,
                         provenance={key: {'kind': 'resolver_declaration'} for key in resolver['arguments']})
    if result['state'] != 'ready':
        raise ValueError('Resolver call is incomplete')
    return result


def resolved_choices(draft, definitions, event):
    """Only observed scalar fields enter drafts; selecting them never executes."""
    definition = next(d for d, _ in definitions if d['name'] == draft['name'])
    resolver = definition['resolvers'][draft['missing'][0]]
    if event['name'] != resolver['tool'] or event['arguments'] != resolver['arguments']:
        raise ValueError('Unexpected lookup result')
    result = strict_json(event['result'])
    if not isinstance(result, dict) or result.get('ok') is not True:
        raise ValueError('Lookup failed; no values were filled')
    records = result.get(resolver['items'])
    if not isinstance(records, list):
        raise ValueError('Lookup did not return the declared record list')
    choices = []
    for record in records[:20]:
        if not isinstance(record, dict) or any(source not in record for source in resolver['fill'].values()):
            continue
        args = copy.deepcopy(draft['arguments']); sources = copy.deepcopy(draft['provenance'])
        for field, source in resolver['fill'].items():
            args[field] = record[source]
            sources[field] = {'kind': 'tool_result', 'tool': event['name'], 'call_id': event['call_id'],
                              'field': source, 'observed_at': result.get('observed_at')}
        choice = build_draft({'name': draft['name'], 'arguments': args}, definitions, provenance=sources)
        if any(field not in choice['arguments'] for field in resolver['fill']):
            continue
        choice['choice_label'] = ' · '.join(str(record.get(field, '')) for field in resolver['label'])
        choices.append(choice)
    return choices
