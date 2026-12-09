from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from app.main import app
from app.models import FoodItem, Order, OrderItem
from app.services import orders


client = TestClient(app)
NOW = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def freeze_checkout_clock(monkeypatch):
    monkeypatch.setattr(orders, 'now_utc', lambda: NOW)


def payload(food_id=10001, quantity=2, **changes):
    return {'request_key': str(uuid4()), 'items': [{'food_id': food_id, 'quantity': quantity}],
            'pickup_location_id': 1, **changes}


def place(alice, body):
    return client.post('/orders', headers=alice[0], json=body)


def test_pickup_payment_totals_and_committed_relationships(alice, sessions):
    response = place(alice, payload())
    assert response.status_code == 201, response.text
    order = response.json()
    assert order['order_number'] == f"DM-{order['id']:04d}"
    assert order['status'] == 'pending'
    assert order['order_type'] == 'asap' and order['scheduled_at'] is None
    assert order['fulfillment_type'] == 'pickup' and order['pickup_location']['floor'] == 1
    assert order['address'] == 'SDU University' and order['payment_method'] == 'payment_on_receipt'
    assert order['items'][0]['unit_price'] == '4820.00' and order['total_price'] == '9640.00'
    with sessions() as db:
        stored = db.get(Order, order['id'])
        assert stored.user_id == alice[1] and stored.items[0].food_id == 10001
        assert stored.items[0].subtotal == Decimal('9640.00')
    with TestClient(app) as restarted_client:
        history = restarted_client.get('/orders/me', headers=alice[0])
    assert history.json() == [order]


def test_scheduled_food_court_is_stored_in_utc(alice):
    body = payload(10006, pickup_location_id=2, order_type='scheduled', scheduled_at='2026-12-03T12:40:00+05:00')
    response = place(alice, body)
    assert response.status_code == 201, response.text
    order = response.json()
    assert order['pickup_location']['name'] == 'SDU FoodCourt' and order['pickup_location']['floor'] == 3
    assert order['scheduled_at'] == '2026-12-03T07:40:00Z'


def test_both_campus_locations_are_supported_for_a_mixed_canteen_cart(alice):
    lines = [{'food_id': 10001, 'quantity': 1}, {'food_id': 10006, 'quantity': 1}]
    for location in (1, 2):
        response = place(alice, payload(items=lines, pickup_location_id=location))
        assert response.status_code == 201, response.text
        assert response.json()['pickup_location']['id'] == location


@pytest.mark.parametrize('scheduled', [False, True])
def test_delivery_has_fixed_address_and_instructions(alice, scheduled):
    options = {'order_type': 'scheduled', 'scheduled_at': '2026-12-03T12:40:00+05:00'} if scheduled else {}
    response = place(alice, payload(10008, pickup_location_id=None, delivery_meeting_point='wifi_zone',
                                    delivery_instructions='Call when you arrive', **options))
    assert response.status_code == 201, response.text
    assert response.json()['fulfillment_type'] == 'delivery'
    assert response.json()['address'] == 'SDU University'
    assert response.json()['delivery_meeting_point'] == 'wifi_zone'
    assert response.json()['delivery_instructions'] == 'Call when you arrive'
    assert response.json()['pickup_location'] is None


