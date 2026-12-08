# Measuring open-source growth

The question a reader asks is "did this package grow while this person was responsible for it?" Answer it with matched windows and a stated method.

## Method

1. Take the tenure from the ledger's `[[package]]` row: `from` and `to`, or yesterday while current.
2. Count downloads in the 30 days ending on `from` (the baseline, before the user's influence) and the 30 days ending on `to`. Same length, same source.
3. Report both counts with their end dates, and the multiple.
4. For npm, divide by the whole registry's growth over the same two windows. A package that grew 3× while npm grew 1.8× grew 1.7× relative to the registry. Mention the relative figure in the report. Put it on the CV only when the user asks.

```bash
python3 scripts/oss_growth.py --ledger ledger.toml
python3 scripts/oss_growth.py npm:@acme/sdk --from 2023-03-01 --to 2025-06-30
python3 scripts/oss_growth.py pypi:acme-sdk --from 2026-08-01 --json
```

## Sources and their limits

| Registry | Source | History |
| --- | --- | --- |
| npm | `api.npmjs.org/downloads` | Daily counts since 2015 |
| PyPI | `pypistats.org` | Last 180 days only |

For an older PyPI baseline, query the public BigQuery table `bigquery-public-data.pypi.file_downloads` and record the result as a ledger `fact` with the query as its `source`. For crates.io, Docker Hub, or GitHub release assets, record the numbers by hand the same way.

## Wording

- "during my tenure", "while I maintained it", "between my first and last release". Not "I grew downloads".
- Put the user's contribution in the next bullet or the same line: the release they led, the runtime they added, the migration they shipped.
- Downloads include CI and mirrors. Say "npm downloads", never "users".
- A package first published during the tenure has no baseline. Report the latest 30-day count and the publish date instead of a multiple.
