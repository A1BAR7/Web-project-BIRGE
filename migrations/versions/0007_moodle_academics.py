"""Store the academic snapshot from each Moodle connection."""

from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def _owner(*, primary_key=True, connection=False):
    identifier = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    foreign_key = (sa.ForeignKey('moodle_connections.user_id', ondelete='CASCADE'),) if connection else ()
    return sa.Column('user_id', identifier, *foreign_key, primary_key=primary_key, nullable=False)


def _course_reference(*, nullable=False):
    return (
        sa.Column('moodle_course_id', sa.BigInteger(), nullable=nullable),
        sa.ForeignKeyConstraint(['user_id', 'moodle_course_id'],
                                ['academic_courses.user_id', 'academic_courses.moodle_course_id'], ondelete='CASCADE'),
    )


def upgrade():
    identifier = sa.BigInteger()
    timestamp = sa.DateTime(timezone=True)
    short_text = sa.String(255)
    url = sa.String(512)
    op.create_table(
        'academic_courses', _owner(connection=True), sa.Column('moodle_course_id', identifier, primary_key=True),
        sa.Column('name', short_text, nullable=False), sa.Column('short_name', short_text, nullable=False),
        sa.Column('url', url, nullable=False), sa.Column('updated_at', timestamp, nullable=False),
    )
    op.create_table(
        'academic_assignments', _owner(), sa.Column('moodle_assignment_id', identifier, primary_key=True),
        *_course_reference(), sa.Column('title', short_text, nullable=False),
        sa.Column('description', sa.Text(), nullable=False), sa.Column('due_at', timestamp),
        sa.Column('submission_status', sa.String(20), nullable=False), sa.Column('url', url, nullable=False),
        sa.CheckConstraint("submission_status IN ('unknown', 'submitted', 'not_submitted')"),
    )
    op.create_table(
        'academic_events', _owner(connection=True), sa.Column('source', sa.String(16), primary_key=True),
        sa.Column('moodle_event_id', identifier, primary_key=True), *_course_reference(nullable=True),
        sa.Column('title', short_text, nullable=False), sa.Column('event_type', sa.String(32), nullable=False),
        sa.Column('starts_at', timestamp, nullable=False), sa.Column('ends_at', timestamp, nullable=False),
        sa.Column('url', url, nullable=False), sa.CheckConstraint("source IN ('calendar', 'quiz')"),
    )
    op.create_table(
        'academic_announcements', _owner(), sa.Column('moodle_discussion_id', identifier, primary_key=True),
        *_course_reference(), sa.Column('title', short_text, nullable=False),
        sa.Column('content', sa.Text(), nullable=False), sa.Column('author', short_text, nullable=False),
        sa.Column('published_at', timestamp, nullable=False), sa.Column('url', url, nullable=False),
    )
    op.create_table(
        'academic_notifications',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True),
        _owner(primary_key=False, connection=True), sa.Column('dedupe_key', sa.String(160), nullable=False),
        sa.Column('notification_type', sa.String(32), nullable=False), sa.Column('title', short_text, nullable=False),
        sa.Column('message', sa.Text(), nullable=False), sa.Column('related_entity_id', sa.BigInteger()),
        sa.Column('is_read', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', timestamp, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('user_id', 'dedupe_key', name='uq_academic_notification_owner_key'),
    )
    for table in ('assignments', 'events', 'announcements'):
        op.create_index(f'ix_academic_{table}_course', f'academic_{table}', ['user_id', 'moodle_course_id'])
    op.create_index('ix_academic_events_start', 'academic_events', ['user_id', 'starts_at'])
    op.create_index('ix_academic_notifications_owner_read', 'academic_notifications', ['user_id', 'is_read'])


def downgrade():
    for table in ('notifications', 'announcements', 'events', 'assignments', 'courses'):
        op.drop_table(f'academic_{table}')
