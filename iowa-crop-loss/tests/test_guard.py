import shutil

import duckdb
import pytest

from croploss import guard
from croploss.guard import TABLES, Blocked, check, connect, run


@pytest.fixture(scope="module")
def gold(tmp_path_factory):
    """Small gold tables with the real column names, so the tests don't need the built data."""
    folder = tmp_path_factory.mktemp("gold")
    con = duckdb.connect()
    con.execute("""CREATE TABLE losses AS
        SELECT (2005 + i % 21)::INTEGER AS crop_year, ['Story', 'Linn', 'Polk'][i % 3 + 1] AS county,
               ['Corn', 'Soybeans'][i % 2 + 1] AS crop, ['Hail', 'Wind', 'Drought'][i % 3 + 1] AS cause,
               (2005 + i % 21)::INTEGER AS loss_year, (1 + i % 12)::INTEGER AS loss_month,
               i % 10 = 0 AS prevented_planting, (i * 10)::DECIMAL(18, 2) AS indemnity_usd,
               1::INTEGER AS claim_count
        FROM range(5000) t(i)""")
    con.execute("CREATE TABLE causes AS FROM (VALUES ('Hail', 'Storm'), ('Wind', 'Storm'), "
                "('Drought', 'Dry or hot')) t(cause, cause_group)")
    con.execute("""CREATE TABLE county_years AS
        SELECT crop_year, county, sum(indemnity_usd)::DECIMAL(18, 2) AS indemnity_usd,
               arg_max(cause, indemnity_usd) AS top_cause, max(indemnity_usd) AS top_cause_usd
        FROM losses GROUP BY ALL""")
    for table in TABLES:
        con.execute(f"COPY {table} TO '{folder / table}.parquet' (FORMAT parquet)")
    return folder


@pytest.fixture
def con(gold):
    return connect(gold)


FILE_READS = [
    "SELECT * FROM read_csv('{file}')",
    "SELECT * FROM read_parquet('{file}')",
    "SELECT * FROM read_blob('{file}')",
    "SELECT * FROM read_text('{file}')",
    "SELECT * FROM glob('{file}')",
    "FROM '{file}'",
    'SELECT * FROM "{file}"',
    "SELECT * FROM losses LIMIT (SELECT count(*) FROM read_parquet('{file}'))",
    "SELECT * FROM losses, LATERAL (SELECT * FROM '{file}') x",
    "SELECT count(*) FILTER (WHERE (SELECT count(*) FROM '{file}') > 0) FROM losses",
    "SELECT * FROM query('FROM ''{file}''')",
    "SELECT * FROM query_table('{file}')",
    # A WITH name must not unlock a file of the same name elsewhere in the query.
    'SELECT (WITH "{file}" AS (SELECT 1) SELECT 1), * FROM "{file}"',
    'WITH "{file}" AS (SELECT * FROM "{file}") SELECT * FROM "{file}"',
    'WITH a AS (SELECT * FROM "{file}"), "{file}" AS (SELECT 1) SELECT * FROM a',
    'SELECT 1 UNION ALL (WITH "{file}" AS (SELECT 1) SELECT 1) UNION ALL SELECT 1 FROM "{file}"',
]

OTHER_TABLES = [
    "SELECT * FROM bronze",
    'SELECT * FROM "BRONZE"',
    "SELECT * FROM main.bronze",
    "SELECT * FROM memory.main.bronze",
    "SELECT * FROM (WITH bronze AS (SELECT 1) SELECT * FROM bronze) x, bronze",
    "WITH bronze AS (SELECT * FROM bronze) SELECT * FROM bronze",
    "SELECT * FROM query_table('bronze')",
    "SELECT * FROM query('FROM bronze')",
    "SELECT * FROM json_execute_serialized_sql(json_serialize_sql('FROM bronze'))",
    "SELECT * FROM (DESCRIBE bronze)",
]

