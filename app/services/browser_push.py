"""Deliver queued notifications to recognized browser push services."""

from base64 import b64decode, urlsafe_b64encode
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import json
import os
import re
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    AcademicAnnouncement, AcademicAssignment, AcademicEvent, AcademicNotification, MoodleConnection,
    PushDelivery, PushSubscription, User,
)
from app.services.notifications import CAMPUS_TYPES, as_utc, now_utc


MAX_ATTEMPTS = 3


def _decode(key):
    return b64decode(key + '=' * (-len(key) % 4), altchars=b'-_', validate=True)


def valid_endpoint(value):
    if not value.isascii() or not re.fullmatch(r'https://[^\s\\]+', value):
        return False
    try:
        url = urlsplit(value)
        host = url.hostname or ''
        if url.port not in (None, 443) or url.username is not None or url.password is not None or url.fragment:
            return False
    except ValueError:
        return False
    if not re.fullmatch(r'[a-z0-9.-]+', host) or not url.path or url.path == '/':
        return False
    if host in {'fcm.googleapis.com', 'android.googleapis.com'}:
        return url.path.startswith('/fcm/send/')
    if host == 'updates.push.services.mozilla.com':
        return url.path.startswith('/wpush/')
    return host == 'web.push.apple.com' or host.endswith(('.push.apple.com', '.notify.windows.com'))


def valid_keys(p256dh, auth):
    try:
        point = _decode(p256dh)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
        return len(point) == 65 and len(_decode(auth)) == 16
    except (TypeError, ValueError):
        return False


@dataclass(frozen=True)
class VapidSettings:
    private_key: ec.EllipticCurvePrivateKey
    public_key: str
    subject: str


def settings():
    raw = os.getenv('BIRGE_VAPID_PRIVATE_KEY', '').strip()
    subject = os.getenv('BIRGE_VAPID_SUBJECT', '').strip()
    try:
        if subject.startswith('https://'):
            contact = urlsplit(subject)
            if not re.fullmatch(r'https://[^\s\\]+', subject) or not contact.hostname or contact.username is not None or contact.fragment:
                return None
            if contact.port not in (None, 443):
                return None
        elif not re.fullmatch(r'mailto:[^\s@?]+@[^\s@?]+', subject):
            return None
        key_bytes = _decode(raw)
        if len(key_bytes) != 32:
            return None
        key = ec.derive_private_key(int.from_bytes(key_bytes, 'big'), ec.SECP256R1())
    except (TypeError, ValueError):
        return None
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return VapidSettings(key, urlsafe_b64encode(public).decode('ascii').rstrip('='), subject)


def send(subscription, notification_id, config):
    # Imported here so disabled push has no effect on in-app notifications.
    import requests
    from py_vapid import Vapid, VapidException
    from pywebpush import WebPushException, webpush

    class NoRedirectSession(requests.Session):
        def request(self, method, url, **kwargs):
            return super().request(method, url, **{**kwargs, 'allow_redirects': False})

    if not valid_endpoint(subscription.endpoint) or not valid_keys(subscription.p256dh, subscription.auth):
        return 'remove'
    tag = urlsafe_b64encode(sha256(str(notification_id).encode()).digest()[:18]).decode().rstrip('=')
    payload = json.dumps({'tag': tag, 'url': '/app/?notifications=1'})
    with NoRedirectSession() as session:
        session.trust_env = False
        try:
            # RFC 8292 permits an HTTPS contact. py-vapid's default validator only accepts mailto.
            signer = Vapid(private_key=config.private_key, conf={'no-strict': config.subject.startswith('https://')})
            response = webpush(
                subscription_info={'endpoint': subscription.endpoint,
                                   'keys': {'p256dh': subscription.p256dh, 'auth': subscription.auth}},
                data=payload, vapid_private_key=signer, vapid_claims={'sub': config.subject},
                headers={'Topic': tag}, ttl=900, timeout=7, requests_session=session,
            )
            return 'sent' if 200 <= response.status_code < 300 else 'reject'
        except WebPushException as error:
            code = error.response.status_code if error.response is not None else 0
            if code in (404, 410):
                return 'remove'
            return 'retry' if code == 429 or code >= 500 else 'reject'
        except requests.RequestException:
            return 'retry'
        except (TypeError, ValueError, VapidException):
            return 'reject'


