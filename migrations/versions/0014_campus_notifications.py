"""Share notifications across campus services and persist uploaded food photos."""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None

CONVENTION = {'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s'}


def change_owner(old, new):
    db = op.get_bind()
    sqlite = db.dialect.name == 'sqlite'
    if sqlite:
        op.execute('CREATE TEMP TABLE saved_push_deliveries AS SELECT * FROM push_deliveries')
    foreign_key = next(key for key in sa.inspect(db).get_foreign_keys('academic_notifications')
                       if key['constrained_columns'] == ['user_id'])
    name = foreign_key['name'] or f'fk_academic_notifications_user_id_{old}'
    with op.batch_alter_table('academic_notifications', naming_convention=CONVENTION) as batch:
        batch.drop_constraint(name, type_='foreignkey')
        batch.create_foreign_key(f'fk_academic_notifications_user_id_{new}', new,
                                 ['user_id'], ['id' if new == 'users' else 'user_id'],
                                 ondelete='CASCADE')
        if new == 'users':
            batch.add_column(sa.Column('contact_url', sa.String(100)))
        else:
            batch.drop_column('contact_url')
    if sqlite:
        op.execute('INSERT OR IGNORE INTO push_deliveries SELECT * FROM saved_push_deliveries')
        op.execute('DROP TABLE saved_push_deliveries')


def upgrade():
    change_owner('moodle_connections', 'users')
    op.create_table(
        'food_photos',
        sa.Column('food_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'),
                  sa.ForeignKey('food_items.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('content_type', sa.String(20), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
    )


def downgrade():
    op.execute("""UPDATE food_items SET image_url='/static/images/food/placeholder.svg',
        image_kind='placeholder', image_alt=name, image_credit='', image_source=''
        WHERE EXISTS (SELECT 1 FROM food_photos WHERE food_photos.food_id=food_items.id)""")
    op.drop_table('food_photos')
    op.execute("""DELETE FROM academic_notifications
        WHERE notification_type IN ('skill_request', 'skill_accepted', 'skill_rejected',
                                    'lost_contact', 'order_status')
           OR NOT EXISTS (SELECT 1 FROM moodle_connections
                          WHERE user_id=academic_notifications.user_id)""")
    change_owner('users', 'moodle_connections')
