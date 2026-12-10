from datetime import datetime, timedelta, timezone
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import app
from app.models import AcademicAssignment, AcademicCourse, MoodleConnection
from app.routers import chat
from app.services import student_chat
from app.services.gemini import Gemini, VECTOR_SIZE
from app.services.sdu_knowledge import load_index
from scripts.index_sdu import Page, chunks, parse_life, parse_university, write_index


VECTOR = [1, *[0] * (VECTOR_SIZE - 1)]
URL = 'https://sdu.edu.kz/ru/admission/'
FACT = 'Университет принимает заявки на своём сайте.'


@pytest.fixture(autouse=True)
def local_chat_settings(monkeypatch, tmp_path):
    monkeypatch.setenv('SDU_KNOWLEDGE_PATH', str(tmp_path / 'public.sqlite3'))
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    chat.attempts.clear()
    student_chat.public_query_vector.cache_clear()


class IndexGemini:
    def embed(self, documents):
        return [VECTOR for _ in documents]


def add_snapshot(sessions, owner, label):
    now = datetime.now(timezone.utc)
    with sessions.begin() as db:
        db.add(MoodleConnection(user_id=owner, moodle_user_id=owner, moodle_username='local',
                                encrypted_token='secret-moodle-test-fixture', course_count=1,
                                academic_synced_at=now, last_synced_at=now))
        db.flush()
        db.add(AcademicCourse(user_id=owner, moodle_course_id=7, name=label,
                              short_name='Course', url='https://moodle.sdu.edu.kz/course/view.php?id=7', updated_at=now))
        db.flush()
        db.add(AcademicAssignment(user_id=owner, moodle_course_id=7, moodle_assignment_id=21,
                                  title=label + ' assignment', description='Personal Moodle notes',
                                  due_at=now + timedelta(days=1), submission_status='not_submitted',
                                  url='https://moodle.sdu.edu.kz/mod/assign/view.php?id=21'))


def test_moodle_isolated_with_identical_course_ids_and_works_without_key(sessions, alice, bob):
    add_snapshot(sessions, alice[1], 'Alice separate course')
    add_snapshot(sessions, bob[1], 'Bob separate course')
    client = TestClient(app)
    assert client.post('/api/chat', json={'message': 'Мои курсы'}).status_code == 401
    for account, expected, private in ((alice, 'Alice', 'Bob'), (bob, 'Bob', 'Alice')):
        reply = client.post('/api/chat', headers=account[0], json={'message': 'Какие у меня задания в Moodle?'})
        assert reply.status_code == 200 and reply.headers['cache-control'] == 'no-store'
        assert reply.json()['status'] == 'ok'
        assert expected + ' separate course assignment' in reply.json()['answer']
        assert private not in reply.text and 'secret-moodle' not in reply.text
        assert reply.json()['sources'][0]['source'] == 'Moodle'
    rejected = client.post('/api/chat', headers=alice[0], json={'message': 'My courses', 'user_id': bob[1]})
    assert rejected.status_code == 422


