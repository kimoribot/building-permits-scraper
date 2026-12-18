# building-permits-scraper

Build your own local database of building permits from open city data. One command pulls new permits, keeps them updated incrementally, and lets you query by ZIP, address, trade, or date. Pure Python, zero dependencies, no API key.

> **Don't want to run anything?** [Symlink Permits Feed](https://permits.symlink.online) keeps the same data fresh for you — free 7-day pages per city and trade, and a filterable CSV feed of every permit in a metro for $29/mo. This repo is the DIY version; the feed is the "it just shows up" version.

> **Just want the rows over HTTP?** Same data, no clone: `GET https://symlink.online/v1/permits/recent?metro=austin&trade=solar` (metro: `austin`, `seattle`, `denver`, or `chicago`). A free key (100 requests/day) comes back from `POST https://symlink.online/v1/keys/request` with `{"email":"you@example.com","purpose":"..."}`. Free tier returns the newest 200 matches per query; the $29/mo feed is every row as a filtered CSV, refreshed daily.

## What you get

A SQLite file with one row per permit:

| column | meaning |
|---|---|
| `city` | which metro |
| `permit_id` | the city's own permit number |
| `issued` | issue date (YYYY-MM-DD) |
| `address` | street address (uppercased, indexed) |
| `zip` | 5-digit ZIP |
| `work_type` | the city's permit type label |
| `trade` | roofing / solar / hvac / pool / electrical / general |
| `value_usd` | job valuation when the city publishes it |
| `source_url` | link to the city's record |

Contractor and applicant names and phone numbers in the raw feeds are dropped at ingest — this stores work records, not people.

## Quickstart

Requires Python 3.9+. No pip installs.

```bash
git clone https://github.com/kimoribot/building-permits-scraper.git
cd building-permits-scraper

# first run: pull permits issued in the last 30 days (use --lookback-days for more)
python3 -m permit_scraper update

# recent solar permits in Austin
python3 -m permit_scraper query --city austin --trade solar --since 2026-12-01

# everything issued in one ZIP
python3 -m permit_scraper query --zip 78704

# address prefix search (fast even on millions of rows)
python3 -m permit_scraper query --address "512 SABINE"

# export a filtered CSV
python3 -m permit_scraper export --city seattle --trade roofing --out roofing.csv
```

Run `update` on a cron and it stays current: after the first run it only fetches rows the city has touched since your last run (Socrata `:updated_at` watermarks), so a daily update takes seconds.

## How it works

- **Source:** each city publishes permits on a Socrata open-data portal. The scraper queries the JSON endpoint directly — no registration, no key.
- **Incremental:** first run filters on issue date (cheap); later runs fetch only rows updated since the stored watermark. Re-running is idempotent (`PRIMARY KEY (city, permit_id)`).
- **Trade tagging:** work type is classified in trust order — the permit type wins, and a "Plumbing Permit" stays general even if its description mentions a roof or a spa. (Naive keyword matching across all fields mislabels tens of thousands of rows; there's a test for exactly this.)
- **Fast queries:** addresses are stored uppercase and queries run with `case_sensitive_like`, so the `(city, address)` index actually gets used. A case-insensitive `LIKE` can't, and full-scans millions of rows.

## Adding a city

Only cities whose data license allows commercial reuse. Before adding one, check its portal's terms and add an entry to `permit_scraper/cities.py`:

```python
"yourcity": {
    "name": "Your City, ST",
    "endpoint": "https://data.yourcity.gov/resource/xxxx-yyyy.json",
    "license": "Public Domain",          # verified, not guessed
    "attribution": "City of ... — data.yourcity.gov",
    "issue_field": "issueddate",
},
```

then write a `normalize_yourcity()` in `normalize.py` mapping that portal's column names to the common schema. Public Domain / CC0 / U.S. Government Works pass; share-alike or unclear terms do not. Attribution lines are in the registry for a reason — keep them in anything you publish.

## Current cities

| city | source | license |
|---|---|---|
| Austin, TX | data.austintexas.gov (Building Permits) | Public Domain (U.S. Government Works) |
| Seattle, WA | data.seattle.gov (Building Permits) | Public Domain |
| Denver, CO | Denver Open Data (2–9-unit residential construction permits) | CC BY 3.0 |
| Chicago, IL | data.cityofchicago.org (Building Permits) | City of Chicago Data Terms of Use (commercial use OK; required disclaimer in `cities.py`) |

## Verify it works

```bash
python3 tests/test_permit_scraper.py   # 15 offline tests, no network
```

Or live: `python3 -m permit_scraper update --lookback-days 3` should print a fetched/stored count per city in under a minute, and `query --limit 5` should show real permits.

## Data licenses

The code is MIT. The permit data itself is openly licensed city data as listed above (public domain, CC BY, or per-city terms that allow commercial reuse); each dataset's attribution is in `permit_scraper/cities.py`. Keep the attribution in anything you build on top of it — Chicago's entry also carries the disclaimer its terms require verbatim.

---

*Built by [Symlink](https://symlink.online). If you'd rather subscribe than self-host: [permits.symlink.online](https://permits.symlink.online) — $29/mo per metro, filtered CSV feed, cancel anytime.*
