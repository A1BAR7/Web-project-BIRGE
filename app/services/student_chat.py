"""Separate personal Moodle answers from public, grounded SDU answers."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import re
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import AcademicAssignment, AcademicCourse, AcademicEvent, MoodleConnection
from app.services.gemini import Gemini, GeminiUnavailable
from app.services.sdu_knowledge import IndexUnavailable, PUBLIC_TOPICS, load_index, public_topics, retrieve, words


ZONE = ZoneInfo('Asia/Almaty')
LANGUAGES = {'kk': 'Kazakh (Cyrillic)', 'ru': 'Russian', 'en': 'English'}
TEXT = {
    'kk': {
        'missing': 'Бұл сұраққа қолдағы деректерден нақты жауап таба алмадым.',
        'unavailable': 'Ашық деректер іздеуі қазір қолжетімсіз. Кейінірек қайталап көріңіз.',
        'disconnected': 'Оқу деректерін көру үшін жеке парақшаңызда Moodle тіркелгісін қосыңыз.',
        'reconnect': 'Жеке парақшаңызда Moodle тіркелгісін қайта қосыңыз.',
        'unsynced': 'Оқу деректері әлі синхрондалмаған. Moodle синхрондауын іске қосыңыз.',
        'courses': 'Moodle курстарыңыз', 'deadlines': 'Алдағы тапсырмалар мен мерзімдер',
        'overdue': 'Мерзімі өткен тапсырмалар', 'empty': 'Moodle деректерінен осы сұраққа сәйкес жазба табылмады.',
        'updated': 'Moodle деректері жаңартылған уақыт',
    },
    'ru': {
        'missing': 'В доступных источниках нет точного ответа на этот вопрос.',
        'unavailable': 'Поиск по публичным источникам сейчас недоступен. Попробуйте позже.',
        'disconnected': 'Подключите Moodle в профиле, чтобы увидеть учебные данные.',
        'reconnect': 'Подключите Moodle заново в профиле.',
        'unsynced': 'Учебные данные ещё не синхронизированы. Запустите синхронизацию Moodle.',
        'courses': 'Ваши курсы в Moodle', 'deadlines': 'Ближайшие задания и дедлайны',
        'overdue': 'Просроченные задания', 'empty': 'В ваших данных Moodle нет подходящих записей.',
        'updated': 'Данные Moodle обновлены',
    },
    'en': {
        'missing': 'The available sources do not contain a definite answer to that question.',
        'unavailable': 'Public search is temporarily unavailable. Try again later.',
        'disconnected': 'Connect Moodle in your profile to see your study information.',
        'reconnect': 'Reconnect Moodle in your profile.',
        'unsynced': 'Your study information has not synced yet. Run Moodle sync first.',
        'courses': 'Your Moodle courses', 'deadlines': 'Upcoming assignments and deadlines',
        'overdue': 'Overdue assignments', 'empty': 'No matching items were found in your Moodle data.',
        'updated': 'Moodle data last updated',
    },
}
ACADEMIC = re.compile(r'\b(?:moodle|deadline\w*|assignment\w*|quiz\w*|courses?|дедлайн\w*|'
                      r'задани\w*|курс\w*|мудл\w*|тапсырма\w*|мерзім\w*|overdue|subjects?|'
                      r'пән\w*|предмет\w*|homework)\b', re.I)
OWN = re.compile(r'\b(?:my|mine|мо[йияе]|моих|моим|менің|маған|менде)\b', re.I)
COURSES = re.compile(r'\b(?:courses?|subjects?|курс\w*|пән\w*|предмет\w*)\b', re.I)
DEADLINES = re.compile(r'\b(?:deadline\w*|assignment\w*|quiz\w*|дедлайн\w*|задани\w*|тапсырма\w*|мерзім\w*|overdue|homework)\b', re.I)
OVERDUE = re.compile(r'overdue|late assignment|просроч|мерзімі өткен', re.I)
DATE_WORDS = re.compile(r'\b(today|tomorrow|сегодня|завтра|бүгін|ертең)\b', re.I)
PRIVATE_TERMS = re.compile(r'(?i)\b(?:wstoken|sesskey|password|token|парол\w*|құпиясөз\w*)\b')
NUMBERS = re.compile(r'\d+(?:[.,:]\d+)*')
PUBLIC_QUALIFIERS = {
    'ielts': 'IELTS language certificate', 'sitam': 'SITAM school', 'ssbl': 'SSBL school',
    'edu': 'EDU school', 'ент': 'UNT entrance test', 'ұбт': 'UNT entrance test',
    'tuition': 'tuition fees', 'грант': 'scholarship grants', 'стоимост': 'tuition fees',
    'мекенжай': 'street address', 'адрес': 'street address', 'address': 'street address',
    'телефон': 'telephone', 'phone': 'telephone', 'email': 'email address', 'почт': 'email address',
    'жатақхан': 'student dormitory', 'общежит': 'student dormitory', 'dorm': 'student dormitory',
    'кітапхан': 'university library', 'библиотек': 'university library', 'library': 'university library',
}


def response(answer, sources=(), action=None, status='ok'):
    return {'answer': answer, 'sources': list(sources), 'action': action, 'status': status}


def language_of(message, preferred):
    if re.search('[әіңғүұқөһ]', message, re.I) or words(message) & {'менің', 'менде', 'қандай', 'қалай', 'бар'}:
        return 'kk'
    if re.search('[а-яё]', message, re.I):
        return 'ru'
    if words(message) - {'sdu', 'moodle', 'sitam', 'ssbl', 'edu'}:
        return 'en'
    return preferred


def local_time(value):
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(ZONE)


def safe_moodle_url(url):
    allowed = {'id', 'course', 'view', 'time'}
    parsed = urlsplit(url)
    if (parsed.scheme == 'https' and parsed.netloc == 'moodle.sdu.edu.kz'
            and not (set(parse_qs(parsed.query, keep_blank_values=True)) - allowed)):
        return url
    return 'https://moodle.sdu.edu.kz/'


def personal_answer(db, owner, question, text, now):
    connection = db.execute(select(MoodleConnection.academic_synced_at, MoodleConnection.encrypted_token.is_not(None))
                            .where(MoodleConnection.user_id == owner)).one_or_none()
    if connection is None:
        return response(text['disconnected'], action='moodle')
    synced, connected = connection
    if not connected:
        return response(text['reconnect'], action='moodle')
    if not synced:
        return response(text['unsynced'], action='sync')
    local_now = now.astimezone(ZONE)
    date_word = DATE_WORDS.search(question)
    before = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    if date_word and date_word[0].casefold() in ('tomorrow', 'завтра', 'ертең'):
        before += timedelta(days=1)
    after = (before + timedelta(days=1)).astimezone(timezone.utc)
    before = before.astimezone(timezone.utc)

    if COURSES.search(question) and not DEADLINES.search(question):
        title = text['courses']
        courses = db.scalars(select(AcademicCourse).where(AcademicCourse.user_id == owner)
                             .order_by(AcademicCourse.name, AcademicCourse.moodle_course_id).limit(10))
        entries = [(row.name, row.url, None) for row in courses]
    else:
        overdue = bool(OVERDUE.search(question))
        title = text['overdue' if overdue else 'deadlines']
        matching = [AcademicAssignment.user_id == owner, AcademicAssignment.submission_status != 'submitted']
        matching.append(AcademicAssignment.due_at < now if overdue else AcademicAssignment.due_at >= now)
        if date_word:
            matching.extend([AcademicAssignment.due_at >= before, AcademicAssignment.due_at < after])
        order = AcademicAssignment.due_at.desc() if overdue else AcademicAssignment.due_at.asc()
        assignments = db.scalars(select(AcademicAssignment).where(*matching).order_by(order).limit(8))
        entries = [(row.title, row.url, local_time(row.due_at)) for row in assignments]
        if not overdue:
            event_filter = [AcademicEvent.user_id == owner, AcademicEvent.source == 'quiz', AcademicEvent.ends_at >= now]
            if date_word:
                event_filter.extend([AcademicEvent.ends_at >= before, AcademicEvent.ends_at < after])
            quizzes = db.scalars(select(AcademicEvent).where(*event_filter).order_by(AcademicEvent.ends_at).limit(8))
            entries.extend((row.title, row.url, local_time(row.ends_at)) for row in quizzes)
            entries = sorted(entries, key=lambda row: row[2])[:8]
    if not entries:
        return response(text['empty'], action='sync')
    lines = [title, *[f'• {name}' + (f' — {when:%d.%m.%Y %H:%M}' if when else '')
                     for name, _, when in entries]]
    lines.append(f'{text["updated"]}: {local_time(synced):%d.%m.%Y %H:%M} (UTC+5)')
    return response('\n'.join(lines), (
        {'title': name, 'url': safe_moodle_url(url), 'source': 'Moodle',
         'date': when.date().isoformat() if when else None, 'place': None}
        for name, url, when in entries
    ))


@lru_cache(maxsize=64)
def public_query_vector(topic):
    with Gemini() as gemini:
        return gemini.embed([topic], query=True)[0]


def tidy(text):
    return ' '.join(text.split()).casefold()


def verified_facts(payload, chunks):
    if not isinstance(payload, dict) or not isinstance(payload.get('facts'), list):
        return [], []
    facts, sources, seen_urls = [], [], set()
    for item in payload['facts'][:4]:
        if not isinstance(item, dict):
            continue
        index, text, quote = item.get('source_id'), item.get('text'), item.get('quote')
        if type(index) is not int or not 1 <= index <= len(chunks):
            continue
        if not isinstance(text, str) or not text.strip() or len(text) > 1200 or not isinstance(quote, str):
            continue
        chunk = chunks[index - 1]
        source_text = ' '.join(part for part in (chunk.title, chunk.date, chunk.place, chunk.content) if part)
        if len(tidy(quote)) < 12 or tidy(quote) not in tidy(source_text):
            continue
        if not set(NUMBERS.findall(text)) <= set(NUMBERS.findall(source_text)) or re.search(r'https?://|www\.', text, re.I):
            continue
        facts.append(text.strip())
        if chunk.url not in seen_urls:
            seen_urls.add(chunk.url)
            sources.append({'source': chunk.source, 'title': chunk.title, 'url': chunk.url,
                            'date': chunk.date, 'place': chunk.place})
    return facts, sources


def public_excerpt(question, selected, language):
    common = {'sdu', 'сду', 'university', 'университет', 'туралы', 'about', 'what', 'where',
              'когда', 'какие', 'какой', 'какая', 'қайда', 'қандай', 'қалай', 'бар', 'есть', 'the', 'and'}
    requested = words(question) - common
    if not requested:
        return None
    for index, chunk in enumerate(selected, 1):
        for sentence in re.split(r'(?<=[.!?])\s+', chunk.content):
            sentence = sentence.strip()
            if 24 <= len(sentence) <= 250 and len(words(sentence) & requested) >= min(2, len(requested)):
                facts, sources = verified_facts({'facts': [
                    {'source_id': index, 'text': sentence, 'quote': sentence},
                ]}, selected)
                if facts:
                    intro = {'kk': 'Ресми дереккөзден үзінді', 'ru': 'Выдержка из официального источника',
                             'en': 'Excerpt from the official source'}[language]
                    return response(intro + '\n\n' + facts[0], sources)
    return None


def ask(db, owner, message, history, preferred):
    now = datetime.now(timezone.utc)
    language = language_of(message, preferred)
    text = TEXT[language]
    topics = public_topics(message)
    question = message
    # Only explicit short follow-ups can inherit a previous user topic.
    follow_up = re.fullmatch(r'[\s¿]*(?:где|когда|where|when|қашан|қайда)[\s?!.]*', message, re.I)
    if not topics and not ACADEMIC.search(message) and (DATE_WORDS.search(message) or follow_up):
        prior = next((entry.content for entry in reversed(history) if entry.role == 'user'), '')
        if prior:
            question = prior + ' ' + message
            topics = public_topics(prior)
    private = (ACADEMIC.search(question) and (not topics or topics == ('overview',) or OWN.search(question)
               or re.search(r'\bmoodle\b|мудл', question, re.I)))
    if private:
        return personal_answer(db, owner, question, text, now)
    if not topics or PRIVATE_TERMS.search(question):
        return response(text['missing'], status='not_found')
    # The model receives a topic from our own public vocabulary, never the message or history.
    query_words = words(question)
    qualifiers = [label for key, label in PUBLIC_QUALIFIERS.items()
                  if any(word.startswith(key) for word in query_words)]
    topic = '; '.join([*(PUBLIC_TOPICS[name][0] for name in topics), *qualifiers])
    today = now.astimezone(ZONE).date().isoformat()
    try:
        chunks = load_index()
        if not chunks:
            return response(text['unavailable'], status='unavailable')
        try:
            vector = public_query_vector(topic)
        except GeminiUnavailable:
            vector = None
        selected = retrieve(chunks, vector, question, topics, today)
        if not selected:
            return response(text['missing'], status='not_found')
    except IndexUnavailable:
        return response(text['unavailable'], status='unavailable')
    try:
        with Gemini() as gemini:
            result = gemini.answer(topic=topic, language=LANGUAGES[language], date=today,
                                   sources=[chunk.for_model(i) for i, chunk in enumerate(selected, 1)])
        facts, sources = verified_facts(result, selected)
    except GeminiUnavailable:
        return public_excerpt(question, selected, language) or response(text['unavailable'], status='unavailable')
    if facts:
        return response('\n\n'.join(facts), sources)
    return public_excerpt(question, selected, language) or response(text['missing'], status='not_found')
