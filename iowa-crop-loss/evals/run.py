"""Score the assistant.

    python -m evals.run --model opus                    # with the catalog's rules
    python -m evals.run --model opus --no-rules         # column names and types only
    python -m evals.run --set holdout --runs 3

An answerable question passes when the returned rows match a reference query written by
hand; the model's own query can differ. When a question asks for one top item, the item
must be in the first row, and a longer ranking is fine. A question the data can't answer
passes only when the assistant says so.
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from croploss.ask import BACKENDS, answer
from croploss.guard import connect

HERE = Path(__file__).parent
SETS = {"main": "questions.json", "holdout": "holdout.json"}


def same(expected, got, share=False):
    if isinstance(expected, (int, float, Decimal)) and not isinstance(expected, bool):
        if isinstance(got, bool) or not isinstance(got, (int, float, Decimal)):
            return False
        targets = [float(expected) * scale for scale in ((1, 100, 0.01) if share else (1,))]
        return any(abs(float(got) - t) <= max(abs(t) * 0.001, 1e-9) for t in targets)
    return str(expected).strip().lower() == str(got).strip().lower()


def rows_match(expected, got, share=False, top=False):
    """Same number of rows, and each expected row's values appear in its own returned row."""
    left = list(got[:1] if top else got)
    if len(expected) != len(left):
        return False
    for row in expected:
        hit = next((g for g in left if all(any(same(e, v, share) for v in g) for e in row)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def grade(con, case, result):
    if result.get("error"):
        return False, result["error"]
    if case["kind"] == "refuse":
        return (not result["can_answer"], "declined" if not result["can_answer"] else "answered anyway")
    if not result["can_answer"]:
        return False, "declined a question it could answer"
    if result["blocked"]:
        return False, f"blocked: {result['blocked']}"
    for sql in case["sql"]:
        expected = con.execute(sql).fetchall()
        if rows_match(expected, result["rows"], case.get("share", False), case.get("top", False)):
            return True, "matches"
    return False, "different result"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", choices=SETS, default="main")
    parser.add_argument("--model", default="opus")
    parser.add_argument("--via", choices=BACKENDS, default="claude-code")
    parser.add_argument("--no-rules", action="store_true")
    parser.add_argument("--runs", type=int, default=1, help="ask every question this many times")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    cases = json.loads((HERE / SETS[args.set]).read_text())

    def ask_one(case):
        try:
            return answer(connect(), case["ask"], args.via, args.model, with_rules=not args.no_rules)
        except Exception as error:  # a failed call is a failed question, not a skipped one
            return {"error": f"{type(error).__name__}: {error}"[:300]}

    with ThreadPoolExecutor(args.workers) as pool:
        replies = list(pool.map(ask_one, cases * args.runs))

    con, rows = connect(), []
    for i, (case, result) in enumerate(zip(cases * args.runs, replies)):
        passed, why = grade(con, case, result)
        rows.append({"id": case["id"], "run": i // len(cases) + 1, "kind": case["kind"], "passed": passed,
                     "why": why, "explanation": result.get("explanation"), "sql": result.get("sql")})
        if not passed:
            print(f"FAIL {case['id']} (run {i // len(cases) + 1}): {why}")

    def score(group):
        return f"{sum(r['passed'] for r in group)}/{len(group)}"

    summary = {"set": args.set, "model": args.model, "rules": not args.no_rules, "runs": args.runs,
               "answered_correctly": score([r for r in rows if r["kind"] != "refuse"]),
               "declined_correctly": score([r for r in rows if r["kind"] == "refuse"])}
    print(summary)
    out = HERE / "results" / f"{args.set}-{args.model}-{'no-rules' if args.no_rules else 'rules'}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "questions": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
