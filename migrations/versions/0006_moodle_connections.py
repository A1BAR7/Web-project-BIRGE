"""Store per-user Moodle connections."""

from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'moodle_connections',
        sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'),
                  sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('moodle_user_id', sa.BigInteger(), nullable=False),
        sa.Column('moodle_username', sa.String(255), nullable=False),
        sa.Column('encrypted_token', sa.Text()),
        sa.Column('course_count', sa.Integer(), nullable=False),
        sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('version', sa.String(32), nullable=False),
    )


def downgrade():
    op.drop_table('moodle_connections')
