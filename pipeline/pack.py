"""Optional data rebuild. Never called by normal startup."""
import argparse
from pathlib import Path
from .common import WORK, db, save, now, sha, export, quote
from .download import download, CODES, FIELDS, START, END, month


def pack(src, out):
    out.mkdir(parents=True, exist_ok=True)
    info = {"prepared_utc": now(), "publisher": "City of Chicago / Chicago Police Department",
            "start": month(START), "end_exclusive": month(END), "source_ids": CODES, "fields": FIELDS,
            "counts": {}, "sha256": {}}
    with db() as c:
        for name in CODES:
            files = [str(src / f'{name}-{month(i)}.csv') for i in range(START, END)]
            c.execute(f"CREATE TABLE {name} AS SELECT * FROM read_csv({files!r},header=true,all_varchar=true)")
            pk = FIELDS[name].split(',')[0]
            n, distinct, bad = c.execute(f"""SELECT count(*),count(distinct {pk}),
              count(*) filter(where not regexp_full_match(coalesce(crash_record_id,''),'[0-9a-f]{{128}}'))
              FROM {name}""").fetchone()
            if n < 1000000 or distinct != n or bad:
                raise ValueError(f"{name}: check coverage, keys and ID encoding {n,distinct,bad}")
            info["counts"][name] = n
        # Dictionary compression only. The loader restores every 128-character ID.
        c.execute("""CREATE TABLE ids AS SELECT row_number() over(order by ts, crash_record_id)::INT AS crash_key,
                 crash_record_id FROM (SELECT crash_record_id,min(crash_date) ts FROM
                 (SELECT crash_record_id, crash_date FROM vehicles UNION ALL
                  SELECT crash_record_id, crash_date FROM people) GROUP BY 1)""")
        export(c, "SELECT crash_key,unhex(crash_record_id) AS bytes_id FROM ids ORDER BY crash_key", out/"keys.parquet")
        for name in CODES:
            pk = FIELDS[name].split(',')[0]
            export(c, f"""SELECT crash_key, s.* EXCLUDE(crash_record_id)
                FROM {name} s JOIN ids USING(crash_record_id) ORDER BY crash_key, {pk}""", out/f"{name}.parquet")
        for name in (*CODES, 'keys'):
            info['sha256'][name + '.parquet'] = sha(out / (name + '.parquet'))
    save(out / "manifest.json", info)
    print(info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=WORK / 'new-extract')
    args = parser.parse_args()
    download(WORK / 'downloads')
    pack(WORK / 'downloads', args.out)
