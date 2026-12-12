"""Bounded exploration queries. Only the compiler emits SQL."""
import json
import threading
import duckdb

from build_home_credit import reader

MAX_BYTES = 32768
SECONDS = 5


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def compile_query(spec, catalog):
    if not isinstance(spec, dict) or len(wire(spec).encode()) > 8192 or spec.keys() - {
        "table", "parent", "select", "group", "metrics", "where", "limit"
    }:
        raise ValueError("invalid_request")
    base = spec["table"]
    tables = catalog["tables"]
    item = tables[base]
    scope = [base]
    sql_from = f'"{base}"'
    if type(spec.get("parent", False)) is not bool:
        raise ValueError("invalid_parent")
    if spec.get("parent"):
        if not item["parent"]:
            raise ValueError("no_catalog_parent")
        parent, keys = item["parent"]
        scope.append(parent)
        on = " AND ".join(f'"{base}"."{k}"="{parent}"."{k}"' for k in keys)
        sql_from += f' INNER JOIN "{parent}" ON {on}'

    def field(name):
        t,c = name.split(".")
        if t not in scope or c not in tables[t]["fields"]:
            raise ValueError("unavailable_column")
        return f'"{t}"."{c}"'

    def items(key):
        v = spec.get(key, [])
        if type(v) is not list or len(v) > 8:
            raise ValueError("invalid_" + key)
        return v

    selected, grouped, metrics = items("select"), items("group"), items("metrics")
    if (selected and (grouped or metrics)) or not (selected or grouped or metrics):
        raise ValueError("invalid_projection")
    labels = list(selected or grouped)
    expr = [field(x) for x in labels]
    for metric in metrics:
        if metric == ["count"]:
            expr.append("COUNT(*)")
        else:
            op, name = metric
            col = field(name)
            if op == "distinct":
                expr.append(f"COUNT(DISTINCT {col})")
            elif op in ("avg", "sum"):
                expr.append(f"{op}(CAST({col} AS DOUBLE))")
            else:
                raise ValueError("unknown_metric")
        labels.append(":".join(metric))
    if len(labels) != len(set(labels)):
        raise ValueError("duplicate_column")
    filters, params = [], []
    for name, op, val in items("where"):
        col = field(name)
        if op not in ("=", "!=", "<", "<=", ">", ">=") or type(val) not in (str, int, float):
            raise ValueError("invalid_condition")
        if type(val) in (int, float):
            col = f"CAST({col} AS DOUBLE)"
        filters.append(col + op + "?")
        params.append(val)
    limit = spec.get("limit", 50)
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("invalid_limit")
    sql = "SELECT " + ",".join(expr) + " FROM " + sql_from
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    if grouped:
        positions = ",".join(str(i+1) for i in range(len(grouped)))
        sql += " GROUP BY " + positions + " ORDER BY " + positions
    grain = ("group: " + ", ".join(grouped)) if grouped else ("全體符合條件的紀錄" if metrics else item["grain"])
    return sql + f" LIMIT {limit+1}", params, labels, grain, scope, limit


def query(db, catalog, spec):
    result = dict(version=1, snapshot=catalog["snapshot"], tool="query",
                  source_refs=["r21-v1/split/sha256:" + catalog["split_sha256"]])
    try:
        sql, params, labels, grain, scope, limit = compile_query(spec, catalog)
        result["source_refs"].extend("r21-v1/schema/" + t for t in scope)
        with reader(db) as conn:
            conn.execute("SET threads=2")
            conn.execute("SET memory_limit='256MB'")
            timer = threading.Timer(SECONDS, conn.interrupt)
            timer.start()
            try:
                rows = conn.execute(sql, params).fetchall()
            finally:
                timer.cancel()
                timer.join()
        data = dict(columns=labels, grain=grain, rows=rows[:limit], truncated=len(rows)>limit)
        result["data"] = data
        while len(wire(result).encode()) > MAX_BYTES:
            data["rows"].pop()
            data["truncated"] = True
    except duckdb.InterruptException:
        result["error"] = {"code":"query_timeout"}
    except (ValueError, KeyError, TypeError, AttributeError, duckdb.Error, OverflowError) as exc:
        result.pop("data", None)
        result["error"] = {"code":"query_rejected", "reason":type(exc).__name__,
                           "hint":"Check table, qualified columns, types and supported operations."}
    return result