def _wanted(db, notice, now):
    owner = db.get(User, notice.user_id)
    if owner is None or not owner.is_active:
        return False
    if notice.notification_type in CAMPUS_TYPES:
        return True
    connection = db.get(MoodleConnection, notice.user_id)
    if connection is None or not connection.encrypted_token:
        return False
    due = as_utc(notice.reminder_due_at)
    if due is not None and now >= due:
        return False
    prefix = (notice.activity_key or '').split('-', 1)[0]
    if prefix == 'a':
        current = db.get(AcademicAssignment, (notice.user_id, notice.related_entity_id))
        return current is not None and (
            due is None or (current.submission_status == 'not_submitted' and as_utc(current.due_at) == due)
        )
    if prefix == 'quiz':
        current = db.get(AcademicEvent, (notice.user_id, 'quiz', notice.related_entity_id))
        return current is not None and (
            due is None or (current.event_type == 'quiz_deadline' and as_utc(current.starts_at) == due)
        )
    if prefix == 'n':
        return db.get(AcademicAnnouncement, (notice.user_id, notice.related_entity_id)) is not None
    return due is None


def dispatch(bind, owner=None, limit=30):
    config = settings()
    if config is None:
        return 0
    ready_at = now_utc()
    with Session(bind) as db:
        db.execute(update(PushDelivery).where(PushDelivery.completed.is_(False),
                   PushDelivery.attempts >= MAX_ATTEMPTS, PushDelivery.next_attempt_at <= ready_at).values(completed=True))
        query = select(PushDelivery.notification_id, PushDelivery.subscription_id, PushDelivery.attempts).join(
            AcademicNotification, AcademicNotification.id == PushDelivery.notification_id,
        ).where(PushDelivery.completed.is_(False), PushDelivery.attempts < MAX_ATTEMPTS,
                PushDelivery.next_attempt_at <= ready_at).order_by(PushDelivery.next_attempt_at).limit(limit)
        if owner is not None:
            query = query.where(AcademicNotification.user_id == owner)
        available = list(db.execute(query))
        db.commit()
        sent = 0
        for notice_id, device_id, attempts in available:
            pair = (PushDelivery.notification_id == notice_id, PushDelivery.subscription_id == device_id)
            claimed = db.execute(update(PushDelivery).where(
                *pair, PushDelivery.attempts == attempts, PushDelivery.completed.is_(False),
                PushDelivery.next_attempt_at <= now_utc(),
            ).values(attempts=attempts + 1, next_attempt_at=now_utc() + timedelta(seconds=60))).rowcount
            db.commit()
            if not claimed:
                continue
            notice = db.get(AcademicNotification, notice_id)
            device = db.get(PushSubscription, device_id)
            pending = notice and device and device.user_id == notice.user_id and _wanted(db, notice, now_utc())
            if pending:
                db.expunge(device)
            db.commit()
            result = send(device, notice_id, config) if pending else 'reject'
            if result == 'remove':
                current = db.get(PushSubscription, device_id)
                if current is not None and current.endpoint == device.endpoint and current.auth == device.auth:
                    db.delete(current)
            else:
                db.execute(update(PushDelivery).where(*pair, PushDelivery.attempts == attempts + 1).values(
                    completed=result != 'retry' or attempts + 1 >= MAX_ATTEMPTS,
                    next_attempt_at=now_utc() + timedelta(minutes=2 ** attempts),
                ))
            db.commit()
            sent += int(result == 'sent')
        return sent
