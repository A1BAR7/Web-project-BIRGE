"""Connect an SDU Moodle account to the authenticated BIRGE user."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.database import DatabaseSession
from app.dependencies import CurrentUser
from app.models import MoodleConnection
from app.routers.auth import reserve_login_attempt
from app.services import academic_jobs, browser_push, moodle, moodle_sync
from app.services.academic_jobs import SyncResult


class MoodleRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, 'Enter a valid Moodle username and password.') from None

        return handle


router = APIRouter(prefix='/moodle', tags=['Moodle'], route_class=MoodleRoute)


class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)

    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: SecretStr = Field(min_length=1, max_length=256)


class ConnectionStatus(BaseModel):
    status: Literal['disconnected', 'connected', 'reconnect_required']
    configured: bool
    moodle_username: str | None = None
    last_synced_at: datetime | None = None


def _status(connection):
    configured = moodle.token_cipher() is not None
    if connection is None:
        return ConnectionStatus(status='disconnected', configured=configured)
    synced = connection.last_synced_at
    return ConnectionStatus(
        status='connected' if connection.encrypted_token else 'reconnect_required',
        configured=configured,
        moodle_username=connection.moodle_username,
        last_synced_at=synced.astimezone(timezone.utc) if synced.tzinfo else synced.replace(tzinfo=timezone.utc),
    )


def _cipher():
    cipher = moodle.token_cipher()
    if cipher is None:
        raise HTTPException(503, 'Moodle is not configured.')
    return cipher


def _commit(db, write_academics=None):
    try:
        if write_academics is not None:
            db.flush()  # Check the connection version before changing a user's academic data.
            write_academics()
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        raise HTTPException(409, 'Moodle connection changed. Refresh the status and try again.') from None


def _save_account(connection, account):
    connection.moodle_user_id = account.user_id
    connection.moodle_username = account.username
    connection.course_count = account.course_count
    connection.last_synced_at = datetime.now(timezone.utc)


@router.get('/status', response_model=ConnectionStatus)
def status(db: DatabaseSession, user: CurrentUser):
    return _status(db.get(MoodleConnection, user.id))


@router.post('/connect', response_model=ConnectionStatus)
def connect(credentials: Credentials, request: Request, db: DatabaseSession, user: CurrentUser):
    loopback = {'localhost', '127.0.0.1', '::1'}
    is_local = request.url.hostname in loopback and request.client and request.client.host in loopback
    if request.url.scheme != 'https' and not is_local:
        raise HTTPException(400, 'Use HTTPS to connect Moodle.')
    cipher = _cipher()
    connection = db.get(MoodleConnection, user.id)
    if connection and connection.encrypted_token:
        raise HTTPException(409, 'Disconnect the current Moodle account first.')
    reserve_login_attempt(f'moodle:{request.client.host if request.client else "unknown"}')
    try:
        with moodle.http_client() as client:
            token = moodle.issue_token(client, credentials.username, credentials.password.get_secret_value())
            account = moodle.read_account(client, token)
    except moodle.MoodleLoginRejected:
        raise HTTPException(422, 'Moodle rejected the username or password.') from None
    except moodle.MoodleRateLimited:
        raise HTTPException(429, 'Moodle is rate limiting requests.') from None
    except moodle.MoodleError:
        raise HTTPException(502, 'Moodle is temporarily unavailable.') from None
    different_account = connection is not None and connection.moodle_user_id != account.user_id
    if connection is None:
        connection = MoodleConnection(user_id=user.id)
        db.add(connection)
    _save_account(connection, account)
    connection.encrypted_token = cipher.encrypt(token.encode('utf-8')).decode('ascii')
    connection.next_academic_sync_at = None
    connection.sync_lease_id = connection.sync_lease_until = None
    if different_account:
        connection.academic_synced_at = None
    _commit(db, (lambda: moodle_sync.purge(db, user.id)) if different_account else None)
    return _status(connection)


@router.post('/sync', response_model=ConnectionStatus)
def sync(db: DatabaseSession, user: CurrentUser, background: BackgroundTasks):
    owner = user.id
    try:
        result = academic_jobs.synchronize(db, owner)
    except (IntegrityError, StaleDataError):
        db.rollback()
        result = SyncResult.CHANGED
    if result in (SyncResult.SKIPPED, SyncResult.UNCONFIGURED):
        connection = db.get(MoodleConnection, owner)
        if connection is None or connection.encrypted_token is None:
            raise HTTPException(409, 'Connect Moodle before syncing.')
        if result == SyncResult.SKIPPED:
            raise HTTPException(409, 'Moodle synchronization is already running.')
    errors = {
        SyncResult.CHANGED: (409, 'Moodle connection changed. Refresh the status and try again.'),
        SyncResult.UNCONFIGURED: (503, 'Moodle is not configured.'),
        SyncResult.UNREADABLE: (503, 'The Moodle encryption key cannot read this connection.'),
        SyncResult.RATE_LIMITED: (429, 'Moodle is rate limiting requests.'),
        SyncResult.FAILED: (502, 'Moodle is temporarily unavailable.'),
    }
    if result in errors:
        raise HTTPException(*errors[result])
    if result == SyncResult.SYNCED and browser_push.settings():
        background.add_task(browser_push.dispatch, db.get_bind(), owner, 10)
    return _status(db.get(MoodleConnection, owner))


@router.delete('/disconnect', status_code=204, response_class=Response)
def disconnect(db: DatabaseSession, user: CurrentUser):
    connection = db.get(MoodleConnection, user.id)
    if connection is not None:
        moodle_sync.purge(db, user.id)
        db.delete(connection)
        _commit(db)
    return Response(status_code=204)
