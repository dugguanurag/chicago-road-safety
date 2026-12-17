"""Small parameterized DuckDB queries over the published Gold snapshot."""
import duckdb
from pipeline.common import quote


def connect(folder):
    c = duckdb.connect(config={'threads':2})
    for name in ('vehicle','crash','people'):
        path = quote(folder / f'{name}_daily.parquet')
        c.execute(f'CREATE VIEW {name} AS SELECT * FROM read_parquet({path})')
    return c


def filters(c, mode):
    table, field = ('vehicle','vehicle_type') if mode=='vehicle' else ('people','person_type')
    bounds = c.execute(f'SELECT min(day),max(day) FROM {table}').fetchone()
    options = [r[0] for r in c.execute(f'SELECT DISTINCT {field} FROM {table} ORDER BY 1').fetchall()]
    return bounds, ['*'] + options


def vehicle(c, start, end, choice):
    args = [start, end, choice]
    c.execute("""CREATE TEMP TABLE selected AS SELECT * FROM vehicle
        WHERE day BETWEEN $1 AND $2 AND ($3='*' OR vehicle_type=$3)""", args)
    trend = c.execute("""SELECT date_trunc('month',day) AS period, sum(crashes)::BIGINT AS n
        FROM crash WHERE day BETWEEN $1 AND $2 AND vehicle_type=$3 GROUP BY 1 ORDER BY 1""",args).fetchdf()
    units, rate, deaths = c.execute("""SELECT sum(units),sum(serious)/nullif(sum(known),0),
                                   sum(fatalities) FROM selected""").fetchone()
    def series(dim):
        return c.execute(f"""WITH groups AS (
          SELECT {dim} AS label, sum(known)::BIGINT AS n, sum(serious)::BIGINT AS cases,
            sum(serious)/nullif(sum(known),0) AS rate
          FROM selected GROUP BY 1 HAVING sum(known)>0 ORDER BY n DESC, label LIMIT 8)
          SELECT * FROM groups ORDER BY rate,label""").fetchdf()
    return (int(trend.n.sum()), units, rate, deaths), series('vehicle_type'), series('maneuver'), trend


def people(c, start, end, choice):
    c.execute("""CREATE TEMP TABLE selected AS SELECT *, IF(severity='Unknown',0,persons) AS known,
          IF(severity IN ('Unknown','None'),0,persons) AS injured
          FROM people WHERE day BETWEEN $1 AND $2 AND ($3='*' OR person_type=$3)""", [start,end,choice])
    kpis = c.execute("""SELECT sum(persons), sum(injured)/nullif(sum(known),0),
        sum(injured) FILTER(WHERE person_type='PEDESTRIAN') /
            nullif(sum(known) FILTER(WHERE person_type='PEDESTRIAN'),0),
        sum(injured) FILTER(WHERE person_type='BICYCLE') /
            nullif(sum(known) FILTER(WHERE person_type='BICYCLE'),0) FROM selected""").fetchone()
    ages = c.execute("""SELECT age_group AS label,sum(known)::BIGINT AS n,sum(injured)::BIGINT AS cases,
        sum(injured)/sum(known) AS rate FROM selected WHERE age_group<>'Unknown'
        GROUP BY 1 HAVING sum(known)>0 ORDER BY 1""").fetchdf()
    severity = c.execute("""SELECT person_type,severity,sum(persons)::BIGINT AS n,
          sum(persons)/sum(sum(persons)) over(partition by person_type) AS share
          FROM selected GROUP BY 1,2 ORDER BY 1,2""").fetchdf()
    gear = c.execute("""SELECT gear AS label,use_status,sum(known)::BIGINT AS n,
        sum(injured)::BIGINT AS cases,sum(injured)/sum(known) AS rate FROM selected
        WHERE gear IS NOT NULL GROUP BY 1,2 HAVING sum(known)>0 ORDER BY 1 DESC""").fetchdf()
    return kpis, ages, severity, gear
