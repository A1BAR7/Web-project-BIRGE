from io import BytesIO
from pathlib import Path
import json
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from app.main import app
from app.menu import MENU
from app.services import lost_images

client = TestClient(app)


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    directory = tmp_path / 'uploads'
    directory.mkdir()
    monkeypatch.setattr(lost_images, 'UPLOAD_DIR', directory)
    return directory


def announcement(headers):
    response = client.post('/lost-items', headers=headers, json={
        'name': 'Қара құлаққап', 'status': 'lost', 'place': 'Library',
        'desc': 'Әдемі ғимарат жанында'})
    assert response.status_code == 201
    return response.json()['id']


def image(fmt='PNG', filename=None, mime=None):
    data = BytesIO()
    Image.new('RGB', (20, 16), '#98ad65').save(data, fmt)
    ext = {'PNG': 'png', 'JPEG': 'jpg', 'WEBP': 'webp'}[fmt]
    return ('files', (filename or f'photo.{ext}', data.getvalue(), mime or Image.MIME[fmt]))


DEFAULT = {}


@pytest.fixture(autouse=True)
def default_uploader(alice):
    DEFAULT['headers'] = alice[0]


def upload(item_id, files, headers=None):
    return client.post(f'/lost-items/{item_id}/images', headers=headers or DEFAULT['headers'], files=files)


def test_admin_creates_food_with_photo_in_one_request(admin, alice):
    details = {'name': 'Photo dish', 'description': 'Test dish', 'price': 1500,
               'category': 'Test category', 'canteen': 'Maki Maki'}
    path = '/food/with-photo'
    picture = image()[1]
    form = {'details': json.dumps(details)}
    assert client.post(path, headers=alice[0], data=form, files={'photo': picture}).status_code == 403
    corrupted = ('broken.png', b'invalid image', 'image/png')
    assert client.post(path, headers=admin[0], data=form, files={'photo': corrupted}).status_code == 422
    assert not any(item['name'] == details['name'] for item in client.get('/food').json())
    saved = client.post(path, headers=admin[0], data=form, files={'photo': picture})
    assert saved.status_code == 201, saved.text
    item = saved.json()
    reply = client.get(item['image_url'])
    assert reply.headers['content-type'] == 'image/png'
    assert reply.content == picture[1]
    edited = client.patch(f"/food/{item['id']}", headers=admin[0], json={'name': 'Renamed dish'})
    assert edited.json()['image_url'] == item['image_url']


@pytest.mark.parametrize('fmt', ['PNG', 'JPEG', 'WEBP'])
def test_valid_image_content_and_generated_names(fmt, upload_dir, alice, bob):
    item_id = announcement(alice[0])
    response = upload(item_id, [image(fmt, '../../unsafe.' + ('jpg' if fmt == 'JPEG' else fmt.lower()))])
    assert response.status_code == 201, response.text
    stored = response.json()['images'][0]
    assert len(stored['id']) == 32 and 'unsafe' not in stored['url'] and '..' not in stored['url']
    fetched = client.get(stored['url'])
    assert fetched.status_code == 200
    assert fetched.headers['content-type'] == Image.MIME[fmt]
    Image.open(BytesIO(fetched.content)).verify()


def test_upload_batch_and_total_limit(upload_dir, alice, bob):
    item_id = announcement(alice[0])
    assert len(upload(item_id, [image(), image()]).json()['images']) == 2
    assert upload(item_id, [image()] * 4).status_code == 422
    assert len(client.get(f'/lost-items/{item_id}').json()['images']) == 2
    assert len(upload(item_id, [image()] * 3).json()['images']) == 5
    assert upload(item_id, [image()]).status_code == 422
    assert upload(announcement(alice[0]), [image()] * 6).status_code == 422


@pytest.mark.parametrize('bad_file', [
    ('file.gif', b'GIF89a', 'image/gif'),
    ('fake.png', b'not an image', 'image/png'),
    ('script.svg', b'<svg onload="alert(1)"/>', 'image/svg+xml'),
    ('empty.jpg', b'', 'image/jpeg'),
])
def test_invalid_formats_atomic_batch(bad_file, upload_dir, alice, bob):
    item_id = announcement(alice[0])
    assert upload(item_id, [image(), ('files', bad_file)]).status_code == 422
    assert client.get(f'/lost-items/{item_id}').json()['images'] == []
    assert not list(upload_dir.iterdir())


