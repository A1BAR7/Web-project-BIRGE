"""Create and deduplicate notices for the current academic snapshot."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import (
    AcademicAnnouncement, AcademicAssignment, AcademicEvent, AcademicNotification,
    NotificationPreference, PushDelivery, PushSubscription,
)


DEFAULT_REMINDERS = (1440, 180, 60)
CAMPUS_ZONE = ZoneInfo('Asia/Almaty')


def now_utc():
    return datetime.now(timezone.utc)


def as_utc(value):
    if value is None:
        return None
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def reminders_for(db, owner):
    preference = db.get(NotificationPreference, owner)
    return list(DEFAULT_REMINDERS) if preference is None else preference.reminder_minutes


def _owned(db, model, owner):
    return db.scalars(select(model).where(model.user_id == owner))


def _quizzes(db, owner):
    return db.scalars(select(AcademicEvent).where(AcademicEvent.user_id == owner, AcademicEvent.source == 'quiz'))


def previous_state(db, owner):
    return (
        {row.moodle_assignment_id: as_utc(row.due_at) for row in _owned(db, AcademicAssignment, owner)},
        {row.moodle_event_id: as_utc(row.available_at) for row in _quizzes(db, owner)},
        {row.moodle_discussion_id for row in _owned(db, AcademicAnnouncement, owner)},
    )


@dataclass(frozen=True)
class Notice:
    kind: str
    key: str
    entity_id: int | None
    activity: str
    title: str
    message: str
    reminder_due_at: datetime | None = None
    contact_url: str | None = None


def _date(value):
    return value.astimezone(CAMPUS_ZONE).strftime('%d.%m.%Y %H:%M') if value else 'мерзім алынып тасталды'


CAMPUS_TYPES = ('skill_request', 'skill_accepted', 'skill_rejected', 'lost_contact', 'order_status')


def notify(db, owner, kind, key, title, message, activity, contact_url=None):
    _persist(db, owner, [Notice(kind=kind, key=key, entity_id=None, activity=activity,
                                title=title, message=message, contact_url=contact_url)], now_utc())


def _persist(db, owner, notices, now):
    if not notices:
        return
    existing = set(db.scalars(select(AcademicNotification.dedupe_key).where(
        AcademicNotification.user_id == owner, AcademicNotification.dedupe_key.in_([item.key for item in notices]),
    )))
    created = []
    for item in notices:
        if item.key in existing:
            continue
        existing.add(item.key)
        created.append(AcademicNotification(
            user_id=owner, dedupe_key=item.key, notification_type=item.kind, title=item.title,
            message=item.message, related_entity_id=item.entity_id, activity_key=item.activity,
            reminder_due_at=item.reminder_due_at, created_at=now, contact_url=item.contact_url,
        ))
    db.add_all(created)
    if not created:
        return
    db.flush()
    devices = list(db.scalars(select(PushSubscription.id).where(PushSubscription.user_id == owner)))
    db.add_all(PushDelivery(notification_id=item.id, subscription_id=device, next_attempt_at=now)
               for item in created for device in devices)


def _scheduled(db, owner, now, assignments, quizzes):
    offsets = sorted(reminders_for(db, owner))
    notices = []
    deadlines = [('a', item.moodle_assignment_id, item.title, as_utc(item.due_at))
                 for item in assignments if item.submission_status == 'not_submitted' and item.due_at is not None]
    for quiz in quizzes:
        quiz_id = quiz.moodle_event_id
        opens = as_utc(quiz.available_at)
        if quiz.availability_notice_pending and (opens is None or opens <= now):
            quiz.availability_notice_pending = False
            if quiz.event_type != 'quiz_deadline' or as_utc(quiz.starts_at) > now:
                notices.append(Notice('quiz_available', f'quiz:{quiz_id}', quiz_id, f'quiz-{quiz_id}',
                                      quiz.title, 'Moodle тесті қолжетімді.'))
        if quiz.event_type == 'quiz_deadline':
            deadlines.append(('quiz', quiz_id, quiz.title, as_utc(quiz.starts_at)))
    for prefix, entity_id, title, due in deadlines:
        remaining = due - now
        if remaining <= timedelta(0):
            continue
        offset = next((minute for minute in offsets if remaining <= timedelta(minutes=minute)), None)
        if offset is not None:
            activity = f'{prefix}-{entity_id}'
            notices.append(Notice('deadline_reminder', f'reminder:{activity}:{int(due.timestamp())}:{offset}',
                                  entity_id, activity, title, f'Мерзімі жақындады. Соңғы уақыт {_date(due)}.', due))
    return notices


def after_sync(db, owner, before, had_snapshot, version, now):
    old_assignments, old_quizzes, old_announcements = before
    assignments = list(_owned(db, AcademicAssignment, owner))
    quizzes = list(_quizzes(db, owner))
    notices = []
    for item in assignments:
        entity_id = item.moodle_assignment_id
        due = as_utc(item.due_at)
        if had_snapshot and entity_id not in old_assignments:
            notices.append(Notice('assignment_published', f'assign:{entity_id}', entity_id, f'a-{entity_id}',
                                  item.title, 'Moodle-да жаңа тапсырма жарияланды.'))
        elif entity_id in old_assignments and old_assignments[entity_id] != due:
            notices.append(Notice('deadline_changed', f'due:{entity_id}:{version}', entity_id, f'a-{entity_id}',
                                  item.title, f'Жаңа мерзім: {_date(due)}.' if due else 'Тапсырма мерзімі алынып тасталды.'))
    for quiz in quizzes:
        opens = as_utc(quiz.available_at)
        known = quiz.moodle_event_id in old_quizzes
        newly_available = had_snapshot and not known
        newly_scheduled = opens is not None and opens > now and old_quizzes.get(quiz.moodle_event_id) != opens
        if newly_available or newly_scheduled:
            quiz.availability_notice_pending = True
    if had_snapshot:
        for announcement in _owned(db, AcademicAnnouncement, owner):
            entity_id = announcement.moodle_discussion_id
            if entity_id not in old_announcements:
                notices.append(Notice('announcement_published', f'announcement:{entity_id}', entity_id, f'n-{entity_id}',
                                      announcement.title, 'Курста жаңа хабарландыру жарияланды.'))
    notices.extend(_scheduled(db, owner, now, assignments, quizzes))
    _persist(db, owner, notices, now)


def refresh_due(db, owner, now=None):
    now = now or now_utc()
    notices = _scheduled(db, owner, now, _owned(db, AcademicAssignment, owner), _quizzes(db, owner))
    _persist(db, owner, notices, now)
