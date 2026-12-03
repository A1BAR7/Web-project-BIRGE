"""Store uploaded Lost & Found images in PostgreSQL for ephemeral hosts.

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('lost_item_images', sa.Column('content_type', sa.String(length=20), nullable=True))
    op.add_column('lost_item_images', sa.Column('data', sa.LargeBinary(), nullable=True))


def downgrade():
    op.drop_column('lost_item_images', 'data')
    op.drop_column('lost_item_images', 'content_type')
