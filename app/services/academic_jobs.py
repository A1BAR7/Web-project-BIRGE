"""Durable claims shared by manual and scheduled Moodle synchronization."""

import asyncio
from datetime import timedelta
from enum import StrEnum
from uuid import uuid4

from cryptography.fernet import InvalidToken
from sqlalchemy import exists, or_, select, update

from app.models import MoodleConnection, User
from app.services import moodle, moodle_sync, notifications
from app.services.notifications import now_utc


SYNC_INTERVAL = timedelta(minutes=30)
RETRY_INTERVAL = timedelta(minutes=5)
# Moodle collection has a 100-second deadline. The remainder covers the local commit.
LEASE_INTERVAL = timedelta(seconds=150)


class SyncResult(StrEnum):
    SYNCED = 'synced'
    SKIPPED = 'skipped'
    CHANGED = 'changed'
    RECONNECT = 'reconnect_required'
    UNCONFIGURED = 'unconfigured'
    UNREADABLE = 'unreadable'
    RATE_LIMITED = 'rate_limited'
    FAILED = 'failed'


def _active_owner():
    return exists(select(User.id).where(User.id == MoodleConnection.user_id, User.is_active.is_(True)))


def _due(now):
    return or_(MoodleConnection.next_academic_sync_at.is_(None), MoodleConnection.next_academic_sync_at <= now)


def _unclaimed(now):
    return or_(MoodleConnection.sync_lease_until.is_(None), MoodleConnection.sync_lease_until <= now)


def due_owners(db, limit):
    now = now_utc()
    return list(db.scalars(select(MoodleConnection.user_id).where(
        MoodleConnection.encrypted_token.is_not(None), _active_owner(), _due(now), _unclaimed(now),
    ).order_by(MoodleConnection.next_academic_sync_at.nulls_first(), MoodleConnection.user_id).limit(limit)))


def _claim(db, owner, due_only):
    now = now_utc()
    lease = uuid4().hex
    statement = update(MoodleConnection).where(
        MoodleConnection.user_id == owner, MoodleConnection.encrypted_token.is_not(None),
        _active_owner(), _unclaimed(now),
    )
    if due_only:
        statement = statement.where(_due(now))
    row = db.execute(statement.values(
        sync_lease_id=lease, sync_lease_until=now + LEASE_INTERVAL, version=uuid4().hex,
    ).returning(MoodleConnection.encrypted_token, MoodleConnection.moodle_user_id, MoodleConnection.academic_synced_at)
        .execution_options(synchronize_session=False)).one_or_none()
    db.commit()
    return (lease, row) if row else None


def _complete(db, owner, lease, had_snapshot, result, snapshot=None):
    now = now_utc()
    version = uuid4().hex
    delay = RETRY_INTERVAL if result == SyncResult.FAILED else SYNC_INTERVAL
    changes = {
        'sync_lease_id': None, 'sync_lease_until': None, 'version': version,
        'next_academic_sync_at': now + delay,
    }
    if result == SyncResult.RECONNECT:
        changes['encrypted_token'] = None
    if snapshot is not None:
        changes.update(
            moodle_username=snapshot.account.username, course_count=snapshot.account.course_count,
            last_synced_at=now, academic_synced_at=now,
        )
    # This write both fences out stale workers and keeps the connection locked until the snapshot commits.
    touched = db.execute(update(MoodleConnection).where(
        MoodleConnection.user_id == owner, MoodleConnection.sync_lease_id == lease,
        MoodleConnection.sync_lease_until > now, _active_owner(),
    ).values(**changes).execution_options(synchronize_session=False)).rowcount
    if not touched:
        db.rollback()
        return SyncResult.CHANGED
    if snapshot is not None:
        before = notifications.previous_state(db, owner)
        moodle_sync.persist(db, owner, snapshot)
        notifications.after_sync(db, owner, before, had_snapshot, version, now)
    db.commit()
    return result


def synchronize(db, owner, *, due_only=False):
    cipher = moodle.token_cipher()
    if cipher is None:
        return SyncResult.UNCONFIGURED
    claimed = _claim(db, owner, due_only)
    if claimed is None:
        return SyncResult.SKIPPED
    lease, (ciphertext, moodle_user_id, last_sync) = claimed
    snapshot = None
    try:
        token = cipher.decrypt(ciphertext.encode('ascii')).decode('utf-8')
        snapshot = asyncio.run(moodle_sync.collect(token, moodle_user_id))
        result = SyncResult.SYNCED
    except (InvalidToken, UnicodeError):
        result = SyncResult.UNREADABLE
    except moodle.MoodleTokenRejected:
        result = SyncResult.RECONNECT
    except moodle.MoodleRateLimited:
        result = SyncResult.RATE_LIMITED
    except moodle.MoodleError:
        result = SyncResult.FAILED
    return _complete(db, owner, lease, last_sync is not None, result, snapshot)
