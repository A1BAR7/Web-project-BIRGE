from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from urllib.parse import parse_qs

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select

from app.main import app
from app.models import AcademicAnnouncement, AcademicAssignment, AcademicCourse, AcademicEvent, MoodleConnection, PushDelivery, PushSubscription, User
from app.routers import auth
from app.services import academic_jobs, browser_push, moodle, notifications
from app.services.academic_jobs import SyncResult
from scripts.process_academic_notifications import generate_due
from scripts.run_academic_jobs import sync_due


CLIENT = TestClient(app, base_url='https://testserver')
CREDENTIALS = {'username': 'student.sdu', 'password': 'synthetic-moodle-password'}
TOKEN = 'synthetic-moodle-token'


@pytest.fixture
def remote(monkeypatch):
    key = Fernet.generate_key()
    monkeypatch.setenv('MOODLE_TOKEN_ENCRYPTION_KEY', key.decode())
    monkeypatch.setattr(auth, 'login_attempts', {})
    state = {'mode': 'ok', 'courses': 1, 'username': 'student.sdu', 'calls': [], 'key': key}

    def reply(request):
        assert request.url.host == 'moodle.sdu.edu.kz'
        assert request.url.scheme == 'https' and not request.url.query
        assert request.method == 'POST'
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        state['calls'].append(request.url.path)
        if state['mode'] == 'offline':
            raise httpx.ReadTimeout('test timeout')
        if state['mode'] == 'rate_limited':
            return httpx.Response(429)
        if state['mode'] == 'redirect':
            return httpx.Response(307, headers={'Location': 'https://example.org/'})
        if request.url.path == '/login/token.php':
            assert form == {**CREDENTIALS, 'service': 'moodle_mobile_app'}
            if state['mode'] == 'bad_login':
                return httpx.Response(200, json={'errorcode': 'invalidlogin', 'error': CREDENTIALS['password']})
            return httpx.Response(200, json={'token': TOKEN})
        assert request.url.path == '/webservice/rest/server.php'
        assert form['wstoken'] == TOKEN and 'password' not in form
        if state['mode'] == 'revoked':
            return httpx.Response(200, json={'errorcode': 'invalidtoken', 'message': TOKEN})
        if form['wsfunction'] == 'core_webservice_get_site_info':
            return httpx.Response(200, json={
                'userid': state.get('moodle_user_id', 91), 'username': state['username'],
                'functions': [{'name': name} for name in state.get('handlers', {})],
            })
        if form['wsfunction'] in state.get('handlers', {}):
            return state['handlers'][form['wsfunction']](form)
        assert form['wsfunction'] == 'core_enrol_get_users_courses' and form['userid'] == str(state.get('moodle_user_id', 91))
        return httpx.Response(200, json=state.get('course_rows', [
            {'id': i + 1, 'fullname': f'Course {i + 1}', 'shortname': f'C{i + 1}'} for i in range(state['courses'])
        ]))

    monkeypatch.setattr(moodle, 'http_client', lambda: httpx.Client(
        base_url=moodle.SITE, transport=httpx.MockTransport(reply), follow_redirects=False,
    ))
    monkeypatch.setattr(moodle, 'async_http_client', lambda: httpx.AsyncClient(
        base_url=moodle.SITE, transport=httpx.MockTransport(reply), follow_redirects=False,
    ))
    return state


