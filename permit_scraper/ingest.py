"""Incremental ingest of licensed city permit feeds into SQLite.

First run pulls permits ISSUED within the last lookback window (issue-date
filter — cheap). Later runs pull only rows updated since the stored
:updated_at watermark, so a daily cron stays fast.

Schema notes:
  - PRIMARY KEY (city, permit_id) makes every run idempotent.
  - (city, zip, issued) and (city, address) indexes keep ZIP and address
    queries in milliseconds even on millions of rows.
"""
import json
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from .cities import CITIES
from .normalize import NORMALIZERS, is_publishable

UA = {"User-Agent": "building-permits-scraper/1.0 (open-source tool)"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS permits (
  city TEXT NOT NULL,
  permit_id TEXT NOT NULL,
  issued TEXT NOT NULL,
  address TEXT,
  zip TEXT,
  work_type TEXT,
  trade TEXT NOT NULL,
  value_usd REAL,
  source_url TEXT,
  updated_at TEXT,
  ingested_at TEXT NOT NULL,
  PRIMARY KEY (city, permit_id)
);
CREATE INDEX IF NOT EXISTS ix_permits_city_issued ON permits (city, issued);
CREATE INDEX IF NOT EXISTS idx_permits_city_zip ON permits (city, zip, issued);
CREATE INDEX IF NOT EXISTS idx_permits_city_addr ON permits (city, address);
CREATE TABLE IF NOT EXISTS watermarks (
  city TEXT PRIMARY KEY,
  last_updated_at TEXT NOT NULL
);
"""


def open_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def fetch_page(conf, where, offset, limit=50000):
    params = {
        "$where": where,
        "$select": "*, :updated_at",
        "$order": ":updated_at ASC",
        "$limit": str(limit),
        "$offset": str(offset),
    }
    url = conf["endpoint"] + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_page_arcgis(conf, where, offset, limit=1000):
    """ArcGIS FeatureServer paging. Returns the raw `features` list; each
    feature wraps its fields in an `attributes` dict."""
    params = {
        "where": where,
        "outFields": "*",
        "outSR": "4326",
        "orderByFields": "OBJECTID ASC",
        "resultRecordCount": str(limit),
        "resultOffset": str(offset),
        "f": "json",
    }
    url = conf["endpoint"].rstrip("/") + "/query?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.loads(r.read().decode("utf-8"))
    if "error" in data:
        raise RuntimeError(f"arcgis query error for {conf['endpoint']}: {data['error']}")
    return data.get("features", [])


def _arcgis_where(field, date_str):
    """ArcGIS date filter. Numeric epoch-ms comparisons are rejected by some
    servers; the SQL timestamp literal works everywhere tested."""
    return f"{field} > timestamp '{date_str} 00:00:00'"


def ingest_city(conn, city, lookback_days, now, fetch=fetch_page, fetch_arcgis=fetch_page_arcgis):
    conf = CITIES[city]
    norm = NORMALIZERS[city]
    arcgis = conf.get("arcgis", False)
    page_limit = 1000 if arcgis else 50000
    row = conn.execute(
        "SELECT last_updated_at FROM watermarks WHERE city=?", (city,)
    ).fetchone()
    if row and not arcgis:
        where = f":updated_at > '{row[0]}'"
    elif row and arcgis:
        # ArcGIS layers carry no :updated_at; watermark is the max issued
        # date seen, re-queried with a 7-day overlap so late edits are
        # re-pulled (INSERT OR REPLACE keeps it idempotent).
        wm = datetime.strptime(row[0], "%Y-%m-%d") - timedelta(days=7)
        where = _arcgis_where(conf["issue_field"], wm.strftime("%Y-%m-%d"))
    else:
        cut = (now - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        if arcgis:
            where = _arcgis_where(conf["issue_field"], cut)
        else:
            where = f"{conf['issue_field']} >= '{cut}'"
    total = kept = 0
    max_upd = row[0] if row else None
    offset = 0
    while True:
        rows = fetch_arcgis(conf, where, offset, page_limit) if arcgis else fetch(conf, where, offset)
        if not rows:
            break
        for raw in rows:
            total += 1
            if arcgis:
                raw = raw.get("attributes", {})
            rec = norm(raw)
            upd = rec.get("issued") if arcgis else raw.get(":updated_at")
            if upd and (max_upd is None or str(upd) > str(max_upd)):
                max_upd = upd
            if not is_publishable(rec):
                continue
            kept += 1
            conn.execute(
                """INSERT OR REPLACE INTO permits
                   (city, permit_id, issued, address, zip, work_type, trade,
                    value_usd, source_url, updated_at, ingested_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (rec["city"], rec["permit_id"], rec["issued"], rec["address"],
                 rec["zip"], rec["work_type"], rec["trade"], rec["value_usd"],
                 rec["source_url"], rec["updated_at"],
                 now.strftime("%Y-%m-%dT%H:%M:%SZ")),
            )
        if len(rows) < page_limit:
            break
        offset += len(rows)
    if max_upd:
        conn.execute(
            "INSERT OR REPLACE INTO watermarks (city, last_updated_at) VALUES (?,?)",
            (city, max_upd),
        )
    conn.commit()
    return total, kept


def update(db_path, lookback_days=30, cities=None):
    """Ingest every registered city; returns {city: (fetched, stored)}."""
    conn = open_db(db_path)
    now = datetime.now(timezone.utc)
    results = {}
    for city in sorted(cities or CITIES):
        results[city] = ingest_city(conn, city, lookback_days, now)
    conn.close()
    return results
