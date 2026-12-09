from datetime import datetime, time, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas import ActorId, StoredText


FulfillmentType = Literal['pickup', 'delivery']
OrderType = Literal['asap', 'scheduled']
OrderStatus = Literal['pending', 'confirmed', 'preparing', 'ready_for_pickup',
                      'out_for_delivery', 'completed', 'cancelled']
MeetingPoint = Literal['wifi_zone', 'main_entrance', 'university_hall', 'dormitory_entrance', 'other']


def utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def naive_local_time(value):
    if value.tzinfo is not None:
        raise ValueError('Operating hours must be local wall-clock times')
    return value


def scheduling_date(value):
    if not 1 < value.year < 9999:
        raise ValueError('Scheduled date is out of range')
    return value


UtcDateTime = Annotated[datetime, AfterValidator(utc)]
LocalTime = Annotated[time, AfterValidator(naive_local_time)]


class RestaurantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    fulfillment_type: FulfillmentType
    opens_at: time
    closes_at: time
    prep_minutes: int
    is_active: bool


class RestaurantUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    opens_at: LocalTime | None = None
    closes_at: LocalTime | None = None
    prep_minutes: int | None = Field(None, ge=1, le=720)
    is_active: bool | None = None


class PickupLocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    address: Literal['SDU University']
    floor: int
    is_active: bool


class OrderLineCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    food_id: ActorId
    quantity: int = Field(strict=True, ge=1, le=99)


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    request_key: UUID
    items: list[OrderLineCreate] = Field(min_length=1, max_length=30)
    order_type: OrderType = 'asap'
    scheduled_at: Annotated[AwareDatetime, AfterValidator(scheduling_date)] | None = None
    pickup_location_id: ActorId | None = None
    delivery_meeting_point: MeetingPoint | None = None
    delivery_instructions: StoredText | None = Field(None, max_length=300)
    notes: StoredText | None = Field(None, max_length=300)


class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    food_id: int | None
    food_name: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_number: str
    restaurant: RestaurantRead
    pickup_location: PickupLocationRead | None
    fulfillment_type: FulfillmentType
    order_type: OrderType
    scheduled_at: UtcDateTime | None
    status: OrderStatus
    total_price: Decimal
    address: Literal['SDU University']
    delivery_meeting_point: MeetingPoint | None
    delivery_instructions: str | None
    notes: str | None
    payment_method: Literal['payment_on_receipt']
    created_at: UtcDateTime
    updated_at: UtcDateTime
    items: list[OrderItemRead]


class OrderCustomer(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    email: str


class AdminOrderRead(OrderRead):
    customer: OrderCustomer


class AdminOrderList(BaseModel):
    orders: list[AdminOrderRead]
    counts: dict[OrderStatus, int]


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: OrderStatus
