"""Make due academic reminders and drain the Web Push queue on demand."""

from sqlalchemy import select

from app.database import session_factory
from app.models import MoodleConnection, User
from app.services import browser_push, notifications


def generate_due(factory):
    with factory() as db:
        owners = list(db.scalars(select(MoodleConnection.user_id).join(User, User.id == MoodleConnection.user_id).where(
            User.is_active.is_(True), MoodleConnection.academic_synced_at.is_not(None), MoodleConnection.encrypted_token.is_not(None),
        ).order_by(MoodleConnection.user_id)))
    for owner in owners:
        with factory.begin() as db:
            connection = db.scalar(select(MoodleConnection).join(User, User.id == MoodleConnection.user_id).where(
                MoodleConnection.user_id == owner, User.is_active.is_(True),
                MoodleConnection.academic_synced_at.is_not(None), MoodleConnection.encrypted_token.is_not(None),
            ).with_for_update(of=MoodleConnection))
            if connection:
                notifications.refresh_due(db, owner)
    return len(owners)


def main():
    factory = session_factory()
    owners = generate_due(factory)
    with factory() as db:
        bind = db.get_bind()
    print(f'Checked {owners} linked accounts. Web Push sent: {browser_push.dispatch(bind, limit=100)}.')


if __name__ == '__main__':
    main()
