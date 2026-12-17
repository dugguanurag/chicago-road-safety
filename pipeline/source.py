"""Populate the two independent source systems. The pipeline reads only those systems."""
import json
import os
import time
from pathlib import Path
import tempfile

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
import psycopg

from .common import DATA, SQL, BUCKET, VEHICLES, PEOPLE, db, quote, export, sha


def pg():
    return psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=8)


def storage():
    return boto3.client('s3', endpoint_url=os.environ["S3_ENDPOINT"],
                        aws_access_key_id=os.environ["S3_USER"], aws_secret_access_key=os.environ["S3_PASSWORD"],
                        region_name='us-east-1', config=Config(signature_version='s3v4',
                        s3={'addressing_style': 'path'}, retries={'max_attempts': 3},
                        connect_timeout=5, read_timeout=60, request_checksum_calculation='when_required'))


def objects(s):
    pages = s.get_paginator('list_objects_v2').paginate(Bucket=BUCKET, Prefix="incoming/")
    return {entry['Key']: entry['ETag'] for page in pages for entry in page.get('Contents', [])
            if entry['Key'].lower().endswith('.parquet')}


def ready(s):
    for attempt in range(24):
        try:
            with pg() as conn:
                conn.execute((SQL / 'postgres.sql').read_text())
            try:
                s.head_bucket(Bucket=BUCKET)
            except ClientError as exc:
                if exc.response['ResponseMetadata']['HTTPStatusCode'] != 404:
                    raise
                s.create_bucket(Bucket=BUCKET)
            return
        except Exception as exc:
            if attempt == 23:
                raise
            print(f'Waiting for source services ({attempt+1}/24): {exc}', flush=True)
            time.sleep(3)


def unpack(c, name):
    """Expand the key dictionary. Ordinal is for reproducible source-only demos."""
    fields = VEHICLES if name == 'vehicles' else PEOPLE
    path = quote(DATA / (name + '.parquet'))
    keys = quote(DATA / 'keys.parquet')
    order = ""
    if name == 'vehicles':
        # Only reserve unoccupied parked vehicles so no person loses a join.
        people = quote(DATA / 'people.parquet')
        order = f"""CASE WHEN unit_type='PARKED' AND vehicle_id IS NOT NULL AND
                   vehicle_id NOT IN (SELECT vehicle_id FROM read_parquet({people})
                                       WHERE vehicle_id IS NOT NULL) THEN 0 ELSE 1 END, """
    c.execute(f"""CREATE OR REPLACE TEMP TABLE {name} AS
        SELECT {','.join(fields)},row_number() OVER(ORDER BY {order}md5({fields[0]}),{fields[0]}) AS seq
        FROM read_parquet({path}) JOIN
        (SELECT crash_key,lower(hex(bytes_id)) crash_record_id FROM read_parquet({keys})) USING(crash_key)""")
    n = c.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    if n != json.loads((DATA / 'manifest.json').read_text())['counts'][name]:
        raise ValueError(f'Unexpected record count after unpacking {name}')


def copy_in(conn, path):
    with conn.cursor().copy(f"COPY vehicles ({','.join(VEHICLES)}) FROM STDIN WITH (FORMAT CSV,HEADER)") as copy:
        with path.open('rb') as f:
            while chunk := f.read(1024 * 1024):
                copy.write(chunk)


def stage(c, root, name):
    unpack(c, name)
    if name == 'vehicles':
        for label, where in [('base', 'seq>1000'), ('extra', 'seq<=1000')]:
            c.execute(f"""COPY (SELECT * EXCLUDE(seq) FROM vehicles WHERE {where})
                TO {quote(root / (label+'.csv'))} (HEADER,FORMAT CSV)""")
    else:
        for i in range(6):
            where = 'seq>5000' if i == 0 else f'seq>{(i-1)*1000} AND seq<={i*1000}'
            export(c, f"SELECT * EXCLUDE(seq) FROM people WHERE {where}", root / f'people-{i}.parquet')
    c.execute(f"DROP TABLE {name}")


