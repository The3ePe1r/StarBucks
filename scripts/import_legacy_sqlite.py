"""Restore an explicitly chosen legacy SQLite snapshot into an EMPTY StarBucks database.
Use a local, read-only snapshot. Never log credentials, row values or connection URLs.
By default import the catalog only. Account and order records require explicit selection;
passwords from the publicly committed legacy snapshot are not trusted and are disabled.
"""
import argparse
import os
from pathlib import Path
import secrets
import sys
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.engine import URL
from werkzeug.security import generate_password_hash
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import app, db


def restore(snapshot: Path, include_private: bool) -> dict[str, int]:
    if not snapshot.is_file():
        raise FileNotFoundError('Snapshot missing')
    source = create_engine(URL.create('sqlite', database=f'file:{snapshot.resolve()}?mode=ro', query={'uri':'true'}))
    tables = [table for table in db.metadata.sorted_tables if table.name != 'product_images']
    with source.connect() as src, app.app_context():
        target = db.engine
        if target.dialect.name not in ('postgresql', 'sqlite'):
            raise RuntimeError('Refusing to restore to the legacy engine')
        db.create_all()
        counts = {}
        with target.begin() as dst:
            for table in tables:
                if dst.scalar(select(func.count()).select_from(table)):
                    raise RuntimeError('Refusing to merge into a nonempty target')
            for table in tables:
                if not include_private and table.name != 'products':
                    continue
                rows = [dict(row._mapping) for row in src.execute(select(table))]
                if table.name == 'users':
                    for row in rows:
                        # The legacy snapshot was committed into a public repository.
                        # Do not enable login with publicly exposed legacy password hashes.
                        row['password_hash'] = generate_password_hash(secrets.token_urlsafe(48))
                if rows:
                    dst.execute(table.insert(), rows)
                counts[table.name] = dst.scalar(select(func.count()).select_from(table))
                if counts[table.name] != len(rows):
                    raise RuntimeError(f'Row count mismatch: {table.name}')
                if target.dialect.name == 'postgresql' and rows:
                    dst.execute(text("SELECT setval(pg_get_serial_sequence(:table, 'id'), :max_id, true)"), {'table': table.name, 'max_id': max(row['id'] for row in rows)})
        return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--include-private', action='store_true', help='Explicitly include legacy account/order/support records; password login is disabled for imported accounts.')
    args = parser.parse_args()
    if not os.environ.get('DATABASE_URL'):
        parser.error('DATABASE_URL must reference the new destination database')
    print(restore(args.snapshot, args.include_private))