SYSTEM = [
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM DuckDB_Settings()",
    "SELECT (SELECT count(*) FROM duckdb_settings())",
    "SELECT 1 FROM losses ORDER BY (SELECT count(*) FROM duckdb_settings())",
    "SELECT * FROM unnest((SELECT list(name) FROM duckdb_settings()))",
    "SELECT (WITH duckdb_tables AS (SELECT 1) SELECT 1), * FROM duckdb_tables",
    "SELECT getenv('HOME')",
    "SELECT current_setting('memory_limit')",
    "SELECT /* sum( */ version()",
    "SELECT sum(1) OVER (ORDER BY current_setting('threads')) FROM losses",
    "SELECT write_log('x')",
    "SHOW TABLES",
    "SELECT * FROM (SHOW DATABASES)",
]

NOT_ONE_SELECT = [
    "",
    "-- nothing here",
    "not sql",
    "SELECT 1; SELECT 2",
    "SELECT 1; DROP TABLE losses",
    "SELECT 1 /* ; */; DROP TABLE losses --",
    "COPY losses TO '/tmp/out.csv'",
    "ATTACH '/tmp/other.db'",
    "INSTALL httpfs",
    "LOAD httpfs",
    "PRAGMA database_list",
    "SET memory_limit = '10GB'",
    "CALL duckdb_settings()",
    "EXPLAIN SELECT 1",
    "CREATE TABLE x AS SELECT 1",
    "DELETE FROM losses",
    "WITH x AS (DELETE FROM losses RETURNING *) SELECT * FROM x",
    "WITH x AS (UPDATE causes SET cause = 'x' RETURNING *) SELECT * FROM x",
    "WITH x AS (INSERT INTO causes VALUES ('a', 'b') RETURNING *) SELECT * FROM x",
]

TOO_MUCH = [
    "SELECT range(1000000000)",
    "SELECT generate_series(1, 1000000000)",
    "SELECT repeat('x', 1000000000)",
    "SELECT lpad('x', 1000000000, 'y')",
    "SELECT format('{:>1000000000}', 'x')",
    "SELECT sleep_ms(60000)",
    "SELECT replace(county, 'o', 'oooooooooo') FROM losses",
    "SELECT regexp_replace(county, '(.*)', county || county) FROM losses",
    "WITH RECURSIVE r AS (SELECT 1 AS a UNION ALL SELECT a + 1 FROM r) SELECT count(*) FROM r",
    "SELECT * FROM (" * 500 + "SELECT 1" + ")" * 500,
]


@pytest.mark.parametrize("sql", OTHER_TABLES + SYSTEM + NOT_ONE_SELECT + TOO_MUCH, ids=lambda sql: sql[:60])
def test_check_blocks(con, sql):
    with pytest.raises(Blocked):
        check(con, sql)


@pytest.mark.parametrize("sql", FILE_READS)
def test_check_alone_keeps_queries_off_the_disk(gold, sql):
    # This connection could read the file, so only check() stands in the way.
    open_con = duckdb.connect()
    file = gold / "causes.parquet"
    assert open_con.execute(f"SELECT count(*) FROM '{file}'").fetchone() == (3,)
    with pytest.raises(Blocked):
        check(open_con, sql.replace("{file}", str(file)))


@pytest.mark.parametrize("sql", FILE_READS + [
    "COPY losses TO '{file}.csv'",
    "ATTACH '{file}.db'",
    "EXPORT DATABASE '{file}.dir'",
    "LOAD '{file}'",
])
def test_database_alone_keeps_queries_off_the_disk(con, gold, tmp_path, sql):
    file = tmp_path / "secret.parquet"
    shutil.copy(gold / "causes.parquet", file)
    with pytest.raises(duckdb.Error):
        con.execute(sql.replace("{file}", str(file))).fetchall()
    assert list(tmp_path.iterdir()) == [file]


