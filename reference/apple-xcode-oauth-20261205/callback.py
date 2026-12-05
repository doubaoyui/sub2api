"""Apple-specific counterpart of import_auth/oauth.rs callback + exchange_form.

Does not make requests or import Apple tokens as Codex credentials. Caller must
consume the transaction before exchanging, and independently verify ID tokens.
"""
import secrets
from urllib.parse import parse_qs, urlencode, urlsplit
from create_authorization import CLIENT_ID, REDIRECT_URI


def exchange_form(transaction, callback_url):
    if transaction.get('status') != 'prepared':
        raise ValueError('Transaction is no longer available')
    parameters = transaction['parameters']
    if parameters['client_id'] != CLIENT_ID or parameters['redirect_uri'] != REDIRECT_URI:
        raise ValueError('Unexpected authorization profile')
    callback = urlsplit(callback_url)
    expected = urlsplit(REDIRECT_URI)
    # Exact custom-scheme authority and path; no arbitrary localhost replacement.
    if (callback.scheme, callback.netloc, callback.path) != (expected.scheme, expected.netloc, expected.path) or callback.fragment:
        raise ValueError('Unexpected callback destination')
    query = parse_qs(callback.query, keep_blank_values=True)
    states = query.get('state', [])
    if len(states) != 1 or not secrets.compare_digest(states[0], parameters['state']):
        raise ValueError('State mismatch or duplicate state')
    if 'error' in query:
        raise ValueError('Authorization rejected')
    codes = query.get('code', [])
    if len(codes) != 1 or not codes[0]:
        raise ValueError('Missing or duplicate code')
    verifier = transaction['code_verifier']
    if not 43 <= len(verifier) <= 128 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~' for c in verifier):
        raise ValueError('Invalid PKCE verifier')
    return urlencode({
        'grant_type': 'authorization_code',
        'code': codes[0],
        'redirect_uri': REDIRECT_URI,
        'client_id': CLIENT_ID,
        'code_verifier': verifier,
    })
