"""Reproduce the two data extracts using the City of Chicago SODA API."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
import duckdb

FIELDS = {
    'vehicles': 'crash_unit_id,crash_record_id,crash_date,unit_type,vehicle_id,vehicle_type,maneuver',
    'people': 'person_id,crash_record_id,crash_date,person_type,vehicle_id,age,injury_classification,safety_equipment'
}
CODES = {'vehicles': '68nd-jvt3', 'people': 'u6pd-qa9d'}
START, END = 2021*12+6, 2026*12

def month(i):
    return f'{i//12}-{i%12+1:02}-01'

def fetch(item):
    root, name, i = item
    path = root / f'{name}-{month(i)}.csv'
    if path.exists():
        return
    url = f'https://data.cityofchicago.org/resource/{CODES[name]}.csv'
    params = {'$select': FIELDS[name], '$limit': 50000,
              '$where': f"crash_date >= '{month(i)}T00:00:00' AND crash_date < '{month(i+1)}T00:00:00'",
              '$order': FIELDS[name].split(',')[0]}
    headers = {'X-App-Token': os.environ['CHICAGO_TOKEN']} if os.getenv('CHICAGO_TOKEN') else {}
    for attempt in range(5):
        temp = path.with_suffix('.part')
        try:
            r = requests.get(url, params=params, headers=headers, timeout=(25, 150))
            r.raise_for_status()
            temp.write_bytes(r.content)
            with duckdb.connect() as c:
                table = c.read_csv(str(temp), header=True, all_varchar=True)
                if table.columns != FIELDS[name].split(',') or not (0 < table.count('*').fetchall()[0][0] < 50000):
                    raise ValueError(f'Check schema or monthly page size in {path.name}')
            temp.replace(path)
            print(f'Downloaded {path.name}', flush=True)
            return
        except Exception as exc:
            print(path.name, exc, flush=True)
            if attempt == 4:
                raise
            time.sleep(3 * 2**attempt)

def download(root):
    root.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, [(root, name, i) for i in range(START, END) for name in CODES]))

if __name__ == '__main__':
    download(Path('work/downloads'))
