"""Persistent records for Birge's existing workflows."""

from datetime import datetime, time
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint, Identity,
    Index, Integer, JSON, LargeBinary, Numeric, String, Table, Text, Time, UniqueConstraint, false, func, text, true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


IDENTIFIER = BigInteger().with_variant(Integer, 'sqlite')


class MoodleConnection(Base):
    __tablename__ = 'moodle_connections'
    __table_args__ = (Index('ix_moodle_connections_next_sync', 'next_academic_sync_at'),)

    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    moodle_user_id: Mapped[int] = mapped_column(BigInteger)
    moodle_username: Mapped[str] = mapped_column(String(255))
    encrypted_token: Mapped[str | None] = mapped_column(Text)
    course_count: Mapped[int] = mapped_column(Integer)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    academic_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_academic_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sync_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sync_lease_id: Mapped[str | None] = mapped_column(String(32))
    version: Mapped[str] = mapped_column(String(32))

    __mapper_args__ = {'version_id_col': version, 'version_id_generator': lambda _: uuid4().hex}


class AcademicCourse(Base):
    __tablename__ = 'academic_courses'

    user_id: Mapped[int] = mapped_column(ForeignKey('moodle_connections.user_id', ondelete='CASCADE'), primary_key=True)
    moodle_course_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    short_name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(String(512))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AcademicAssignment(Base):
    __tablename__ = 'academic_assignments'
    __table_args__ = (
        ForeignKeyConstraint(['user_id', 'moodle_course_id'],
                             ['academic_courses.user_id', 'academic_courses.moodle_course_id'], ondelete='CASCADE'),
        Index('ix_academic_assignments_course', 'user_id', 'moodle_course_id'),
        CheckConstraint("submission_status IN ('unknown', 'submitted', 'not_submitted')"),
    )

    user_id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    moodle_assignment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    moodle_course_id: Mapped[int] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submission_status: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(String(512))


class AcademicEvent(Base):
    __tablename__ = 'academic_events'
    __table_args__ = (
        ForeignKeyConstraint(['user_id', 'moodle_course_id'],
                             ['academic_courses.user_id', 'academic_courses.moodle_course_id'], ondelete='CASCADE'),
        Index('ix_academic_events_course', 'user_id', 'moodle_course_id'),
        Index('ix_academic_events_start', 'user_id', 'starts_at'),
        CheckConstraint("source IN ('calendar', 'quiz')"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey('moodle_connections.user_id', ondelete='CASCADE'), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    moodle_event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    moodle_course_id: Mapped[int | None] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(255))
    event_type: Mapped[str] = mapped_column(String(32))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    availability_notice_pending: Mapped[bool] = mapped_column(Boolean, server_default=false())
    url: Mapped[str] = mapped_column(String(512))


class AcademicAnnouncement(Base):
    __tablename__ = 'academic_announcements'
    __table_args__ = (
        ForeignKeyConstraint(['user_id', 'moodle_course_id'],
                             ['academic_courses.user_id', 'academic_courses.moodle_course_id'], ondelete='CASCADE'),
        Index('ix_academic_announcements_course', 'user_id', 'moodle_course_id'),
    )

    user_id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    moodle_discussion_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    moodle_course_id: Mapped[int] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(255))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    url: Mapped[str] = mapped_column(String(512))


