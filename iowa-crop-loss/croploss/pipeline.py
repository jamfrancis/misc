"""Build the Iowa crop-loss tables: download -> bronze -> silver -> gold -> checks.

    python -m croploss.pipeline             # use downloaded files if present
    python -m croploss.pipeline --refresh   # download every year again

Bronze keeps USDA's rows exactly as sent, plus where each came from.
Silver gives them names, types and one spelling, and sets aside rows it can't use.
Gold is the small set of tables people and the assistant may query.
A failed check stops the build and leaves the last good gold tables in place.
"""

import argparse
import concurrent.futures
import json
import shutil
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from . import DATA, GOLD
from .checks import run_checks

URL = "https://www.rma.usda.gov/sites/default/files/information-tools/colsom_{year}.zip"
YEARS = range(2005, 2026)
STATE = "IA"

# USDA's file has no header row. These are the 30 fields in its published layout.
COLUMNS = """crop_year state_code state county_code county crop_code crop plan_code plan
coverage_category stage_code cause_code cause month_code month_name loss_year
policies_earning_premium policies_indemnified net_planted_quantity net_endorsed_acres
liability total_premium producer_premium subsidy state_private_subsidy additional_subsidy
efa_discount net_determined_quantity indemnity loss_ratio""".split()

CROPS = {
    "0011": "Wheat", "0016": "Oats", "0032": "Forage seeding", "0033": "Forage production",
    "0041": "Corn", "0042": "Sweet corn", "0043": "Popcorn", "0051": "Grain sorghum",
    "0062": "Hybrid corn seed", "0064": "Green peas", "0081": "Soybeans",
    "0088": "Pasture, rangeland, forage", "0091": "Barley", "1191": "Apiculture",
    "9999": "All other crops",
}

# One name per USDA cause code. Its own wording changes between years: code 55 has nine
# spellings. Groups are this project's, not USDA's.
CAUSES = {
    "01": ("Decline in price", "Price"),
    "09": ("Asian soybean rust", "Pest or disease"),
    "11": ("Drought", "Dry or hot"),
    "12": ("Heat", "Dry or hot"),
    "13": ("Failure of irrigation supply", "Other"),
    "14": ("Failure of irrigation equipment", "Other"),
    "15": ("Inability to prepare land for irrigation", "Other"),
    "21": ("Hail", "Storm"),
    "31": ("Excess moisture", "Wet or flooded"),
    "41": ("Frost", "Cold"),
    "42": ("Freeze", "Cold"),
    "43": ("Cold winter", "Cold"),
    "44": ("Cold wet weather", "Wet or flooded"),
    "51": ("Flood", "Wet or flooded"),
    "55": ("Area plan loss", "Area plan"),
    "61": ("Wind", "Storm"),
    "62": ("Hot wind", "Dry or hot"),
    "63": ("Cyclone", "Storm"),
    "64": ("Tornado", "Storm"),
    "71": ("Insects", "Pest or disease"),
    "81": ("Plant disease", "Pest or disease"),
    "82": ("Mycotoxin", "Pest or disease"),
    "85": ("Ordered destruction", "Other"),
    "91": ("Fire", "Other"),
    "92": ("Hurricane or tropical depression", "Storm"),
    "93": ("Wildlife", "Pest or disease"),
    "97": ("Earthquake", "Other"),
    "98": ("Volcanic eruption", "Other"),
    "99": ("Other (snow, lightning, etc.)", "Other"),
    "XX": ("All other causes", "Other"),
}

PREVENTED_PLANTING = ("P2", "PF", "PT")


def download(year, refresh):
    path = DATA / "raw" / f"colsom_{year}.zip"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        with urllib.request.urlopen(URL.format(year=year), timeout=60) as src, open(part, "wb") as out:
            shutil.copyfileobj(src, out)
        try:
            with zipfile.ZipFile(part) as z:
                damaged = z.testzip()  # returns the first damaged file's name, it doesn't raise
        except zipfile.BadZipFile:
            damaged = "the whole file"
        if damaged:
            raise SystemExit(f"The {year} download is damaged ({damaged}). Run the build again.")
        part.replace(path)  # only a complete, readable file gets the real name
    return path


