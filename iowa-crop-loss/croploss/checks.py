"""Checks that must pass before new gold tables replace the old ones."""

import json

from . import ROOT

COUNTY_MAP = ROOT / "site" / "iowa-counties.json"  # county name -> outline, for all 99 counties


def run_checks(con, years):
    one = lambda sql: con.execute(sql).fetchone()[0]
    checks = []

    def check(name, passed, found):
        checks.append({"check": name, "passed": bool(passed), "found": str(found)})

    bronze, silver, held = (one(f"SELECT count(*) FROM {t}") for t in ("bronze", "silver", "quarantine"))
    check("every bronze row is in silver or quarantine", bronze == silver + held, f"{bronze:,} = {silver:,} + {held:,}")
    check("under 0.1% of rows are quarantined", held <= bronze * 0.001, f"{held:,} rows")

    # TRY_CAST, because an amount that isn't a number is already counted in quarantine.
    raw = one("SELECT coalesce(sum(TRY_CAST(indemnity AS DECIMAL(28, 10))), 0)::DECIMAL(18, 2) FROM bronze")
    kept = one("SELECT coalesce(sum(indemnity), 0) FROM silver") + one(
        "SELECT coalesce(sum(indemnity), 0) FROM quarantine")
    check("dollars match from bronze to silver", abs(raw - kept) < 1, f"${raw:,} and ${kept:,}")
    for table in ("losses", "county_years"):
        gold = one(f"SELECT coalesce(sum(indemnity_usd), 0) FROM {table}")
        silver_usd = one("SELECT coalesce(sum(indemnity), 0) FROM silver")
        check(f"dollars match from silver to gold.{table}", gold == silver_usd, f"${gold:,}")

    found = [r[0] for r in con.execute("SELECT DISTINCT crop_year FROM silver ORDER BY 1").fetchall()]
    span = f"{found[0]} to {found[-1]}, " if found else ""
    check("every crop year is present", found == list(years), f"{span}{len(found)} years")
    counties = {r[0] for r in con.execute(
        "SELECT DISTINCT county FROM silver WHERE county IS DISTINCT FROM 'All Other Counties'").fetchall()}
    real = set(json.loads(COUNTY_MAP.read_text()))
    wrong = sorted(map(str, counties ^ real))
    check("county names are exactly Iowa's 99", counties == real,
          f"{len(counties)} counties" + (f", missing or misspelled: {', '.join(wrong[:5])}" if wrong else ""))

    keys = "crop_year, county, crop, cause, loss_year, loss_month, prevented_planting"
    repeats = one(f"SELECT count(*) FROM (SELECT 1 FROM losses GROUP BY {keys} HAVING count(*) > 1)")
    check("no repeated rows in gold.losses", repeats == 0, repeats)
    months = one("SELECT count(*) FROM silver WHERE loss_month NOT BETWEEN 1 AND 12")
    check("loss months are 1 to 12 or blank", months == 0, f"{months} out of range")
    odd = one("SELECT count(*) FROM silver WHERE date_removed")
    check("under 0.5% of loss dates were impossible and left blank", odd <= silver * 0.005, f"{odd} rows")

    # A known event, as a check on meaning and not only arithmetic: the August 10, 2020 derecho.
    top = con.execute("""SELECT crop_year, loss_month FROM losses WHERE cause = 'Wind'
                         GROUP BY ALL ORDER BY sum(indemnity_usd) DESC LIMIT 1""").fetchone()
    month = f"{top[0]}-{top[1] or 0:02d}" if top else "no wind losses"
    check("the largest wind loss is August 2020", top == (2020, 8), month)
    return checks
