"""Enforce user ownership after the deployed image storage revision."""
from alembic import op
import sqlalchemy as sa


revision = '0003_ownership'
down_revision = '0003'
branch_labels = None
depends_on = None

OWNERS = (
    ('skill_requests', 'applicant_id', 'fk_request_applicant'),
    ('confession_likes', 'user_id', 'fk_like_user'),
    ('lost_items', 'owner_id', 'fk_lost_owner'),
    ('skills', 'owner_id', 'fk_skill_owner'),
    ('confessions', 'author_id', 'fk_confession_author'),
)


def upgrade():
    db = op.get_bind()
    for table, column, _ in OWNERS:
        has_orphans = db.scalar(sa.text(
            f'SELECT EXISTS (SELECT 1 FROM {table} WHERE NOT EXISTS '
            f'(SELECT 1 FROM users WHERE users.id = {table}.{column}))'
        ))
        if has_orphans:
            raise RuntimeError(f'Ownership migration stopped: {table} has records with missing users.')
    backup_sqlite_children()
    for table, column, constraint in OWNERS:
        with op.batch_alter_table(table) as batch:
            batch.create_foreign_key(constraint, 'users', [column], ['id'])
            batch.create_index(f'ix_{table}_{column}', [column])
    restore_sqlite_children()
    op.create_table('revoked_tokens',
                    sa.Column('digest', sa.String(64), primary_key=True),
                    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_revoked_tokens_expires_at', 'revoked_tokens', ['expires_at'])


def downgrade():
    op.drop_table('revoked_tokens')
    backup_sqlite_children()
    for table, column, constraint in reversed(OWNERS):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f'ix_{table}_{column}')
            batch.drop_constraint(constraint, type_='foreignkey')
    restore_sqlite_children()


def backup_sqlite_children():
    # SQLite's batch table replacement can cascade deletes to existing children.
    if op.get_context().dialect.name == 'sqlite':
        for table in ('lost_item_images', 'skill_requests', 'confession_likes'):
            op.execute(f'CREATE TEMP TABLE saved_{table} AS SELECT * FROM {table}')


def restore_sqlite_children():
    if op.get_context().dialect.name == 'sqlite':
        for table in ('lost_item_images', 'skill_requests', 'confession_likes'):
            op.execute(f'INSERT OR IGNORE INTO {table} SELECT * FROM saved_{table}')
            op.execute(f'DROP TABLE saved_{table}')
