"""Offer both campus pickup points for the Red Canteen menu."""
from alembic import op
import sqlalchemy as sa


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def rename(before, after):
    points = sa.table('pickup_locations', sa.column('name', sa.String()))
    op.execute(points.update().where(points.c.name == before).values(name=after))


def upgrade():
    rename('Red Canteen', 'SDU RedCanteen')
    rename('Food Court', 'SDU FoodCourt')
    op.execute("""
        INSERT INTO food_pickup_locations (food_id, pickup_location_id)
        SELECT food_items.id, pickup_locations.id
        FROM food_items
        JOIN restaurants ON restaurants.id = food_items.restaurant_id
        CROSS JOIN pickup_locations
        WHERE restaurants.name = 'SDU-Red canteen'
          AND pickup_locations.name IN ('SDU RedCanteen', 'SDU FoodCourt')
          AND NOT EXISTS (
              SELECT 1 FROM food_pickup_locations
              WHERE food_id = food_items.id AND pickup_location_id = pickup_locations.id
          )
    """)


def downgrade():
    # Both locations already existed at 0011. Keep menu assignments made since upgrading.
    rename('SDU RedCanteen', 'Red Canteen')
    rename('SDU FoodCourt', 'Food Court')
