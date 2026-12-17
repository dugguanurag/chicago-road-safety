"""One writer. Snapshots are private until an atomic pointer switch."""
import json
import os
import shutil
import sqlite3
import time
import traceback
import uuid
from pathlib import Path
from .common import WORK, SQL, BUCKET, db, quote, export, sha, now, save
from .source import pg, storage, objects, seed
from .transform import transform

CURRENT = WORK / 'current.json'
RUNS = WORK / 'snapshots'
INTERVAL = int(os.getenv('POLL_SECONDS', '30'))


def record(event):
    event['time'] = now()
    line = json.dumps(event, sort_keys=True)
    print(line, flush=True)
    with (WORK / 'pipeline.jsonl').open('a') as f:
        f.write(line + '\n')
    with sqlite3.connect(WORK / 'metrics.sqlite') as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS runs
                     (time text, run_id text, status text, seconds real, details text)""")
        conn.execute('INSERT INTO runs VALUES (?,?,?,?,?)',
                     (event['time'], event['run_id'], event['status'], event['seconds'], line))


def status():
    if not (WORK / 'metrics.sqlite').exists():
        print('No completed attempts yet. Check docker compose logs worker.')
        return
    with sqlite3.connect(WORK / 'metrics.sqlite') as conn:
        for (detail,) in conn.execute('SELECT details FROM runs ORDER BY rowid DESC LIMIT 5'):
            d = json.loads(detail)
            print(d['time'], d['status'], str(d['seconds'])+'s', d.get('error', ''))
            for source in ('vehicles','people'):
                if source in d:
                    m = d[source]
                    print(f"  {source}: raw={m['raw']:,} valid={m['valid']:,} "
                          f"duplicates={m['duplicates']:,} ({m['duplicate_pct']}%) "
                          f"invalid={m['invalid']:,} ({m['invalid_pct']}%)")
            for msg in d.get('warnings', []):
                print('  WARNING',msg)


def fingerprint(conn, keys):
    cols = conn.execute("""SELECT column_name,data_type FROM information_schema.columns
         WHERE table_schema='public' AND table_name='vehicles' ORDER BY ordinal_position""").fetchall()
    revision = conn.execute("SELECT revision FROM source_revision").fetchone()[0]
    return {'revision': revision, 'schema': [list(row) for row in cols], 'objects': keys,
            'code': [sha(path) for path in (SQL / 'gold.sql', SQL / 'silver.sql',
                                            Path(__file__).with_name('transform.py'), Path(__file__))]}


def extract(base, conn, s, keys):
    bronze = base / 'bronze'
    (bronze / 'people').mkdir(parents=True)
    tmp = bronze / 'vehicles.csv'
    with conn.cursor().copy('COPY vehicles TO STDOUT WITH (FORMAT CSV,HEADER)') as copy, tmp.open('wb') as out:
        while block := copy.read():
            out.write(block)
    with db() as c:
        export(c, f"SELECT * FROM read_csv({quote(tmp)},header=true,all_varchar=true)",
               bronze / 'vehicles' / 'source.parquet')
    tmp.unlink()
    if not keys:
        raise ValueError('No incoming Parquet objects')
    mapping = {}
    for i, key in enumerate(sorted(keys)):
        f = bronze / 'people' / f'part-{i:04}.parquet'
        s.download_file(BUCKET, key, str(f))
        mapping[f.name] = key
    save(bronze / 'objects.json', mapping)
    if objects(s) != keys:
        raise RuntimeError('Object list changed during ingestion. Retrying next cycle.')


def warnings(metrics):
    out = []
    for name in ('vehicles','people'):
        m = metrics[name]
        if m['duplicate_pct'] >= 5:
            out.append(f"{name} high duplication: {m['duplicate_pct']}%")
        if m['invalid_pct'] >= 1:
            out.append(f"{name} invalid records: {m['invalid_pct']}%")
        if m['raw'] < 1000000:
            out.append(f"{name} under 1M rows")
    if metrics['unmatched_vehicle_links']:
        out.append(f"{metrics['unmatched_vehicle_links']} unmatched vehicle links")
    return out


def run_once():
    RUNS.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    run_id = uuid.uuid4().hex
    base = RUNS / run_id
    event = {'run_id': run_id}
    published = False
    try:
        old = json.loads(CURRENT.read_text()) if CURRENT.exists() else {}
        s = storage()
        with pg() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            keys = objects(s)
            version = fingerprint(conn, keys)
            if not (WORK / 'retry').exists() and version == old.get('sources') and all(
                    (RUNS / old['run_id'] / 'gold' / f'{t}_daily.parquet').exists()
                    for t in ('people','vehicle','crash')):
                return False
            print(f'Building snapshot {run_id} ...', flush=True)
            extract(base, conn, s, keys)
        event.update(transform(base))
        event['warnings'] = warnings(event)
        event['status'] = 'WARNING' if event['warnings'] else 'SUCCESS'
        save(base / 'checks.json', event)
        save(CURRENT, {'run_id': run_id, 'sources': version, 'published_utc': now()})
        published = True
        (WORK / 'retry').unlink(missing_ok=True)
        # Keep the last good previous snapshot for readers and debugging.
        for path in RUNS.iterdir():
            if path.name not in (run_id, old.get('run_id')) and len(path.name) == 32 and path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
    except Exception as exc:
        event.update(status='FAILED',error=str(exc))
        if not published:
            (WORK / 'retry').touch()
            shutil.rmtree(base, ignore_errors=True)
        raise
    finally:
        if 'status' in event:
            event['seconds'] = round(time.monotonic() - start, 2)
            record(event)
    return True


def watch():
    WORK.mkdir(exist_ok=True, parents=True)
    initialized = False
    while True:
        try:
            if not initialized:
                seed()
                initialized = True
            run_once()
        except Exception as exc:
            if not initialized:
                record(dict(status='FAILED',run_id='setup',seconds=0,error=str(exc)))
            traceback.print_exc()
            print(f'Retrying in {INTERVAL}s. The previous successful snapshot remains active.', flush=True)
        time.sleep(INTERVAL)
