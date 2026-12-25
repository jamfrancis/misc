"""Run a query the model wrote, without trusting the model.

Two layers. The first reads the parsed query and allows one SELECT over the gold tables,
built from a short list of query parts and functions. The second is the database itself:
it holds only the gold tables, file and network access are switched off and locked before
any query runs, and each query runs in a read-only transaction. Either layer alone would
stop a query from reaching bronze, silver or the disk.

Time and memory limits are weaker. DuckDB does not count every allocation against its
memory limit, and it can't interrupt a single slow function call. The first layer leaves
out the functions that make this easy, but it is not a hard cap on the process.
"""

import json
import threading

import duckdb

from . import GOLD

TABLES = ("losses", "causes", "county_years")
SAFE_TABLE_FUNCTIONS = {"unnest", "range", "generate_series"}
# range, repeat and lpad are left out: one call can ask for gigabytes.
SAFE_FUNCTIONS = set("""
    any_value approx_count_distinct arg_max arg_min avg bool_and bool_or corr count count_if count_star first
    last list array_agg string_agg group_concat listagg max max_by mean median min min_by mode product quantile
    quantile_cont quantile_disc regr_intercept regr_r2 regr_slope skewness kurtosis stddev stddev_pop
    stddev_samp sum var_pop var_samp variance histogram mad covar_pop covar_samp
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value
    abs ceil ceiling exp floor greatest least ln log log10 log2 mod pow power round sign sqrt trunc divide
    if ifnull nullif isnan isfinite
    concat concat_ws contains ends_with starts_with prefix suffix instr position strpos left right length len
    lower upper lcase ucase trim ltrim rtrim replace split_part substr substring
    regexp_extract regexp_full_match regexp_matches regexp_replace like_escape ilike_escape
    not_like_escape not_ilike_escape
    date_add date_diff date_part date_sub date_trunc datediff datepart datetrunc day last_day make_date month
    monthname quarter strftime strptime try_strptime year to_days to_months to_years to_weeks
    array_extract array_length array_to_string list_contains list_distinct list_extract list_sort list_sum
    list_value map struct_extract struct_pack unnest grouping grouping_id
""".split())
# DuckDB's names for the parts of a plain SELECT. Not here: SHOW, WITH RECURSIVE, and the
# INSERT, UPDATE and DELETE that DuckDB allows inside WITH.
SAFE_PARTS = {
    "SELECT_NODE", "SET_OPERATION_NODE",
    "BASE_TABLE", "TABLE_FUNCTION", "SUBQUERY", "JOIN", "PIVOT", "EXPRESSION_LIST", "EMPTY",
    "ORDER_MODIFIER", "LIMIT_MODIFIER", "LIMIT_PERCENT_MODIFIER", "DISTINCT_MODIFIER",
    "ASCENDING", "DESCENDING", "ORDER_DEFAULT",
}
MAX_ROWS = 200
MAX_CHARACTERS = 1_000_000
TIMEOUT_SECONDS = 10


class Blocked(Exception):
    """The query broke a rule and was not run."""


def connect(gold=GOLD):
    con = duckdb.connect(":memory:")
    for table in TABLES:
        con.execute(f"CREATE TABLE {table} AS FROM read_parquet(?)", [str(gold / f"{table}.parquet")])
    con.execute("SET temp_directory = ''")
    con.execute("SET enable_external_access = false")
    con.execute("SET memory_limit = '512MB'")
    con.execute("SET threads = 2")
    con.execute("SET lock_configuration = true")
    return con


def _check_node(node, tables):
    """Check one piece of the parsed query and everything in it. tables holds the names in scope."""
    if isinstance(node, list):
        for value in node:
            _check_node(value, tables)
    if not isinstance(node, dict):
        return

    # A WITH name counts only inside its own query, and only after it is defined.
    # Elsewhere the same name could mean a system table or a file.
    for entry in (node.get("cte_map") or {}).get("map", []):
        _check_node(entry["value"], tables)
        tables = tables | {entry["key"].lower()}

    part = node.get("type")
    if isinstance(part, str) and "class" not in node and part not in SAFE_PARTS:
        raise Blocked(f"{part} is not allowed")
    if part == "BASE_TABLE":
        if node["schema_name"] or node["catalog_name"] or node["table_name"].lower() not in tables:
            raise Blocked(f"table '{node['table_name']}' is not one of {', '.join(TABLES)}")
    if part == "TABLE_FUNCTION":
        name = node["function"]["function_name"].lower()
        if name not in SAFE_TABLE_FUNCTIONS:
            raise Blocked(f"function '{name}' is not allowed")
        _check_node({k: v for k, v in node["function"].items() if k != "function_name"}, tables)
    elif "function_name" in node and not node.get("is_operator"):
        name = node["function_name"].lower()
        if name not in SAFE_FUNCTIONS:
            raise Blocked(f"function '{name}' is not allowed here")
        # Nested replacements that lengthen the text can reach gigabytes in a few steps.
        if name in {"replace", "regexp_replace"}:
            new = [a["expression"].get("literal", {}).get("text") for a in node["arguments"][2:3]]
            if any(text is None or len(text) > 1 for text in new):
                raise Blocked(f"{name} can only put in a fixed text of one character or none")

    for key, value in node.items():
        if key != "cte_map" and not (part == "TABLE_FUNCTION" and key == "function"):
            _check_node(value, tables)


def check(con, sql):
    """Raise Blocked unless sql is a single SELECT that reads only gold tables."""
    try:
        parsed = json.loads(con.execute("SELECT json_serialize_sql(?::VARCHAR)", [sql]).fetchone()[0])
        if parsed.get("error"):
            raise Blocked(f"not a readable SELECT: {parsed.get('error_message', 'unknown error')}")
        if len(parsed["statements"]) != 1:
            raise Blocked("only one statement is allowed")
        _check_node(parsed["statements"], frozenset(TABLES))
    except RecursionError:
        raise Blocked("the query is nested too deeply") from None


def run(con, sql):
    """Return (column names, rows, whether rows were cut off)."""
    check(con, sql)
    con.execute("BEGIN TRANSACTION READ ONLY")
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
        con.rollback()
    if sum(len(str(value)) for row in rows for value in row) > MAX_CHARACTERS:
        raise Blocked("the result is too large to show")
    return columns, rows[:MAX_ROWS], len(rows) > MAX_ROWS