def test_connect_sync_and_disconnect_only_own_account(remote, alice, bob, sessions):
    owner, user_id = alice
    other, _ = bob
    assert CLIENT.get('/moodle/status').status_code == 401
    assert CLIENT.get('/moodle/status', headers=owner).json()['status'] == 'disconnected'
    response = CLIENT.post('/moodle/connect', headers=owner, json=CREDENTIALS)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert response.json()['status'] == 'connected' and response.json()['moodle_username'] == 'student.sdu'
    assert TOKEN not in response.text and CREDENTIALS['password'] not in response.text
    original_sync = response.json()['last_synced_at']
    assert original_sync.endswith('Z')
    with sessions() as session:
        record = session.get(MoodleConnection, user_id)
        assert record.course_count == 1 and record.encrypted_token != TOKEN
        assert Fernet(remote['key']).decrypt(record.encrypted_token.encode()).decode() == TOKEN
    assert CLIENT.get('/moodle/status', headers=other).json()['status'] == 'disconnected'
    assert CLIENT.post('/moodle/sync', headers=other).status_code == 409
    assert CLIENT.delete('/moodle/disconnect', headers=other).status_code == 204
    assert CLIENT.post('/moodle/connect', headers=owner, json=CREDENTIALS).status_code == 409
    remote.update(courses=3, username='updated.sdu')
    sync = CLIENT.post('/moodle/sync', headers=owner).json()
    assert sync['moodle_username'] == 'updated.sdu' and sync['last_synced_at'] >= original_sync
    with sessions() as session:
        assert session.get(MoodleConnection, user_id).course_count == 3
    assert CLIENT.delete('/moodle/disconnect', headers=owner).status_code == 204
    with sessions() as session:
        assert session.get(MoodleConnection, user_id) is None


def test_moodle_errors_preserve_session_and_do_not_expose_input(remote, alice, monkeypatch):
    headers, _ = alice
    bad = CLIENT.post('/moodle/connect', headers=headers, json={'password': CREDENTIALS['password']})
    assert bad.status_code == 422 and CREDENTIALS['password'] not in bad.text
    insecure = TestClient(app).post('/moodle/connect', headers=headers, json=CREDENTIALS)
    assert insecure.status_code == 400 and not remote['calls']
    remote['mode'] = 'bad_login'
    failure = CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS)
    assert failure.status_code == 422 and CREDENTIALS['password'] not in failure.text
    assert CLIENT.get('/auth/me', headers=headers).status_code == 200
    remote['mode'] = 'redirect'
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 502
    remote['mode'] = 'ok'
    with monkeypatch.context() as env:
        env.setenv('MOODLE_TOKEN_ENCRYPTION_KEY', 'invalid-key')
        assert CLIENT.get('/moodle/status', headers=headers).json()['configured'] is False
        assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 503
    original = CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).json()
    with monkeypatch.context() as env:
        env.setenv('MOODLE_TOKEN_ENCRYPTION_KEY', Fernet.generate_key().decode())
        assert CLIENT.post('/moodle/sync', headers=headers).status_code == 503
        assert CLIENT.get('/moodle/status', headers=headers).json() == original
    remote['mode'] = 'offline'
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 502
    assert CLIENT.get('/moodle/status', headers=headers).json() == original
    remote['mode'] = 'revoked'
    revoked = CLIENT.post('/moodle/sync', headers=headers)
    assert revoked.json()['status'] == 'reconnect_required' and TOKEN not in revoked.text
    assert revoked.json()['last_synced_at'] == original['last_synced_at']
    assert CLIENT.get('/auth/me', headers=headers).status_code == 200
    remote['mode'] = 'ok'
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).json()['status'] == 'connected'


