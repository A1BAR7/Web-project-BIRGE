"""Däm validation, filtering and record management; assets are shared/read-only."""
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import func, select
from app.models import FoodItem, OrderItem, PickupLocation, Restaurant
from app.services.core import get_or_404, list_records

FOOD_IMAGES = Path(__file__).resolve().parents[2] / 'static/images/food'


def validate_image_url(value):
    prefix = '/static/images/food/'
    if not isinstance(value, str) or not value.startswith(prefix):
        raise ValueError('Use an existing local /static/images/food/ asset')
    filename = value[len(prefix):]
    if not filename or '/' in filename or '\\' in filename or filename in {'.', '..'}:
        raise ValueError('Invalid image filename')
    if Path(filename).suffix.lower() not in {'.svg', '.jpg', '.jpeg', '.png', '.webp'} or not (FOOD_IMAGES / filename).is_file():
        raise ValueError('Image asset does not exist')
    return value


def image_metadata(url, name):
    # Source manifest contains licensing/provenance for any downloaded photographs.
    import json
    manifest = FOOD_IMAGES / 'credits.json'
    credits = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
    info = credits.get(url.rsplit('/', 1)[-1], {})
    return {'image_kind': info.get('kind', 'placeholder'),
            'image_alt': info.get('alt', f'{name} — photo unavailable / Фото жоқ'),
            'image_credit': info.get('credit', ''), 'image_source': info.get('source', '')}


def list_food(db, canteen, category, search, min_price, max_price):
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(422, 'min_price must not exceed max_price')
    filters = []
    if min_price is not None:
        filters.append(FoodItem.price >= min_price)
    if max_price is not None:
        filters.append(FoodItem.price <= max_price)
    return [item for item in list_records(db, FoodItem, *filters)
            if (canteen is None or item.canteen.casefold() == canteen.casefold())
            and (category is None or item.category.casefold() == category.casefold())
            and (not search or search.casefold() in item.name.casefold())]


def create_food(db, body):
    item = FoodItem()
    save_food(db, item, body.model_dump(exclude_unset=True), defaults=body.model_dump())
    return item


def update_food(db, food_id, body):
    item = get_or_404(db, FoodItem, food_id, lock=True)
    save_food(db, item, body.model_dump(exclude_unset=True))
    return item


def save_food(db, item, changes, *, defaults=None):
    if any(value is None for value in changes.values()):
        raise HTTPException(422, 'Fields cannot be null')
    pickup_ids = changes.pop('pickup_location_ids', None)
    if defaults is not None:
        defaults.pop('pickup_location_ids')
        changes = defaults
    current_restaurant = item.restaurant
    if 'canteen' in changes:
        name = changes['canteen']
        restaurant = db.scalar(select(Restaurant).where(func.lower(Restaurant.name) == name.lower())
                               .order_by(Restaurant.id))
        if restaurant is None:
            restaurant = Restaurant(name=name, fulfillment_type='delivery')
            db.add(restaurant)
        item.restaurant = restaurant
    if pickup_ids is not None:
        locations = list(db.scalars(select(PickupLocation).where(
            PickupLocation.id.in_(pickup_ids), PickupLocation.is_active.is_(True),
        ).order_by(PickupLocation.id)))
        if len(locations) != len(set(pickup_ids)) or (locations and item.restaurant.fulfillment_type != 'pickup'):
            raise HTTPException(422, 'Select active pickup locations for a university canteen')
        item.pickup_locations = locations
    elif item.restaurant is not current_restaurant:
        item.pickup_locations = []
    for field, value in changes.items():
        setattr(item, field, value)
    if item.available and item.restaurant.fulfillment_type == 'pickup' and not item.pickup_locations:
        raise HTTPException(422, 'Available university food needs at least one pickup location')
    for field, value in image_metadata(item.image_url, item.name).items():
        setattr(item, field, value)
    db.add(item)
    db.commit()


def remove_food(db, food_id):
    item = get_or_404(db, FoodItem, food_id, lock=True)
    if db.scalar(select(OrderItem.id).where(OrderItem.food_id == food_id).limit(1)) is None:
        db.delete(item)
    else:
        item.available = False
    db.commit()
