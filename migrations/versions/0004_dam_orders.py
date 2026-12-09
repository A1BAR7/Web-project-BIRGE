"""Add Däm providers, fulfillment locations, and orders."""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003_ownership'
branch_labels = None
depends_on = None
identifier = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')


def upgrade():
    restaurants = op.create_table(
        'restaurants',
        sa.Column('id', identifier, primary_key=True),
        sa.Column('name', sa.String(100), nullable=False, unique=True),
        sa.Column('fulfillment_type', sa.String(8), nullable=False),
        sa.Column('opens_at', sa.Time(), nullable=False, server_default='09:00:00'),
        sa.Column('closes_at', sa.Time(), nullable=False, server_default='18:00:00'),
        sa.Column('prep_minutes', sa.Integer(), nullable=False, server_default='15'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("fulfillment_type IN ('pickup', 'delivery')", name='ck_restaurant_fulfillment'),
        sa.CheckConstraint('opens_at < closes_at AND prep_minutes BETWEEN 1 AND 720', name='ck_restaurant_hours'),
    )
    locations = op.create_table(
        'pickup_locations',
        sa.Column('id', identifier, primary_key=True),
        sa.Column('name', sa.String(100), nullable=False, unique=True),
        sa.Column('address', sa.String(100), nullable=False),
        sa.Column('floor', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.bulk_insert(locations, [
        {'name': 'Red Canteen', 'address': 'SDU University', 'floor': 1},
        {'name': 'Food Court', 'address': 'SDU University', 'floor': 3},
    ])
    for name, kind in [('SDU-Red canteen', 'pickup'), ('Injoo', 'delivery'), ('Maki Maki', 'delivery')]:
        op.execute(restaurants.insert().values(name=name, fulfillment_type=kind))
    op.execute("""
        INSERT INTO restaurants (name, fulfillment_type)
        SELECT DISTINCT canteen, 'delivery' FROM food_items
        WHERE canteen NOT IN (SELECT name FROM restaurants)
    """)
    op.add_column('food_items', sa.Column('restaurant_id', identifier))
    op.execute('UPDATE food_items SET restaurant_id = '
               '(SELECT id FROM restaurants WHERE restaurants.name = food_items.canteen)')
    with op.batch_alter_table('food_items') as batch:
        batch.drop_constraint('ck_food_price', type_='check')
        batch.alter_column('price', existing_type=sa.Float(53), type_=sa.Numeric(10, 2),
                           postgresql_using='price::numeric(10, 2)')
        batch.create_check_constraint('ck_food_price', 'price > 0 AND price <= 99999999.99')
        batch.alter_column('restaurant_id', existing_type=identifier, nullable=False)
        batch.create_foreign_key('fk_food_restaurant', 'restaurants', ['restaurant_id'], ['id'])
        batch.create_index('ix_food_items_restaurant_id', ['restaurant_id'])

    op.create_table(
        'food_pickup_locations',
        sa.Column('food_id', identifier, sa.ForeignKey('food_items.id', name='fk_food_pickup_food', ondelete='CASCADE'), primary_key=True),
        sa.Column('pickup_location_id', identifier, sa.ForeignKey('pickup_locations.id'), primary_key=True),
    )
    op.execute("""
        INSERT INTO food_pickup_locations (food_id, pickup_location_id)
        SELECT food_items.id, pickup_locations.id FROM food_items CROSS JOIN pickup_locations
        WHERE food_items.canteen = 'SDU-Red canteen'
          AND (pickup_locations.name = 'Red Canteen'
               OR (pickup_locations.name = 'Food Court' AND food_items.id = 10006))
    """)
    op.create_table(
        'orders',
        sa.Column('id', identifier, primary_key=True),
        sa.Column('user_id', identifier, sa.ForeignKey('users.id'), nullable=False),
        sa.Column('restaurant_id', identifier, sa.ForeignKey('restaurants.id'), nullable=False),
        sa.Column('pickup_location_id', identifier, sa.ForeignKey('pickup_locations.id')),
        sa.Column('request_key', sa.String(36), nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('fulfillment_type', sa.String(8), nullable=False),
        sa.Column('order_type', sa.String(9), nullable=False),
        sa.Column('scheduled_at', sa.DateTime(timezone=True)),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        sa.Column('total_price', sa.Numeric(15, 2), nullable=False),
        sa.Column('address', sa.String(100), nullable=False),
        sa.Column('delivery_meeting_point', sa.String(20)),
        sa.Column('delivery_instructions', sa.String(300)),
        sa.Column('notes', sa.String(300)),
        sa.Column('payment_method', sa.String(20), nullable=False, server_default='payment_on_receipt'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('user_id', 'request_key', name='uq_order_request'),
        sa.CheckConstraint("fulfillment_type IN ('pickup', 'delivery')", name='ck_order_fulfillment'),
        sa.CheckConstraint("order_type IN ('asap', 'scheduled')", name='ck_order_type'),
        sa.CheckConstraint("(order_type = 'scheduled') = (scheduled_at IS NOT NULL)", name='ck_order_schedule'),
        sa.CheckConstraint("status IN ('pending', 'confirmed', 'preparing', 'ready_for_pickup', "
                           "'out_for_delivery', 'completed', 'cancelled')", name='ck_order_status'),
        sa.CheckConstraint('total_price > 0', name='ck_order_total'),
    )
    for column in ('restaurant_id', 'scheduled_at', 'status'):
        op.create_index(f'ix_orders_{column}', 'orders', [column])
    op.create_table(
        'order_items',
        sa.Column('id', identifier, primary_key=True),
        sa.Column('order_id', identifier, sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
        sa.Column('food_id', identifier, sa.ForeignKey('food_items.id', ondelete='SET NULL')),
        sa.Column('food_name', sa.String(100), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_price', sa.Numeric(10, 2), nullable=False),
        sa.Column('subtotal', sa.Numeric(13, 2), nullable=False),
        sa.CheckConstraint('quantity BETWEEN 1 AND 99', name='ck_order_item_quantity'),
        sa.CheckConstraint('unit_price > 0 AND subtotal = round(unit_price * quantity, 2)', name='ck_order_item_price'),
    )
    for column in ('food_id', 'order_id'):
        op.create_index(f'ix_order_items_{column}', 'order_items', [column])


def downgrade():
    op.drop_table('order_items')
    op.drop_table('orders')
    op.drop_table('food_pickup_locations')
    with op.batch_alter_table('food_items') as batch:
        batch.drop_index('ix_food_items_restaurant_id')
        batch.drop_constraint('fk_food_restaurant', type_='foreignkey')
        batch.drop_column('restaurant_id')
        batch.drop_constraint('ck_food_price', type_='check')
        batch.alter_column('price', existing_type=sa.Numeric(10, 2), type_=sa.Float(53))
        batch.create_check_constraint('ck_food_price', 'price > 0 AND price <= 1.7976931348623157e308')
    op.drop_table('pickup_locations')
    op.drop_table('restaurants')