@pytest.fixture
def academics(remote):
    due = int((datetime.now(timezone.utc) + timedelta(days=10)).timestamp())
    data = {
        'due': due, 'status': 'submitted', 'warnings': [], 'assignments': True,
        'server_error': False, 'calendar_attempts': 0, 'submission_denied': False,
    }
    remote['course_rows'] = [
        {'id': 9, 'fullname': 'Introduction to Music', 'shortname': 'MUS101', 'visible': 1},
        {'id': 17, 'fullname': 'Other course', 'shortname': 'GEN101', 'visible': 1},
        {'id': 21, 'fullname': 'Hidden', 'visible': 0},
    ]

    def assignments(form):
        assert form['courseids[0]'] == '9'
        entries = [{'id': 3, 'cmid': 303, 'name': 'Assignment A', 'duedate': data['due'],
                    'intro': '<p>Write a report</p><script>ignored()</script>'}]
        return httpx.Response(200, json={'courses': [{'id': 9, 'assignments': entries if data['assignments'] else []}],
                                         'warnings': data['warnings']})

    def submission(form):
        assert form['assignid'] == '3' and 'userid' not in form
        if data['submission_denied']:
            return httpx.Response(200, json={'errorcode': 'nopermissions'})
        return httpx.Response(200, json={'lastattempt': {
            'submission': {'status': data['status']}, 'extensionduedate': data['due'] + 600,
        }, 'feedback': {'grade': 'must not be stored'}})

    def calendar(form):
        if remote['course_rows']:
            assert form['events[courseids][0]'] == '9'
        else:
            assert 'events[courseids][0]' not in form
        data['calendar_attempts'] += 1
        if data['server_error']:
            return httpx.Response(503)
        return httpx.Response(200, json={'events': [
            {'id': 1, 'courseid': 9, 'name': 'Report deadline', 'modulename': 'assign', 'instance': 3,
             'eventtype': 'due', 'timestart': data['due']},
            {'id': 2, 'courseid': 9, 'name': 'Seminar', 'eventtype': 'course', 'timestart': due, 'timeduration': 3600},
            {'id': 3, 'courseid': 0, 'name': 'Personal event', 'eventtype': 'user', 'userid': 91, 'timestart': due},
            {'id': 4, 'courseid': 0, 'name': 'Private to someone else', 'eventtype': 'user', 'userid': 92, 'timestart': due},
            {'id': 5, 'courseid': 21, 'name': 'Hidden course event', 'eventtype': 'course', 'timestart': due},
        ]})

    def respond(payload):
        return lambda _: httpx.Response(200, json=payload)

    remote['handlers'] = {
        'mod_assign_get_assignments': assignments,
        'mod_assign_get_submission_status': submission,
        'core_calendar_get_calendar_events': calendar,
        'mod_quiz_get_quizzes_by_courses': respond({'quizzes': [
            {'id': 2, 'course': 9, 'coursemodule': 402, 'name': 'Quiz', 'timeclose': due}
        ]}),
        'mod_forum_get_forums_by_courses': respond([
            {'id': 50, 'course': 9, 'type': 'news'},
            {'id': 51, 'course': 17, 'type': 'general'},
        ]),
        'mod_forum_get_forum_discussions': respond({'discussions': [
            {'id': 109, 'discussion': 7, 'subject': 'Notice', 'message': '<p>Room changed</p>',
             'created': due - 600, 'userfullname': 'Course staff'},
        ]}),
    }
    return data


def test_academic_snapshot_is_idempotent_and_separated_by_owner(remote, academics, alice, bob, sessions):
    for headers, _ in (alice, bob):
        assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
        assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    headers, owner = alice
    _, other = bob
    with sessions() as db:
        assert len(list(db.scalars(select(AcademicCourse)))) == 4
        assert len(list(db.scalars(select(AcademicAssignment)))) == 2
        assignment = db.get(AcademicAssignment, (owner, 3))
        assert assignment.submission_status == 'submitted' and assignment.description == 'Write a report'
        stored_due = assignment.due_at if assignment.due_at.tzinfo else assignment.due_at.replace(tzinfo=timezone.utc)
        assert stored_due.timestamp() == academics['due'] + 600
        assert db.get(AcademicEvent, (owner, 'calendar', 1)) is None
        assert db.get(AcademicEvent, (owner, 'calendar', 4)) is None
        assert db.get(AcademicEvent, (owner, 'calendar', 5)) is None
        assert db.get(AcademicEvent, (owner, 'calendar', 2)).title == 'Seminar'
        assert db.get(AcademicEvent, (owner, 'quiz', 2)).url.endswith('/mod/quiz/view.php?id=402')
        assert db.get(AcademicAnnouncement, (owner, 7)).content == 'Room changed'
        assert db.get(AcademicAnnouncement, (owner, 7)).url.endswith('discuss.php?d=7')

    academics.update(due=academics['due'] + 3600, submission_denied=True)
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    with sessions() as db:
        updated = db.get(AcademicAssignment, (owner, 3))
        older = db.get(AcademicAssignment, (other, 3))
        assert updated.due_at > older.due_at
        assert updated.submission_status == 'unknown' and older.submission_status == 'submitted'
        assert len(list(db.scalars(select(AcademicAssignment)))) == 2
    assert CLIENT.delete('/moodle/disconnect', headers=headers).status_code == 204
    with sessions() as db:
        for model in (AcademicCourse, AcademicAssignment, AcademicAnnouncement, AcademicEvent):
            assert not list(db.scalars(select(model).where(model.user_id == owner)))
            assert list(db.scalars(select(model).where(model.user_id == other)))


