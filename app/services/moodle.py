"""Server-side client for the SDU Moodle Mobile service."""

import asyncio
from dataclasses import dataclass
import os

from cryptography.fernet import Fernet
import httpx


SITE = 'https://moodle.sdu.edu.kz'
SERVICE = 'moodle_mobile_app'


class MoodleError(Exception):
    pass


class MoodleLoginRejected(MoodleError):
    pass


class MoodleTokenRejected(MoodleError):
    pass


class MoodleRateLimited(MoodleError):
    pass


class MoodlePermissionDenied(MoodleError):
    pass


@dataclass(frozen=True)
class MoodleAccount:
    user_id: int
    username: str
    course_count: int


def token_cipher():
    try:
        return Fernet(os.getenv('MOODLE_TOKEN_ENCRYPTION_KEY', '').encode('ascii'))
    except ValueError:
        return None


def http_client():
    return httpx.Client(base_url=SITE, timeout=httpx.Timeout(10, connect=3), trust_env=False, follow_redirects=False)


def async_http_client():
    return httpx.AsyncClient(base_url=SITE, timeout=httpx.Timeout(10, connect=3), trust_env=False, follow_redirects=False)


def _decode(path, response):
    try:
        if response.status_code == 429:
            raise MoodleRateLimited
        if response.status_code == 401:
            if path == '/login/token.php':
                raise MoodleLoginRejected
            raise MoodleTokenRejected
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise MoodleError from None
    if isinstance(data, dict) and any(key in data for key in ('error', 'exception', 'errorcode')):
        code = data.get('errorcode')
        if code == 'invalidlogin' and path == '/login/token.php':
            raise MoodleLoginRejected
        if code == 'invalidtoken' and path == '/webservice/rest/server.php':
            raise MoodleTokenRejected
        if code in ('nopermissions', 'accessexception', 'accessdenied', 'noviewdiscussionspermission'):
            raise MoodlePermissionDenied
        raise MoodleError
    return data


def _post(client, path, form):
    try:
        response = client.post(path, data=form, headers={'Accept': 'application/json'})
    except httpx.RequestError:
        raise MoodleError from None
    return _decode(path, response)


def issue_token(client, username, password):
    result = _post(client, '/login/token.php', {'username': username, 'password': password, 'service': SERVICE})
    token = result.get('token') if isinstance(result, dict) else None
    if not isinstance(token, str) or not token or len(token) > 512:
        raise MoodleError
    return token


def _rest_form(token, name, parameters):
    return {
        'wstoken': token, 'wsfunction': name, 'moodlewsrestformat': 'json', **parameters,
    }


def parse_identity(info):
    if not isinstance(info, dict):
        raise MoodleError
    user_id = info.get('userid')
    username = info.get('username')
    if type(user_id) is not int or not 0 < user_id <= 2**63 - 1 or not isinstance(username, str) or not 0 < len(username) <= 255:
        raise MoodleError
    return user_id, username


def read_account(client, token):
    path = '/webservice/rest/server.php'
    info = _post(client, path, _rest_form(token, 'core_webservice_get_site_info', {}))
    user_id, username = parse_identity(info)
    courses = _post(client, path, _rest_form(token, 'core_enrol_get_users_courses', {'userid': user_id}))
    if not isinstance(courses, list):
        raise MoodleError
    return MoodleAccount(user_id, username, len(courses))


class MoodleReader:
    """Read the authenticated student's data with one in-flight request per sync."""

    def __init__(self, client, token):
        self.client = client
        self.token = token
        self.next_request = 0

    async def read(self, name, **parameters):
        path = '/webservice/rest/server.php'
        clock = asyncio.get_running_loop()
        form = _rest_form(self.token, name, parameters)
        for attempt in range(2):
            await asyncio.sleep(max(0, self.next_request - clock.time()))
            self.next_request = clock.time() + 0.15
            try:
                response = await self.client.post(path, data=form, headers={'Accept': 'application/json'})
            except httpx.RequestError:
                if attempt:
                    raise MoodleError from None
                continue
            if response.status_code in (500, 502, 503, 504) and not attempt:
                continue
            return _decode(path, response)