def seed():
    s = storage()
    ready(s)
    with pg() as conn:
        seeded = conn.execute('SELECT seeded FROM source_revision').fetchone()[0]
    keys = objects(s)
    if seeded and 'incoming/people-0.parquet' in keys and (DATA / 'manifest.json').exists():
        print('Found existing sources. Leaving data intact.', flush=True)
        return
    verify_bundle()
    with tempfile.TemporaryDirectory() as folder, db() as c:
        root = Path(folder)
        if not seeded:
            print("Loading the PostgreSQL vehicle source...", flush=True)
            stage(c, root, 'vehicles')
            s.upload_file(str(root / 'extra.csv'), BUCKET, 'reserve/vehicles.csv')
            with pg() as conn:
                conn.execute('LOCK TABLE vehicles IN EXCLUSIVE MODE')
                if conn.execute("SELECT EXISTS(SELECT FROM vehicles)").fetchone()[0]:
                    raise RuntimeError('Refusing to overwrite an uninitialized nonempty table')
                copy_in(conn, root / 'base.csv')
                n = conn.execute('SELECT count(*) FROM vehicles').fetchone()[0]
                if n < 1000000:
                    raise RuntimeError('Insufficient vehicle data')
                conn.execute('UPDATE source_revision SET seeded=true')
            print(f"PostgreSQL ready: {n:,} rows", flush=True)
        if 'incoming/people-0.parquet' not in keys:
            print("Loading the MinIO people source...", flush=True)
            stage(c, root, 'people')
            for i in (1, 2, 3, 4, 5, 0):
                name = f'people-{i}.parquet'
                prefix = 'reserve' if i else 'incoming'
                s.upload_file(str(root / name), BUCKET, f'{prefix}/{name}')
            print("MinIO ready", flush=True)


def verify_bundle():
    manifest = json.loads((DATA / 'manifest.json').read_text())
    for name, digest in manifest['sha256'].items():
        if sha(DATA / name) != digest:
            raise RuntimeError(f'Checksum failed: {name}. Extract the ZIP again.')
    if manifest['counts']['people'] < 1005000 or manifest['counts']['vehicles'] < 1001000:
        raise ValueError('Too few records after reserving demo batches')


def demo(kind):
    s = storage()
    if kind == 'vehicles':
        with tempfile.TemporaryDirectory() as temp, pg() as conn:
            path = Path(temp) / 'extra.csv'
            s.download_file(BUCKET, 'reserve/vehicles.csv', str(path))
            with path.open() as f:
                next(f)
                first = next(f).split(',')[0].strip('"')
            if conn.execute("SELECT 1 FROM vehicles WHERE crash_unit_id=%s LIMIT 1", (first,)).fetchone():
                raise SystemExit('Vehicle batch already added.')
            copy_in(conn, path)
        print('Added 1,000 real records to PostgreSQL.')
    elif kind == 'people':
        keys = objects(s)
        for i in range(1, 6):
            name = f'people-{i}.parquet'
            if 'incoming/' + name not in keys:
                s.copy_object(Bucket=BUCKET, Key='incoming/' + name,
                              CopySource={'Bucket': BUCKET, 'Key': 'reserve/' + name})
                print(f'Added 1,000 real people to MinIO (batch {i} of 5).')
                return
        raise SystemExit('All five batches already added.')
    elif kind == 'duplicate':
        s.copy_object(Bucket=BUCKET, Key='incoming/replay.parquet',
                      CopySource={'Bucket': BUCKET, 'Key': 'incoming/people-0.parquet'})
        print('Replayed the base file under a second key. Expect a duplicate warning.')
    elif kind == 'bad-schema':
        with db() as c, tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'bad.parquet'
            export(c, "SELECT 'invalid' AS missing_fields", path)
            s.upload_file(str(path), BUCKET, 'incoming/bad-schema.parquet')
            print('Added a malformed test file. Expect a failed run and unchanged dashboard.')
    elif kind == 'repair':
        for key in ('incoming/bad-schema.parquet', 'incoming/replay.parquet'):
            s.delete_object(Bucket=BUCKET, Key=key)
        print('Removed only the two fault-injection files.')
