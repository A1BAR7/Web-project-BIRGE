"""Update the stored metadata for the five replaced Däm images."""
from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


PHOTOS = (
    ('kapsalon.jpg', 'капсалон', 'капсолон', 'Капсалон', 'Капсалон'),
    ('pizza-margherita.jpg', 'маргарита', 'маргарита', 'Пицца Маргарита', 'Пицца Маргарита'),
    ('pizza-pepperoni.jpg', 'пепперони', 'пепперони', 'Пицца Пепперони', 'Пицца Пепперони'),
    ('chicken-pide.jpg', 'пиде', 'пиде', 'Пиде тауық етімен', 'Ірімшікті пиде — үлгі сурет'),
    ('hot-dog.jpg', 'хот-дог', 'хот-дог', 'Хот-дог', 'Жүгері қосылған хот-дог — үлгі сурет'),
)


def update_photos(new):
    items = sa.table('food_items', sa.column('image_url'), sa.column('image_kind'),
                     sa.column('image_alt'), sa.column('image_credit'), sa.column('image_source'))
    for filename, supplied, original, old_alt, new_alt in PHOTOS:
        op.execute(items.update().where(items.c.image_url == '/static/images/food/' + filename).values(
            image_kind='representative' if new else 'authentic',
            image_alt=new_alt if new else old_alt,
            image_credit='Жобаға берілген жаңа сурет' if new else 'Жобаға берілген фото',
            image_source=f'New photos.zip / {supplied}.jpeg' if new else f'Photo/{original}.jpg',
        ))


def upgrade():
    update_photos(new=True)


def downgrade():
    update_photos(new=False)
