# Iowa crop losses

What federal crop insurance paid in every Iowa county from 2005 to 2025, and an assistant that answers questions about it in plain English.

Most "chat with your data" demos stop when the answer looks right. This one is built around two questions a company would ask first: how do you know the number is right, and what happens when the data can't answer?

- **Data:** 129,000 rows from [USDA's Cause of Loss files](https://www.rma.usda.gov/tools-reports/summary-of-business/cause-loss), covering $11.6 billion in payments.
- **Page:** `site/index.html`, a county map by year with real replies from the assistant.

## How it works
```
USDA zip files -> bronze -> silver -> gold -> assistant
                  as is     cleaned   3 small tables, after 11 checks
```
1. **Bronze** keeps every Iowa row as text, exactly as USDA sent it.
2. **Silver** fixes types and names. USDA spells one cause nine ways, splits Pottawattamie County in two, and writes O'Brien without its apostrophe. Rows that can't be read go to a quarantine file. There are none today.
3. **Checks** run before gold is replaced. Dollars must match to the cent at each step, the county list must be exactly Iowa's 99, and the largest wind loss must fall in August 2020, the month of the derecho. If one fails, the old tables stay.
4. **The assistant** reads a short catalog of what the columns mean and what the data can't show. It either writes one query or says it can't answer. It never sees the results and never writes a figure.
5. **The guard** parses that query before it runs. Only a single SELECT over the three gold tables gets through, in a database with file and network access switched off.

An independent script that shares no code with the pipeline reproduced the totals. They also match a separate USDA file, the Summary of Business, in all 21 years.

## Run it
```
pip install -r requirements.txt
python -m pytest tests
python -m croploss.ask "Which counties were paid the most for wind in 2020?"
python -m croploss.pipeline        # downloads the USDA files and rebuilds everything
```
The gold tables are in the repo, so the first three work without a download. The assistant uses Claude Code by default. `--via api --model <full model ID>` uses the Claude API instead; sign in with `ant auth login` or set `ANTHROPIC_API_KEY`. The API path has been tested only against a stand-in, not the live service.

## How good is it?
**These scores need a rerun.** They come from a complete run made before the last changes to `catalog.json` and the county spelling. A later run was cut off by a usage limit and thrown out, and the per-question files from the complete run were lost with it.

Correct answers and correct refusals, with each question asked three times:

| Questions | Model | Column names only | With the catalog's rules |
|---|---|---|---|
| Blind set (24) | haiku | 62 of 72 | 72 of 72 |
| Blind set (24) | opus | 66 of 72 | 72 of 72 |
| Main set (37) | haiku | 88 of 111 | 111 of 111 |
| Main set (37) | opus | 98 of 111 | 111 of 111 |

The main questions and the rules had the same author, so the blind set is the fairer test. A perfect score also means the questions are too easy to show where the assistant breaks.

`python -m evals.run --set holdout --model opus --runs 3` repeats one of these.

## Limits
- These are payments, not total damage. Private hail policies, uninsured fields and livestock aren't in the data.
- It can't give a loss ratio. The file holds premium only for policies with a reported loss, about a quarter of Iowa's total. Dividing the two gives 2.73 for all years, when the real figure is 0.69. The assistant refuses this question.
- `claim_count` repeats a policy that has more than one kind of loss. Added up, it runs about 35% high.
- 131 rows had a loss date more than a year away from the crop year. The dates are blank and the dollars are kept.
- The guard limits what a query can read. Its time and memory limits are weaker, so a public version would need a separate process with hard limits.

## Who did what
Built with Claude Code. An agent wrote most of the code and tests, a second one audited the numbers from the raw files, and a third attacked the guard. The blind questions came from agents that weren't shown the rules. `STUDY_GUIDE.md` covers the decisions and why they were made.
