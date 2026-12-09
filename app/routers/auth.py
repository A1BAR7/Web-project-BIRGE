from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, or_, select

from app.database import DatabaseSession
from app.dependencies import AdminUser, BearerToken, CurrentUser
from app.models import PushSubscription, RevokedToken, User
from app.schemas import ProfileUpdate, Token, UserAdminUpdate, UserRead, UserRegister
from app.security import AuthConfigError, create_access_token, decode_access_token, hash_password, verify_password
from app.services.core import get_or_404

router = APIRouter(tags=['Auth'])
LOGIN_LIMIT = 8
LOGIN_WINDOW = 300
login_attempts: dict[str, tuple[int, float]] = {}
login_lock = Lock()


@router.post('/auth/register', status_code=201, response_model=UserRead)
def register(body: UserRegister, db: DatabaseSession):
    taken = db.scalar(select(User.id).where(or_(User.email == body.email, User.username == body.username)))
    if taken is not None:
        raise HTTPException(409, 'Email or username is already registered')
    # New accounts are always regular users; admins are created with scripts/create_admin.py.
    user = User(email=body.email, username=body.username, hashed_password=hash_password(body.password))
    db.add(user)
    db.commit()  # a concurrent duplicate hits the unique constraint and becomes a 409 in main.py
    return user



def reserve_login_attempt(source):
    now = monotonic()
    with login_lock:
        count, expires = login_attempts.get(source, (0, now + LOGIN_WINDOW))
        if expires <= now:
            count, expires = 0, now + LOGIN_WINDOW
        if count >= LOGIN_LIMIT:
            raise HTTPException(429, 'Too many login attempts. Try again later.',
                                headers={'Retry-After': str(max(1, int(expires - now) + 1))})
        if len(login_attempts) >= 4096 and source not in login_attempts:
            for key, (_, deadline) in list(login_attempts.items()):
                if deadline <= now:
                    login_attempts.pop(key)
            if len(login_attempts) >= 4096:
                raise HTTPException(429, 'Too many login attempts. Try again later.',
                                    headers={'Retry-After': str(LOGIN_WINDOW)})
        login_attempts[source] = (count + 1, expires)


@router.post('/auth/login', response_model=Token)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DatabaseSession, request: Request):
    """Log in with email or username; the form field is called `username` (OAuth2 standard)."""
    login_name = form.username.strip().lower()
    source = request.client.host if request.client else 'unknown'
    reserve_login_attempt(source)
    user = None
    if 0 < len(login_name) <= 254 and '\x00' not in login_name and len(form.password) <= 128:
        user = db.scalar(select(User).where(or_(User.email == login_name, User.username == login_name)))
    if not verify_password(form.password[:128], user.hashed_password if user else None):
        raise HTTPException(401, 'Incorrect email/username or password', headers={'WWW-Authenticate': 'Bearer'})
    with login_lock:
        login_attempts.pop(source, None)
    if not user.is_active:
        raise HTTPException(403, 'Inactive user')
    try:
        token, expires_in = create_access_token(user.id)
    except AuthConfigError as error:
        raise HTTPException(503, str(error)) from None
    return Token(access_token=token, expires_in=expires_in)


@router.get('/auth/me', response_model=UserRead)
def me(user: CurrentUser):
    return user


@router.patch('/auth/me', response_model=UserRead)
def update_profile(body: ProfileUpdate, user: CurrentUser, db: DatabaseSession):
    username = body.username.lower()
    taken = db.scalar(select(User.id).where(User.username == username, User.id != user.id))
    if taken is not None:
        raise HTTPException(409, 'Username is already taken')
    user.username = username
    db.commit()
    return user


@router.post('/auth/logout', status_code=204)
def logout(token: BearerToken, user: CurrentUser, db: DatabaseSession, request: Request):
    credentials = decode_access_token(token)
    if credentials is None:
        raise HTTPException(401, 'Invalid or expired token')
    _, digest, expires_at = credentials
    get_or_404(db, User, user.id, lock=True)
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= datetime.now(timezone.utc)))
    device_id = request.headers.get('x-birge-push-device', '')
    if len(device_id) == 32:
        db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id, PushSubscription.id == device_id))
    db.merge(RevokedToken(digest=digest, expires_at=expires_at))
    db.commit()


@router.get('/users', response_model=list[UserRead])
def list_users(_admin: AdminUser, db: DatabaseSession):
    return list(db.scalars(select(User).order_by(User.id)))


@router.patch('/users/{user_id}', response_model=UserRead)
def update_user(user_id: int, body: UserAdminUpdate, admin: AdminUser, db: DatabaseSession):
    user = get_or_404(db, User, user_id, lock=True)
    if user.id == admin.id and (body.role == 'user' or body.is_active is False):
        raise HTTPException(409, 'Administrators cannot demote or deactivate themselves')
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    return user
