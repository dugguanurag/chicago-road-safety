# Validation evidence

The project uses three complementary checks. The eight automated tests run without live sources. The live check compares both active sources with the published results. The browser test follows a real file addition through to a visible change in the dashboard.

## Reproduce the checks

After [starting the project](../README.md#run-locally), run the following from the repository root.

```bash
docker compose exec worker python -m pipeline verify
docker compose exec worker python -m unittest discover -s tests -v
docker compose exec worker python -m pipeline.check_live
docker compose exec worker python -m pipeline status
```

| Check | What a pass establishes |
|---|---|
| Source bundle | Three Parquet files match the SHA-256 digests in [the manifest](../data/manifest.json). |
| [Dashboard tests](../tests/test_dashboard.py) | Both preview pages show the expected metrics and three charts. Filters and page navigation work. |
| [Transformation tests](../tests/test_pipeline.py) | Multiple occupants, new columns, duplicate input, conflicting keys, missing fields, invalid values and mismatched links are handled as designed. |
| [Live reconciliation](../pipeline/check_live.py) | Source counts exceed one million, the published source fingerprint is current, and the dashboard counts match the pipeline's recorded totals. |

The tests use small temporary fixtures and the bundled baseline preview. They stay independent of any batches added to the running project.

## Recorded integration runs

### December 17, 2026 · Browser refresh and recovery

A headless Chromium session opened the updated Streamlit application against a fresh worker, PostgreSQL 16.2 and a Moto S3 test server. The worker checked every three seconds for this run. Streamlit used its standard ten-second interval. The Compose configuration uses MinIO and a thirty-second idle poll.

| Action | Status | Observed result |
|---|---|---|
| Load both sources | SUCCESS | 1,014,874 units and 1,084,114 people. Two invalid ages, 203 unknown injury outcomes and zero unmatched nonempty links. |
| Copy a new people file | SUCCESS | The same open browser tab changed from 1,084,112 to 1,085,112 people. The injury rate changed from 9.98% to 9.99%. |
| Replay the base file | WARNING | 1,084,112 duplicate records, or 49.97686% of raw people rows. The valid total held at 1,085,112. |
| Add a malformed file | FAILED | The worker logged eight missing fields. The publication pointer was unchanged. |
| Remove both fault objects | SUCCESS | Zero duplicates, two invalid ages and a passing live check. The new batch remained active. |

[Five worker events from this test](browser-runs.jsonl). The failed attempt is intentional. Durations depend on the machine and workload.

### December 16, 2026 · Database update and additional checks

The [six-event integration log](validation-runs.jsonl) includes a separate database update using PostgreSQL and a simulated S3 endpoint. Inserting 1,000 parked vehicles raised the motor vehicle count from 989,422 to 990,422. The distinct crash count rose from 497,791 to 497,796. An unchanged source fingerprint skipped the rebuild.

A separate Docker Desktop run on macOS with PostgreSQL and MinIO confirmed the initial and first-batch counts, replay warning, missing-column rejection and recovery. During a PostgreSQL outage, the worker logged failed connections. After the database restarted, it retried successfully and the live totals reconciled.

## Check an installation

Follow the [demo procedure](DEMO.md) to repeat the update and failure scenarios against the running Compose services. Source changes persist in Docker volumes. The two example event files above are historical evidence. The active installation writes its own history under `/app/work`.
