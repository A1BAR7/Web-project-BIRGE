from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


def test_upgrade_removes_only_provable_orphans_and_preserves_children(database_engine):
    config = Config(str(Path(__file__).with_name('alembic.ini')))
    with database_engine.begin() as db:
        config.attributes['connection'] = db
        command.downgrade(config, '0002')
        db.execute(text("""INSERT INTO users (id, email, username, hashed_password)
                        VALUES (1, 'valid@sdu.edu.kz', 'valid', 'placeholder')"""))
        db.execute(text("""INSERT INTO lost_items (id, name, status, place, "desc", owner_id)
                        VALUES (1, 'Valid record', 'lost', 'Hall', 'Valid description', 1),
                               (2, 'Orphan', 'lost', 'Hall', 'Orphaned description', 8)"""))
        db.execute(text("""INSERT INTO lost_item_images (position, id, item_id, url)
                        VALUES (1, 'valid_image', 1, '/uploads/lost_items/valid.png'),
                               (2, 'orphan_image', 2, '/uploads/lost_items/orphan.png')"""))
        db.execute(text("""INSERT INTO confessions (id, text, author_id)
                        VALUES (1, 'Valid anonymous post', 1), (2, 'Orphaned post', 8)"""))
        db.execute(text("""INSERT INTO confession_likes (post_id, user_id)
                        VALUES (1, 1), (2, 1), (1, 8)"""))
        command.upgrade(config, 'head')
        assert db.execute(text('SELECT id FROM lost_items')).scalars().all() == [1]
        assert db.execute(text('SELECT id FROM users')).scalars().all() == [1]
        assert db.execute(text('SELECT id FROM lost_item_images')).scalars().all() == ['valid_image']
        assert db.execute(text('SELECT post_id, user_id FROM confession_likes')).all() == [(1, 1)]
        assert db.execute(text('SELECT count(*) FROM food_items')).scalar_one() == 10
        assert db.execute(text('SELECT version_num FROM alembic_version')).scalar_one() == '0011'
    with database_engine.connect() as db:
        with pytest.raises(IntegrityError):
            db.execute(text("""INSERT INTO confessions (id, text, author_id)
                            VALUES (3, 'Invalid author', 8)"""))


def test_cleanup_legacy_script_dry_run_and_confirm(sessions, alice, monkeypatch, capsys):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.models import LostItem
    from scripts import cleanup_legacy

    client = TestClient(app)
    created = client.post('/lost-items', headers=alice[0], json={
        'name': 'Legacy umbrella', 'status': 'lost', 'place': 'Hall', 'desc': 'Old test record',
    }).json()
    spec = f"lost:{created['id']}:{alice[1]}"
    monkeypatch.setattr(cleanup_legacy, 'session_factory', lambda: sessions)

    monkeypatch.setattr('sys.argv', ['cleanup_legacy.py', '--record', spec])
    cleanup_legacy.main()
    assert 'Dry run.' in capsys.readouterr().out
    with sessions() as db:
        assert db.get(LostItem, created['id']) is not None

    monkeypatch.setattr('sys.argv', ['cleanup_legacy.py', '--record', spec, '--confirm'])
    cleanup_legacy.main()
    assert 'Deleted 1 selected records' in capsys.readouterr().out
    with sessions() as db:
        assert db.get(LostItem, created['id']) is None
