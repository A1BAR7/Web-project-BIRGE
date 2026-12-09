"""Track academic refreshes and announcement reads."""

from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('moodle_connections', sa.Column('academic_synced_at', sa.DateTime(timezone=True)))
    op.add_column('academic_announcements', sa.Column('read_at', sa.DateTime(timezone=True)))
    op.execute("""
        UPDATE moodle_connections SET academic_synced_at = last_synced_at
        WHERE EXISTS (
            SELECT 1 FROM academic_courses WHERE academic_courses.user_id = moodle_connections.user_id
        ) OR EXISTS (
            SELECT 1 FROM academic_events WHERE academic_events.user_id = moodle_connections.user_id
        )
    """)


def downgrade():
    op.drop_column('academic_announcements', 'read_at')
    op.drop_column('moodle_connections', 'academic_synced_at')
