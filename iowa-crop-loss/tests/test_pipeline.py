"""Runs the whole build on a small made-up fixture. No network and no USDA files needed.

The fixture has 21 crop years and 99 counties, because the build's own checks ask for them.
County names are real. Every amount is made up.
"""

import io
import json
import sys
import zipfile
from decimal import Decimal

import duckdb
import pytest

from croploss import pipeline
from croploss.checks import COUNTY_MAP


def usda_row(year, **changes):
    """One line in USDA's 30-column layout."""
    row = dict.fromkeys(pipeline.COLUMNS, "0")
    row.update(
        crop_year=str(year), state_code="19", state="IA", county_code="001", county="Adair",
        crop_code="0041", crop="CORN", plan_code="02", plan="RP", coverage_category="A", stage_code="H",
        cause_code="11", cause="Drought", month_code="07", month_name="JUL", loss_year=str(year),
        policies_earning_premium="1", policies_indemnified="1", liability="5000.0000000000",
        total_premium="50.0000000000", indemnity="100.0000000000", loss_ratio="2.00",
    )
    row.update(changes)
    assert len(row) == 30
    return "|".join(row.values())


# USDA's spelling: no apostrophe in O'Brien, and Pottawattamie split into east and west.
USDA_COUNTIES = [(f"{500 + n}", name.replace("'", " "))
                 for n, name in enumerate(json.loads(COUNTY_MAP.read_text())) if name != "Pottawattamie"]
USDA_COUNTIES += [("155", "E Pottawattamie"), ("156", "W Pottawattamie")]


def base_rows(year):
    rows = [usda_row(year, county_code=code, county=name) for code, name in USDA_COUNTIES]
    if year == 2020:
        rows.append(usda_row(year, cause_code="61", cause="Wind/Excess Wind", month_code="08", indemnity="9000.00"))
    return rows


BASE_TOTAL = 21 * 100 * 100 + 9000  # 21 years of 100 rows at $100, and one wind loss


def zip_bytes(rows):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("colsom.txt", "\r\n".join(rows) + "\r\n")
    return data.getvalue()


@pytest.fixture
def build(tmp_path, monkeypatch):
    """Returns a function that runs the pipeline. Rows given for a year are added to its file."""
    monkeypatch.setattr(pipeline, "DATA", tmp_path)
    monkeypatch.setattr(pipeline, "GOLD", tmp_path / "gold")
    monkeypatch.setattr(sys, "argv", ["pipeline"])
    monkeypatch.setattr(pipeline.urllib.request, "urlopen", lambda *a, **k: pytest.fail("used the network"))
    (tmp_path / "raw").mkdir()

    def run(extra=None, skip=()):
        for year in pipeline.YEARS:
            rows = [] if year in skip else base_rows(year)
            rows += (extra or {}).get(year, [])
            rows.append(usda_row(year, state="NE", county="Not Iowa", indemnity="777777.00"))
            (tmp_path / "raw" / f"colsom_{year}.zip").write_bytes(zip_bytes(rows))
        pipeline.main()

    return run


def query(tmp_path, table, sql):
    path = tmp_path / f"{table}.parquet"
    return duckdb.sql(sql.replace("TABLE", f"'{path}'")).fetchall()


def gold_files(tmp_path):
    return {p.name: p.read_bytes() for p in (tmp_path / "gold").iterdir()}


def test_names_and_codes_are_cleaned(build, tmp_path):
    build({
        2008: [usda_row(2008, crop_code=" 0081 ", crop="SOYBEANS", cause_code="55 ", cause="GRP/GRIP  Crops Only`")],
        2023: [usda_row(2023, crop_code="0081", crop="Soybeans", cause_code="55", cause="ARPI/SCO/STAX Crops Only")],
    })
    found = query(tmp_path, "gold/losses", "SELECT crop_year, crop, cause FROM TABLE WHERE crop = 'Soybeans' ORDER BY 1")
    assert found == [(2008, "Soybeans", "Area plan loss"), (2023, "Soybeans", "Area plan loss")]


def test_county_names_are_corrected(build, tmp_path):
    build()
    found = query(tmp_path, "gold/county_years", """SELECT county, indemnity_usd FROM TABLE
        WHERE crop_year = 2012 AND (county LIKE '%Pott%' OR county LIKE 'O%Brien') ORDER BY county""")
    assert found == [("O'Brien", Decimal("100.00")), ("Pottawattamie", Decimal("200.00"))]


def test_prevented_planting_codes(build, tmp_path):
    build({2019: [usda_row(2019, crop_code="0016", crop="Oats", stage_code=code, indemnity=dollars)
                  for code, dollars in [("P2", "1"), ("PF", "10"), ("PT", "100"), ("P", "1000"), ("", "10000")]]})
    found = query(tmp_path, "gold/losses", """SELECT prevented_planting, indemnity_usd FROM TABLE
                                              WHERE crop = 'Oats' ORDER BY 1""")
    assert found == [(False, Decimal("11000.00")), (True, Decimal("111.00"))]


