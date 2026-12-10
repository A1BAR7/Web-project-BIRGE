"""Local SQLite index and semantic retrieval for public SDU pages."""
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import unquote, urlsplit

from app.services.gemini import EMBEDDING_MODEL, normalize


ROOT = Path(__file__).resolve().parents[2]
PUBLIC_HOSTS = {'sdu.edu.kz': 'SDU', 'life.sdu.edu.kz': 'SDU Life'}
PUBLIC_TOPICS = {
    'admission': ('admission requirements, application, grants, tuition and fees',
                  'admiss apply applic entrant tuition scholarship fees поступ абитури ент грант оплат стоимость бағасы құжат қабыл түсу стипенд bursary ielts sat ұбт'),
    'schools': ('schools, faculties, majors and educational programs',
                'school facul major programs programme sitam ssbl edu факульт школ специаль направл бакалавр магистр мамандық мектеп бағдарлам'),
    'rules': ('academic rules, policies, exams, academic calendar and student services',
              'rule polic regulation academic semester exam refund register кредит ереже емтихан академ правил политик регистр экзамен колледж'),
    'contacts': ('university office contacts, email, phone, map and open hours',
                 'contact email phone address location where mail телефон контакт почт адрес орналас байланыс мекенжай қайда'),
    'events': ('upcoming campus events, schedules, and locations',
               'event activit happening мероприят афиш событ ісшара шара кездесу'),
    'news': ('recently published campus news and events', 'news recent новост жаңалық өткен'),
    'clubs': ('student clubs, organizations and how to join',
              'club society societies organization клуб кружок үйірме ұйым'),
    'services': ('library, student support, dormitory, campus resources and student life',
                 'library housing dorm residence hostel dormitory campus support knih кітапхан жатақхан кампус қызмет библиотек общежит поддержк столов dining cafeteria спорт sport'),
    'overview': ('SDU University campus, location, academic schools and student information',
                 'sdu сду университет university универ тарих history туралы about'),
}


@dataclass(frozen=True)
class Chunk:
    source: str
    title: str
    url: str
    date: str | None
    place: str | None
    content: str
    vector: tuple

    def for_model(self, number):
        return {'id': number, 'title': self.title, 'date': self.date, 'place': self.place, 'content': self.content}


class IndexUnavailable(Exception):
    pass


def index_path():
    setting = os.getenv('SDU_KNOWLEDGE_PATH')
    return Path(setting).resolve() if setting else ROOT / '.birge-local' / 'sdu-knowledge.sqlite3'


def public_source(url):
    parsed = urlsplit(url)
    if parsed.scheme == 'https' and parsed.netloc in PUBLIC_HOSTS and not parsed.query and not parsed.fragment:
        return PUBLIC_HOSTS[parsed.netloc]


def words(text):
    return {word for word in re.findall(r'[^\W_]+', text.casefold()) if len(word) >= 3}


def public_topics(text):
    query = words(text)
    matched = tuple(name for name, (_, vocabulary) in PUBLIC_TOPICS.items()
                    if any(term.startswith(prefix) for prefix in vocabulary.split() for term in query))
    return tuple(name for name in matched if name != 'overview') or matched


@lru_cache(maxsize=2)
def read_index(path, fingerprint):
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as connection:
            model = connection.execute('SELECT value FROM meta WHERE key = ?', ('embedding_model',)).fetchone()
            if model != (EMBEDDING_MODEL,):
                raise IndexUnavailable('Rebuild the public index with the configured embedding model')
            rows = connection.execute(
                'SELECT source, title, url, date, place, content, embedding FROM chunks ORDER BY id',
            ).fetchall()
        return tuple(Chunk(*row[:-1], normalize(json.loads(row[-1]))) for row in rows
                     if public_source(row[2]) == row[0])
    except (sqlite3.Error, TypeError, ValueError, OverflowError):
        raise IndexUnavailable('The public index could not be read') from None


def load_index():
    path = index_path()
    try:
        stat = path.stat()
    except OSError:
        raise IndexUnavailable('The public index has not been built') from None
    return read_index(path, (stat.st_mtime_ns, stat.st_size, stat.st_ino))


def retrieve(chunks, vector, message, topics, today):
    query = words(message)
    recent_query = 'news' in topics
    event_query = 'events' in topics or recent_query
    life_only = event_query or 'clubs' in topics
    university_only = not life_only

    def rank(chunk):
        title_matches = len(query & words(chunk.title))
        passages = len(query & words(chunk.content))
        cosine = sum(left * right for left, right in zip(vector, chunk.vector, strict=True)) if vector else 0
        heading = chunk.title + ' ' + unquote(urlsplit(chunk.url).path)
        topical = bool(set(topics) & set(public_topics(heading)))
        return cosine + 0.20 * topical + 0.09 * min(title_matches, 4) + 0.035 * min(passages, 8)

    cutoff = (date.fromisoformat(today) - timedelta(days=45)).isoformat() if recent_query else today
    candidates = [chunk for chunk in chunks
                  if (not university_only or chunk.source == 'SDU')
                  and (not life_only or chunk.source == 'SDU Life')
                  and (not event_query or (chunk.date and chunk.date >= cutoff and '/events/' in chunk.url))
                  and ('clubs' not in topics or event_query or '/events/' not in chunk.url)]
    # Avoid a single long page crowding the answer out with adjacent paragraphs.
    result, per_page = [], {}
    for chunk in sorted(candidates, key=rank, reverse=True):
        if per_page.get(chunk.url, 0) == 2:
            continue
        result.append(chunk)
        per_page[chunk.url] = per_page.get(chunk.url, 0) + 1
        if len(result) == 5:
            break
    return result
