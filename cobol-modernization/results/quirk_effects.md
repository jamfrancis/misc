# What each correction would change

Made by `tools/quirk_report.py` from 100,000 synthetic policies (seed 1987).
With every quirk kept, 99,150 policies are rated for $66,011,076.73 a year.
The policies are made up, so the dollars show the method. They predict nothing.

| Correction | Policies changed | Increases | Decreases | Net | Largest change |
| --- | ---: | ---: | ---: | ---: | ---: |
| truncate-cents | 63,731 | $704.66 | -$178.31 | $526.35 | $0.09 |
| century-window | 179 | $324.17 | -$52,144.56 | -$51,820.39 | $1,023.40 |
| age-by-year | 1,862 | $229,776.39 | -$76,999.36 | $152,777.03 | $1,072.26 |
| unknown-territory | 1,636 | $0.00 | -$996,804.34 | -$996,804.34 | $2,395.02 |
| surcharge-overflow | 119 | $150,665.00 | $0.00 | $150,665.00 | $6,000.00 |
| minimum-before-discount | 1,138 | $19,889.74 | $0.00 | $19,889.74 | $19.12 |
| all six corrected | 65,153 | $397,846.26 | -$1,123,431.64 | -$725,585.38 | $5,999.98 |

A policy counts as changed when its annual premium changes.
For `unknown-territory` the decrease is premium on policies that would be
rejected until someone fixes the code. It is on hold, and may come back.
The rows do not add up to the last one, because the corrections affect each other.

## The rules

**truncate-cents**
- Kept: Base, territory, age, credit and discount amounts drop fractions of a cent.
- Corrected: Round each of those amounts to the nearest cent, half up.

**century-window**
- Kept: Birth years 00-29 mean 2000-2029, and a negative age loses its sign.
- Corrected: If the driver would be under 14, use the century before.

**age-by-year**
- Kept: Age is effective year minus birth year, ignoring month and day.
- Corrected: Subtract one year if the birthday has not happened yet.

**unknown-territory**
- Kept: An unknown territory is rated at factor 1.000 with no warning.
- Corrected: Reject the policy with status T so a person can fix the code.

**surcharge-overflow**
- Kept: A claims surcharge of $1,000 or more loses its thousands digit.
- Corrected: Charge the full surcharge.

**minimum-before-discount**
- Kept: The $225 minimum is applied before the multi-policy discount.
- Corrected: Take the discount first, then apply the minimum.
