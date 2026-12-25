"""Write site/data.js from the gold tables and the saved evaluation results.

    python site/build.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from croploss.guard import connect, run  # noqa: E402

GROUPS = ["Wet or flooded", "Dry or hot", "Storm", "Price"]  # everything else is shown as Other
EXAMPLES = ["wind-top5", "weather-top-2014", "no-loss-ratio"]


def main():
    con = connect()
    rows = con.execute("""
        SELECT crop_year, county, cause_group, sum(indemnity_usd)::DOUBLE
        FROM losses JOIN causes USING (cause) GROUP BY ALL""").fetchall()
    counties = json.loads((ROOT / "site" / "iowa-counties.json").read_text())
    # paid[county][year] holds thousands of dollars for each group, then Other
    years = sorted({r[0] for r in rows})
    paid = {c: [[0.0] * (len(GROUPS) + 1) for _ in years] for c in [*counties, "All Other Counties"]}
    for year, county, group, dollars in rows:
        county = "O'Brien" if county == "O Brien" else county
        slot = GROUPS.index(group) if group in GROUPS else len(GROUPS)
        paid[county][years.index(year)][slot] += dollars / 1000
    top = con.execute("""
        SELECT crop_year, arg_max(cause, paid), max(paid)::DOUBLE FROM (
            SELECT crop_year, cause, sum(indemnity_usd) AS paid FROM losses GROUP BY ALL)
        GROUP BY 1 ORDER BY 1""").fetchall()

    results = {p.stem: json.loads(p.read_text()) for p in (ROOT / "evals" / "results").glob("*.json")}
    first = {q["id"]: q for q in results["main-opus-rules"]["questions"] if q["run"] == 1}
    asked = {q["id"]: q["ask"] for q in json.loads((ROOT / "evals" / "questions.json").read_text())}
    examples = []
    for name in EXAMPLES:
        reply = first[name]
        table = None
        if reply["sql"]:
            columns, found, _ = run(con, reply["sql"])
            table = {"columns": columns, "rows": [[v if isinstance(v, str) else float(v) for v in r] for r in found[:5]]}
        examples.append({"ask": asked[name], "says": reply["explanation"], "sql": reply["sql"], "table": table})

    data = {
        "years": years, "groups": [*GROUPS, "Other"], "shapes": counties,
        "paid": {c: [[round(v) for v in y] for y in ys] for c, ys in paid.items()},
        "top": [[c, round(p / 1000)] for _, c, p in top],
        "scores": [r["summary"] for _, r in sorted(results.items())],
        "examples": examples,
        "build": json.loads((ROOT / "data" / "gold" / "build_report.json").read_text()),
    }
    # Every dollar figure on the page is in thousands. No single cause can exceed its year's total.
    for i, (cause, cost) in enumerate(data["top"]):
        total = sum(sum(ys[i]) for ys in data["paid"].values())
        if not 0 < cost <= total * 1.02:
            raise SystemExit(f"{years[i]}: {cause} at {cost} doesn't fit a total of {total}")
    out = ROOT / "site" / "data.js"
    out.write_text("const DATA = " + json.dumps(data, separators=(",", ":")) + ";\n")
    print(f"Wrote {out.relative_to(ROOT)}, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
