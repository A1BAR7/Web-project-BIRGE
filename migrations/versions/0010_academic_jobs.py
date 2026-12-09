"""Persist Moodle sync scheduling and per-connection leases."""

from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('moodle_connections', sa.Column('next_academic_sync_at', sa.DateTime(timezone=True)))
    op.add_column('moodle_connections', sa.Column('sync_lease_until', sa.DateTime(timezone=True)))
    op.add_column('moodle_connections', sa.Column('sync_lease_id', sa.String(32)))
    op.create_index('ix_moodle_connections_next_sync', 'moodle_connections', ['next_academic_sync_at'])


def downgrade():
    op.drop_index('ix_moodle_connections_next_sync', table_name='moodle_connections')
    for name in ('sync_lease_id', 'sync_lease_until', 'next_academic_sync_at'):
        op.drop_column('moodle_connections', name)
