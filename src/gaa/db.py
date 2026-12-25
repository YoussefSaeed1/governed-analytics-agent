"""Load the synthetic supply chain tables into an in-memory DuckDB database."""
from pathlib import Path

import duckdb

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
TABLES = [
    "bom", "capacity", "demand", "lines", "materials", "mps",
    "mrp", "pos", "products", "recs", "suppliers", "weeks",
]
PLANNING_DATE = "2026-10-14"
PLANNING_WEEK = "2026-W42"


def connect(data_dir: Path = DATA_DIR) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for table in TABLES:
        path = (data_dir / f"{table}.json").as_posix()
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_json_auto('{path}')")
    return con
