from datetime import date, datetime, time, timedelta, timezone
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.database import DatabaseSession
from app.dependencies import AdminUser, CurrentUser
from app.models import Order, PickupLocation, Restaurant, User
from app.order_schemas import (
    AdminOrderList, AdminOrderRead, FulfillmentType, OrderCreate, OrderRead, OrderStatus,
    OrderStatusUpdate, PickupLocationRead, RestaurantRead, RestaurantUpdate,
)
from app.schemas import ActorId, MAX_IDENTIFIER
from app.services.core import apply_update, get_or_404
from app.services.orders import APP_TIMEZONE, STATUSES, create_order, own_order, update_status


router = APIRouter(tags=['Däm orders'])


@router.get('/pickup-locations', response_model=list[PickupLocationRead])
def pickup_locations(db: DatabaseSession):
    return list(db.scalars(select(PickupLocation).where(PickupLocation.is_active.is_(True))
                           .order_by(PickupLocation.floor, PickupLocation.id)))


@router.get('/restaurants', response_model=list[RestaurantRead])
def restaurants(db: DatabaseSession):
    return list(db.scalars(select(Restaurant).order_by(Restaurant.name)))


@router.patch('/admin/restaurants/{restaurant_id}', response_model=RestaurantRead)
def edit_restaurant(restaurant_id: ActorId, body: RestaurantUpdate, db: DatabaseSession, admin: AdminUser):
    restaurant = get_or_404(db, Restaurant, restaurant_id, lock=True)
    apply_update(restaurant, body)
    if restaurant.opens_at >= restaurant.closes_at:
        raise HTTPException(422, 'Closing time must be after opening time')
    db.commit()
    return restaurant


@router.post('/orders', response_model=OrderRead, status_code=201)
def place_order(body: OrderCreate, db: DatabaseSession, user: CurrentUser):
    return create_order(db, user, body)


@router.get('/orders/me', response_model=list[OrderRead])
def my_orders(db: DatabaseSession, user: CurrentUser):
    return list(db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc())))


@router.get('/orders/{order_id}', response_model=OrderRead)
def order_detail(order_id: ActorId, db: DatabaseSession, user: CurrentUser):
    return own_order(db, order_id, user)


@router.patch('/orders/{order_id}/cancel', response_model=OrderRead)
def cancel_order(order_id: ActorId, db: DatabaseSession, user: CurrentUser):
    return update_status(db, own_order(db, order_id, user, lock=True), 'cancelled')


@router.get('/admin/orders', response_model=AdminOrderList)
def admin_orders(db: DatabaseSession, admin: AdminUser, status: OrderStatus | None = None,
                 restaurant_id: ActorId | None = None, fulfillment_type: FulfillmentType | None = None,
                 order_date: date | None = None, number: str = Query('', max_length=24),
                 sort: Literal['scheduled', 'newest'] = 'scheduled'):
    query = select(Order).options(joinedload(Order.customer))
    if status:
        query = query.where(Order.status == status)
    if restaurant_id:
        query = query.where(Order.restaurant_id == restaurant_id)
    if fulfillment_type:
        query = query.where(Order.fulfillment_type == fulfillment_type)
    if order_date:
        if order_date in (date.min, date.max):
            raise HTTPException(422, 'Date is out of range')
        start = datetime.combine(order_date, time.min, APP_TIMEZONE)
        end = (start + timedelta(days=1)).astimezone(timezone.utc)
        order_time = func.coalesce(Order.scheduled_at, Order.created_at)
        query = query.where(order_time >= start.astimezone(timezone.utc), order_time < end)
    if number.strip():
        match = re.fullmatch(r'(?:DM-)?([0-9]+)', number.strip().upper())
        order_id = int(match[1]) if match else 0
        query = query.where(Order.id == (order_id if order_id <= MAX_IDENTIFIER else 0))
    if sort == 'scheduled':
        query = query.order_by(Order.scheduled_at.asc().nulls_last())
    orders = list(db.scalars(query.order_by(Order.id.desc())))
    counts = dict.fromkeys(STATUSES, 0)
    counts.update(dict(db.execute(select(Order.status, func.count()).group_by(Order.status)).all()))
    return {'orders': orders, 'counts': counts}


@router.patch('/admin/orders/{order_id}/status', response_model=AdminOrderRead)
def admin_update_status(order_id: ActorId, body: OrderStatusUpdate, db: DatabaseSession, admin: AdminUser):
    order = get_or_404(db, Order, order_id, lock=True)
    order.customer = db.get(User, order.user_id)
    return update_status(db, order, body.status, admin=True)
