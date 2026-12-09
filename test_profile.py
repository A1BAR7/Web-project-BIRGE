from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import StudentProfile, User


def test_student_card_is_private_and_persists(sessions, alice, bob):
    headers, user_id = alice
    client = TestClient(app)
    path = '/api/profile'
    for response in (client.get(path), client.put(path, json={})):
        assert response.status_code == 401
        assert response.headers['cache-control'] == 'no-store'
    initial = client.get(path, headers=headers).json()
    assert initial['student_id'] == ''
    assert initial['outfit'] == {'hat': 2, 'clothes': 1, 'shoes': 1, 'acc': None}
    data = {
        'full_name': '  Алихан Смагулов  ', 'faculty': 'SITAM', 'major': 'Computer Science',
        'year': 3, 'phone': '+7 (707) 123-45-67', 'instagram': '@alikhan_sdu',
        'student_id': '0220104083', 'outfit': {'hat': 3, 'clothes': 2, 'shoes': 4, 'acc': None},
    }
    saved = client.put(path, headers=headers, json=data)
    assert saved.status_code == 200, saved.text
    data['full_name'] = data['full_name'].strip()
    assert saved.json() == data
    assert client.get(path, headers=headers).json() == data
    assert client.get(path, headers=bob[0]).json() == initial
    with sessions() as db:
        db.delete(db.get(User, user_id))
        db.commit()
        assert db.get(StudentProfile, user_id) is None


@pytest.mark.parametrize('payload', [
    {'user_id': 2}, {'student_id': '1e5'}, {'student_id': '1' * 21}, {'year': '3'},
    {'full_name': 'Разрыв\x00'}, {'instagram': 'https://example.org'}, {'faculty': 'Инженерия'},
    {'outfit': {'acc': 0}}, {'outfit': {'acc': 5}}, {'outfit': {'hat': True}}, {'outfit': {'hat': '4'}},
    {'outfit': {'base': 1}},
])
def test_student_profile_validates_updates(alice, payload):
    client = TestClient(app)
    response = client.put('/api/profile', headers=alice[0], json=payload)
    assert response.status_code == 422
    assert client.get('/api/profile', headers=alice[0]).json()['student_id'] == ''


def test_independent_card_and_outfit_saves_are_atomic(alice):
    headers = alice[0]
    start = Barrier(2)
    outfit = {'hat': None, 'clothes': 4, 'shoes': 2, 'acc': 1}

    def save(payload):
        client = TestClient(app)
        start.wait(timeout=10)
        return client.put('/api/profile', headers=headers, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(save, {'outfit': outfit})
        second = pool.submit(save, {'student_id': '123456', 'year': 2})
        for response in (first.result(), second.result()):
            assert response.status_code == 200, response.text
    profile = TestClient(app).get('/api/profile', headers=headers).json()
    assert profile['outfit'] == outfit
    assert profile['student_id'] == '123456'
    assert profile['year'] == 2


def test_legacy_headphones_clear_without_changing_other_profile_data(sessions, alice):
    headers, user_id = alice
    client = TestClient(app)
    original = {'hat': 1, 'clothes': 4, 'shoes': 2, 'acc': 4}
    response = client.put('/api/profile', headers=headers, json={'full_name': 'Әлихан', 'outfit': original})
    normalized = {**original, 'acc': None}
    assert response.json()['outfit'] == normalized
    with sessions() as db:
        db.get(StudentProfile, user_id).outfit = original
        db.commit()
    profile = client.get('/api/profile', headers=headers).json()
    assert profile['outfit'] == normalized
    assert profile['full_name'] == 'Әлихан'
