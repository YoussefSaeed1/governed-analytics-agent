"""Compile governed metric requests into SQL and run them.

The governed agent never writes SQL. It asks for a metric by name, optional
dimensions to group by and filters on allowed dimensions. Unknown metrics,
dimensions or filter values are rejected with a message the agent can act on.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

CATALOG_PATH = Path(__file__).resolve().parents[2] / "semantic" / "metrics.yaml"


class MetricError(ValueError):
    """A metric request that the semantic layer cannot serve."""


@dataclass
class MetricQuery:
    metric: str
    sql: str
    params: list
    group_by: list
    filters: dict


@lru_cache(maxsize=1)
def load_catalog(path: Path = CATALOG_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def list_metrics() -> list[dict]:
    catalog = load_catalog()
    return [
        {
            "name": name,
            "label": m["label"],
            "description": m["description"],
            "unit": m["unit"],
            "dimensions": sorted(m["dimensions"]),
        }
        for name, m in catalog["metrics"].items()
    ]


def _normalise_filters(filters: dict | None) -> dict[str, list]:
    out = {}
    for dim, value in (filters or {}).items():
        values = value if isinstance(value, list) else [value]
        if not values:
            raise MetricError(f"Filter '{dim}' has no values.")
        out[dim] = values
    return out


def compile_query(metric: str, group_by: list | None = None, filters: dict | None = None,
                  order: str | None = None, limit: int | None = None) -> MetricQuery:
    catalog = load_catalog()["metrics"]
    if metric not in catalog:
        raise MetricError(f"Unknown metric '{metric}'. Available: {', '.join(catalog)}.")
    spec = catalog[metric]
    dims = spec["dimensions"]
    group_by = list(group_by or [])
    filters = _normalise_filters(filters)

    for dim in [*group_by, *filters]:
        if dim not in dims:
            raise MetricError(
                f"Metric '{metric}' cannot be split or filtered by '{dim}'. "
                f"Allowed: {', '.join(sorted(dims))}."
            )
    if order not in (None, "asc", "desc"):
        raise MetricError("order must be 'asc' or 'desc'.")
    if limit is not None and (not isinstance(limit, int) or limit < 1):
        raise MetricError("limit must be a positive integer.")

    where, params = [], []
    if spec.get("where"):
        where.append(f"({spec['where']})")
    for dim, values in filters.items():
        placeholders = ", ".join("?" for _ in values)
        where.append(f"CAST({dims[dim]} AS VARCHAR) IN ({placeholders})")
        params.extend(str(v) for v in values)

    select = [f"{dims[d]} AS {d}" for d in group_by] + [f"{spec['measure']} AS value"]
    sql = f"SELECT {', '.join(select)}\nFROM {spec['from']}"
    if where:
        sql += "\nWHERE " + "\n  AND ".join(where)
    if group_by:
        sql += "\nGROUP BY " + ", ".join(str(i + 1) for i in range(len(group_by)))
        sql += f"\nORDER BY value {(order or 'desc').upper()}"
    if limit:
        sql += f"\nLIMIT {limit}"
    return MetricQuery(metric, sql, params, group_by, filters)


def _check_filter_values(con, metric: str, filters: dict[str, list]) -> None:
    spec = load_catalog()["metrics"][metric]
    for dim, values in filters.items():
        expr = spec["dimensions"][dim]
        valid = {
            str(r[0]) for r in con.execute(
                f"SELECT DISTINCT CAST({expr} AS VARCHAR) FROM {spec['from']}"
            ).fetchall()
        }
        unknown = [v for v in values if str(v) not in valid]
        if unknown:
            sample = ", ".join(sorted(valid)[:12])
            raise MetricError(
                f"Unknown value(s) {unknown} for '{dim}'. Valid values include: {sample}."
            )


def run_metric(con, metric: str, group_by: list | None = None, filters: dict | None = None,
               order: str | None = None, limit: int | None = None) -> dict:
    query = compile_query(metric, group_by, filters, order, limit)
    _check_filter_values(con, metric, query.filters)
    rows = con.execute(query.sql, query.params).fetchall()
    columns = [*query.group_by, "value"]
    spec = load_catalog()["metrics"][metric]
    return {
        "metric": metric,
        "unit": spec["unit"],
        "group_by": query.group_by,
        "filters": query.filters,
        "sql": query.sql,
        "params": query.params,
        "rows": [dict(zip(columns, r)) for r in rows],
    }
