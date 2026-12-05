"""Two bounded probes of documented public OpenAI API endpoints.

Uses the separately acquired Apple credential only with api.openai.com.
No retries, redirects, guessed endpoints, or fallback models.
"""
import json
import time
from pathlib import Path
from curl_cffi import requests

root = Path(__file__).resolve().parent
attempt = '1796446865-d91290b9'
transaction = json.loads((root/'private'/f'{attempt}.json').read_text(encoding='utf-8'))
if transaction['status'] != 'tokens_id_verified':
    raise SystemExit('Expected verified authorization result')
tokens = json.loads((root/'private'/f'{attempt}.token-response.json').read_text(encoding='utf-8'))
headers = {'Authorization': 'Bearer '+tokens['access_token'], 'Accept':'application/json'}
cases = [
    ('models', 'GET', 'https://api.openai.com/v1/models', None),
    ('responses', 'POST', 'https://api.openai.com/v1/responses', {
        'model':'gpt-5.6-terra', 'input':'Reply only APPLE_PROBE_OK.',
        'max_output_tokens':64, 'stream':False, 'store':False,
    }),
]
run = str(int(time.time()))
results = []
for name, method, url, body in cases:
    started = time.monotonic()
    path = root/'private'/f'{run}-standard-{name}.json'
    try:
        response = requests.request(method, url, headers=headers, json=body,
            proxy='http://127.0.0.1:7897', impersonate='chrome',
            timeout=35, allow_redirects=False)
        try:
            data = response.json()
        except Exception:
            data = None
        record = {'url':url, 'method':method, 'request_body':body,
            'status':response.status_code, 'response_headers':dict(response.headers),
            'body':data if data is not None else response.text,
            'elapsed_seconds':round(time.monotonic()-started,3)}
        path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        error = data.get('error') if isinstance(data,dict) else None
        summary = {'case':name,'status':response.status_code,'elapsed_seconds':record['elapsed_seconds'],
            'content_type':response.headers.get('content-type'),'request_id':response.headers.get('x-request-id'),
            'response_keys':list(data) if isinstance(data,dict) else [],
            'error':{k:error.get(k) for k in ['code','type','param','message']} if isinstance(error,dict) else error,
            'model_ids':[x.get('id') for x in data.get('data',[]) if isinstance(x,dict)][:100] if isinstance(data,dict) else [],
            'usage':data.get('usage') if isinstance(data,dict) else None,
            'response_status':data.get('status') if isinstance(data,dict) else None}
    except Exception as exc:
        summary = {'case':name,'transport_error':type(exc).__name__,'automatic_retry':False}
        path.write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    rendered = json.dumps(summary,ensure_ascii=False)
    for key in ['access_token','refresh_token','id_token']:
        rendered = rendered.replace(tokens[key],'<credential>')
    summary = json.loads(rendered)
    results.append(summary)
    print(rendered,flush=True)
(root/f'{run}-standard-api-summary.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
