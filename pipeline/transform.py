"""Deterministic Bronze -> Silver -> Gold transforms on a private candidate snapshot."""
from .common import db, SQL, quote, export, VEHICLES, PEOPLE

def bronze_views(c, base):
    extras = {}
    for name, fields in [('vehicles', VEHICLES), ('people', PEOPLE)]:
        files = sorted((base / 'bronze' / name).glob('*.parquet'))
        if not files:
            raise ValueError(f'No {name} files found')
        views, extra = [], set()
        for f in files:
            relation = f"read_parquet({quote(f)})"
            cols = {r[0].lower() for r in c.execute('DESCRIBE SELECT * FROM ' + relation).fetchall()}
            missing = set(fields) - cols
            if missing:
                raise ValueError(f'{name}/{f.name} missing required columns: {sorted(missing)}')
            extra |= cols - set(fields)
            projection = ','.join(f'"{col}"::VARCHAR AS "{col}"' for col in fields)
            views.append(f'SELECT {projection} FROM {relation}')
        c.execute('CREATE VIEW raw_' + name + ' AS ' + ' UNION ALL '.join(views))
        extras[name] = sorted(extra)
    return extras


def transform(base):
    metrics = {}
    with db() as c:
        metrics['extra_columns'] = bronze_views(c, base)
        c.execute((SQL / 'silver.sql').read_text())
        for name, key in [('vehicles','unit_id'), ('people','person_id')]:
            target = base / 'silver' / f'{name}.parquet'
            errors = base / 'quarantine' / f'{name}.parquet'
            export(c, f"SELECT * FROM checked_{name} WHERE reason IS NOT NULL", errors)
            # Reject conflicting versions instead of selecting an arbitrary winner.
            export(c, f"SELECT DISTINCT * FROM valid_{name}", target)
            c.execute(f"CREATE VIEW {name} AS FROM read_parquet({quote(target)})")
            n, unique = c.execute(f'SELECT count(*), count(distinct {key}) FROM {name}').fetchone()
            if not n:
                raise ValueError(f'No valid records left in {name}')
            if unique != n:
                raise ValueError(f'Conflicting {name} values for {n-unique:,} repeated IDs')
            total = c.execute(f'SELECT count(*) FROM raw_{name}').fetchone()[0]
            invalid = c.execute(f'SELECT count(*) FROM read_parquet({quote(errors)})').fetchone()[0]
            dup = total - n - invalid
            metrics[name] = dict(raw=total, valid=n, invalid=invalid, duplicates=dup,
                                 duplicate_pct=round(100*dup/total,5), invalid_pct=round(100*invalid/total,5))
        collision = c.execute("""SELECT 1 FROM vehicles WHERE vehicle_id IS NOT NULL
            GROUP BY crash_id,vehicle_id HAVING count(*)>1 LIMIT 1""").fetchone()
        if collision:
            raise ValueError('Non-unique vehicle links risk inflating person counts')
        metrics['unmatched_vehicle_links'] = c.execute("""SELECT count(*) FROM people p
            ANTI JOIN vehicles USING(crash_id,vehicle_id) WHERE p.vehicle_id IS NOT NULL""").fetchone()[0]
        metrics['unknown_injury'] = c.execute("SELECT count(*) FROM people WHERE severity='Unknown'").fetchone()[0]
        c.execute((SQL / 'gold.sql').read_text())
        for table in ('vehicle_daily','crash_daily','people_daily'):
            export(c, f"SELECT * FROM {table} ORDER BY ALL", base / 'gold' / (table+'.parquet'))
        totals = c.execute("""SELECT (SELECT sum(persons) FROM people_daily),
                              (SELECT sum(units) FROM vehicle_daily),
                              (SELECT count(*) FROM vehicles WHERE vehicle_id IS NOT NULL),
                              (SELECT sum(crashes) FROM crash_daily WHERE vehicle_type='*')""").fetchone()
        if totals[0] != metrics['people']['valid'] or not totals[1] or totals[1] != totals[2]:
            raise ValueError('Gold totals failed reconciliation')
        metrics['motor_vehicles'], metrics['motor_crashes'] = totals[1], totals[3]
    return metrics