def build_bronze(con, archives, workdir):
    """Load every row as text. Nothing is fixed here, so a mistake later can be traced back."""
    workdir.mkdir(parents=True, exist_ok=True)
    files = []
    for archive in archives:
        with zipfile.ZipFile(archive) as z:
            [name] = z.namelist()
            target = workdir / f"{archive.stem}.txt"
            target.write_bytes(z.read(name))
            files.append(str(target))
    fields = ", ".join(f"'{c}': 'VARCHAR'" for c in COLUMNS)
    con.execute(f"""
        CREATE OR REPLACE TABLE bronze AS
        SELECT * REPLACE (parse_filename(source_file) AS source_file)
        FROM read_csv({files}, delim='|', header=false, quote='', encoding='latin-1',
                      columns={{{fields}}}, filename='source_file')
        WHERE trim(state) = '{STATE}'
    """)
    for f in files:
        Path(f).unlink()


def build_silver(con):
    con.execute("CREATE OR REPLACE TABLE crop_names (crop_code VARCHAR, crop VARCHAR)")
    con.executemany("INSERT INTO crop_names VALUES (?, ?)", list(CROPS.items()))
    con.execute("CREATE OR REPLACE TABLE cause_names (cause_code VARCHAR, cause VARCHAR, cause_group VARCHAR)")
    con.executemany("INSERT INTO cause_names VALUES (?, ?, ?)", [(k, *v) for k, v in CAUSES.items()])
    con.execute(f"""
        CREATE OR REPLACE TABLE typed AS
        SELECT
            TRY_CAST(b.crop_year AS INTEGER) AS crop_year,
            -- RMA splits Pottawattamie into 155 (east) and 156 (west). It is one county.
            CASE trim(b.county_code) WHEN '156' THEN '155' ELSE trim(b.county_code) END AS county_code,
            CASE WHEN trim(b.county_code) IN ('155', '156') THEN 'Pottawattamie'
                 WHEN trim(b.county) = 'O Brien' THEN 'O''Brien'  -- USDA drops the apostrophe
                 ELSE trim(b.county) END AS county,
            trim(b.crop_code) AS crop_code,
            c.crop,
            trim(b.plan_code) AS plan_code,
            coalesce(trim(b.stage_code), '') AS stage_code,
            coalesce(trim(b.stage_code), '') IN {PREVENTED_PLANTING} AS prevented_planting,
            trim(b.cause_code) AS cause_code,
            k.cause,
            k.cause_group,
            -- A few loss dates can't be right, such as a 2023 crop lost in 2003. The dollars are
            -- kept and the date is left blank, and the build report counts them.
            coalesce(abs(TRY_CAST(b.loss_year AS INTEGER) - TRY_CAST(b.crop_year AS INTEGER)) > 1, false)
                AS date_removed,
            CASE WHEN date_removed THEN NULL ELSE TRY_CAST(b.loss_year AS INTEGER) END AS loss_year,
            CASE WHEN date_removed THEN NULL
                 ELSE nullif(TRY_CAST(b.month_code AS INTEGER), 0) END AS loss_month,
            TRY_CAST(b.policies_indemnified AS INTEGER) AS policies_indemnified,
            TRY_CAST(b.liability AS DECIMAL(18, 2)) AS liability,
            TRY_CAST(b.total_premium AS DECIMAL(18, 2)) AS total_premium,
            TRY_CAST(b.indemnity AS DECIMAL(18, 2)) AS indemnity,
            b.indemnity AS raw_indemnity,
            b.source_file,
            CASE
                WHEN TRY_CAST(b.crop_year AS INTEGER) IS NULL THEN 'no crop year'
                WHEN c.crop IS NULL THEN 'unknown crop code'
                WHEN k.cause IS NULL THEN 'unknown cause code'
                WHEN TRY_CAST(b.indemnity AS DECIMAL(18, 2)) IS NULL THEN 'indemnity is not a number'
            END AS problem
        FROM bronze b
        LEFT JOIN crop_names c ON c.crop_code = trim(b.crop_code)
        LEFT JOIN cause_names k ON k.cause_code = trim(b.cause_code)
    """)
    con.execute("""
        CREATE OR REPLACE TABLE silver AS
        SELECT * EXCLUDE (problem, raw_indemnity) FROM typed WHERE problem IS NULL
    """)
    con.execute("""
        CREATE OR REPLACE TABLE quarantine AS
        SELECT * FROM typed WHERE problem IS NOT NULL
    """)