@pytest.mark.parametrize(('changes', 'status'), [
    ({'items': []}, 422),
    ({'items': [{'food_id': 900, 'quantity': 1}]}, 404),
    ({'items': [{'food_id': 10001, 'quantity': 0}]}, 422),
    ({'items': [{'food_id': 10001, 'quantity': 100}]}, 422),
    ({'items': [{'food_id': 10001, 'quantity': 1.5}]}, 422),
    ({'items': [{'food_id': 10001, 'quantity': 1, 'unit_price': '0.01'}]}, 422),
    ({'items': [{'food_id': 10001, 'quantity': 1}, {'food_id': 10001, 'quantity': 1}]}, 422),
    ({'items': [{'food_id': 10001, 'quantity': 1}, {'food_id': 10008, 'quantity': 1}]}, 422),
    ({'pickup_location_id': None}, 422),
    ({'pickup_location_id': 99}, 422),
    ({'address': 'Different university'}, 422),
    ({'user_id': 42}, 422),
    ({'status': 'confirmed'}, 422),
    ({'total_price': '0.01'}, 422),
    ({'order_type': 'scheduled'}, 422),
    ({'order_type': 'scheduled', 'scheduled_at': '2026-12-03T12:40'}, 422),
    ({'scheduled_at': '2026-12-03T12:40+05:00', 'order_type': 'asap'}, 422),
    ({'order_type': 'scheduled', 'scheduled_at': '2026-12-02T12:40+05:00'}, 422),
    ({'order_type': 'scheduled', 'scheduled_at': '2026-12-04T08:59+05:00'}, 422),
    ({'order_type': 'scheduled', 'scheduled_at': '2026-12-04T09:10+05:00'}, 422),
    ({'order_type': 'scheduled', 'scheduled_at': '2026-12-03T11:14+05:00'}, 422),
    ({'order_type': 'scheduled', 'scheduled_at': '2026-12-03T18:01+05:00'}, 422),
    ({'items': [{'food_id': 10008, 'quantity': 1}], 'pickup_location_id': None,
      'delivery_meeting_point': 'other', 'delivery_instructions': 'Old meeting point'}, 422),
])
def test_invalid_orders_leave_no_order(alice, changes, status):
    response = place(alice, payload(**changes))
    assert response.status_code == status, response.text
    assert client.get('/orders/me', headers=alice[0]).json() == []


def test_inactive_provider_unavailable_food_and_asap_hours(alice, admin):
    assert client.patch('/food/10001', headers=admin[0], json={'available': False}).status_code == 200
    assert place(alice, payload()).status_code == 409
    provider = client.get('/food/10002').json()['restaurant']['id']
    endpoint = f'/admin/restaurants/{provider}'
    assert client.patch(endpoint, headers=alice[0], json={'is_active': False}).status_code == 403
    assert client.patch(endpoint, headers=admin[0], json={'closes_at': '11:10'}).status_code == 200
    assert place(alice, payload(10002)).status_code == 409
    assert client.patch(endpoint, headers=admin[0], json={'is_active': False}).status_code == 200
    assert place(alice, payload(10002, order_type='scheduled', scheduled_at='2026-12-04T10:00+05:00')).status_code == 409


def test_request_replay_and_historical_names_prices(alice, admin):
    body = payload()
    first = place(alice, body).json()
    changed = client.patch('/food/10001', headers=admin[0], json={'name':'New name', 'price':'99.95'})
    assert changed.status_code == 200, changed.text
    assert place(alice, body).json() == first
    assert place(alice, {**body, 'notes': 'Changed'}).status_code == 409
    second = place(alice, payload(quantity=3)).json()
    assert second['total_price'] == '299.85' and second['items'][0]['food_name'] == 'New name'
    assert client.delete('/food/10001', headers=admin[0]).status_code == 204
    assert client.get('/food/10001').json()['available'] is False
    assert place(alice, payload()).status_code == 409
    assert client.get(f"/orders/{first['id']}", headers=alice[0]).json() == first


def test_concurrent_retry_creates_one_order(database_engine, alice):
    if database_engine.dialect.name != 'postgresql':
        pytest.skip('Concurrent row locks are verified on PostgreSQL')
    body = payload()
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(lambda _: place(alice, body), range(2)))
    assert [result.status_code for result in responses] == [201, 201]
    assert responses[0].json()['id'] == responses[1].json()['id']
    assert len(client.get('/orders/me', headers=alice[0]).json()) == 1


def test_order_and_item_rollback(alice, sessions):
    def fail_order_item(_mapper, _connection, _item):
        raise IntegrityError('order item insert', {}, Exception('test failure'))

    event.listen(OrderItem, 'before_insert', fail_order_item)
    try:
        assert place(alice, payload()).status_code == 409
    finally:
        event.remove(OrderItem, 'before_insert', fail_order_item)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0
        assert db.scalar(select(func.count()).select_from(OrderItem)) == 0


