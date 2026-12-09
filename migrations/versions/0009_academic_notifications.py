"""Add reminder preferences, notification targets and Web Push delivery state."""

from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    identifier = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    timestamp = sa.DateTime(timezone=True)
    op.add_column('academic_events', sa.Column('available_at', timestamp))
    op.add_column('academic_events', sa.Column('availability_notice_pending', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('academic_notifications', sa.Column('activity_key', sa.String(40)))
    op.add_column('academic_notifications', sa.Column('reminder_due_at', timestamp))
    op.create_table(
        'notification_preferences', sa.Column('user_id', identifier, sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('reminder_minutes', sa.JSON(), nullable=False),
    )
    op.create_table(
        'push_subscriptions', sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('user_id', identifier, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('endpoint', sa.String(2048), nullable=False, unique=True),
        sa.Column('p256dh', sa.String(100), nullable=False), sa.Column('auth', sa.String(32), nullable=False),
    )
    op.create_index('ix_push_subscriptions_user_id', 'push_subscriptions', ['user_id'])
    op.create_table(
        'push_deliveries',
        sa.Column('notification_id', identifier, sa.ForeignKey('academic_notifications.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('subscription_id', sa.String(32), sa.ForeignKey('push_subscriptions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('completed', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('next_attempt_at', timestamp, nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_push_deliveries_pending', 'push_deliveries', ['completed', 'next_attempt_at'])


def downgrade():
    for name in ('push_deliveries', 'push_subscriptions', 'notification_preferences'):
        op.drop_table(name)
    op.drop_column('academic_notifications', 'reminder_due_at')
    op.drop_column('academic_notifications', 'activity_key')
    op.drop_column('academic_events', 'availability_notice_pending')
    op.drop_column('academic_events', 'available_at')
