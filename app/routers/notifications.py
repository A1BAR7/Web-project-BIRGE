"""Authenticated notification inbox, reminders and per-browser subscriptions."""

from datetime import datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt
from sqlalchemy import delete, func, select, update

from app.database import DatabaseSession
from app.dependencies import CurrentUser
from app.models import AcademicNotification, MoodleConnection, NotificationPreference, PushSubscription, User
from app.services import browser_push, notifications


class NotificationRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, 'Invalid notification settings or request.') from None

        return handle


router = APIRouter(prefix='/notifications', tags=['Notifications'], route_class=NotificationRoute)


class Notice(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Annotated[str, BeforeValidator(str)]
    notification_type: str
    title: str
    message: str
    activity_key: str | None
    contact_url: str | None
    is_read: bool
    created_at: Annotated[datetime, BeforeValidator(notifications.as_utc)]


class Inbox(BaseModel):
    items: list[Notice]
    next_before: str | None


class Preferences(BaseModel):
    reminder_minutes: list[int]
    vapid_public_key: str | None


class PreferenceUpdate(BaseModel):
    reminder_minutes: list[Annotated[StrictInt, Field(ge=1, le=10080)]] = Field(max_length=8)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=86, max_length=100)
    auth: str = Field(min_length=22, max_length=32)


class Subscription(BaseModel):
    endpoint: str = Field(min_length=12, max_length=2048)
    keys: PushKeys


PositiveId = Annotated[int, Path(gt=0, le=2**63 - 1)]
DeviceId = Annotated[str, Field(pattern=r'^[0-9a-f]{32}$')]


class Device(BaseModel):
    id: DeviceId


def _preferences(db, owner):
    config = browser_push.settings()
    return Preferences(reminder_minutes=notifications.reminders_for(db, owner),
                       vapid_public_key=config.public_key if config else None)


@router.get('', response_model=Inbox)
def inbox(db: DatabaseSession, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=50)] = 20,
          before: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None):
    query = select(AcademicNotification).where(AcademicNotification.user_id == user.id)
    if before is not None:
        query = query.where(AcademicNotification.id < before)
    items = list(db.scalars(query.order_by(AcademicNotification.id.desc()).limit(limit + 1)))
    return Inbox(items=items[:limit], next_before=str(items[limit - 1].id) if len(items) > limit else None)


@router.get('/unread-count')
def unread_count(db: DatabaseSession, user: CurrentUser):
    return {'count': db.scalar(select(func.count()).select_from(AcademicNotification).where(
        AcademicNotification.user_id == user.id, AcademicNotification.is_read.is_(False),
    ))}


@router.post('/refresh', status_code=204, response_class=Response)
def refresh(db: DatabaseSession, user: CurrentUser, background: BackgroundTasks):
    connection = db.scalar(select(MoodleConnection).where(MoodleConnection.user_id == user.id).with_for_update())
    if connection and connection.encrypted_token and connection.academic_synced_at:
        notifications.refresh_due(db, user.id)
        db.commit()
    if browser_push.settings():
        background.add_task(browser_push.dispatch, db.get_bind(), user.id, 10)
    return Response(status_code=204)


@router.patch('/read-all', status_code=204, response_class=Response)
def read_all(db: DatabaseSession, user: CurrentUser):
    db.execute(update(AcademicNotification).where(AcademicNotification.user_id == user.id,
               AcademicNotification.is_read.is_(False)).values(is_read=True))
    db.commit()
    return Response(status_code=204)


@router.patch('/{notification_id}/read', status_code=204, response_class=Response)
def read(notification_id: PositiveId, db: DatabaseSession, user: CurrentUser):
    changed = db.execute(update(AcademicNotification).where(
        AcademicNotification.id == notification_id, AcademicNotification.user_id == user.id,
    ).values(is_read=True)).rowcount
    if not changed:
        raise HTTPException(404, 'Notification not found.')
    db.commit()
    return Response(status_code=204)


@router.get('/preferences', response_model=Preferences)
def preferences(db: DatabaseSession, user: CurrentUser):
    return _preferences(db, user.id)


@router.patch('/preferences', response_model=Preferences)
def change_preferences(body: PreferenceUpdate, db: DatabaseSession, user: CurrentUser):
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    db.merge(NotificationPreference(user_id=user.id, reminder_minutes=sorted(set(body.reminder_minutes), reverse=True)))
    db.commit()
    return _preferences(db, user.id)


@router.post('/push/subscribe', response_model=Device)
def subscribe(body: Subscription, db: DatabaseSession, user: CurrentUser):
    if not browser_push.settings():
        raise HTTPException(503, 'Browser push is not configured.')
    if not browser_push.valid_endpoint(body.endpoint) or not browser_push.valid_keys(body.keys.p256dh, body.keys.auth):
        raise HTTPException(422, 'Unsupported push subscription.')
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    device = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if device and device.user_id != user.id:
        raise HTTPException(409, 'Reset push for this browser before subscribing.')
    if device is None:
        count = db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == user.id))
        if count >= 8:
            raise HTTPException(409, 'Too many registered browsers.')
        device = PushSubscription(id=uuid4().hex, user_id=user.id, endpoint=body.endpoint)
        db.add(device)
    device.p256dh, device.auth = body.keys.p256dh, body.keys.auth
    db.commit()
    return Device(id=device.id)


@router.delete('/push/subscription', status_code=204, response_class=Response)
def unsubscribe(body: Device, db: DatabaseSession, user: CurrentUser):
    db.execute(delete(PushSubscription).where(PushSubscription.id == body.id, PushSubscription.user_id == user.id))
    db.commit()
    return Response(status_code=204)
