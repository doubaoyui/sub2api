"""Probe the session-response candidate reconstructed from Anvil plus the user URL.

This URL was reconstructed, not captured on Mac; it returned schema validation
errors. Always name a low-cost test model explicitly, never a server default.
"""
import argparse
import json
from pathlib import Path
import time
from curl_cffi import requests

ROOT = Path(__file__).resolve().parent
ATTEMPT = '1796446865-d91290b9'
URL = 'https://api.chatgpt.com/v1/sessions/responses'
BODY = {
    'model': 'gpt-5.6-terra',
    'input': [{'type': 'message', 'message': {'role': 'user', 'content': [{'type': 'text', 'text': 'Reply only APPLE_PROBE_OK.'}]}}],
    'stream': True,
    'max_output_tokens': 64,
}

def summarize_body(body, content_type):
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        return {'body_keys': list(data), 'error': data.get('error', data.get('detail')), 'response_status': data.get('status'), 'usage': data.get('usage')}
    if 'text/event-stream' not in content_type:
        return {'body_keys': [], 'error': 'Non-JSON, non-SSE response; full body saved privately', 'response_status': None, 'usage': None}
    events = []
    for frame in body.replace('\r\n', '\n').split('\n\n'):
        payload = '\n'.join(line[5:].lstrip() for line in frame.splitlines() if line.startswith('data:'))
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict): events.append(event)
    terminal = next((event['session.response.done'] for event in reversed(events) if isinstance(event.get('session.response.done'), dict)), {})
    choices = terminal.get('choices', [])
    texts = []
    for choice in choices:
        for item in choice.get('output', []):
            for part in item.get('message', {}).get('content', []):
                value = part.get('text')
                if isinstance(value, dict) and isinstance(value.get('value'), str): texts.append(value['value'])
    status = 'completed' if choices and all(choice.get('status') == 'completed' for choice in choices) else None
    return {
        'body_keys': [], 'error': next((e.get('error') for e in events if e.get('type') == 'error'), None),
        'event_types': list(dict.fromkeys(e.get('type') for e in events)),
        'terminal_event_received': bool(terminal), 'response_status': status,
        'response_model': terminal.get('model'), 'output_text': '\n'.join(texts),
        'usage': terminal.get('usage'), 'terminal_keys': list(terminal),
        'response_configuration_id': terminal.get('response_configuration_id'),
        'response_configuration_rule_id': terminal.get('response_configuration_rule_id'),
        'rate_limit_event_received': any(e.get('type') == 'session_rate_limits.updated' for e in events),
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--omit-output-limit', action='store_true', help='Follow the observed unknown_parameter error; keep explicit model and one-line prompt')
    parser.add_argument('--model', choices=['gpt-5.6-terra', 'gpt-4.1-mini-apple-2025-04-14-ev3'], default='gpt-5.6-terra')
    parser.add_argument('--standard-responses', action='store_true', help='Compare the documented standard Responses path on the now-verified API origin')
    args = parser.parse_args()
    request_body = dict(BODY)
    request_body['model'] = args.model
    url = URL
    label = 'chatgpt-session-response'
    if args.standard_responses:
        url = 'https://api.chatgpt.com/v1/responses'
        label = 'chatgpt-standard-response'
        request_body['input'] = 'Reply only APPLE_PROBE_OK.'
    if args.omit_output_limit:
        request_body.pop('max_output_tokens')
    transaction = json.loads((ROOT/'private'/f'{ATTEMPT}.json').read_text(encoding='utf-8'))
    if transaction['status'] != 'tokens_id_verified':
        raise SystemExit('Expected verified authorization result')
    tokens = json.loads((ROOT/'private'/f'{ATTEMPT}.token-response.json').read_text(encoding='utf-8'))
    run = str(time.time_ns())
    started = time.monotonic()
    with requests.Session(impersonate='chrome', proxy='http://127.0.0.1:7897') as session:
        response = session.post(url, json=request_body, headers={
            'Authorization': 'Bearer ' + tokens['access_token'],
            'Accept': 'text/event-stream, application/json',
        }, timeout=45, allow_redirects=False, stream=True)
        try:
            chunks = []
            size = 0
            for chunk in response.iter_content(chunk_size=16384):
                size += len(chunk)
                if size > 4 * 1024 * 1024:
                    raise RuntimeError('Probe response exceeds diagnostic bound')
                chunks.append(chunk)
            body = b''.join(chunks).decode('utf-8', errors='replace')
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                data = None
            record = {
                'url': url, 'method': 'POST', 'request_body': request_body,
                'route_source': 'Standard Responses path comparison on verified origin' if args.standard_responses else 'Anvil_05.mm sub_1DD983354 plus Anvil_06.mm:8015; origin and /v1 prefix inferred from user supplied model-list URL',
                'status': response.status_code, 'response_headers': dict(response.headers),
                'body': data if data is not None else body,
                'elapsed_seconds': round(time.monotonic() - started, 3),
                'response_bytes': size,
            }
            (ROOT/'private'/f'{run}-{label}.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            summary = {
                'url': url, 'method': 'POST', 'status': response.status_code,
                'content_type': response.headers.get('content-type'),
                'request_id': response.headers.get('x-request-id'),
                'response_bytes': size, 'elapsed_seconds': record['elapsed_seconds'],
                **summarize_body(body, response.headers.get('content-type', '')),
                'explicit_requested_model': request_body['model'],
                'automatic_retry': False, 'automatic_model_fallback': False,
            }
            rendered = json.dumps(summary, ensure_ascii=False, indent=2)
            for key in ('access_token', 'id_token', 'refresh_token'):
                if tokens.get(key): rendered = rendered.replace(tokens[key], '<credential>')
            (ROOT/f'{run}-{label}-summary.json').write_text(rendered+'\n', encoding='utf-8')
            print(rendered)
        finally:
            response.close()

if __name__ == '__main__':
    main()