def test_order_access_customer_cancellation_and_admin_filters(alice, bob, admin):
    assert client.post('/orders', json=payload()).status_code == 401
    assert client.get('/orders/me').status_code == 401
    body = payload(order_type='scheduled', scheduled_at='2026-12-04T09:20+05:00')
    order = place(alice, body).json()
    detail = f"/orders/{order['id']}"
    assert client.get(detail, headers=bob[0]).status_code == 404
    assert client.patch(detail+'/cancel', headers=bob[0]).status_code == 404
    assert client.get('/admin/orders', headers=bob[0]).status_code == 403
    assert client.patch('/admin'+detail+'/status', headers=alice[0], json={'status':'confirmed'}).status_code == 403
    result = client.get('/admin/orders', headers=admin[0], params={
        'number':order['order_number'], 'status':'pending', 'fulfillment_type':'pickup',
        'restaurant_id':order['restaurant']['id'], 'order_date':'2026-12-04',
    }).json()
    assert result['counts']['pending'] == 1 and result['orders'][0]['customer']['username'] == 'alice'
    assert client.get('/admin/orders', headers=admin[0], params={'order_date':'2026-12-03'}).json()['orders'] == []
    assert client.patch(detail+'/cancel', headers=alice[0]).json()['status'] == 'cancelled'
    assert client.patch(detail+'/cancel', headers=alice[0]).status_code == 409


@pytest.mark.parametrize(('food_id','stage','invalid'), [
    (10001,'ready_for_pickup','out_for_delivery'), (10008,'out_for_delivery','ready_for_pickup')
])
def test_admin_status_transitions_and_terminal_statuses(alice, admin, food_id, stage, invalid):
    delivery = {'pickup_location_id':None, 'delivery_meeting_point':'wifi_zone'} if food_id == 10008 else {}
    order = place(alice, payload(food_id, **delivery)).json()
    admin_endpoint = f"/admin/orders/{order['id']}/status"

    def update(status):
        return client.patch(admin_endpoint, headers=admin[0], json={'status':status})

    assert update(stage).status_code == 409
    assert update('confirmed').json()['status'] == 'confirmed'
    assert client.patch(f"/orders/{order['id']}/cancel", headers=alice[0]).status_code == 409
    assert update('preparing').json()['status'] == 'preparing'
    assert update(invalid).status_code == 409
    assert update(stage).json()['status'] == stage
    assert update('completed').json()['status'] == 'completed'
    assert update('cancelled').status_code == 409


def test_admin_can_cancel_preparing_order(alice, admin):
    order = place(alice, payload()).json()
    endpoint = f"/admin/orders/{order['id']}/status"
    for status in ('confirmed','preparing','cancelled'):
        assert client.patch(endpoint, headers=admin[0], json={'status':status}).json()['status'] == status
    assert client.patch(endpoint, headers=admin[0], json={'status':'completed'}).status_code == 409


def test_database_rejects_orders_with_invalid_food_reference(alice, sessions):
    order_id = place(alice,payload()).json()['id']
    with sessions() as db:
        db.add(OrderItem(order_id=order_id,food_id=42,food_name='Missing',quantity=1,unit_price=1,subtotal=1))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert db.get(FoodItem, 10001).price == Decimal('4820.00')


def test_pickup_locations_and_restaurants_seeded():
    locations = client.get('/pickup-locations')
    assert locations.status_code == 200
    assert [(loc['name'], loc['address'], loc['floor']) for loc in locations.json()] == [
        ('SDU RedCanteen', 'SDU University', 1),
        ('SDU FoodCourt', 'SDU University', 3),
    ]
    providers = client.get('/restaurants')
    assert providers.status_code == 200
    by_name = {p['name']: p for p in providers.json()}
    assert by_name['SDU-Red canteen']['fulfillment_type'] == 'pickup'
    assert by_name['Injoo']['fulfillment_type'] == 'delivery'
    assert by_name['Maki Maki']['fulfillment_type'] == 'delivery'


def test_admin_food_pickup_location_assignment(admin):
    # University food requires at least one pickup location when available
    bad = client.post('/food', headers=admin[0], json={
        'name': 'Campus Tea', 'price': 300, 'category': 'Drinks', 'canteen': 'SDU-Red canteen',
        'pickup_location_ids': [],
    })
    assert bad.status_code == 422
    created = client.post('/food', headers=admin[0], json={
        'name': 'Campus Tea', 'price': 300, 'category': 'Drinks', 'canteen': 'SDU-Red canteen',
        'pickup_location_ids': [1, 2],
    })
    assert created.status_code == 201
    assert [loc['floor'] for loc in created.json()['pickup_locations']] == [1, 3]
    # External delivery restaurant rejects pickup locations
    bad_delivery = client.post('/food', headers=admin[0], json={
        'name': 'Miso Soup', 'price': 900, 'category': 'Soup', 'canteen': 'Maki Maki',
        'pickup_location_ids': [1],
    })
    assert bad_delivery.status_code == 422
