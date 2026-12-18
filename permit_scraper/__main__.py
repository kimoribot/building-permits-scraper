"""CLI: python3 -m permit_scraper <update|query|export> [options]"""
import argparse
import os
import sys

from .cities import CITIES
from .ingest import update
from .query import export_csv, print_table, query

DEFAULT_DB = os.path.join(os.getcwd(), "permits.db")


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="permit_scraper",
        description="Build and query a local SQLite database of building "
                    "permits from open city data (no API key needed).",
    )
    ap.add_argument("--db", default=DEFAULT_DB, help="SQLite file (default: ./permits.db)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    up = sub.add_parser("update", help="fetch new/updated permits (incremental)")
    up.add_argument("--lookback-days", type=int, default=30,
                    help="first run: how far back to pull (default 30)")
    up.add_argument("--city", choices=sorted(CITIES), help="limit to one city")

    q = sub.add_parser("query", help="query stored permits")
    q.add_argument("--city", choices=sorted(CITIES))
    q.add_argument("--zip", dest="zip_code", help="5-digit ZIP, exact match")
    q.add_argument("--address", help="address prefix, e.g. '512 SABINE'")
    q.add_argument("--trade", choices=["roofing", "solar", "hvac", "pool",
                                       "electrical", "general"])
    q.add_argument("--since", help="issued on/after YYYY-MM-DD")
    q.add_argument("--limit", type=int, default=50)

    ex = sub.add_parser("export", help="same filters as query, writes CSV")
    ex.add_argument("--city", choices=sorted(CITIES))
    ex.add_argument("--zip", dest="zip_code")
    ex.add_argument("--address")
    ex.add_argument("--trade", choices=["roofing", "solar", "hvac", "pool",
                                        "electrical", "general"])
    ex.add_argument("--since")
    ex.add_argument("--limit", type=int, default=100000)
    ex.add_argument("--out", default="-", help="output file, - = stdout")

    args = ap.parse_args(argv)

    if args.cmd == "update":
        results = update(args.db, args.lookback_days,
                         [args.city] if args.city else None)
        for city, (fetched, kept) in results.items():
            print(f"{city}: fetched {fetched}, stored {kept}")
        return 0

    filters = dict(city=args.city, zip_code=args.zip_code,
                   address=args.address, trade=args.trade,
                   since=args.since, limit=args.limit)
    if args.cmd == "query":
        print_table(query(args.db, **filters))
        return 0

    if args.out == "-":
        n = export_csv(args.db, sys.stdout, **filters)
    else:
        with open(args.out, "w", newline="") as f:
            n = export_csv(args.db, f, **filters)
    print(f"{n} rows written", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
