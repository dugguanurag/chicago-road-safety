# How the project works

## Data provenance

The City of Chicago publishes both datasets on behalf of the Chicago Police Department. They describe police-reported traffic crashes. This project uses two distinct tables from one publisher and two independent storage systems. The records cover 54 calendar months. The city may correct past reports, so a fresh download may differ slightly.

1. Chicago Police Department. [Traffic Crashes – Vehicles](https://data.cityofchicago.org/Transportation/Traffic-Crashes-Vehicles/68nd-jvt3), City of Chicago Data Portal, dataset 68nd-jvt3. [CSV API](https://data.cityofchicago.org/resource/68nd-jvt3.csv). Retrieved December 16, 2026.
2. Chicago Police Department. [Traffic Crashes – People](https://data.cityofchicago.org/Transportation/Traffic-Crashes-People/u6pd-qa9d), City of Chicago Data Portal, dataset u6pd-qa9d. [CSV API](https://data.cityofchicago.org/resource/u6pd-qa9d.csv). Retrieved December 16, 2026.

The extracts use local crash dates from 2021-07-01 inclusive to 2026-01-01 exclusive. They include only the fields listed in [the manifest](../data/manifest.json). A shared dictionary stores long hexadecimal crash IDs once to reduce ZIP size. The loader restores the original strings before seeding. The dictionary is a compression aid for the extracts. It does not supply new observations.

| Calendar period | Crash units | People |
|---|---:|---:|
| July–December 2021 | 117,649 | 124,961 |
| 2022 | 220,602 | 233,845 |
| 2023 | 227,436 | 245,190 |
| 2024 | 228,316 | 246,702 |
| 2025 | 221,871 | 238,416 |
| **Total** | **1,015,874** | **1,089,114** |

To reproduce the extracts separately using the Python environment described in the [README](../README.md), run `python -m pipeline.pack` at the project root. This downloads 108 monthly CSV files into `work/downloads` and creates `work/new-extract`. It reuses completed downloads. An optional CHICAGO_TOKEN environment variable is supported. The bundled snapshot and running sources stay unchanged. Compare counts and schema before adopting any new extract.

## Data flow

```mermaid
flowchart TD
    P["PostgreSQL · vehicles"] --> B["Bronze · raw snapshot"]
    S["MinIO · people Parquet"] --> B
    B --> V["Silver · validate and deduplicate"]
    V --> Q["Quarantine · rejected rows and reasons"]
    V --> G["Gold · join and aggregate by day"]
    G --> A["Vehicle safety"]
    G --> C["Road user vulnerability"]
```

**Initialization.** The worker verifies checksums. PostgreSQL receives the vehicle source via transactional COPY. MinIO stores the active People object in `chicago-people/incoming/`. Separate reserved files support demonstrations. They never enter the pipeline until added to the active sources. Records are ordered deterministically using an MD5 sort of the record ID. The 1,000 parked vehicles selected for the database demonstration have no linked people. The five 1,000-person batches use the first 5,000 people in the deterministic ordering.

**Change detection.** A PostgreSQL statement trigger tracks committed inserts, updates, deletes and truncations. The worker also compares column metadata, incoming object names and ETags, and transformation file checksums. It skips work if these match the last published version. Automatic updates start when you change PostgreSQL or MinIO. The project does not continually download the public portal.

**Bronze.** A repeatable-read transaction captures the vehicle table. The worker saves it as Parquet, downloads incoming People Parquet files and rechecks the object list. This is a full snapshot on change, practical at this scale. The database and object store have no shared transaction. A change during a run can trigger a further pass.

**Silver.** Every file is checked for required fields. Extra columns are recorded and preserved in Bronze. The known fields are trimmed, standardized and typed. Rows with malformed IDs, unparseable dates, invalid ages or unexpected injury classes go to quarantine with a reason. Missing age remains unknown. Exact normalized duplicates collapse to one row. Conflicting versions of one key or ambiguous vehicle links stop publication. Missing injury data stays unknown and is excluded from injury-rate denominators.

**Gold.** DuckDB writes three compact daily tables for the two reports. The extra daily crash table keeps distinct counts correct across categories. Quality gates compare counts across layers. The worker writes a new current.json pointer atomically only after the checks pass. The previous good snapshot remains available. A failed attempt retains the previous pointer and is retried. The latest two successful snapshots are retained in the named volume.

## Why the join matters

The unit record key is crash_unit_id. The person record key is person_id. In this extract the correct person-to-vehicle match uses **both crash_record_id and vehicle_id**. On the full extracts all 1,064,549 people with a populated vehicle ID matched exactly one vehicle with these two fields. Using crash_unit_id in place of vehicle_id alongside the crash ID produced zero matches. The pipeline enforces uniqueness of the vehicle side.

A real crash on July 1, 2021 (ID prefix `629bfcf3`) involved two vehicles. Vehicle `1072242` had a driver. Vehicle `1072251` had a driver and a passenger with a minor injury. Joining on the crash ID alone creates six pairs. The full crash ID and vehicle ID together give three people, two vehicles and one crash. It aggregates people per vehicle before calculating vehicle statistics. Pedestrians and cyclists can have no vehicle ID, so the people report retains them with a left join.

## Business objective 1 • Vehicle safety

A transport analyst can identify vehicle groups and maneuvers worth investigating for serious injuries. Motor vehicles have a nonempty vehicle ID. This excludes standalone pedestrian and bicycle units. The vehicle report counts linked outcomes only.

| Metric | Definition |
|---|---|
| Crashes | Distinct crash IDs involving at least one selected motor vehicle. Daily all-type counts are computed separately. |
| Motor vehicles | Number of qualifying unit records, including unoccupied vehicles. |
| Serious injury rate | Linked people with incapacitating or fatal injuries divided by linked people with known outcomes. |
| Occupant fatalities | Number of linked people with fatal injuries. |

The horizontal bars and ranked dots show up to eight categories with the most known linked outcomes. They are ordered by serious injury rate. Hover to inspect numerators and denominators. Orange highlights the highest rate among named categories. The monthly line counts each crash once within the selected vehicle category. Its dashed average requires two complete calendar months, includes zero-count months and omits partial months. A narrow date filter may include partial months. A low rate in an unknown category can reflect missing reporting.

## Business objective 2 • Road user vulnerability

A road safety team can compare age groups, identify vulnerable users and prioritize education about reported equipment use.

| Metric | Definition |
|---|---|
| People involved | Distinct valid person records, including people with unknown outcomes. |
| Injury rate | Reported, nonincapacitating, incapacitating or fatal injuries divided by people with known outcomes. |
| Pedestrian injury rate | Same computation within the pedestrian group. |
| Cyclist injury rate | Same computation within the bicycle group. |

The age bars require known age and injury outcome. Orange highlights the highest rate among the visible age groups. Each horizontal severity bar totals 100% including unknown injuries. The labels Reported, Minor and Severe correspond to reported but not evident, nonincapacitating and incapacitating injuries. The equipment chart uses explicit used and not-used labels for belts, helmets and child restraints. Belt observations require a linked vehicle. Unknown, absent and improperly used equipment is excluded from the comparison. A dash means there is no eligible denominator.

These are descriptive rates conditional on recorded crashes. They do not measure exposure per trip, determine fault or establish that a specific intervention caused an outcome. Severity, mode, age and reporting differences can affect the comparisons.