class AcademicNotification(Base):
    __tablename__ = 'academic_notifications'
    __table_args__ = (
        UniqueConstraint('user_id', 'dedupe_key', name='uq_academic_notification_owner_key'),
        Index('ix_academic_notifications_owner_read', 'user_id', 'is_read'),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    contact_url: Mapped[str | None] = mapped_column(String(100))
    dedupe_key: Mapped[str] = mapped_column(String(160))
    notification_type: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    related_entity_id: Mapped[int | None] = mapped_column(BigInteger)
    activity_key: Mapped[str | None] = mapped_column(String(40))
    reminder_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_read: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NotificationPreference(Base):
    __tablename__ = 'notification_preferences'

    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    reminder_minutes: Mapped[list[int]] = mapped_column(JSON)


class PushSubscription(Base):
    __tablename__ = 'push_subscriptions'

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    endpoint: Mapped[str] = mapped_column(String(2048), unique=True)
    p256dh: Mapped[str] = mapped_column(String(100))
    auth: Mapped[str] = mapped_column(String(32))


class PushDelivery(Base):
    __tablename__ = 'push_deliveries'
    __table_args__ = (Index('ix_push_deliveries_pending', 'completed', 'next_attempt_at'),)

    notification_id: Mapped[int] = mapped_column(
        ForeignKey('academic_notifications.id', ondelete='CASCADE'), primary_key=True)
    subscription_id: Mapped[str] = mapped_column(ForeignKey('push_subscriptions.id', ondelete='CASCADE'), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, server_default='0')
    completed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LostItem(Base):
    __tablename__ = 'lost_items'
    __table_args__ = (
        CheckConstraint("status IN ('lost', 'found')", name='ck_lost_status'),
        CheckConstraint('owner_id > 0', name='ck_lost_owner'),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(5))
    place: Mapped[str] = mapped_column(String(120))
    desc: Mapped[str] = mapped_column(String(500))
    owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', name='fk_lost_owner'), index=True)
    resolved: Mapped[bool] = mapped_column(Boolean, server_default=false())
    images: Mapped[list['LostItemImage']] = relationship(
        back_populates='item', cascade='all, delete-orphan', passive_deletes=True,
        lazy='selectin', order_by='LostItemImage.position',
    )


class LostItemImage(Base):
    __tablename__ = 'lost_item_images'

    position: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    id: Mapped[str] = mapped_column(String(32), unique=True)
    item_id: Mapped[int] = mapped_column(ForeignKey('lost_items.id', ondelete='CASCADE'), index=True)
    url: Mapped[str] = mapped_column(String(100))
    content_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    item: Mapped[LostItem] = relationship(back_populates='images')


class Skill(Base):
    __tablename__ = 'skills'
    __table_args__ = (
        CheckConstraint("kind IN ('teach', 'learn')", name='ck_skill_kind'),
        CheckConstraint('owner_id > 0', name='ck_skill_owner'),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    person: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(5))
    detail: Mapped[str] = mapped_column(String(500))
    exchange: Mapped[str] = mapped_column(String(120))
    owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', name='fk_skill_owner'), index=True)
    active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    requests: Mapped[list['SkillRequest']] = relationship(
        back_populates='skill', cascade='all, delete-orphan', passive_deletes=True,
        lazy='raise', order_by='SkillRequest.id',
    )


class SkillRequest(Base):
    __tablename__ = 'skill_requests'
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'rejected')", name='ck_request_status'),
        CheckConstraint('applicant_id > 0', name='ck_request_applicant'),
        Index(
            'uq_skill_requests_pending', 'skill_id', 'applicant_id', unique=True,
            postgresql_where=text("status = 'pending'"), sqlite_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey('skills.id', ondelete='CASCADE'), index=True)
    applicant_id: Mapped[int] = mapped_column(ForeignKey('users.id', name='fk_request_applicant'), index=True)
    message: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(8), server_default='pending')
    skill: Mapped[Skill] = relationship(back_populates='requests')


class Confession(Base):
    __tablename__ = 'confessions'
    __table_args__ = (CheckConstraint('author_id > 0', name='ck_confession_author'),)

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    text: Mapped[str] = mapped_column(String(280))
    author_id: Mapped[int] = mapped_column(ForeignKey('users.id', name='fk_confession_author'), index=True)
    reactions: Mapped[list['ConfessionLike']] = relationship(
        back_populates='confession', cascade='all, delete-orphan', passive_deletes=True,
        lazy='raise',
    )
    comments: Mapped[list['ConfessionComment']] = relationship(
        back_populates='post', cascade='all, delete-orphan', passive_deletes=True, lazy='raise',
    )


class ConfessionLike(Base):
    __tablename__ = 'confession_likes'
    __table_args__ = (CheckConstraint('user_id > 0', name='ck_like_user'),)

    post_id: Mapped[int] = mapped_column(ForeignKey('confessions.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', name='fk_like_user'), primary_key=True, index=True)
    confession: Mapped[Confession] = relationship(back_populates='reactions')


class ConfessionComment(Base):
    __tablename__ = 'confession_comments'

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey('confessions.id', ondelete='CASCADE'), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey('users.id'), index=True)
    text: Mapped[str] = mapped_column(String(280))
    post: Mapped[Confession] = relationship(back_populates='comments')

