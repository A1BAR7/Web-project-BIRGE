"""Read the authenticated student's stored Moodle snapshot."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Response
from pydantic import BaseModel, BeforeValidator, ConfigDict
from sqlalchemy import select, update

from app.database import DatabaseSession
from app.dependencies import CurrentUser
from app.models import AcademicAnnouncement, AcademicAssignment, AcademicCourse, AcademicEvent, MoodleConnection


router = APIRouter(prefix='/academic', tags=['Academic'])


def utc(value):
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


UTCDateTime = Annotated[datetime, BeforeValidator(utc)]
MoodleID = Annotated[str, BeforeValidator(str)]


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Course(Record):
    moodle_course_id: MoodleID
    name: str
    short_name: str
    url: str


class Assignment(Record):
    moodle_assignment_id: MoodleID
    moodle_course_id: MoodleID
    title: str
    description: str
    due_at: UTCDateTime | None
    submission_status: Literal['unknown', 'submitted', 'not_submitted']
    url: str


class Event(Record):
    moodle_event_id: MoodleID
    moodle_course_id: MoodleID | None
    source: Literal['quiz', 'calendar']
    title: str
    event_type: str
    starts_at: UTCDateTime
    ends_at: UTCDateTime
    available_at: UTCDateTime | None
    url: str


class Announcement(Record):
    moodle_discussion_id: MoodleID
    moodle_course_id: MoodleID
    title: str
    content: str
    author: str
    published_at: UTCDateTime
    read_at: UTCDateTime | None
    url: str


class Overview(BaseModel):
    status: Literal['disconnected', 'connected', 'reconnect_required']
    last_synced_at: UTCDateTime | None
    courses: list[Course]
    assignments: list[Assignment]
    events: list[Event]
    announcements: list[Announcement]


@router.get('/overview', response_model=Overview)
def overview(db: DatabaseSession, user: CurrentUser):
    owner = user.id
    connection = db.scalar(select(MoodleConnection).where(MoodleConnection.user_id == owner).with_for_update(read=True))
    if connection is None:
        return Overview(status='disconnected', last_synced_at=None, courses=[], assignments=[], events=[], announcements=[])
    return Overview(
        status='connected' if connection.encrypted_token else 'reconnect_required',
        last_synced_at=connection.academic_synced_at,
        courses=list(db.scalars(select(AcademicCourse).where(AcademicCourse.user_id == owner)
                               .order_by(AcademicCourse.name, AcademicCourse.moodle_course_id))),
        assignments=list(db.scalars(select(AcademicAssignment).where(AcademicAssignment.user_id == owner)
                                   .order_by(AcademicAssignment.due_at.nulls_last(), AcademicAssignment.moodle_assignment_id))),
        events=list(db.scalars(select(AcademicEvent).where(AcademicEvent.user_id == owner)
                              .order_by(AcademicEvent.starts_at, AcademicEvent.source, AcademicEvent.moodle_event_id))),
        announcements=list(db.scalars(select(AcademicAnnouncement).where(AcademicAnnouncement.user_id == owner)
                                     .order_by(AcademicAnnouncement.published_at.desc(), AcademicAnnouncement.moodle_discussion_id))),
    )


@router.put('/announcements/{discussion_id}/read', status_code=204, response_class=Response)
def mark_read(discussion_id: Annotated[int, Path(gt=0, le=2**63 - 1)], db: DatabaseSession, user: CurrentUser):
    item = db.get(AcademicAnnouncement, (user.id, discussion_id))
    if item is None:
        raise HTTPException(404, 'Announcement not found.')
    if item.read_at is None:
        db.execute(update(AcademicAnnouncement).where(
            AcademicAnnouncement.user_id == user.id, AcademicAnnouncement.moodle_discussion_id == discussion_id,
            AcademicAnnouncement.read_at.is_(None),
        ).values(read_at=datetime.now(timezone.utc)))
        db.commit()
    return Response(status_code=204)
