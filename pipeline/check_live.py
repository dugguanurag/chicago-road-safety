"""Read-only check of live source counts, last published batch and business totals."""
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from dashboard.queries import connect, filters, vehicle, people
from .common import BUCKET, db, quote
from .worker import CURRENT, RUNS, fingerprint
from .source import pg, storage, objects


def check():
    if not CURRENT.exists():
        raise SystemExit('First snapshot pending. See docker compose logs worker.')
    state = json.loads(CURRENT.read_text())
    root = RUNS / state['run_id']
    report = json.loads((root / 'checks.json').read_text())
    s = storage()
    keys = objects(s)
    with pg() as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        if fingerprint(conn,keys) != state['sources']:
            raise SystemExit('Sources changed since publication. Wait for the worker and check its logs.')
        units = conn.execute('SELECT count(*) FROM vehicles').fetchone()[0]
    people_count = 0
    with TemporaryDirectory() as tmp, db() as c:
        f=Path(tmp)/'batch.parquet'
        for key in keys:
            s.download_file(BUCKET,key,str(f))
            people_count += c.execute(f"SELECT count(*) FROM read_parquet({quote(f)})").fetchone()[0]
    for name,n in [('vehicles',units), ('people',people_count)]:
        print(f"{name} in source = {n:,}")
        if n<1_000_000 or n!=report[name]['raw']:
            raise SystemExit(f'{name} below one million or out of sync')
    for mode,fn in [('vehicle',vehicle), ('people',people)]:
        with connect(root / 'gold') as c:
            bounds,_=filters(c,mode)
            values=fn(c,*bounds,'*')[0]
            print(f'{mode} dashboard KPIs = {values}')
            if mode=='vehicle' and values[:2]!=(report['motor_crashes'],report['motor_vehicles']):
                raise SystemExit('Vehicle totals do not reconcile')
            if mode=='people' and values[0]!=report['people']['valid']:
                raise SystemExit('People total does not reconcile')
    if objects(s)!=keys or json.loads(CURRENT.read_text())!=state:
        raise SystemExit('Data changed during the check. Run it again.')
    print('PASS: both live sources exceed one million rows and dashboard totals reconcile.')


if __name__ == '__main__':
    check()
