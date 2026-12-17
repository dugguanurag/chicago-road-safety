import os
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("WORK", ROOT / "work")).resolve()
DATA = ROOT / "data"
SQL = ROOT / "sql"
BUCKET = "chicago-people"
VEHICLES = ["crash_unit_id", "crash_record_id", "crash_date", "unit_type",
            "vehicle_id", "vehicle_type", "maneuver"]
PEOPLE = ["person_id", "crash_record_id", "crash_date", "person_type", "vehicle_id",
          "age", "injury_classification", "safety_equipment"]


def quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def db():
    WORK.mkdir(exist_ok=True, parents=True)
    return duckdb.connect(config={"threads": 3, "memory_limit": os.getenv("DUCKDB_MEMORY", "1400MB"),
                                  "preserve_insertion_order": False, "temp_directory": str(WORK / "spill")})


def export(c, query, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    c.execute(f"COPY ({query}) TO {quote(path)} (FORMAT PARQUET, COMPRESSION ZSTD)")


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)