def test_sync_failure_keeps_previous_data_and_only_complete_results_prune(remote, academics, alice, sessions):
    headers, owner = alice
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    original = CLIENT.post('/moodle/sync', headers=headers).json()
    academics.update(assignments=False, server_error=True, calendar_attempts=0)
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 502
    assert academics['calendar_attempts'] == 2
    assert CLIENT.get('/moodle/status', headers=headers).json() == original
    with sessions() as db:
        assert db.get(AcademicAssignment, (owner, 3)) is not None
    academics.update(server_error=False, warnings=[{'warningcode': 'partial'}])
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    with sessions() as db:
        assert db.get(AcademicAssignment, (owner, 3)) is not None
    academics['warnings'] = []
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    with sessions() as db:
        assert db.get(AcademicAssignment, (owner, 3)) is None
        assert db.get(AcademicAnnouncement, (owner, 7)) is not None
    remote['course_rows'] = []
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    with sessions() as db:
        assert db.get(AcademicCourse, (owner, 9)) is None
        assert db.get(AcademicAnnouncement, (owner, 7)) is None


def test_reconnecting_a_different_moodle_account_purges_old_academic_data(remote, academics, alice, sessions):
    headers, owner = alice
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    remote['mode'] = 'revoked'
    assert CLIENT.post('/moodle/sync', headers=headers).json()['status'] == 'reconnect_required'
    with sessions() as db:
        assert db.get(AcademicCourse, (owner, 9)) is not None
    remote.update(mode='ok', moodle_user_id=90)
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    with sessions() as db:
        assert db.get(MoodleConnection, owner).moodle_user_id == 90
        assert not list(db.scalars(select(AcademicEvent).where(AcademicEvent.user_id == owner)))
        assert db.get(AcademicCourse, (owner, 9)) is None


def test_disconnect_during_sync_does_not_restore_academic_rows(remote, academics, alice, sessions):
    headers, owner = alice
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    calendar = remote['handlers']['core_calendar_get_calendar_events']

    def disconnect_then_reply(form):
        with sessions.begin() as db:
            db.delete(db.get(MoodleConnection, owner))
        return calendar(form)

    remote['handlers']['core_calendar_get_calendar_events'] = disconnect_then_reply
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 409
    assert CLIENT.get('/moodle/status', headers=headers).json()['status'] == 'disconnected'
    with sessions() as db:
        assert db.get(AcademicCourse, (owner, 9)) is None
        assert db.get(AcademicAnnouncement, (owner, 7)) is None


