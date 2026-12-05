"""Create a separate, local PKCE transaction matching the supplied Apple URL.

This only prepares authorization. It does not log in, grant consent, exchange
credentials, register OS protocol handlers, or make inference requests.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
from urllib.parse import urlencode

CLIENT_ID = 'app_M0w6toBhiL3u1tcDWuhPjp3n'
REDIRECT_URI = 'apple-chatgpt://authorize/callback'


def create_transaction():
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
    params = {
    'client_id': CLIENT_ID,
    'response_type': 'code',
    'redirect_uri': REDIRECT_URI,
    'scope': 'apple.v1.request openid offline_access',
    'state': state,
    'code_challenge': challenge,
    'code_challenge_method': 'S256',
    }
    attempt = f'{int(time.time())}-{secrets.token_hex(4)}'
    return {
    'attempt': attempt, 'created_at_unix': int(time.time()),
    'authorization_endpoint': 'https://auth.openai.com/oauth/authorize',
    'token_endpoint_from_discovery': 'https://auth.openai.com/api/accounts/oauth/token',
    'parameters': params, 'code_verifier': verifier,
    'authorization_url': 'https://auth.openai.com/oauth/authorize?' + urlencode(params),
    'status': 'prepared',
    }


def main():
    root = Path(__file__).resolve().parent
    private = root / 'private'
    private.mkdir(exist_ok=True)
    transaction = create_transaction()
    path = private / f"{transaction['attempt']}.json"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as output:
        json.dump(transaction, output, ensure_ascii=False, indent=2)
        output.write('\n')
    (root / 'authorization-url.txt').write_text(transaction['authorization_url'] + '\n', encoding='utf-8')
    print(json.dumps({'transaction_file': str(path), 'authorization_url': transaction['authorization_url'],
                     'pkce_verifier_saved_locally': True, 'original_xcode_transaction_reused': False}))


if __name__ == '__main__':
    main()
