# Study guide

Read this before you put the project on a resume. If you can answer every question here without looking, you can defend it in an interview. Plan on about three hours.

## Do these first
1. Run the tests and ask the assistant five questions of your own. Try to make it wrong.
2. Open `croploss/pipeline.py` and find where silver merges the two halves of Pottawattamie County.
3. Break something on purpose. Change a dollar amount in silver, rebuild, and read which check stops it.
4. Write one new evaluation question with its reference query and run it.

## Questions you should be able to answer
**Why keep bronze if silver is cleaner?**
When a cleaning rule turns out to be wrong, you can fix it and rebuild without downloading again. You can also prove that nothing was lost between the steps.

**What does "quarantine" mean here?**
A row that can't be read goes to its own file with a reason. The build stops if there are too many. Dropping bad rows silently is how totals drift.

**Why check that the biggest wind loss was August 2020?**
It's a fact from outside the data. A dollar total can match at every step and still be wrong if the months were read from the wrong column. The derecho would catch that.

**Why doesn't the model see the results?**
Models can misquote numbers. Here the figures go straight from the database to the screen, so the model can pick the wrong query but can't invent a figure.

**Then what can still go wrong?**
The query can be valid and answer a slightly different question. That's why the query is always shown, and why the evaluation compares results with queries written by hand.

**What is the catalog, and why did it matter so much?**
It's the written meaning of each column plus the rules: hail and wind are separate causes, price declines aren't weather, premium is incomplete. A new analyst would need the same page. In a company this is a data dictionary or semantic layer.

**Why is 'no' an answer worth testing?**
A confident wrong answer costs more than a refusal. Someone who asks for a loss ratio would get 2.73, when the real one is 0.69.

**How does the guard work?**
DuckDB turns the query into a tree. The guard walks the tree and allows only known parts, tables and functions. A list of what's allowed is safer than a list of what's banned, because you can't think of every bad thing. The database behind it also has files and network switched off, so one layer can fail.

**Why two sets of blind questions?**
Whoever writes the rules knows which questions they cover. Someone who hasn't read them will ask things the rules missed.

**What would you do next in a real company?**
Collect real questions from users and add the failures to the evaluation. Run the evaluation when the catalog, the model or the data changes. Put the query runner in its own process with hard limits. Log who asked what.

## Words to know
| Word | Plain meaning |
|---|---|
| Indemnity | What insurance pays for a loss |
| Loss ratio | Payments divided by premium |
| Prevented planting | Payment because the crop couldn't be planted |
| Crop year | The year the crop would normally be harvested |
| Lineage | Being able to trace a number back to its source |
| Medallion architecture | The bronze, silver and gold pattern |
| Parquet | A compact file format that stores tables by column |

## Before it goes on the resume
- Say it was built with Claude Code. Your part has to be real: what you checked, changed and decided.
- Add at least one thing yourself, such as a second state or a new check, so there's a decision that is yours.
- A line that would be true after that: *Built a tested data pipeline (Python, SQL, DuckDB) over 129,000 USDA crop-insurance records, with an AI assistant evaluated on both its answers and its refusals.*