def test_academic_overview_and_announcement_reads_are_private(remote, academics, alice, bob):
    headers, _ = alice
    other, _ = bob
    assert CLIENT.get('/academic/overview').status_code == 401
    empty = CLIENT.get('/academic/overview', headers=other).json()
    assert empty == {
        'status': 'disconnected', 'last_synced_at': None, 'courses': [], 'assignments': [],
        'events': [], 'announcements': [],
    }
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert CLIENT.get('/academic/overview', headers=headers).json()['last_synced_at'] is None
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    response = CLIENT.get('/academic/overview', headers=headers)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    snapshot = response.json()
    assert snapshot['last_synced_at'].endswith('Z')
    assert snapshot['assignments'][0]['moodle_assignment_id'] == '3'
    assert snapshot['assignments'][0]['submission_status'] == 'submitted'
    assert snapshot['announcements'][0]['read_at'] is None
    assert TOKEN not in response.text and 'ignored()' not in response.text
    assert CLIENT.get('/academic/overview', headers=other).json() == empty
    read = '/academic/announcements/7/read'
    assert CLIENT.put(read, headers=other).status_code == 404
    assert CLIENT.put(read, headers=headers).status_code == 204
    assert CLIENT.put(read, headers=headers).status_code == 204
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    marked = CLIENT.get('/academic/overview', headers=headers).json()
    assert marked['announcements'][0]['read_at'].endswith('Z')
    remote['mode'] = 'revoked'
    assert CLIENT.post('/moodle/sync', headers=headers).json()['status'] == 'reconnect_required'
    retained = CLIENT.get('/academic/overview', headers=headers).json()
    assert retained['status'] == 'reconnect_required' and retained['courses'] == marked['courses']


def test_academic_migration_preserves_an_existing_snapshot(remote, academics, alice, database_engine):
    headers, _ = alice
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    original = CLIENT.get('/academic/overview', headers=headers).json()
    config = Config(str(Path(__file__).with_name('alembic.ini')))
    with database_engine.begin() as connection:
        config.attributes['connection'] = connection
        command.downgrade(config, '0007')
        command.upgrade(config, 'head')
    assert CLIENT.get('/academic/overview', headers=headers).json() == original


def test_notices_follow_moodle_changes_and_reminders_without_duplicates(remote, academics, alice, bob, monkeypatch):
    headers, _ = alice
    other, _ = bob
    assert CLIENT.get('/notifications').status_code == 401
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    assert CLIENT.get('/notifications', headers=headers).json()['items'] == []
    assert CLIENT.get('/notifications/preferences', headers=headers).json()['reminder_minutes'] == [1440, 180, 60]
    custom = CLIENT.patch('/notifications/preferences', headers=headers, json={'reminder_minutes': [120, 120, 30]})
    assert custom.json()['reminder_minutes'] == [120, 30]
    assert CLIENT.patch('/notifications/preferences', headers=headers, json={'reminder_minutes': [0]}).status_code == 422

    now = datetime.now(timezone.utc)
    due = int((now + timedelta(minutes=100)).timestamp())
    opening = int((now + timedelta(minutes=15)).timestamp())
    academics['due'] = due
    handlers = remote['handlers']
    base_assignments = handlers['mod_assign_get_assignments']
    base_status = handlers['mod_assign_get_submission_status']

    def updated_assignments(form):
        data = base_assignments(form).json()
        data['courses'][0]['assignments'].append({'id': 4, 'cmid': 304, 'name': 'New assignment', 'duedate': due})
        return httpx.Response(200, json=data)

    def updated_status(form):
        if form['assignid'] == '4':
            return httpx.Response(200, json={'lastattempt': {'submission': {'status': 'draft'}}})
        return base_status(form)

    handlers['mod_assign_get_assignments'] = updated_assignments
    handlers['mod_assign_get_submission_status'] = updated_status
    handlers['mod_quiz_get_quizzes_by_courses'] = lambda _: httpx.Response(200, json={'quizzes': [
        {'id': 6, 'course': 9, 'coursemodule': 406, 'name': 'Scheduled quiz', 'timeopen': opening, 'timeclose': 0},
        {'id': 8, 'course': 9, 'coursemodule': 408, 'name': 'Available quiz', 'timeopen': 0, 'timeclose': 0},
    ]})
    handlers['mod_forum_get_forum_discussions'] = lambda _: httpx.Response(200, json={'discussions': [
        {'discussion': 8, 'subject': 'New announcement', 'message': 'Notice', 'created': int(now.timestamp())}
    ]})
    for _ in range(2):
        assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    items = CLIENT.get('/notifications', headers=headers).json()['items']
    assert sorted(item['notification_type'] for item in items) == [
        'announcement_published', 'assignment_published', 'deadline_changed', 'deadline_reminder', 'quiz_available',
    ]
    assert {item['activity_key'] for item in items if item['notification_type'] == 'deadline_reminder'} == {'a-4'}
    assert not any(item['activity_key'] == 'quiz-6' for item in items)
    assert CLIENT.get('/notifications/unread-count', headers=headers).json() == {'count': 5}
    first = CLIENT.get('/notifications?limit=1', headers=headers).json()
    item_id = first['items'][0]['id']
    assert CLIENT.get(f'/notifications?limit=1&before={first["next_before"]}', headers=headers).json()['items'][0]['id'] != item_id
    assert CLIENT.patch(f'/notifications/{item_id}/read', headers=other).status_code == 404
    assert CLIENT.get('/notifications', headers=other).json()['items'] == []
    assert CLIENT.patch(f'/notifications/{item_id}/read', headers=headers).status_code == 204
    assert CLIENT.get('/notifications/unread-count', headers=headers).json() == {'count': 4}
    assert CLIENT.patch('/notifications/read-all', headers=headers).status_code == 204
    assert CLIENT.get('/notifications/unread-count', headers=headers).json() == {'count': 0}
    monkeypatch.setattr(notifications, 'now_utc', lambda: now + timedelta(minutes=20))
    for _ in range(2):
        assert CLIENT.post('/notifications/refresh', headers=headers).status_code == 204
    items = CLIENT.get('/notifications', headers=headers).json()['items']
    assert [item['activity_key'] for item in items if not item['is_read']] == ['quiz-6']


