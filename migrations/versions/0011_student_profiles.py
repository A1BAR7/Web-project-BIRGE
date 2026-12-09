"""Store the editable SDU card and mascot outfit for each BIRGE user."""

from alembic import op
import sqlalchemy as sa


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'student_profiles',
        sa.Column('user_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
        sa.Column('full_name', sa.String(120), nullable=False),
        sa.Column('faculty', sa.String(120), nullable=False),
        sa.Column('major', sa.String(120), nullable=False),
        sa.Column('year', sa.Integer()),
        sa.Column('phone', sa.String(32), nullable=False),
        sa.Column('instagram', sa.String(31), nullable=False),
        sa.Column('student_id', sa.String(20), nullable=False),
        sa.Column('outfit', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id'),
    )


def downgrade():
    op.drop_table('student_profiles')
