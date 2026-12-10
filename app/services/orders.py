"""Däm checkout and order transitions."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import FoodItem, Order, OrderItem, Restaurant, User
from app.services.core import get_or_404


APP_TIMEZONE = ZoneInfo('Asia/Almaty')
SDU_ADDRESS = 'SDU University'
TERMINAL = {'completed', 'cancelled'}
STATUSES = ('pending', 'confirmed', 'preparing', 'ready_for_pickup',
            'out_for_delivery', 'completed', 'cancelled')


def now_utc():
    return datetime.now(timezone.utc)


def validate_schedule(body, restaurant, now):
    if not restaurant.is_active:
        raise HTTPException(409, 'This provider is currently unavailable')
    if body.order_type == 'scheduled' and body.scheduled_at is None:
        raise HTTPException(422, 'Select a date and time for the scheduled order')
    if body.order_type == 'asap' and body.scheduled_at is not None:
        raise HTTPException(422, 'Order Now does not take a scheduled time')
    earliest = now + timedelta(minutes=restaurant.prep_minutes)
    if body.scheduled_at is not None and body.scheduled_at < earliest:
        raise HTTPException(422, f'Select a time at least {restaurant.prep_minutes} minutes from now')
    local_time = (body.scheduled_at or now).astimezone(APP_TIMEZONE)
    opening = datetime.combine(local_time.date(), restaurant.opens_at, APP_TIMEZONE)
    closing = datetime.combine(local_time.date(), restaurant.closes_at, APP_TIMEZONE)
    if body.order_type == 'asap':
        if not opening <= local_time < closing or earliest >= closing:
            raise HTTPException(409, 'The provider cannot prepare an immediate order during its current hours')
    elif not opening + timedelta(minutes=restaurant.prep_minutes) <= local_time < closing:
        raise HTTPException(422, 'Select a time during operating hours that allows preparation after opening')
    return body.scheduled_at.astimezone(timezone.utc) if body.scheduled_at is not None else None


def fulfillment(body, foods, restaurant):
    if restaurant.fulfillment_type == 'pickup':
        if body.delivery_meeting_point or body.delivery_instructions:
            raise HTTPException(422, 'Delivery details are only accepted for delivery orders')
        for item in foods:
            location = next((location for location in item.pickup_locations
                             if location.is_active and location.id == body.pickup_location_id), None)
            if location is None:
                raise HTTPException(422, 'Select a pickup location available for every item')
        return location
    if body.pickup_location_id is not None or body.delivery_meeting_point != 'wifi_zone':
        raise HTTPException(422, 'Жеткізу орны ретінде SDU Wifi-zone таңдаңыз.')
    return None


def create_order(db, user, body):
    key = str(body.request_key)
    fingerprint = sha256(body.model_dump_json(exclude={'request_key'}).encode('utf-8')).hexdigest()
    prior = select(Order).where(Order.user_id == user.id, Order.request_key == key)

    def existing_order():
        order = db.scalar(prior)
        if order is not None and order.request_hash != fingerprint:
            raise HTTPException(409, 'This checkout request was already used for a different order')
        return order

    # Serialize retries for this customer. The unique constraint is the final safeguard.
    get_or_404(db, User, user.id, lock=True)
    order = existing_order()
    if order is not None:
        return order
    quantities = {line.food_id: line.quantity for line in body.items}
    if len(quantities) != len(body.items):
        raise HTTPException(422, 'Combine repeated food items into a single quantity')
    foods = list(db.scalars(select(FoodItem).where(FoodItem.id.in_(quantities))
                            .order_by(FoodItem.id).with_for_update()))
    if len(foods) != len(quantities):
        raise HTTPException(404, 'One or more menu items no longer exist')
    if not all(food.available for food in foods):
        raise HTTPException(409, 'One or more menu items are currently unavailable')
    restaurant_id = foods[0].restaurant_id
    if any(food.restaurant_id != restaurant_id for food in foods):
        raise HTTPException(422, 'Order items must come from the same provider')
    restaurant = get_or_404(db, Restaurant, restaurant_id, lock=True)
    scheduled_at = validate_schedule(body, restaurant, now_utc())
    location = fulfillment(body, foods, restaurant)
    lines = [
        OrderItem(food_id=food.id, food_name=food.name, quantity=quantities[food.id],
                  unit_price=food.price, subtotal=food.price * quantities[food.id])
        for food in foods
    ]
    order = Order(
        user_id=user.id, restaurant=restaurant, pickup_location=location,
        request_key=key, request_hash=fingerprint, fulfillment_type=restaurant.fulfillment_type,
        order_type=body.order_type, scheduled_at=scheduled_at, address=SDU_ADDRESS,
        delivery_meeting_point=body.delivery_meeting_point,
        delivery_instructions=body.delivery_instructions or None, notes=body.notes or None,
        total_price=sum((line.subtotal for line in lines), Decimal('0.00')), items=lines,
    )
    db.add(order)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        order = existing_order()
        if order is None:
            raise
    return order


def own_order(db, order_id, user, *, lock=False):
    order = get_or_404(db, Order, order_id, lock=lock)
    if order.user_id != user.id:
        raise HTTPException(404, 'Order not found')
    return order


def update_status(db, order, status, *, admin=False):
    next_status = {
        'pending': 'confirmed',
        'confirmed': 'preparing',
        'preparing': 'ready_for_pickup' if order.fulfillment_type == 'pickup' else 'out_for_delivery',
        'ready_for_pickup': 'completed',
        'out_for_delivery': 'completed',
    }.get(order.status)
    allowed = order.status not in TERMINAL and (
        (status == 'cancelled' and (admin or order.status == 'pending'))
        or (admin and status == next_status)
    )
    if not allowed:
        raise HTTPException(409, 'This status change is not allowed')
    order.status = status
    if admin:
        from app.services.notifications import notify

        labels = {
            'confirmed': 'Тапсырыс расталды',
            'preparing': 'Тапсырыс дайындалып жатыр',
            'ready_for_pickup': 'Тапсырысты алып кетуге болады',
            'out_for_delivery': 'Тапсырыс жеткізіліп жатыр',
            'completed': 'Тапсырыс аяқталды',
            'cancelled': 'Тапсырыс тоқтатылды',
        }
        notify(db, order.user_id, 'order_status', f'order_status:{order.id}:{status}',
               f'Däm · {labels[status]}', f'Тапсырыс {order.order_number}', f'order-{order.id}')
    db.commit()
    return order