def _push_data():
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    encode = lambda raw: urlsafe_b64encode(raw).decode().rstrip('=')
    return encode(key.private_numbers().private_value.to_bytes(32, 'big')), {
        'endpoint': 'https://fcm.googleapis.com/fcm/send/test-only-endpoint',
        'keys': {'p256dh': encode(point), 'auth': encode(b'1234567890abcdef')},
    }


def test_push_subscription_does_not_enable_other_accounts_and_logout_removes_its_device(alice, bob, sessions, monkeypatch):
    private_key, body = _push_data()
    monkeypatch.setenv('BIRGE_VAPID_PRIVATE_KEY', private_key)
    monkeypatch.setenv('BIRGE_VAPID_SUBJECT', 'mailto:dev@example.org')
    headers, owner = alice
    other, _ = bob
    assert CLIENT.get('/notifications/preferences', headers=headers).json()['vapid_public_key']
    for address in ('http://fcm.googleapis.com/fcm/send/1', 'https://127.0.0.1/private',
                    'https://attacker.invalid/fcm/send/1', 'https://fcm.googleapis.com:8080/fcm/send/1'):
        rejected = CLIENT.post('/notifications/push/subscribe', headers=headers, json={**body, 'endpoint': address})
        assert rejected.status_code == 422 and address not in rejected.text
    first = CLIENT.post('/notifications/push/subscribe', headers=headers, json=body)
    assert first.status_code == 200 and first.json() == CLIENT.post(
        '/notifications/push/subscribe', headers=headers, json=body
    ).json()
    assert CLIENT.post('/notifications/push/subscribe', headers=other, json=body).status_code == 409
    device = first.json()
    assert CLIENT.request('DELETE', '/notifications/push/subscription', headers=other, json=device).status_code == 204
    with sessions() as db:
        assert db.get(PushSubscription, device['id']).user_id == owner
    assert CLIENT.post('/auth/logout', headers={**headers, 'X-BIRGE-Push-Device': device['id']}).status_code == 204
    with sessions() as db:
        assert db.get(PushSubscription, device['id']) is None


