"""Verify the ID token against official discovery/JWKS; never print tokens."""
import base64
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit
from curl_cffi import requests
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from create_authorization import CLIENT_ID


def decode(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def fetch_json(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname != 'auth.openai.com' or parsed.port not in (None, 443) or parsed.username or parsed.password:
        raise ValueError('Unexpected identity metadata destination')
    response = requests.get(url, proxy='http://127.0.0.1:7897', impersonate='chrome', timeout=30, allow_redirects=False)
    response.raise_for_status()
    return response.json()


root = Path(__file__).resolve().parent
attempt = sys.argv[1]
transaction_path = root / 'private' / f'{attempt}.json'
transaction = json.loads(transaction_path.read_text(encoding='utf-8'))
if transaction['status'] != 'token_received_unvalidated':
    raise SystemExit('Expected newly received, unvalidated tokens')
tokens = json.loads((root / 'private' / f'{attempt}.token-response.json').read_text(encoding='utf-8'))
header_part, claims_part, signature_part = tokens['id_token'].split('.')
header, claims = json.loads(decode(header_part)), json.loads(decode(claims_part))
discovery = fetch_json('https://auth.openai.com/.well-known/openid-configuration')
if discovery.get('issuer') != 'https://auth.openai.com':
    raise ValueError('Unexpected discovered issuer')
jwks = fetch_json(discovery['jwks_uri'])
keys = [k for k in jwks['keys'] if k.get('kid') == header.get('kid') and k.get('use', 'sig') == 'sig' and k.get('alg', header.get('alg')) == header.get('alg')]
if len(keys) != 1:
    raise ValueError('Expected one matching signing key')
key = keys[0]
message = f'{header_part}.{claims_part}'.encode('ascii')
signature = decode(signature_part)
if header.get('alg') == 'RS256' and key.get('kty') == 'RSA':
    public_key = rsa.RSAPublicNumbers(int.from_bytes(decode(key['e']), 'big'), int.from_bytes(decode(key['n']), 'big')).public_key()
    public_key.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
elif header.get('alg') == 'ES256' and key.get('kty') == 'EC' and key.get('crv') == 'P-256' and len(signature) == 64:
    public_key = ec.EllipticCurvePublicNumbers(int.from_bytes(decode(key['x']), 'big'), int.from_bytes(decode(key['y']), 'big'), ec.SECP256R1()).public_key()
    public_key.verify(encode_dss_signature(int.from_bytes(signature[:32], 'big'), int.from_bytes(signature[32:], 'big')), message, ec.ECDSA(hashes.SHA256()))
else:
    raise ValueError('Unsupported signing algorithm')
now = time.time()
audience = claims.get('aud', [])
audiences = [audience] if isinstance(audience, str) else audience
if claims.get('iss') != discovery['issuer'] or not isinstance(audiences, list) or CLIENT_ID not in audiences:
    raise ValueError('ID token issuer/audience mismatch')
if len(audiences) > 1 and claims.get('azp') != CLIENT_ID:
    raise ValueError('ID token authorized party mismatch')
if not isinstance(claims.get('exp'), (int, float)) or now >= claims['exp']:
    raise ValueError('ID token expired or missing expiry')
if claims.get('nbf', 0) > now + 60 or claims.get('iat', 0) > now + 60:
    raise ValueError('ID token not yet valid')
if not isinstance(claims.get('sub'), str) or not claims['sub']:
    raise ValueError('ID token has no subject')
if 'apple.v1.request' not in tokens.get('scope', '').split():
    raise ValueError('Apple permission missing')
at_hash = claims.get('at_hash')
if at_hash:
    import hashlib
    expected = base64.urlsafe_b64encode(hashlib.sha256(tokens['access_token'].encode('ascii')).digest()[:16]).decode().rstrip('=')
    if at_hash != expected:
        raise ValueError('Access token hash mismatch')
auth = claims.get('https://api.openai.com/auth')
if not isinstance(auth, dict):
    auth = {}
summary = {'id_token_signature_verified': True, 'issuer_verified': True, 'audience_verified': True,
    'expiry_verified': True, 'signing_algorithm': header['alg'], 'scope': tokens['scope'],
    'access_token_expires_in_seconds': tokens.get('expires_in'), 'nonce_requested': False,
    'at_hash_present_and_verified': bool(at_hash), 'id_token_claim_names': sorted(claims),
    'id_token_auth_claim_names': sorted(auth), 'plan_type': auth.get('chatgpt_plan_type'),
    'workspace_id_present': bool(auth.get('chatgpt_account_id')), 'inference_attempted': False}
transaction['status'] = 'tokens_id_verified'
transaction['id_token_verified_at_unix'] = int(now)
transaction_path.write_text(json.dumps(transaction, indent=2) + '\n', encoding='utf-8')
(root / f'{attempt}.verification-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False))
