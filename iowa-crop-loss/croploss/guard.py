"""Run a query the model wrote, without trusting the model.

Two layers. The first reads the parsed query and allows one SELECT over the gold tables.
The second is the database itself: it holds only the gold tables, and file and network
access are switched off and locked before any query runs. Either layer alone would stop
a query from reaching bronze, silver or the disk.
"""

import json
import threading

import duckdb

from . import GOLD

TABLES = ("losses", "causes", "county_years")
SAFE_TABLE_FUNCTIONS = {"unnest", "range", "generate_series"}
MAX_ROWS = 200
TIMEOUT_SECONDS = 10


class Blocked(Exception):
    """The query broke a rule and was not run."""


def connect(gold=GOLD):
    con = duckdb.connect(":memory:")
    for table in TABLES:
        con.execute(f"CREATE TABLE {table} AS FROM read_parquet(?)", [str(gold / f"{table}.parquet")])
    con.execute("SET enable_external_access = false")
    con.execute("SET memory_limit = '512MB'")
    con.execute("SET threads = 2")
    con.execute("SET lock_configuration = true")
    return con


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def check(con, sql):
    """Raise Blocked unless sql is a single SELECT that reads only gold tables."""
    parsed = json.loads(con.execute("SELECT json_serialize_sql(?::VARCHAR)", [sql]).fetchone()[0])
    if parsed.get("error"):
        raise Blocked(f"not a readable SELECT: {parsed.get('error_message', 'unknown error')}")
    if len(parsed["statements"]) != 1:
        raise Blocked("only one statement is allowed")

    nodes = list(_walk(parsed["statements"]))
    named = {entry["key"].lower() for n in nodes if isinstance(n.get("cte_map"), dict)
             for entry in n["cte_map"].get("map", [])}
    for n in nodes:
        if n.get("type") == "BASE_TABLE":
            table = n["table_name"].lower()
            if n.get("schema_name") or n.get("catalog_name") or table not in set(TABLES) | named:
                raise Blocked(f"table '{n['table_name']}' is not one of {', '.join(TABLES)}")
        elif n.get("type") == "TABLE_FUNCTION":
            name = n["function"]["function_name"].lower()
            if name not in SAFE_TABLE_FUNCTIONS:
                raise Blocked(f"function '{name}' is not allowed")


def run(con, sql):
    """Return (column names, rows, whether rows were cut off)."""
    check(con, sql)
    timer = threading.Timer(TIMEOUT_SECONDS, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(sql)
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS + 1)
    except duckdb.InterruptException:
        raise Blocked(f"stopped after {TIMEOUT_SECONDS} seconds") from None
    finally:
        timer.cancel()
    return columns, rows[:MAX_ROWS], len(rows) > MAX_ROWS