def test_public_chat_sends_only_catalogue_topic_and_public_chunks(alice, monkeypatch, tmp_path):
    path = tmp_path / 'public.sqlite3'
    write_index(path, [Page(URL, 'Приёмная комиссия SDU', FACT)], IndexGemini())
    monkeypatch.setenv('GEMINI_API_KEY', 'synthetic-gemini-key')
    requests = []
    real_client = httpx.Client

    def fake(request):
        requests.append(request)
        body = json.loads(request.content)
        assert request.headers['x-goog-api-key'] == 'synthetic-gemini-key'
        assert request.url.host == 'generativelanguage.googleapis.com'
        if request.url.path.endswith(':embedContent'):
            assert body['taskType'] == 'RETRIEVAL_QUERY'
            return httpx.Response(200, json={'embedding': {'values': VECTOR}})
        assert request.url.path.endswith(':generateContent')
        contents = json.loads(body['contents'][0]['parts'][0]['text'])
        assert contents['language'] == 'Russian' and contents['sources'][0]['content'] == FACT
        return httpx.Response(200, json={'candidates': [{'content': {'parts': [{
            'text': json.dumps({'facts': [
                {'source_id': 1, 'text': FACT, 'quote': FACT},
                {'source_id': 1, 'text': 'Аудитория 9999', 'quote': FACT},
                {'source_id': 77, 'text': 'Выдумка', 'quote': 'Этого нет в источниках'},
            ]}),
        }]}}]})

    monkeypatch.setattr('app.services.gemini.httpx.Client',
                        lambda **kwargs: real_client(transport=httpx.MockTransport(fake), **kwargs))
    client = TestClient(app)
    response = client.post('/api/chat', headers=alice[0], json={
        'message': 'Как поступить? СекретнаяЗаметка',
        'history': [{'role': 'user', 'content': 'PRIVATE-MOODLE-98765'}],
    })
    assert response.status_code == 200
    assert response.json()['answer'] == FACT and response.json()['sources'][0]['url'] == URL
    assert len(requests) == 2
    assert all('СекретнаяЗаметка' not in request.content.decode() and b'PRIVATE-MOODLE' not in request.content
               for request in requests)


def test_public_parser_excludes_navigation_and_extracts_life_metadata():
    main = 'Ережелерді тексеру үшін университеттің ресми мәліметтерін қараңыз. ' * 4
    page, _ = parse_university(URL, '<h1>Қабылдау</h1><main><nav>Link noise</nav>' + main + '</main>')
    assert page.title == 'Қабылдау' and 'Link noise' not in page.content
    encoded = json.dumps('2:' + json.dumps([{
        'id': 123, 'title': 'Campus Open Day', 'date': '2030-03-21T09:00:00Z',
        'location': 'SDU Hall', 'description': 'Open campus event',
    }]))
    html = f'<a href="/ru/events/123">Open Day</a><script>self.__next_f.push([1,{encoded}])</script>'
    event, = parse_life('https://life.sdu.edu.kz/ru', html)
    assert (event.title, event.place, event.date, event.url) == (
        'Campus Open Day', 'SDU Hall', '2030-03-21', 'https://life.sdu.edu.kz/ru/events/123',
    )
    portions = list(chunks(main * 10))
    assert len(portions) > 1 and all(len(chunk) <= 700 for chunk in portions)
    assert portions[0][-20:] in portions[1]


def test_missing_evidence_and_index_fail_closed(alice, tmp_path):
    client = TestClient(app)
    assert client.post('/api/chat', headers=alice[0], json={'message': 'Куда летит НЛО?'}).json()['status'] == 'not_found'
    result = client.post('/api/chat', headers=alice[0], json={'message': 'Қабылдау талаптары'})
    assert result.json()['status'] == 'unavailable' and result.json()['sources'] == []
    path = tmp_path / 'public.sqlite3'
    page = Page(URL, 'Admission', FACT)
    assert write_index(path, [page], IndexGemini()) == 1
    assert write_index(path, [page], object()) == 1  # Reindex unchanged content without an embedding request.
    assert len(load_index()) == 1


def test_public_chat_can_quote_relevant_local_evidence_when_gemini_is_unavailable(alice, tmp_path):
    sentence = 'The university library gives students access to digital books and campus resources.'
    url = 'https://sdu.edu.kz/en/library/'
    write_index(tmp_path / 'public.sqlite3', [Page(url, 'SDU library', sentence)], IndexGemini())
    response = TestClient(app).post('/api/chat', headers=alice[0], json={
        'message': 'Which digital books does the SDU library provide access to?',
    }).json()
    assert response['status'] == 'ok'
    assert response['answer'] == 'Excerpt from the official source\n\n' + sentence
    assert response['sources'][0]['url'] == url
