"""Preview and remove explicitly identified legacy records."""
import argparse
from pathlib import Path
import sys

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import session_factory
from app.models import Confession, ConfessionLike, LostItem, Skill, SkillRequest
from app.services.lost_images import remove_file


TARGETS = {
    'lost': (LostItem, 'owner_id'),
    'skill': (Skill, 'owner_id'),
    'request': (SkillRequest, 'applicant_id'),
    'confession': (Confession, 'author_id'),
    'like': (ConfessionLike, 'user_id'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record', action='append', required=True, metavar='TYPE:RECORD_ID:ACTOR_ID',
                        help='TYPE is lost, skill, request, confession or like. For a like, use its post ID.')
    parser.add_argument('--confirm', action='store_true', help='Commit deletion for the listed records.')
    args = parser.parse_args()
    targets = set()
    for record in args.record:
        try:
            kind, record_id, actor_id = record.split(':')
            row_id, user_id = int(record_id), int(actor_id)
            if kind not in TARGETS or not all(0 < value <= 2**63 - 1 for value in (row_id, user_id)):
                raise ValueError
        except ValueError:
            parser.error(f'Invalid record specifier {record!r}')
        targets.add((kind, row_id, user_id))
    paths = []
    with session_factory()() as db:
        rows = []
        for kind, row_id, user_id in sorted(targets):
            model, column = TARGETS[kind]
            id_column = model.post_id if kind == 'like' else model.id
            record = db.scalar(select(model).where(id_column == row_id, getattr(model, column) == user_id)
                               .with_for_update())
            if record is None:
                parser.error(f'{kind}:{row_id}:{user_id} did not match. No records deleted.')
            rows.append(record)
            print(f'{kind}:{row_id}:{user_id}')
        if not args.confirm:
            print('Dry run. Dependent rows also follow foreign-key cascades if confirmed.')
            return
        for record in rows:
            if isinstance(record, LostItem):
                paths.extend(image.url for image in record.images)
            db.delete(record)
        db.commit()
    for path in paths:
        remove_file(path)
    print(f'Deleted {len(rows)} selected records and their dependent data.')


if __name__ == '__main__':
    main()