def test_mismatched_types_and_oversize(upload_dir, alice, bob):
    item_id = announcement(alice[0])
    assert upload(item_id, [image('PNG', 'photo.jpg')]).status_code == 422
    assert upload(item_id, [image('PNG', mime='image/jpeg')]).status_code == 422
    large = ('files', ('big.png', b'x' * (5 * 1024 * 1024 + 1), 'image/png'))
    assert upload(item_id, [large]).status_code == 413
    assert not list(upload_dir.iterdir())


def test_owner_and_missing_announcement(upload_dir, alice, bob):
    item_id = announcement(alice[0])
    assert upload(item_id, [image()], bob[0]).status_code == 403
    assert upload(999, [image()]).status_code == 404
    assert client.post(f'/lost-items/{item_id}/images', files=[image()]).status_code == 401
    assert client.post(f'/lost-items/{item_id}/images', headers=alice[0]).status_code == 422
    assert not list(upload_dir.iterdir())


def test_image_delete_and_announcement_cleanup(upload_dir, alice, bob):
    item_id = announcement(alice[0])
    images = upload(item_id, [image(), image()]).json()['images']
    endpoint = f"/lost-items/{item_id}/images/{images[0]['id']}"
    assert client.delete(endpoint, headers=bob[0]).status_code == 403
    assert client.delete(endpoint, headers=alice[0]).status_code == 204
    assert client.get(images[0]['url']).status_code == 404
    assert len(client.get(f'/lost-items/{item_id}').json()['images']) == 1
    assert client.delete(endpoint, headers=alice[0]).status_code == 404
    assert client.delete(f'/lost-items/{item_id}', headers=bob[0]).status_code == 403
    assert client.delete(f'/lost-items/{item_id}', headers=alice[0]).status_code == 204
    assert client.get(images[1]['url']).status_code == 404


def test_image_cannot_be_deleted_from_another_announcement(alice, bob):
    first, second = announcement(alice[0]), announcement(alice[0])
    stored = upload(first, [image()]).json()['images'][0]
    assert client.delete(f"/lost-items/{second}/images/{stored['id']}", headers=alice[0]).status_code == 404
    assert client.get(stored['url']).status_code == 200


def test_image_persists_in_database_without_local_disk_files(database_engine, upload_dir, alice, bob):
    item_id = announcement(alice[0])
    stored = upload(item_id, [image('PNG')]).json()['images'][0]
    assert not list(upload_dir.iterdir())
    # Simulate backend restart / fresh database connection pool.
    database_engine.dispose()
    response = client.get(stored['url'])
    assert response.status_code == 200 and response.headers['content-type'] == 'image/png'
    Image.open(BytesIO(response.content)).verify()


def test_announcement_without_images(alice, bob):
    item_id = announcement(alice[0])
    assert client.get(f'/lost-items/{item_id}').json()['images'] == []


def test_health_and_no_store_on_authenticated_responses(alice):
    health = client.get('/health')
    assert health.status_code == 200 and health.json() == {'status': 'ok'}
    me = client.get('/auth/me', headers=alice[0])
    assert me.status_code == 200 and me.headers.get('cache-control') == 'no-store'


def test_database_url_enforces_ssl_for_remote_neon_hosts(monkeypatch):
    from app.database import database_url

    monkeypatch.setenv('DATABASE_URL', 'postgresql://user:pass@ep-demo-123.us-east-2.aws.neon.tech/neondb')
    remote = database_url()
    assert remote.drivername == 'postgresql+psycopg'
    assert remote.query.get('sslmode') == 'require'

    monkeypatch.setenv('DATABASE_URL', 'postgresql://birge:pass@localhost:5432/birge')
    local = database_url()
    assert local.drivername == 'postgresql+psycopg'
    assert 'sslmode' not in local.query


def test_all_ten_seed_records_and_assets():
    response = client.get('/food')
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 10
    assert [(x['name'], x['price'], x['description'], x['canteen'], x['category']) for x in items] == [row[:5] for row in MENU]
    representative_photos = {
        'kapsalon.jpg', 'pizza-margherita.jpg', 'pizza-pepperoni.jpg', 'chicken-pide.jpg', 'hot-dog.jpg',
    }
    for item in items:
        assert item['currency'] == 'KZT' and item['available'] is True and item['created_at']
        filename = item['image_url'].rsplit('/', 1)[-1]
        assert item['image_alt']
        assert item['image_kind'] == ('representative' if filename in representative_photos else 'authentic')
        asset = client.get(item['image_url'])
        assert asset.status_code == 200
        if item['image_kind'] == 'placeholder':
            assert 'Photo unavailable' in asset.text
        else:
            assert item['image_credit'] and item['image_source']
            Image.open(BytesIO(asset.content)).verify()


