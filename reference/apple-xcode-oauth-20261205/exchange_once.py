"""Redeem one captured Apple callback. No retry or credential import."""
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, urlsplit
from curl_cffi import requests
from callback import exchange_form

root = Path(__file__).resolve().parent
attempt = sys.argv[1]
transaction_path = root / 'private' / f'{attempt}.json'
transaction = json.loads(transaction_path.read_text(encoding='utf-8'))
callback = (root / 'private' / f'{attempt}.callback.txt').read_text(encoding='utf-8').strip()
if parse_qs(urlsplit(callback).query).get('iss') != ['https://auth.openai.com']:
    raise SystemExit('Unexpected callback issuer')
form = exchange_form(transaction, callback)
endpoint = transaction['token_endpoint_from_discovery']
if endpoint != 'https://auth.openai.com/api/accounts/oauth/token':
    raise SystemExit('Unexpected token endpoint')
transaction['status'] = 'exchanging'
transaction['exchange_started_at_unix'] = int(time.time())
transaction_path.write_text(json.dumps(transaction, indent=2) + '\n', encoding='utf-8')
try:
    response = requests.post(endpoint, data=form,
        headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
        proxy='http://127.0.0.1:7897', impersonate='chrome', timeout=30, allow_redirects=False)
    payload_path = root / 'private' / f'{attempt}.token-response.json'
    with os.fdopen(os.open(payload_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
        f.write(response.content)
    try:
        payload = response.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    transaction['status'] = 'token_received_unvalidated' if response.status_code == 200 and payload.get('access_token') else 'exchange_rejected'
    transaction['exchange_http_status'] = response.status_code
    summary = {'status': response.status_code, 'content_type': response.headers.get('content-type'),
        'response_keys': list(payload.keys()), 'token_presence': {k: bool(payload.get(k)) for k in ['access_token', 'id_token', 'refresh_token']},
        'token_type': payload.get('token_type'), 'scope': payload.get('scope'), 'expires_in': payload.get('expires_in'),
        'transaction_status': transaction['status'], 'error': payload.get('error') if isinstance(payload.get('error'), str) else None,
        'id_token_verified': False, 'inference_attempted': False}
except Exception as exc:
    transaction['status'] = 'exchange_transport_failure_uncertain'
    summary = {'transaction_status': transaction['status'], 'exception_type': type(exc).__name__, 'automatic_retry': False}
transaction_path.write_text(json.dumps(transaction, indent=2) + '\n', encoding='utf-8')
(root / f'{attempt}.exchange-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False))