@pytest.mark.parametrize('contact', ['mailto:dev@example.org', 'https://example.org/birge'])
def test_real_webpush_encoding_without_outbound_network(monkeypatch, contact):
    import jwt
    import requests

    private_key, body = _push_data()
    monkeypatch.setenv('BIRGE_VAPID_PRIVATE_KEY', private_key)
    monkeypatch.setenv('BIRGE_VAPID_SUBJECT', contact)
    device = PushSubscription(endpoint=body['endpoint'], **body['keys'])

    def transport(session, method, url, **options):
        assert method == 'POST' and url == body['endpoint']
        assert options['allow_redirects'] is False and session.trust_env is False
        headers = {key.lower(): value for key, value in options['headers'].items()}
        assert headers['content-encoding'] == 'aes128gcm' and headers['topic']
        jwt_token = headers['authorization'].split('t=', 1)[1].split(',', 1)[0]
        assert jwt.decode(jwt_token, options={'verify_signature': False})['sub'] == contact
        assert 'BIRGE' not in str(options['data'])
        response = requests.Response()
        response.status_code = 201
        return response

    monkeypatch.setattr(requests.Session, 'request', transport)
    assert browser_push.send(device, 11, browser_push.settings()) == 'sent'


def test_push_queue_skips_already_submitted_reminders_and_never_resends_successes(remote, academics, alice, sessions, monkeypatch):
    private_key, body = _push_data()
    monkeypatch.setenv('BIRGE_VAPID_PRIVATE_KEY', private_key)
    monkeypatch.setenv('BIRGE_VAPID_SUBJECT', 'mailto:dev@example.org')
    headers, owner = alice
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    assert CLIENT.post('/notifications/push/subscribe', headers=headers, json=body).status_code == 200
    with sessions.begin() as db:
        assignment = db.get(AcademicAssignment, (owner, 3))
        assignment.due_at = datetime.now(timezone.utc) + timedelta(minutes=50)
        assignment.submission_status = 'not_submitted'
        notifications.refresh_due(db, owner)
    with sessions.begin() as db:
        db.get(AcademicAssignment, (owner, 3)).submission_status = 'submitted'
    sent = []
    monkeypatch.setattr(browser_push, 'send', lambda _, notice, config: sent.append(notice) or 'sent')
    with sessions() as db:
        bind = db.get_bind()
    assert browser_push.dispatch(bind, owner) == 0 and sent == []
    with sessions.begin() as db:
        old = db.scalar(select(PushDelivery))
        assert old.completed
        assignment = db.get(AcademicAssignment, (owner, 3))
        assignment.due_at = datetime.now(timezone.utc) + timedelta(minutes=40)
        assignment.submission_status = 'not_submitted'
        notifications.refresh_due(db, owner)
    assert browser_push.dispatch(bind, owner) == 1
    assert browser_push.dispatch(bind, owner) == 0 and len(sent) == 1


