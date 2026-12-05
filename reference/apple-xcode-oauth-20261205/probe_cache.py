"""Bounded Apple cache evidence probes; explicit mini model, synthetic content.

Raw payloads stay private. Durations alone never establish prompt caching.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time
from curl_cffi import requests
from probe_chatgpt_session_response import summarize_body

ROOT = Path(__file__).resolve().parent
MODEL = 'gpt-4.1-mini-apple-2025-04-14-ev3'
URL = 'https://api.chatgpt.com/v1/sessions/responses'

def events_from(body):
    events = []
    for frame in body.replace('\r\n', '\n').split('\n\n'):
        payload = '\n'.join(line[5:].lstrip() for line in frame.splitlines() if line.startswith('data:'))
        try: event = json.loads(payload)
        except ValueError: continue
        if isinstance(event, dict): events.append(event)
    return events

def metrics(value, path=''):
    rows = []
    if isinstance(value, dict):
        for key, item in value.items():
            name = path + '.' + key
            if re.search(r'usage|cached_tokens|cache_(?:write|creation|read)|(?:input|output|total)_tokens', key, re.I):
                rows.append({'path': name, 'value': item})
            rows.extend(metrics(item, name))
    elif isinstance(value, list):
        for item in value: rows.extend(metrics(item, path+'[]'))
    return rows

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['include', 'repeat'])
    parser.add_argument('--include-value', default='usage')
    args = parser.parse_args()
    attempt = '1796446865-d91290b9'
    txn = json.loads((ROOT/'private'/f'{attempt}.json').read_text(encoding='utf-8'))
    if txn['status'] != 'tokens_id_verified': raise SystemExit('Unverified transaction')
    token = json.loads((ROOT/'private'/f'{attempt}.token-response.json').read_text(encoding='utf-8'))['access_token']
    run = str(time.time_ns())
    prompt = 'Reply only CACHE_PROBE_OK.'
    if args.mode == 'repeat':
        prefix = '\n'.join(f'Record {i:04d}: synthetic inventory item; color blue; location north; quantity {i % 97}; checksum {hashlib.sha256(str(i).encode()).hexdigest()[:12]}.' for i in range(240))
        prompt = f'Synthetic cache experiment {run}. Read the records as data. Reply only CACHE_PROBE_OK.\n{prefix}\nReply only CACHE_PROBE_OK.'
    body = {'model': MODEL, 'stream': True, 'input': [{'type':'message', 'message': {'role':'user', 'content':[{'type':'text', 'text':prompt}]}}]}
    if args.mode == 'include': body['include'] = [args.include_value]
    wire = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode()
    results = []
    session_id = None
    # First two requests are byte-identical and create new sessions; third uses
    # the returned first-session URL with the same body, no previous_choice_id.
    with requests.Session(impersonate='chrome', proxy='http://127.0.0.1:7897') as session:
        for index in range(3 if args.mode == 'repeat' else 1):
            url = URL
            if index == 2:
                if not session_id or not re.fullmatch(r'sess_[A-Za-z0-9]+', session_id): break
                url = 'https://api.chatgpt.com/v1/sessions/'+session_id+'/responses'
            session.cookies.clear()
            started = time.monotonic()
            first = None
            response = session.post(url, data=wire, headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json', 'Accept':'text/event-stream, application/json'}, stream=True, timeout=55, allow_redirects=False)
            chunks = []
            size = 0
            try:
                for chunk in response.iter_content(chunk_size=4096):
                    if first is None: first = time.monotonic()-started
                    size += len(chunk)
                    if size > 2*1024*1024: raise RuntimeError('Response cap exceeded')
                    chunks.append(chunk)
                raw = b''.join(chunks).decode('utf-8', errors='replace')
                events = events_from(raw)
                if index == 0:
                    session_id = next((e['session.created']['id'] for e in events if isinstance(e.get('session.created'), dict)), None)
                summary = {'case': args.mode, 'index':index, 'same_session':index==2, 'http_status':response.status_code,
                    'request_bytes':len(wire),'request_sha256':hashlib.sha256(wire).hexdigest(),
                    'first_body_seconds':round(first,3) if first is not None else None,'total_seconds':round(time.monotonic()-started,3),
                    'response_bytes':size,'request_id':response.headers.get('x-request-id'),
                    'headers':{k:v for k,v in response.headers.items() if re.search(r'cache|usage|tokens|processing|chatgpt-version',k,re.I)},
                    **summarize_body(raw,response.headers.get('content-type','')),
                    'metric_fields':metrics(events),'automatic_retry':False}
                record = {'url':url,'request_body':body,'response_headers':dict(response.headers),'response_body':raw,'summary':summary}
                (ROOT/'private'/f'{run}-cache-{index}.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                results.append(summary)
                (ROOT/f'{run}-cache-summary.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                print(json.dumps(summary,ensure_ascii=False),flush=True)
                if response.status_code != 200 or summary.get('response_status') != 'completed': break
            finally: response.close()

if __name__ == '__main__': main()
