"""Add anonymous comments to Ishimде."""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    identifier = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    op.create_table(
        'confession_comments',
        sa.Column('id', identifier, primary_key=True),
        sa.Column('post_id', identifier, sa.ForeignKey('confessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('author_id', identifier, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('text', sa.String(280), nullable=False),
    )
    for column in ('post_id', 'author_id'):
        op.create_index(f'ix_confession_comments_{column}', 'confession_comments', [column])


def downgrade():
    op.drop_table('confession_comments')
