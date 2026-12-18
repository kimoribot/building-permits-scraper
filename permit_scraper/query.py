"""Query the local permits database: by ZIP, address text, trade, and dates.

All queries are indexed lookups (see ingest.SCHEMA). Addresses are stored
uppercase, so queries run with case_sensitive_like and uppercase the term.
"""
import csv
import sqlite3
import sys

COLUMNS = ["city", "permit_id", "issued", "address", "zip", "work_type",
           "trade", "value_usd", "source_url"]


def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA case_sensitive_like=ON")
    return conn


def query(db_path, city=None, zip_code=None, address=None, trade=None,
          since=None, limit=1000):
    sql = f"SELECT {', '.join(COLUMNS)} FROM permits WHERE 1=1"
    args = []
    if city:
        sql += " AND city = ?"
        args.append(city)
    if zip_code:
        sql += " AND zip = ?"
        args.append(zip_code.strip())
    if address:
        sql += " AND address LIKE ?"
        args.append(address.upper().strip() + "%")
    if trade:
        sql += " AND trade = ?"
        args.append(trade)
    if since:
        sql += " AND issued >= ?"
        args.append(since)
    sql += " ORDER BY issued DESC LIMIT ?"
    args.append(int(limit))
    conn = _connect(db_path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def export_csv(db_path, out, **kwargs):
    rows = query(db_path, **kwargs)
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    return len(rows)


def print_table(rows, out=sys.stdout):
    if not rows:
        print("no permits match", file=out)
        return
    header = COLUMNS
    widths = [len(h) for h in header]
    for r in rows:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], len(str(v if v is not None else "")))
    line = "  ".join(h.ljust(widths[i]) for i, h in enumerate(header))
    print(line, file=out)
    print("-" * len(line), file=out)
    for r in rows:
        print("  ".join(str(v if v is not None else "").ljust(widths[i])
                        for i, v in enumerate(r)), file=out)