@pytest.mark.parametrize(('params', 'count'), [
    ({'canteen': 'Injoo'}, 2), ({'category': 'Combo'}, 3),
    ({'search': 'пицца'}, 2), ({'search': 'ЛАҒМАН'}, 2),
    ({'min_price': 1600, 'max_price': 2000}, 2),
    ({'canteen': 'SDU-Red canteen', 'category': 'Pizza', 'search': 'Маргарита', 'min_price': 2000, 'max_price': 2500}, 1),
    ({'search': 'not-on-menu'}, 0), ({'min_price': 2450, 'max_price': 2450}, 2),
])
def test_food_filters(params, count):
    result = client.get('/food', params=params)
    assert result.status_code == 200
    assert len(result.json()) == count


def food_payload(**changes):
    return {'name': 'Жаңа тағам', 'price': 1200, 'category': 'Lunch', 'canteen': 'Injoo', **changes}


def test_food_crud_availability_and_shared_images(admin):
    result = client.post('/food', json=food_payload(), headers=admin[0])
    assert result.status_code == 201
    item = result.json()
    item_id = item['id']
    assert client.get(f'/food/{item_id}').json()['name'] == 'Жаңа тағам'
    response = client.patch(f'/food/{item_id}', json={'price': 1500, 'available': False}, headers=admin[0])
    assert response.status_code == 200 and response.json()['available'] is False
    assert response.json()['price'] == 1500
    assert client.patch(f'/food/{item_id}', json={}, headers=admin[0]).status_code == 200
    assert client.delete(f'/food/{item_id}', headers=admin[0]).status_code == 204
    assert client.get(f'/food/{item_id}').status_code == 404
    assert client.get(item['image_url']).status_code == 200


@pytest.mark.parametrize('changes', [
    {'price': 0}, {'price': -1}, {'price': 'bad'}, {'name': ''}, {'name': '   '},
    {'canteen': ''}, {'category': ' '}, {'currency': 'USD'}, {'unknown': 1},
    {'image_url': 'javascript:alert(1)'}, {'image_url': '/static/images/food/../other.svg'},
    {'image_url': '/static/images/food/missing.webp'},
])
def test_food_validation(changes, admin):
    assert client.post('/food', json=food_payload(**changes), headers=admin[0]).status_code == 422


def test_food_invalid_ranges_null_and_missing(admin):
    assert client.post('/food', json={}, headers=admin[0]).status_code == 422
    for params in ({'min_price': -1}, {'min_price': 'bad'}, {'min_price': 200, 'max_price': 100}, {'max_price': 'nan'}):
        assert client.get('/food', params=params).status_code == 422
    for changes in ({'name': None}, {'price': None}, {'available': None}, {'price': -1}):
        assert client.patch('/food/10001', json=changes, headers=admin[0]).status_code == 422
    for method in ('get', 'delete', 'patch'):
        options = {'json': {'price': 1000}} if method == 'patch' else {}
        options['headers'] = admin[0] if method != 'get' else {}
        assert getattr(client, method)('/food/999999', **options).status_code == 404


def test_swagger_and_frontend_integration_contract():
    assert client.get('/docs').status_code == 200
    schema = client.get('/openapi.json').json()
    for path in ('/food', '/food/{food_id}', '/lost-items/{item_id}/images', '/skills', '/confessions'):
        assert path in schema['paths']
    upload_operation = schema['paths']['/lost-items/{item_id}/images']['post']
    assert 'multipart/form-data' in upload_operation['requestBody']['content']
    assert 'FoodRead' in schema['components']['schemas']
    assert client.get('/app/').status_code == 200
    script = client.get('/app/script.js').text
    assert "api('/food?'" in script and 'sendImages' in script and 'image-gallery' in script
    assert client.get('/static/fonts/NotoSans-Variable.ttf').status_code == 200
    assert client.get('/static/images/food/ATTRIBUTION.md').status_code == 200


def test_uploaded_image_served_by_fastapi(alice, bob):
    item_id = announcement(alice[0])
    stored = upload(item_id, [image()]).json()['images'][0]
    response = client.get(stored['url'])
    assert response.status_code == 200 and response.headers['content-type'] == 'image/png'
    Image.open(BytesIO(response.content)).verify()
    assert client.get('/uploads/lost_items/%2e%2e/%2e%2e/app/main.py').status_code == 404
