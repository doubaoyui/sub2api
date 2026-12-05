import base64
import hashlib
import unittest
from urllib.parse import parse_qs, urlencode
from create_authorization import create_transaction, REDIRECT_URI, CLIENT_ID
from callback import exchange_form


class CallbackTests(unittest.TestCase):
    def setUp(self):
        self.tx = create_transaction()
        self.query = {'state': self.tx['parameters']['state'], 'code': 'fixture-code'}

    def url(self, base=REDIRECT_URI):
        return base + '?' + urlencode(self.query)

    def test_original_transaction_parameters_are_preserved(self):
        form = parse_qs(exchange_form(self.tx, self.url()))
        self.assertEqual(form['client_id'], [CLIENT_ID])
        self.assertEqual(form['redirect_uri'], [REDIRECT_URI])
        self.assertEqual(form['code_verifier'], [self.tx['code_verifier']])
        expected = base64.urlsafe_b64encode(hashlib.sha256(self.tx['code_verifier'].encode()).digest()).decode().rstrip('=')
        self.assertEqual(self.tx['parameters']['code_challenge'], expected)
        self.assertNotIn('codex_cli_simplified_flow', self.tx['parameters'])

    def test_transactions_are_independent(self):
        other = create_transaction()
        self.assertNotEqual(self.tx['parameters']['state'], other['parameters']['state'])
        self.assertNotEqual(self.tx['code_verifier'], other['code_verifier'])

    def test_bad_destination(self):
        for base in ['http://localhost:1455/auth/callback', 'https://authorize/callback', 'apple-chatgpt://authorize.evil/callback', 'apple-chatgpt://user@authorize/callback', 'apple-chatgpt://authorize:80/callback', 'apple-chatgpt://authorize/callback/']:
            with self.subTest(base=base), self.assertRaises(ValueError):
                exchange_form(self.tx, self.url(base))

    def test_bad_query_or_fragment(self):
        for suffix in ['&state=other', '&code=other', '&error=access_denied', '#fragment']:
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                exchange_form(self.tx, self.url() + suffix)
        for change in [{'state': 'wrong'}, {'code': ''}]:
            query = dict(self.query, **change)
            with self.assertRaises(ValueError):
                exchange_form(self.tx, REDIRECT_URI + '?' + urlencode(query))

    def test_consumed_or_failed_transactions_are_rejected(self):
        for status in ['exchanging', 'complete', 'failed_invalid_state_at_workspace']:
            self.tx['status'] = status
            with self.assertRaises(ValueError):
                exchange_form(self.tx, self.url())


if __name__ == '__main__':
    unittest.main()
