"""Client for the 104 企業大師 (104 HRM Pro) API.

Authentication is OAuth 2.0 client credentials against https://ha-api.104.com.tw/oauth/token
(see 104's "API 串接文件" v1, 2026-11-17). An API key ``ak_oat_<client_id>.<client_secret>``
splits into the OAuth credentials. The client secret and the access token are never logged
or put into error messages.
"""
import logging
import time

import requests

_logger = logging.getLogger(__name__)

BASE_URL = 'https://ha-api.104.com.tw'
TOKEN_PATH = '/oauth/token'
KEY_PREFIX = 'ak_oat_'
REFRESH_MARGIN = 60         # renew the token this many seconds before it expires
CALL_INTERVAL = 0.4         # 104 allows 3 calls per second per route
MAX_ATTEMPTS = 4            # for network errors, 429 and 503
MAX_WAIT = 30
PAGE_LIMIT = 500            # largest page 104 serves
# 104's web firewall answers 403 with an HTML page to the default "python-requests/x" agent
USER_AGENT = 'linkdot-hr-104/1.0 (Odoo)'

WORK_STATUS_ANY = -1


class Hr104ApiError(Exception):
    """A 104 call failed; the message is safe to show to an administrator."""


def parse_api_key(api_key):
    """Return ``(client_id, client_secret)`` from ``ak_oat_<client_id>.<client_secret>``."""
    key = (api_key or '').strip()
    if not key.startswith(KEY_PREFIX) or '.' not in key:
        raise Hr104ApiError("The 104 API key must look like ak_oat_<client id>.<client secret>.")
    client_id, client_secret = key[len(KEY_PREFIX):].split('.', 1)
    if not client_id or not client_secret:
        raise Hr104ApiError("The 104 API key must look like ak_oat_<client id>.<client secret>.")
    return client_id, client_secret


class Hr104Client:

    def __init__(self, api_key, base_url=BASE_URL, session=None, sleep=time.sleep):
        self.client_id, self._client_secret = parse_api_key(api_key)
        self.base_url = base_url.rstrip('/')
        self.session = session or requests.Session()
        self.session.headers['User-Agent'] = USER_AGENT
        self._sleep = sleep
        self._token = None
        self._token_expires = 0.0
        self._last_call = 0.0

    # ------------------------------------------------------------------ transport

    def _send(self, method, path, **kwargs):
        """Send one request, retrying network errors, 429 and 503."""
        url = self.base_url + path
        for attempt in range(MAX_ATTEMPTS):
            last = attempt == MAX_ATTEMPTS - 1
            try:
                response = self.session.request(method, url, timeout=30, **kwargs)
            except requests.RequestException as e:
                if last:
                    raise Hr104ApiError("Cannot reach 104 (%s): %s" % (path, type(e).__name__)) from None
                self._sleep(2 ** attempt)
                continue
            if response.status_code in (429, 503) and not last:
                try:
                    wait = int(response.headers.get('Retry-After') or 0)
                except ValueError:
                    wait = 0
                self._sleep(min(wait or 2 ** attempt, MAX_WAIT))
                continue
            return response

    @staticmethod
    def _describe(response, path):
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        reason = body.get('error') or body.get('reason') or body.get('code') or ''
        detail = body.get('error_description') or body.get('message') or ''
        request_id = response.headers.get('X-Request-ID')
        text = "104 answered HTTP %s on %s" % (response.status_code, path)
        if reason or detail:
            text += ": %s %s" % (reason, detail)
        if response.status_code == 403 and not body and 'html' in response.headers.get('Content-Type', ''):
            text += " — blocked by 104's web firewall (HTML page instead of an API answer)."
        elif response.status_code in (401, 403):
            text += (" — check that the API key is valid and that this server's public IP "
                     "is in the key's IP whitelist at 104.")
        if request_id:
            text += " (X-Request-ID %s)" % request_id
        return text.strip()

    def _access_token(self, force=False):
        if force or not self._token or time.monotonic() >= self._token_expires - REFRESH_MARGIN:
            response = self._send('POST', TOKEN_PATH, auth=(self.client_id, self._client_secret),
                                  data={'grant_type': 'client_credentials'})
            if response.status_code != 200:
                raise Hr104ApiError(self._describe(response, TOKEN_PATH))
            body = response.json()
            self._token = body['access_token']
            self._token_expires = time.monotonic() + int(body.get('expires_in') or 3600)
            _logger.info("104 HRM: got an access token for client %s, scope %s",
                         self.client_id, body.get('scope'))
        return self._token

    def call(self, method, path, params=None, json=None):
        """Call a 104 HRM API and return its ``data``. A 401 renews the token once."""
        for force in (False, True):
            wait = self._last_call + CALL_INTERVAL - time.monotonic()
            if wait > 0:
                self._sleep(wait)
            token = self._access_token(force)
            kwargs = {'headers': {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}}
            if params:
                kwargs['params'] = params
            if json is not None:
                kwargs['json'] = json
            response = self._send(method, path, **kwargs)
            self._last_call = time.monotonic()
            if response.status_code != 401:
                break
        if response.status_code != 200:
            raise Hr104ApiError(self._describe(response, path))
        try:
            body = response.json()
        except ValueError:
            raise Hr104ApiError("104 answered %s with something that is not JSON." % path) from None
        if body.get('code') != 200:
            raise Hr104ApiError("104 answered %s with code %s: %s"
                                % (path, body.get('code'), body.get('message') or ''))
        return body.get('data')

    def _grid(self, method, path, params=None, json=None):
        """Fetch every page of a ``/grid`` API."""
        rows, page = [], 1
        while True:
            if method == 'GET':
                data = self.call(method, path, params={**(params or {}), 'page': page, 'limit': PAGE_LIMIT})
            else:
                data = self.call(method, path, json={**(json or {}), 'page': page, 'limit': PAGE_LIMIT})
            data = data or {}
            batch = data.get('data') or []
            rows += batch
            if not batch or len(rows) >= (data.get('totalNumber') or 0):
                return rows
            page += 1

    # ------------------------------------------------------------------ APIs

    def companies(self):
        """12.1 公司資料."""
        return self._grid('GET', '/hrmpro/dp/api/f0100/grid')

    def org_chart(self):
        """12.2 組織圖資料: the root department, sub-departments in ``children``."""
        return self.call('POST', '/hrmpro/dp/api/f0101/chart')

    def employees(self, work_status=WORK_STATUS_ANY):
        """12.3 員工資料."""
        return self._grid('GET', '/hrmpro/dp/api/f0200/grid', params={'workStatus': work_status})

    def profiles(self, emp_ids):
        """12.4 員工完整檔案, keyed by 104 employee id."""
        result = {}
        ids = list(emp_ids)
        for start in range(0, len(ids), PAGE_LIMIT):
            chunk = ids[start:start + PAGE_LIMIT]
            for profile in self._grid('POST', '/hrmpro/dp/api/f0200/profile/grid', json={'empIds': chunk}):
                result[profile['empId']] = profile
        return result
