# Chicago Road Safety Analytics

Which vehicle maneuvers are associated with serious injuries? Which road users are most often injured in reported crashes? Explore both questions using **54 months of Chicago police reports**.

A Python worker reads PostgreSQL and MinIO, runs a Medallion pipeline in DuckDB, and publishes validated Parquet tables to two Streamlit dashboards. A fresh setup starts with **2,098,988 real source records**.

[Run locally](#run-locally) · [Data sources](#data-sources) · [Architecture](#architecture) · [Try a live update](#try-a-live-update) · [Quality checks](#quality-checks) · [Demo guide](docs/DEMO.md)

## Dashboards

| [Vehicle safety](docs/images/vehicle-safety.png) | [Road user vulnerability](docs/images/road-user-vulnerability.png) |
|:---|:---|
| [![Vehicle safety with ranked injury rates and monthly crash counts](docs/images/vehicle-safety.png)](docs/images/vehicle-safety.png) | [![Injuries by age, severity, road user and safety equipment](docs/images/road-user-vulnerability.png)](docs/images/road-user-vulnerability.png) |
| Compare vehicle types and maneuvers, then inspect monthly crash counts. | Compare injury outcomes by age, road user type and reported equipment use. |

**Two findings from the initial load** · July 2021 through December 2025, all filters cleared

- **Vehicle safety.** Of 589,007 people with known outcomes linked to vehicles going straight ahead, 4,844 had an incapacitating or fatal injury (**0.82%**). The corresponding proportion for left turns was **0.72%**.
- **Road user vulnerability.** Among people with known outcomes, **87.84%** of pedestrians and **72.24%** of cyclists in reported crashes sustained an injury.

These percentages describe people involved in recorded crashes. The data cannot establish the probability of a crash per trip or the causal effect of safety equipment. See [metric definitions and limitations](docs/METHODS.md).

## Run locally

Install **Docker Desktop with Docker Compose** and start the Docker engine. Allow about 5 GB of free disk space and 4 GB of Docker memory. The first build needs internet access for images and packages. Both city extracts are included.

From the directory containing [compose.yaml](compose.yaml), run the following commands.

```bash
docker compose up --build -d
docker compose logs -f worker
```

Wait for `SUCCESS`. Press **Ctrl+C** to leave the logs. The services continue running. On a subsequent start, an unchanged source can skip processing. Use the checks below to confirm that the published data is ready.

| Service | Where to find it |
|---|---|
| Dashboards | [localhost:8501](http://localhost:8501) |
| MinIO console | [localhost:19001](http://localhost:19001) → `chicago-people` → `incoming/` |
| PostgreSQL | Database `road`, table `vehicles`, reachable inside the Compose network |
| Worker | `docker compose exec worker python -m pipeline status` |

```bash
docker compose ps
docker compose exec worker python -m pipeline.check_live
```

A passing check confirms both sources exceed one million rows and the published totals reconcile. A fresh installation shows **497,791 crashes**, **989,422 motor vehicles** and **1,084,112 people**.

> **Local use only.** The web ports bind to the local machine. [Configuration and demo login](docs/DEMO.md#open-the-two-sources) cover the default setup. For overrides, copy [.env.example](.env.example) to `.env` before the first start. Keep real credentials out of Git.

Stop with `docker compose down`. Resume with `docker compose up -d`. Named volumes preserve local data and demo additions. The Compose project is named `chicago-safety`, so two copies on the same Docker engine can share the same state.

## Data sources

The Chicago Police Department reports both datasets through the City of Chicago Data Portal. The included snapshot covers **July 1, 2021 to December 31, 2025**. Each source row represents a crash unit or a person involved in a crash.

| Public dataset | Storage read by the worker | Bundled rows | Reserved for demos | Active at first start |
|---|---|---:|---:|---:|
| [Traffic Crashes – Vehicles](https://data.cityofchicago.org/Transportation/Traffic-Crashes-Vehicles/68nd-jvt3) | PostgreSQL table | 1,015,874 | 1,000 | 1,014,874 |
| [Traffic Crashes – People](https://data.cityofchicago.org/Transportation/Traffic-Crashes-People/u6pd-qa9d) | MinIO Parquet objects | 1,089,114 | 5,000 | 1,084,114 |

The [loader](pipeline/source.py) verifies the [manifest and checksums](data/manifest.json), restores the original crash IDs and initializes both sources. The reserved batches contain real historical records. Subsequent refreshes monitor the two local systems. [Source citations and extract reproduction](docs/METHODS.md#data-provenance) explain how to obtain a new city snapshot.

## Architecture

The Medallion architecture separates raw copies, validated records and report-ready summaries.

```mermaid
flowchart TD
    PG["PostgreSQL · crash units"] --> B["Bronze · raw Parquet"]
    S["MinIO · people files"] --> B
    B --> V["Silver · validate and deduplicate"]
    V --> Q["Quarantine · rejected rows and reasons"]
    V --> G["Gold · join and aggregate by day"]
    G --> C["Check totals and publish"]
    C --> A["Vehicle safety"]
    C --> D["Road user vulnerability"]
```

1. **Bronze** captures a consistent read of the vehicle table, copies active People files and checks whether the object list changed during ingestion.
2. **Silver** standardizes types and categories, removes exact normalized duplicates and records invalid rows separately. In the initial load, two impossible ages explain the difference between 1,084,114 source rows and 1,084,112 valid people.
3. **Gold** groups occupants by `crash_id` and `vehicle_id` before counting vehicles. A separate left join preserves pedestrians and cyclists without a motor vehicle ID. DuckDB writes daily vehicle, crash and people summaries.
4. **Publication** replaces `current.json` only after counts reconcile. The dashboard reads the active Gold files from a read-only volume. A failed candidate leaves the previous report available.

**Why two join keys?** In one July 2021 crash, two vehicles carried three people. Matching only the crash ID would create six pairs. Matching the vehicle ID within that crash gives the correct three. [See the join in SQL](sql/gold.sql).

## Try a live update

Open **Road user vulnerability** at [localhost:8501](http://localhost:8501) with all dates and road users selected. Record **People involved**. Run the following **once** to copy the next 1,000-person batch into MinIO.

```bash
docker compose exec worker python -m pipeline demo people
```

Leave the page open. The first batch changes **1,084,112 → 1,085,112** and the overall injury rate **9.98% → 9.99%**. Each invocation uses the next available batch, up to five. A previously used installation starts at its existing count.

The worker checks for changes every 30 seconds while idle. It compares a PostgreSQL revision counter, column metadata, MinIO object names and ETags, and transformation checksums. A change triggers a full rebuild. Streamlit checks the publication pointer every 10 seconds. Allow processing time in addition to those intervals.

## Quality checks

| Scenario | Pipeline response | Evidence |
|---|---|---|
| File replay | Collapse duplicate rows and warn at 5% duplication | The replay test recorded 49.98% duplicates with an unchanged valid people count. |
| Invalid ages | Quarantine rows with reasons and warn at 1% invalid records | The initial run isolated two rows. |
| Schema change | Record extra fields and reject files missing required fields | Missing fields appear in the failed run. |
| Conflicting records | Block publication if a key has conflicting versions | The previous report stays available. |
| Source outage | Log the failure and retry | Processing resumes after the source returns. |

Monitoring stays in the worker. Use these commands for the five latest attempts and the eight automated tests.

```bash
docker compose exec worker python -m pipeline status
docker compose exec worker python -m unittest discover -s tests -v
```

[Run the failure and recovery demo](docs/DEMO.md) · [Review test evidence](docs/VALIDATION.md) · [Inspect sample run logs](docs/browser-runs.jsonl)

## Code guide

| Area | Entry points |
|---|---|
| Local services and image | [compose.yaml](compose.yaml) · [Dockerfile](Dockerfile) |
| Extract preparation and loading | [download.py](pipeline/download.py) · [pack.py](pipeline/pack.py) · [source.py](pipeline/source.py) |
| Polling, transformation and publication | [worker.py](pipeline/worker.py) · [transform.py](pipeline/transform.py) |
| SQL rules | [Change trigger](sql/postgres.sql) · [Silver](sql/silver.sql) · [Gold](sql/gold.sql) |
| Reporting | [app.py](app.py) · [Dashboard queries](dashboard/queries.py) · [Charts](dashboard/charts.py) |
| Verification | [Live check](pipeline/check_live.py) · [Pipeline tests](tests/test_pipeline.py) · [Dashboard tests](tests/test_dashboard.py) |

<details>
<summary>Preview the dashboards without Docker</summary>

Use Python 3.12 from the repository root. This mode reads the initial [Gold preview](data/preview) and leaves source monitoring off. The live update demonstration requires the Docker setup above.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
PREVIEW=1 python -m streamlit run app.py --server.address=127.0.0.1 --server.port=8502
```

Open [localhost:8502](http://localhost:8502). VS Code users can also select the Python environment and launch the [preview configuration](.vscode/launch.json).

</details>
