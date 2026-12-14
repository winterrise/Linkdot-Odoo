from odoo.tests import BaseCase, tagged

from ..tools.hr104_api import Hr104ApiError, Hr104Client, parse_api_key

SECRET = 'S' * 43


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def json(self):
        if self._body is None:
            raise ValueError
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.headers = {}

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)


def token(value='at_1', expires=3600):
    return FakeResponse(200, {'access_token': value, 'token_type': 'Bearer', 'expires_in': expires})


def ok(data):
    return FakeResponse(200, {'code': 200, 'message': 'OK', 'data': data})


@tagged('post_install', '-at_install')
class TestHr104Api(BaseCase):

    def client(self, responses):
        session = FakeSession(responses)
        return Hr104Client('ak_oat_cid.' + SECRET, session=session, sleep=lambda s: None), session

    def test_own_user_agent(self):
        # 104's firewall blocks the default python-requests agent
        client, session = self.client([])
        self.assertFalse(session.headers['User-Agent'].startswith('python-requests'))

    def test_parse_key(self):
        self.assertEqual(parse_api_key(' ak_oat_abc.def.ghi '), ('abc', 'def.ghi'))
        for bad in ('', 'abc.def', 'ak_oat_abc', 'ak_oat_.x', 'ak_oat_x.'):
            with self.assertRaises(Hr104ApiError):
                parse_api_key(bad)

    def test_token_reused_and_paging(self):
        client, session = self.client([
            token(),
            ok({'totalNumber': 3, 'data': [{'id': 1}, {'id': 2}]}),
            ok({'totalNumber': 3, 'data': [{'id': 3}]}),
        ])
        self.assertEqual([r['id'] for r in client.employees()], [1, 2, 3])
        method, url, kwargs = session.calls[0]
        self.assertTrue(url.endswith('/oauth/token'))
        self.assertEqual(kwargs['auth'], ('cid', SECRET))
        self.assertEqual(session.calls[1][2]['headers']['Authorization'], 'Bearer at_1')
        self.assertEqual(session.calls[2][2]['params'], {'workStatus': -1, 'page': 2, 'limit': 500})
        self.assertEqual(len(session.calls), 3)  # one token for both pages

    def test_401_renews_token_once(self):
        client, session = self.client([
            token('at_1'), FakeResponse(401, {'reason': 'invalid_token'}),
            token('at_2'), ok({'id': 1, 'children': []}),
        ])
        self.assertEqual(client.org_chart()['id'], 1)
        self.assertEqual(session.calls[3][2]['headers']['Authorization'], 'Bearer at_2')

    def test_429_is_retried(self):
        client, session = self.client([
            token(), FakeResponse(429, {'reason': 'rate_limited'}, {'Retry-After': '1'}),
            ok({'totalNumber': 0, 'data': []}),
        ])
        self.assertEqual(client.companies(), [])

    def test_errors_do_not_leak_secrets(self):
        client, session = self.client([
            FakeResponse(401, {'error': 'invalid_client', 'error_description': 'Client authentication failed.'},
                         {'X-Request-ID': 'req-1'}),
        ])
        with self.assertRaises(Hr104ApiError) as cm:
            client.companies()
        text = str(cm.exception)
        self.assertIn('invalid_client', text)
        self.assertIn('req-1', text)
        self.assertNotIn(SECRET, text)

    def test_scope_not_granted(self):
        client, session = self.client([
            token(), FakeResponse(403, {'reason': 'scope_not_granted', 'message': 'no'}),
        ])
        with self.assertRaises(Hr104ApiError) as cm:
            client.org_chart()
        self.assertIn('scope_not_granted', str(cm.exception))

    def test_profiles_keyed_by_emp_id(self):
        client, session = self.client([
            token(), ok({'totalNumber': 2, 'data': [{'empId': 7}, {'empId': 9}]}),
        ])
        self.assertEqual(set(client.profiles([7, 9])), {7, 9})
        self.assertEqual(session.calls[1][2]['json'], {'empIds': [7, 9], 'page': 1, 'limit': 500})
