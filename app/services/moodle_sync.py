"""Collect and reconcile one student's read-only academic snapshot."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

from sqlalchemy import delete, select

from app.models import AcademicAnnouncement, AcademicAssignment, AcademicCourse, AcademicEvent, AcademicNotification
from app.services import moodle


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
ANNOUNCEMENT_LIMIT = 50


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'template'):
            self.hidden += 1
        elif not self.hidden and tag in ('p', 'div', 'br', 'li', 'tr'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'template') and self.hidden:
            self.hidden -= 1
        elif not self.hidden and tag in ('p', 'div', 'li', 'tr'):
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def text(value, limit=255):
    parser = PlainText()
    if isinstance(value, str):
        try:
            parser.feed(value[:100_000].replace('\x00', ''))
            parser.close()
        except (AssertionError, ValueError):
            pass
    return ' '.join(''.join(parser.parts).split())[:limit]


def valid_id(value):
    return type(value) is int and 0 < value <= 2**63 - 1


def timestamp(value):
    if type(value) is int and 0 < value <= 253402300799:
        return EPOCH + timedelta(seconds=value)
    return None


def rows(value):
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise moodle.MoodleError
    return value


def collection(value, key):
    if not isinstance(value, dict):
        raise moodle.MoodleError
    return rows(value.get(key)), not value.get('warnings')


def course_parameters(courses, name='courseids'):
    return {f'{name}[{index}]': course_id for index, course_id in enumerate(courses)}


def path_url(path):
    return moodle.SITE + path


@dataclass
class Dataset:
    entries: dict
    complete: bool


@dataclass
class Snapshot:
    account: moodle.MoodleAccount
    courses: dict
    assignments: Dataset | None
    calendar: Dataset | None
    quizzes: Dataset | None
    announcements: Dataset | None


async def submission(reader, assignment_id, user_id):
    try:
        payload = await reader.read('mod_assign_get_submission_status', assignid=assignment_id)
    except moodle.MoodlePermissionDenied:
        return 'unknown', None
    if not isinstance(payload, dict):
        raise moodle.MoodleError
    attempt = payload.get('lastattempt')
    if not isinstance(attempt, dict) or payload.get('warnings'):
        return 'unknown', None
    individual = attempt.get('submission') or attempt.get('teamsubmission')
    raw = individual.get('status') if isinstance(individual, dict) else None
    if raw == 'submitted':
        outstanding = attempt.get('submissiongroupmemberswhoneedtosubmit')
        status = 'not_submitted' if isinstance(outstanding, list) and user_id in outstanding else 'submitted'
    elif raw in ('new', 'draft', 'reopened'):
        status = 'not_submitted'
    else:
        status = 'unknown'
    return status, timestamp(attempt.get('extensionduedate'))


async def read_assignments(reader, courses, functions, user_id):
    if 'mod_assign_get_assignments' not in functions:
        return None
    if not courses:
        return Dataset({}, True)
    data = await reader.read('mod_assign_get_assignments', **course_parameters(courses))
    groups, complete = collection(data, 'courses')
    entries = {}
    for group in groups:
        course_id = group.get('id')
        if not valid_id(course_id) or course_id not in courses:
            continue
        for item in rows(group.get('assignments')):
            assignment_id = item.get('id')
            module_id = item.get('cmid')
            if not valid_id(assignment_id) or not valid_id(module_id):
                raise moodle.MoodleError
            entries[assignment_id] = {
                'moodle_course_id': course_id, 'title': text(item.get('name')),
                'description': text(item.get('intro'), 20_000), 'due_at': timestamp(item.get('duedate')),
                'submission_status': 'unknown', 'url': path_url(f'/mod/assign/view.php?id={module_id}'),
            }
    if 'mod_assign_get_submission_status' in functions:
        for assignment_id, entry in entries.items():
            status, extension = await submission(reader, assignment_id, user_id)
            entry['submission_status'] = status
            if extension and (entry['due_at'] is None or extension > entry['due_at']):
                entry['due_at'] = extension
    return Dataset(entries, complete)


async def read_quizzes(reader, courses, functions, now):
    if 'mod_quiz_get_quizzes_by_courses' not in functions:
        return None
    if not courses:
        return Dataset({}, True)
    data = await reader.read('mod_quiz_get_quizzes_by_courses', **course_parameters(courses))
    quizzes, complete = collection(data, 'quizzes')
    entries = {}
    for quiz in quizzes:
        course_id = quiz.get('course')
        closes = timestamp(quiz.get('timeclose'))
        opens = timestamp(quiz.get('timeopen'))
        if not valid_id(course_id) or course_id not in courses or (closes is None and 'timeopen' not in quiz):
            continue
        quiz_id = quiz.get('id')
        module = quiz.get('coursemodule')
        if not valid_id(quiz_id) or not valid_id(module):
            raise moodle.MoodleError
        entries[quiz_id] = {
            'moodle_course_id': course_id, 'title': text(quiz.get('name')),
            'event_type': 'quiz_deadline' if closes else 'quiz_open',
            'starts_at': closes or opens or now, 'ends_at': closes or opens or now,
            'available_at': opens,
            'url': path_url(f'/mod/quiz/view.php?id={module}'),
        }
    return Dataset(entries, complete)


async def read_calendar(reader, courses, functions, now, user_id, assignments, quizzes):
    if 'core_calendar_get_calendar_events' not in functions:
        return None
    params = {
        **course_parameters(courses, 'events[courseids]'),
        'options[timestart]': int((now - timedelta(days=90)).timestamp()),
        'options[timeend]': int((now + timedelta(days=180)).timestamp()),
        'options[siteevents]': 0,
    }
    events, complete = collection(await reader.read('core_calendar_get_calendar_events', **params), 'events')
    deadlines = {'assign': assignments, 'quiz': quizzes}
    entries = {}
    for event in events:
        course_id = event.get('courseid')
        kind = text(event.get('eventtype'), 32)
        enrolled = valid_id(course_id) and course_id in courses
        if kind == 'user' and event.get('userid') != user_id:
            continue
        if not enrolled and not (course_id == 0 or kind == 'user'):
            continue
        event_id = event.get('id')
        start = timestamp(event.get('timestart'))
        if not valid_id(event_id) or start is None:
            raise moodle.MoodleError
        module = event.get('modulename')
        dataset = deadlines.get(module) if isinstance(module, str) else None
        instance = event.get('instance')
        matching_deadline = dataset.entries.get(instance) if dataset and valid_id(instance) else None
        if kind in ('due', 'close') and matching_deadline and (
            matching_deadline.get('due_at') or matching_deadline.get('starts_at')
        ):
            continue
        duration = event.get('timeduration')
        end = timestamp(event['timestart'] + duration) if type(duration) is int and duration > 0 else start
        entries[event_id] = {
            'moodle_course_id': course_id if enrolled else None, 'title': text(event.get('name')),
            'event_type': kind or 'calendar', 'starts_at': start, 'ends_at': end or start,
            'url': path_url(f'/calendar/view.php?view=day&time={event["timestart"]}'),
        }
    return Dataset(entries, complete)


async def read_announcements(reader, courses, functions):
    if not {'mod_forum_get_forums_by_courses', 'mod_forum_get_forum_discussions'} <= functions:
        return None
    if not courses:
        return Dataset({}, True)
    forums = rows(await reader.read('mod_forum_get_forums_by_courses', **course_parameters(courses)))
    entries = {}
    complete = True
    for forum in forums:
        course_id = forum.get('course')
        if forum.get('type') != 'news' or not valid_id(course_id) or course_id not in courses:
            continue
        forum_id = forum.get('id')
        if not valid_id(forum_id):
            raise moodle.MoodleError
        try:
            data = await reader.read('mod_forum_get_forum_discussions', forumid=forum_id, page=0, perpage=ANNOUNCEMENT_LIMIT)
        except moodle.MoodlePermissionDenied:
            complete = False
            continue
        discussions, no_warnings = collection(data, 'discussions')
        complete = complete and no_warnings and len(discussions) < ANNOUNCEMENT_LIMIT
        for item in discussions:
            # Moodle's id is the first post ID. Only discussion is accepted by discuss.php.
            discussion_id = item.get('discussion')
            published = timestamp(item.get('created'))
            if not valid_id(discussion_id) or published is None:
                raise moodle.MoodleError
            entries[discussion_id] = {
                'moodle_course_id': course_id, 'title': text(item.get('subject') or item.get('name')),
                'content': text(item.get('message'), 20_000), 'author': text(item.get('userfullname')),
                'published_at': published, 'url': path_url(f'/mod/forum/discuss.php?d={discussion_id}'),
            }
    return Dataset(entries, complete)


async def collect(token, expected_user_id):
    try:
        async with asyncio.timeout(100), moodle.async_http_client() as client:
            reader = moodle.MoodleReader(client, token)
            info = await reader.read('core_webservice_get_site_info')
            user_id, username = moodle.parse_identity(info)
            if user_id != expected_user_id:
                raise moodle.MoodleTokenRejected
            functions = {item['name'] for item in rows(info.get('functions')) if isinstance(item.get('name'), str)}
            now = datetime.now(timezone.utc)
            courses = {}
            for row in rows(await reader.read('core_enrol_get_users_courses', userid=user_id)):
                course_id = row.get('id')
                if not valid_id(course_id):
                    raise moodle.MoodleError
                if row.get('visible') == 0:
                    continue
                courses[course_id] = {
                    'name': text(row.get('fullname')), 'short_name': text(row.get('shortname')),
                    'url': path_url(f'/course/view.php?id={course_id}'), 'updated_at': now,
                }
            assignments = await read_assignments(reader, courses, functions, user_id)
            quizzes = await read_quizzes(reader, courses, functions, now)
            calendar = await read_calendar(reader, courses, functions, now, user_id, assignments, quizzes)
            announcements = await read_announcements(reader, courses, functions)
            return Snapshot(moodle.MoodleAccount(user_id, username, len(courses)),
                            courses, assignments, calendar, quizzes, announcements)
    except TimeoutError:
        raise moodle.MoodleError from None


def merge(db, model, owner, id_field, dataset, *, source=None):
    if dataset is None:
        return
    selection = select(model).where(model.user_id == owner)
    fixed = {'user_id': owner}
    if source is not None:
        selection = selection.where(model.source == source)
        fixed['source'] = source
    existing = {getattr(row, id_field): row for row in db.scalars(selection)}
    for key, values in dataset.entries.items():
        row = existing.pop(key, None)
        if row is None:
            db.add(model(**fixed, **{id_field: key}, **values))
        else:
            for field, value in values.items():
                setattr(row, field, value)
    if dataset.complete:
        for row in existing.values():
            db.delete(row)


def persist(db, owner, snapshot):
    merge(db, AcademicCourse, owner, 'moodle_course_id', Dataset(snapshot.courses, False))
    db.flush()  # Course foreign keys must exist before dependent rows are written.
    merge(db, AcademicAssignment, owner, 'moodle_assignment_id', snapshot.assignments)
    merge(db, AcademicEvent, owner, 'moodle_event_id', snapshot.calendar, source='calendar')
    merge(db, AcademicEvent, owner, 'moodle_event_id', snapshot.quizzes, source='quiz')
    merge(db, AcademicAnnouncement, owner, 'moodle_discussion_id', snapshot.announcements)
    db.flush()
    db.execute(delete(AcademicCourse).where(
        AcademicCourse.user_id == owner, AcademicCourse.moodle_course_id.not_in(snapshot.courses),
    ))


def purge(db, owner):
    from app.services.notifications import CAMPUS_TYPES

    db.execute(delete(AcademicNotification).where(
        AcademicNotification.user_id == owner, AcademicNotification.notification_type.not_in(CAMPUS_TYPES),
    ))
    for model in (AcademicEvent, AcademicCourse):
        db.execute(delete(model).where(model.user_id == owner))
