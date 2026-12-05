"""One GET to the exact Xcode model-list URL supplied by the user.

Uses the already verified Apple authorization. No redirects or retries.
"""
import base64
import json
from pathlib import Path
import time
from curl_cffi import requests

ROOT = Path(__file__).resolve().parent
ATTEMPT = '1796446865-d91290b9'
URL = 'https://api.chatgpt.com/v1/models'

def main():
    transaction = json.loads((ROOT/'private'/f'{ATTEMPT}.json').read_text(encoding='utf-8'))
    if transaction['status'] != 'tokens_id_verified':
        raise SystemExit('Expected verified authorization result')
    tokens = json.loads((ROOT/'private'/f'{ATTEMPT}.token-response.json').read_text(encoding='utf-8'))
    segment = tokens['access_token'].split('.')[1]
    claims = json.loads(base64.urlsafe_b64decode(segment + '=' * (-len(segment) % 4)))
    if claims['exp'] <= time.time():
        raise SystemExit('Access token expired; no refresh attempted')
    run = str(time.time_ns())
    started = time.monotonic()
    with requests.Session(impersonate='chrome', proxy='http://127.0.0.1:7897') as session:
        response = session.get(URL, headers={
            'Authorization': 'Bearer ' + tokens['access_token'],
            'Accept': 'application/json',
        }, timeout=35, allow_redirects=False, stream=True)
        try:
            chunks = []
            size = 0
            for chunk in response.iter_content(chunk_size=16384):
                size += len(chunk)
                if size > 2 * 1024 * 1024:
                    raise RuntimeError('Model response exceeds 2 MiB diagnostic bound')
                chunks.append(chunk)
            body = b''.join(chunks).decode('utf-8', errors='replace')
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                data = None
            record = {
                'url': URL, 'method': 'GET', 'source': 'User captured this model-list URL on Mac/Xcode',
                'status': response.status_code, 'response_headers': dict(response.headers),
                'body': data if data is not None else body,
                'elapsed_seconds': round(time.monotonic() - started, 3),
                'response_bytes': size,
            }
            (ROOT/'private'/f'{run}-chatgpt-models.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            models = data.get('data', []) if isinstance(data, dict) else []
            summary = {
                'url': URL, 'method': 'GET', 'status': response.status_code,
                'content_type': response.headers.get('content-type'),
                'request_id': response.headers.get('x-request-id'),
                'response_bytes': size, 'elapsed_seconds': record['elapsed_seconds'],
                'body_keys': list(data) if isinstance(data, dict) else [],
                'models': models,
                'error': data.get('error', data.get('detail')) if isinstance(data, dict) else body[:1000],
                'inference_attempted': False, 'automatic_retry': False,
            }
            rendered = json.dumps(summary, ensure_ascii=False, indent=2)
            for key in ('access_token', 'id_token', 'refresh_token'):
                if tokens.get(key):
                    rendered = rendered.replace(tokens[key], '<credential>')
            (ROOT/f'{run}-chatgpt-models-summary.json').write_text(rendered+'\n', encoding='utf-8')
            print(rendered)
        finally:
            response.close()

if __name__ == '__main__':
    main()
