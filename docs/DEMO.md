# Run the Chicago road safety demo

Start with the [local setup](../README.md#run-locally). Keep the dashboard visible beside the terminal. Use one terminal for commands and optionally a second to follow `docker compose logs -f --tail=5 worker`. Ctrl+C stops following the logs.

## Open the two sources

**PostgreSQL.** Count the crash units, then inspect a few records.

```bash
docker compose exec postgres psql -U analyst -d road -c "SELECT count(*) FROM vehicles"
docker compose exec postgres psql -U analyst -d road -c "SELECT vehicle_id, vehicle_type, maneuver FROM vehicles WHERE vehicle_id IS NOT NULL LIMIT 5"
```

**MinIO.** Sign in to the [local console](http://localhost:19001) with the local demo username `chicago` and the password `local_chicago_objects`, or the `S3_PASSWORD` override configured at initialization. The bucket `chicago-people` has two relevant prefixes.

- `incoming/` contains the active People Parquet files. The worker watches these files.
- `reserve/` holds historical records set aside for the demo. These records enter the pipeline only when added to a source.

Use the read-only verification command to compare both sources with the active snapshot.

```bash
docker compose exec worker python -m pipeline.check_live
```

A fresh installation has **1,014,874** PostgreSQL rows and **1,084,114** active people rows. The vehicle records include non-motor units. A total of 989,422 have a motor vehicle ID.

## Trace one dashboard number

The following read-only query runs in the worker. Paste the whole block, including the final `PY` on its own line. It reads the published snapshot even if a newer attempt failed.

```bash
docker compose exec -T worker python - <<'PY'
import json
import os
import duckdb
from pipeline.common import WORK

run_id = json.loads((WORK / "current.json").read_text())["run_id"]
os.chdir(WORK / "snapshots" / run_id)
duckdb.sql("""
    SELECT
        (SELECT count(*) FROM 'bronze/people/*.parquet') AS bronze,
        (SELECT count(*) FROM 'quarantine/people.parquet') AS rejected,
        (SELECT count(*) FROM 'silver/people.parquet') AS silver,
        (SELECT sum(persons) FROM 'gold/people_daily.parquet') AS gold_people
""").show()
duckdb.sql("SELECT age, reason FROM 'quarantine/people.parquet' LIMIT 5").show()
PY
```

In the initial load, 1,084,114 rows reach Bronze. Silver excludes ages −59 and −1, leaving 1,084,112 people. A Gold row can represent several people, so `sum(persons)` must match the Silver count. The dashboard reads that total.

## Demonstrate an automatic update

1. Open [Road user vulnerability](http://localhost:8501) and select the full date range and **All road users**. Read **People involved**.
2. Run the following command **once**. It copies one reserved file into the incoming prefix. It makes no calls to the dashboard or transformation functions.

```bash
docker compose exec worker python -m pipeline demo people
```

3. Keep the tab active and watch the worker publish a new `SUCCESS`. Allow for the poll interval, processing time and browser check. If the count does not change, check the worker logs and filters before adding another file.

| State | Active People rows | People involved | Overall injury rate |
|---|---:|---:|---:|
| Fresh installation | 1,084,114 | 1,084,112 | 9.98% |
| After first batch | 1,085,114 | 1,085,112 | 9.99% |

There are five separate 1,000-person batches. Further runs can leave a rounded rate unchanged. Use **People involved** to verify the count. The `repair` command preserves these additions.

### Optional database update

Open **Vehicle safety** with all dates and types. This command inserts 1,000 real, unoccupied parked vehicles into PostgreSQL once.

```bash
docker compose exec worker python -m pipeline demo vehicles
```

Starting from the baseline vehicle data, motor vehicles rise from 989,422 to 990,422 and distinct crashes from 497,791 to 497,796. People counts stay unchanged.

### Adding independent records

A new Parquet object in `incoming/` must have a new object key and all eight People fields in the [manifest](../data/manifest.json). For a new PostgreSQL unit, insert a row into `vehicles` using the seven fields listed there. Use new person or unit keys, ISO local dates and the original city categories. Use a matching crash ID and vehicle ID for occupants. Leave the vehicle ID empty for an unlinked person. A replay collapses duplicate rows. A conflicting value under an existing record key blocks publication.

## Demonstrate failures and recovery

Use these tests on a local demonstration installation. Run one case at a time, wait for the expected status, then repair or restart the affected service before proceeding. Monitor from the terminal.

```bash
docker compose exec worker python -m pipeline status
```

**Replay.** Copy the original People file under a second object key.

```bash
docker compose exec worker python -m pipeline demo duplicate
```

Expect `WARNING` with roughly 50% duplicates and an unchanged valid people count. After observing the warning, remove the test copy.

```bash
docker compose exec worker python -m pipeline demo repair
```

**Missing fields.** Wait for recovery before adding the malformed object.

```bash
docker compose exec worker python -m pipeline demo bad-schema
```

Expect `FAILED` and a list of missing columns. Check that the dashboard still shows the last published results. Remove the fault and wait for `SUCCESS`.

```bash
docker compose exec worker python -m pipeline demo repair
```

**Source outage.** On an isolated local instance, `docker compose stop postgres` interrupts the source. Wait for a failed attempt. Run `docker compose start postgres` to restore it. The worker retries automatically. A successful `pipeline.check_live` confirms recovery.

## Inspect run history

```bash
docker compose exec worker python -m pipeline status
docker compose exec worker tail -n 5 /app/work/pipeline.jsonl
docker compose exec worker cat /app/work/current.json
```

The worker writes JSON Lines and a SQLite `runs` table in `/app/work/metrics.sqlite`. The status command shows the latest five attempts. A poll with no changes skips the rebuild. Each snapshot lives under `/app/work/snapshots/<run_id>/` with `bronze`, `silver`, `gold`, `quarantine` and `checks.json`. The Bronze `objects.json` file maps part names in errors to MinIO keys.

## Troubleshooting

| Symptom | Check |
|---|---|
| Docker daemon unavailable | Start Docker Desktop and wait for the engine. |
| No compose file found | Open the folder containing `compose.yaml` in VS Code. |
| A port is busy | Check `docker compose ps`. To change a host port, set `DASHBOARD_PORT` or `CONSOLE_PORT` in `.env` and run `docker compose up -d`. |
| Reports still preparing | Run `docker compose ps -a` and `docker compose logs --tail=80 worker minio postgres`. The one-time `init-volumes` service normally exits with code zero. |
| Data differs from a fresh clone | Docker volumes can retain earlier batches across restarts. Compare `pipeline.check_live` with the current filters. Avoid removing volumes if the data is needed. |
| Page stays on the initial count | Confirm the tab is active on port 8501. The optional preview on 8502 reads fixed examples. |
| Source changed during the live check | Wait for the worker to finish publishing and repeat the check. |