def test_scheduled_sync_persists_cadence_backoff_and_previous_snapshot(remote, academics, alice, sessions, monkeypatch):
    headers, owner = alice
    clock = [datetime(2026, 12, 8, 12, tzinfo=timezone.utc)]
    monkeypatch.setattr(academic_jobs, 'now_utc', lambda: clock[0])
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert sync_due(sessions) == {SyncResult.SYNCED: 1}
    first = clock[0]
    with sessions() as db:
        link = db.get(MoodleConnection, owner)
        assert notifications.as_utc(link.academic_synced_at) == first
        assert notifications.as_utc(link.next_academic_sync_at) == first + timedelta(minutes=30)
        assert link.sync_lease_id is None
    calls = len(remote['calls'])
    clock[0] += timedelta(minutes=29, seconds=59)
    assert not sync_due(sessions) and len(remote['calls']) == calls
    clock[0] += timedelta(seconds=1)
    remote['mode'] = 'offline'
    assert sync_due(sessions) == {SyncResult.FAILED: 1}
    with sessions() as db:
        link = db.get(MoodleConnection, owner)
        assert notifications.as_utc(link.academic_synced_at) == first
        assert notifications.as_utc(link.next_academic_sync_at) == clock[0] + timedelta(minutes=5)
        assert db.get(AcademicCourse, (owner, 9)) is not None
    clock[0] += timedelta(minutes=5)
    remote['mode'] = 'rate_limited'
    assert sync_due(sessions) == {SyncResult.RATE_LIMITED: 1}
    clock[0] += timedelta(minutes=5)
    remote['mode'] = 'ok'
    assert not sync_due(sessions)
    clock[0] += timedelta(minutes=25)
    assert sync_due(sessions) == {SyncResult.SYNCED: 1}
    # A manual refresh uses the same job and resets the normal interval.
    clock[0] += timedelta(minutes=1)
    assert CLIENT.post('/moodle/sync', headers=headers).status_code == 200
    with sessions() as db:
        assert notifications.as_utc(db.get(MoodleConnection, owner).next_academic_sync_at) == clock[0] + timedelta(minutes=30)


def test_manual_and_scheduled_sync_share_a_lease_and_expired_worker_cannot_overwrite(remote, academics, alice, sessions, monkeypatch):
    headers, owner = alice
    clock = [datetime(2026, 12, 8, 12, tzinfo=timezone.utc)]
    monkeypatch.setattr(academic_jobs, 'now_utc', lambda: clock[0])
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    entered, release = Event(), Event()
    calendar = remote['handlers']['core_calendar_get_calendar_events']

    def hold_first(form):
        if not entered.is_set():
            entered.set()
            assert release.wait(15)
        return calendar(form)

    remote['handlers']['core_calendar_get_calendar_events'] = hold_first
    with ThreadPoolExecutor(max_workers=1) as thread:
        old = thread.submit(sync_due, sessions)
        try:
            assert entered.wait(10)
            collision = CLIENT.post('/moodle/sync', headers=headers)
            assert collision.status_code == 409 and 'already running' in collision.json()['detail']
            assert not sync_due(sessions)
            clock[0] += academic_jobs.LEASE_INTERVAL + timedelta(seconds=1)
            remote['username'] = 'new.worker.sdu'
            assert sync_due(sessions) == {SyncResult.SYNCED: 1}
        finally:
            release.set()
        assert old.result(timeout=10) == {SyncResult.CHANGED: 1}
    with sessions() as db:
        link = db.get(MoodleConnection, owner)
        assert link.moodle_username == 'new.worker.sdu' and link.sync_lease_id is None
        assert notifications.as_utc(link.academic_synced_at) == clock[0]


def test_scheduler_skips_inactive_accounts_and_reminder_generator_skips_their_snapshots(remote, academics, alice, sessions):
    headers, owner = alice
    assert CLIENT.post('/moodle/connect', headers=headers, json=CREDENTIALS).status_code == 200
    assert sync_due(sessions) == {SyncResult.SYNCED: 1}
    with sessions.begin() as db:
        db.get(User, owner).is_active = False
        link = db.get(MoodleConnection, owner)
        link.next_academic_sync_at = None
        assignment = db.get(AcademicAssignment, (owner, 3))
        assignment.due_at = datetime.now(timezone.utc) + timedelta(minutes=40)
        assignment.submission_status = 'not_submitted'
    assert not sync_due(sessions)
    assert generate_due(sessions) == 0
    with sessions.begin() as db:
        db.get(User, owner).is_active = True
    assert generate_due(sessions) == 1
    assert CLIENT.get('/notifications/unread-count', headers=headers).json() == {'count': 1}
