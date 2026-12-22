# 0001. The public demo reads a snapshot published on a GitHub release

Accepted, 2026-12-22.

## The document says

The public demo is "the same app on a daily read-only snapshot" with "no path to the warehouse". Databricks Apps
cannot be made public, so the demo has to run somewhere else. At 14:10 UTC the daily run publishes the snapshot.

## Decided

- `scripts/snapshot.py` copies the gold tables into seven Parquet files and a `manifest.json` with each file's
  size, row count and SHA-256, and the time the snapshot was built.
- `scripts/publish_snapshot.py` puts them on the rolling GitHub release `snapshot`: the files first, the manifest
  last. The release assets are public and need no credential to download.
- The app, on a host with no local data, asks for the manifest (at most every 10 minutes), downloads only the files
  that changed into a side folder, checks each against the manifest and moves them in. A garbled, half-uploaded or
  hostile download changes nothing; the app keeps the data it has (`src/grid/publish.py`, 34 tests).
- `GRID_PUBLIC=1`, or files that came from the release, switch on the footer line that says the demo shows a
  snapshot up to a day old.
- The host is Streamlit Community Cloud, from `main`, with an account the owner creates ([public-demo.md](../public-demo.md)).
  Nothing in the app is specific to it.

## Costs

- Data is up to a day old, and the page says so.
- The data files are public. They hold EIA demand and generation, Open-Meteo weather and this project's forecasts,
  all already public or derived from public data. Questions are never in them.
- A release asset is overwritten on each publish. Rolling the data back means publishing again from the warehouse
  ([release-and-rollback](../runbooks/release-and-rollback.md)); the release keeps no history.
- The host polls instead of being restarted at 14:10, which the document sketches. Polling needs no deploy hook and
  no credential on the host.

## Left out

| Option | Why not |
|---|---|
| Databricks App with sharing turned on | The document says it cannot be made public |
| Parquet files committed to the repository | Every day adds a copy to Git history |
| A cloud bucket | Needs an account, a bill and a credential on the publisher |
| The host querying the warehouse | The document forbids a path to the warehouse |

## What would change it

A snapshot over 50 MB a file (`publish.MAX_BYTES`), a host that cannot reach GitHub, or a need for hourly data.