class Restaurant(Base):
    __tablename__ = 'restaurants'
    __table_args__ = (
        CheckConstraint("fulfillment_type IN ('pickup', 'delivery')", name='ck_restaurant_fulfillment'),
        CheckConstraint('opens_at < closes_at AND prep_minutes BETWEEN 1 AND 720', name='ck_restaurant_hours'),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    fulfillment_type: Mapped[str] = mapped_column(String(8))
    opens_at: Mapped[time] = mapped_column(Time, server_default='09:00:00')
    closes_at: Mapped[time] = mapped_column(Time, server_default='18:00:00')
    prep_minutes: Mapped[int] = mapped_column(Integer, server_default='15')
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


class PickupLocation(Base):
    __tablename__ = 'pickup_locations'

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    address: Mapped[str] = mapped_column(String(100))
    floor: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


food_pickup_locations = Table(
    'food_pickup_locations', Base.metadata,
    Column('food_id', ForeignKey('food_items.id', name='fk_food_pickup_food', ondelete='CASCADE'), primary_key=True),
    Column('pickup_location_id', ForeignKey('pickup_locations.id'), primary_key=True),
)


class FoodItem(Base):
    __tablename__ = 'food_items'
    __table_args__ = (
        CheckConstraint("currency = 'KZT'", name='ck_food_currency'),
        CheckConstraint('price > 0 AND price <= 99999999.99', name='ck_food_price'),
        CheckConstraint(
            "length(trim(name)) > 0 AND length(trim(category)) > 0 AND length(trim(canteen)) > 0",
            name='ck_food_labels',
        ),
        CheckConstraint(
            "image_kind IN ('placeholder', 'representative', 'authentic')", name='ck_food_image_kind',
        ),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, Identity(start=10011), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(1000))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3))
    category: Mapped[str] = mapped_column(String(80))
    canteen: Mapped[str] = mapped_column(String(100))
    image_url: Mapped[str] = mapped_column(Text)
    available: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    image_kind: Mapped[str] = mapped_column(String(14))
    image_alt: Mapped[str] = mapped_column(Text)
    image_credit: Mapped[str] = mapped_column(Text)
    image_source: Mapped[str] = mapped_column(Text)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey('restaurants.id', name='fk_food_restaurant'), index=True)
    restaurant: Mapped[Restaurant] = relationship(lazy='selectin')
    pickup_locations: Mapped[list[PickupLocation]] = relationship(
        secondary=food_pickup_locations, lazy='selectin', order_by=PickupLocation.id,
    )

    @property
    def pickup_location_ids(self):
        return [location.id for location in self.pickup_locations]



class User(Base):
    __tablename__ = 'users'
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name='ck_user_role'),)

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    username: Mapped[str] = mapped_column(String(30), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(5), server_default='user')
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StudentProfile(Base):
    __tablename__ = 'student_profiles'

    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    faculty: Mapped[str] = mapped_column(String(120))
    major: Mapped[str] = mapped_column(String(120))
    year: Mapped[int | None] = mapped_column(Integer)
    phone: Mapped[str] = mapped_column(String(32))
    instagram: Mapped[str] = mapped_column(String(31))
    student_id: Mapped[str] = mapped_column(String(20))
    outfit: Mapped[dict] = mapped_column(JSON)


class FoodPhoto(Base):
    __tablename__ = 'food_photos'

    food_id: Mapped[int] = mapped_column(ForeignKey('food_items.id', ondelete='CASCADE'), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(20))
    data: Mapped[bytes] = mapped_column(LargeBinary)


class RevokedToken(Base):
    __tablename__ = 'revoked_tokens'

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Order(Base):
    __tablename__ = 'orders'
    __table_args__ = (
        UniqueConstraint('user_id', 'request_key', name='uq_order_request'),
        CheckConstraint("fulfillment_type IN ('pickup', 'delivery')", name='ck_order_fulfillment'),
        CheckConstraint("order_type IN ('asap', 'scheduled')", name='ck_order_type'),
        CheckConstraint("(order_type = 'scheduled') = (scheduled_at IS NOT NULL)", name='ck_order_schedule'),
        CheckConstraint("status IN ('pending', 'confirmed', 'preparing', 'ready_for_pickup', "
                        "'out_for_delivery', 'completed', 'cancelled')", name='ck_order_status'),
        CheckConstraint('total_price > 0', name='ck_order_total'),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    restaurant_id: Mapped[int] = mapped_column(ForeignKey('restaurants.id'), index=True)
    pickup_location_id: Mapped[int | None] = mapped_column(ForeignKey('pickup_locations.id'))
    request_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    fulfillment_type: Mapped[str] = mapped_column(String(8))
    order_type: Mapped[str] = mapped_column(String(9))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), server_default='pending', index=True)
    total_price: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    address: Mapped[str] = mapped_column(String(100))
    delivery_meeting_point: Mapped[str | None] = mapped_column(String(20))
    delivery_instructions: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(String(300))
    payment_method: Mapped[str] = mapped_column(String(20), server_default='payment_on_receipt')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    restaurant: Mapped[Restaurant] = relationship(lazy='selectin')
    pickup_location: Mapped[PickupLocation | None] = relationship(lazy='selectin')
    items: Mapped[list['OrderItem']] = relationship(
        back_populates='order', cascade='all, delete-orphan', passive_deletes=True, lazy='selectin',
        order_by='OrderItem.id',
    )
    customer: Mapped[User] = relationship(lazy='raise')

    @property
    def order_number(self):
        return f'DM-{self.id:04d}'


class OrderItem(Base):
    __tablename__ = 'order_items'
    __table_args__ = (
        CheckConstraint('quantity BETWEEN 1 AND 99', name='ck_order_item_quantity'),
        CheckConstraint('unit_price > 0 AND subtotal = round(unit_price * quantity, 2)', name='ck_order_item_price'),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='CASCADE'), index=True)
    food_id: Mapped[int | None] = mapped_column(ForeignKey('food_items.id', ondelete='SET NULL'), index=True)
    food_name: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(13, 2))
    order: Mapped[Order] = relationship(back_populates='items')