def test_impossible_dates_are_blank_and_dollars_are_kept(build, tmp_path):
    build({2023: [
        usda_row(2023, crop_code="0016", loss_year="2003", indemnity="40.00"),  # 20 years early
        usda_row(2023, crop_code="0043", loss_year="2024", indemnity="50.00"),  # the next year is possible
        usda_row(2023, crop_code="0091", loss_year="", month_code="00", indemnity="60.00"),  # USDA left it blank
    ]})
    found = query(tmp_path, "gold/losses", """SELECT crop, loss_year, loss_month, indemnity_usd FROM TABLE
                                              WHERE crop IN ('Oats', 'Popcorn', 'Barley') ORDER BY crop""")
    assert found == [("Barley", None, None, Decimal("60.00")), ("Oats", None, None, Decimal("40.00")),
                     ("Popcorn", 2024, 7, Decimal("50.00"))]
    # Only the impossible date counts as removed, not the one that was already blank.
    counts = query(tmp_path, "silver/losses", "SELECT date_removed, count(*) FROM TABLE GROUP BY 1 ORDER BY 1")
    assert counts == [(False, 21 * 100 + 1 + 2), (True, 1)]


@pytest.mark.parametrize("change, problem", [
    ({"crop_code": "7777"}, "unknown crop code"),
    ({"cause_code": "77"}, "unknown cause code"),
    ({"indemnity": "oops"}, "indemnity is not a number"),
    ({"crop_year": "20x5"}, "no crop year"),
])
def test_a_bad_row_is_quarantined(build, tmp_path, change, problem):
    build({2015: [usda_row(2015, **change)]})
    assert query(tmp_path, "silver/quarantine", "SELECT problem FROM TABLE") == [(problem,)]
    assert query(tmp_path, "gold/losses", "SELECT sum(indemnity_usd) FROM TABLE") == [(Decimal(BASE_TOTAL),)]


def test_totals_are_preserved_and_other_states_left_out(build, tmp_path):
    build({2010: [usda_row(2010, indemnity="-25.50"), usda_row(2010, indemnity="0.25")]})
    total = Decimal(BASE_TOTAL) + Decimal("-25.25")
    for table in ("gold/losses", "gold/county_years"):
        assert query(tmp_path, table, "SELECT sum(indemnity_usd) FROM TABLE") == [(total,)]


@pytest.mark.parametrize("broken, failure", [
    ({"extra": {2015: [usda_row(2015, crop_code="7777")] * 50}}, "FAIL under 0.1% of rows are quarantined"),
    ({"extra": {2015: [usda_row(2015, county="Adiar")]}}, "missing or misspelled: Adiar"),
    ({"skip": [2015]}, "FAIL every crop year is present"),
    ({"skip": list(pipeline.YEARS)}, "FAIL every crop year is present"),
], ids=["unknown crops", "misspelled county", "one year empty", "every year empty"])
def test_a_failed_check_leaves_old_gold_alone(build, tmp_path, capsys, broken, failure):
    build()
    before = gold_files(tmp_path)
    with pytest.raises(SystemExit, match="Gold tables were not replaced"):
        build(**broken)
    assert failure in capsys.readouterr().out
    assert gold_files(tmp_path) == before


def test_a_failed_write_leaves_old_gold_alone(build, tmp_path, monkeypatch):
    build()
    before = gold_files(tmp_path)
    real_write = pipeline.write

    def write(con, table, path):
        if table == "county_years":
            raise OSError("disk full")
        real_write(con, table, path)

    monkeypatch.setattr(pipeline, "write", write)
    with pytest.raises(OSError, match="disk full"):
        build({2015: [usda_row(2015)]})
    after = gold_files(tmp_path)
    assert {name: after[name] for name in before} == before


def test_a_rerun_gives_the_same_tables(build, tmp_path):
    build()
    first = query(tmp_path, "gold/losses", "SELECT * FROM TABLE")
    build()
    assert query(tmp_path, "gold/losses", "SELECT * FROM TABLE") == first


def one_changed_byte():
    data = bytearray(zip_bytes(base_rows(2020)))
    data[1000] ^= 0xFF
    return bytes(data)


@pytest.mark.parametrize("sent", [one_changed_byte(), zip_bytes(base_rows(2020))[:5000], b"<html>Not found</html>"],
                         ids=["one changed byte", "cut short", "a web page"])
def test_a_damaged_download_is_refused(tmp_path, monkeypatch, sent):
    monkeypatch.setattr(pipeline, "DATA", tmp_path)
    good = tmp_path / "raw" / "colsom_2020.zip"
    good.parent.mkdir()
    good.write_bytes(b"the last good file")
    monkeypatch.setattr(pipeline.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(sent))
    with pytest.raises(SystemExit, match="2020 download is damaged"):
        pipeline.download(2020, refresh=True)
    assert good.read_bytes() == b"the last good file"