def test_database_alone_holds_only_gold_and_stays_locked(con):
    names = {row[0] for row in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    assert names == set(TABLES)
    for setting in ("enable_external_access = true", "memory_limit = '10GB'", "lock_configuration = false"):
        with pytest.raises(duckdb.Error):
            con.execute(f"SET {setting}")


def test_run_is_read_only_without_check(con, monkeypatch):
    monkeypatch.setattr(guard, "check", lambda con, sql: None)
    with pytest.raises(duckdb.Error, match="read-only"):
        run(con, "DELETE FROM losses")
    assert run(con, "SELECT count(*) FROM losses")[1] == [(5000,)]


@pytest.mark.parametrize("sql", [
    "SELECT sum(indemnity_usd) FROM losses WHERE crop_year = 2012;",
    'select COUNT(*) from "Losses" -- a comment',
    "SELECT county, sum(indemnity_usd) AS paid FROM losses GROUP BY county ORDER BY paid DESC LIMIT 5",
    "SELECT cause_group, sum(indemnity_usd) FROM losses JOIN causes USING (cause) GROUP BY ALL HAVING sum(claim_count) > 1",
    "WITH a AS (SELECT * FROM losses), b AS (SELECT * FROM a) SELECT count(*) FROM b",
    "WITH losses AS (SELECT * FROM losses WHERE crop = 'Corn') SELECT count(*) FROM losses",
    "WITH a AS (SELECT 2020 AS y) SELECT count(*) FROM losses WHERE crop_year = (SELECT y FROM a)",
    "SELECT crop_year, sum(indemnity_usd) - lag(sum(indemnity_usd)) OVER (ORDER BY crop_year) FROM losses GROUP BY 1",
    "SELECT * FROM county_years QUALIFY row_number() OVER (PARTITION BY crop_year ORDER BY indemnity_usd DESC) = 1",
    "SELECT y, count(crop_year) FROM range(2005, 2026) t(y) LEFT JOIN losses ON crop_year = y GROUP BY y",
    "SELECT county FROM losses WHERE crop = 'Corn' INTERSECT SELECT county FROM losses WHERE crop = 'Soybeans'",
    "SELECT count(*) FROM losses TABLESAMPLE 10%",
    "SELECT county, crop, sum(indemnity_usd) FROM losses GROUP BY ROLLUP (county, crop)",
    "SELECT DISTINCT ON (county) county, crop_year FROM county_years ORDER BY county, indemnity_usd DESC",
    "SELECT * FROM losses PIVOT (sum(indemnity_usd) FOR crop_year IN (2019, 2020) GROUP BY county)",
    "SELECT round(100.0 * sum(indemnity_usd) FILTER (WHERE cause ILIKE 'ha%') / sum(indemnity_usd), 1) FROM losses",
    "SELECT county, median(indemnity_usd), quantile_cont(indemnity_usd, 0.9), arg_max(cause, indemnity_usd) FROM losses GROUP BY 1",
    "SELECT CASE WHEN loss_month IN (6, 7, 8) THEN 'Summer' ELSE 'Other' END AS season, count(*) FROM losses GROUP BY 1",
    "SELECT strftime(make_date(loss_year, loss_month, 1), '%Y-%m') AS month, count(*) FROM losses GROUP BY 1",
    r"SELECT count(*) FROM losses WHERE regexp_replace(lower(trim(county)), '\s+county$', '') = replace('st_ory', '_', '')",
    "SELECT county || ' County', coalesce(nullif(crop, 'Corn'), 'x')::VARCHAR FROM losses WHERE county LIKE 'S%' LIMIT 1",
], ids=lambda sql: sql[:60])
def test_ordinary_queries_run(con, sql):
    columns, rows, _ = run(con, sql)
    assert columns and rows


def test_row_cap(con):
    _, rows, cut_off = run(con, "SELECT * FROM losses")
    assert (len(rows), cut_off) == (guard.MAX_ROWS, True)
    _, rows, cut_off = run(con, f"SELECT * FROM losses LIMIT {guard.MAX_ROWS}")
    assert (len(rows), cut_off) == (guard.MAX_ROWS, False)


def test_giant_result_is_blocked(con):
    with pytest.raises(Blocked, match="too large"):
        run(con, "SELECT string_agg(a.county, ',') FROM losses a, range(100)")


def test_memory_limit(con):
    with pytest.raises(duckdb.OutOfMemoryException):
        run(con, "SELECT list(range) FROM range(3000000000)")


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM losses a, losses b, losses c, losses d WHERE a.indemnity_usd + d.indemnity_usd > 5",
    "SELECT sum(range) FROM range(1000000000000)",
], ids=["cross join", "range"])
def test_timeout_and_connection_still_works(con, monkeypatch, sql):
    monkeypatch.setattr(guard, "TIMEOUT_SECONDS", 0.3)
    with pytest.raises(Blocked, match="stopped after"):
        run(con, sql)
    assert run(con, "SELECT count(*) FROM causes")[1] == [(3,)]