def build_gold(con):
    con.execute("""
        CREATE OR REPLACE TABLE losses AS
        SELECT crop_year, county, crop, cause, loss_year, loss_month, prevented_planting,
               sum(indemnity)::DECIMAL(18, 2) AS indemnity_usd,
               sum(policies_indemnified)::INTEGER AS claim_count
        FROM silver GROUP BY ALL ORDER BY ALL
    """)
    con.execute("""
        CREATE OR REPLACE TABLE causes AS
        SELECT DISTINCT cause, cause_group FROM silver ORDER BY cause_group, cause
    """)
    con.execute("""
        CREATE OR REPLACE TABLE county_years AS
        WITH totals AS (
            SELECT crop_year, county, sum(indemnity) AS indemnity_usd FROM silver GROUP BY ALL
        ), ranked AS (
            SELECT crop_year, county, cause, sum(indemnity) AS paid FROM silver
            GROUP BY crop_year, county, cause
            QUALIFY row_number() OVER (PARTITION BY crop_year, county ORDER BY sum(indemnity) DESC, cause) = 1
        )
        SELECT t.crop_year, t.county, t.indemnity_usd::DECIMAL(18, 2) AS indemnity_usd,
               r.cause AS top_cause, r.paid::DECIMAL(18, 2) AS top_cause_usd
        FROM totals t JOIN ranked r USING (crop_year, county)
        ORDER BY crop_year, county
    """)


def write(con, table, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY {table} TO '{path}' (FORMAT parquet, COMPRESSION zstd)")


def write_gold(con, tables, report):
    """Write every file under a temporary name, then swap them in together. If a write fails,
    the old tables are still there."""
    for table in tables:
        write(con, table, GOLD / f"{table}.parquet.new")
    (GOLD / "build_report.json.new").write_text(json.dumps(report, indent=2) + "\n")
    for name in [f"{table}.parquet" for table in tables] + ["build_report.json"]:
        (GOLD / f"{name}.new").replace(GOLD / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="download every year again")
    args = parser.parse_args()

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        archives = list(pool.map(lambda y: download(y, args.refresh), YEARS))
    con = duckdb.connect()
    build_bronze(con, archives, DATA / "raw" / "unpacked")
    write(con, "bronze", DATA / "bronze" / "cause_of_loss.parquet")
    build_silver(con)
    write(con, "silver", DATA / "silver" / "losses.parquet")
    write(con, "quarantine", DATA / "silver" / "quarantine.parquet")
    build_gold(con)

    checks = run_checks(con, YEARS)
    failed = [c for c in checks if not c["passed"]]
    for c in checks:
        print("pass" if c["passed"] else "FAIL", c["check"], "-", c["found"])
    if failed:
        raise SystemExit(f"{len(failed)} checks failed. Gold tables were not replaced.")

    tables = ("losses", "causes", "county_years")
    report = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "source": URL.format(year="YYYY"),
        "rows": {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                 for t in ("bronze", "silver", "quarantine", *tables)},
        "checks": checks,
    }
    write_gold(con, tables, report)
    print("Built", report["rows"])


if __name__ == "__main__":
    main()
