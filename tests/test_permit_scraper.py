"""Offline tests — no network. Run: python3 tests/test_permit_scraper.py"""
import csv
import io
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from permit_scraper.cities import CITIES
from permit_scraper.ingest import ingest_city, open_db
from permit_scraper.normalize import (
    classify_trade, is_publishable, normalize_austin, normalize_seattle,
    normalize_denver, normalize_chicago,
)
from permit_scraper.query import export_csv, query

NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)


# ---------- trade classification ----------

def test_trade_first_match_wins_solar_before_roofing():
    assert classify_trade("Rooftop PV Array") == "solar"
    assert classify_trade("Solar Panel Installation") == "solar"
    assert classify_trade("Re-roof single family") == "roofing"
    assert classify_trade("Swimming pool and spa") == "pool"
    assert classify_trade("HVAC replacement") == "hvac"
    assert classify_trade("Electrical wiring") == "electrical"


def test_off_trade_work_type_cannot_be_hijacked_by_description():
    # The c439 bug: "Plumbing Permit" rows landed in pool/roofing because the
    # description mentioned a spa or a roof drain. Work type must win.
    assert classify_trade("Plumbing Permit", "install spa on roof deck") == "general"
    assert classify_trade("Demolition Permit", "remove roof") == "general"
    assert classify_trade("Sign Permit", "electric sign") == "general"


def test_neutral_work_type_lets_later_fields_decide():
    assert classify_trade("Building Permit", "", "", "new 12-square roof") == "roofing"


def test_general_when_nothing_matches():
    assert classify_trade("Building Permit", None, "") == "general"


# ---------- normalizers ----------

def test_normalize_austin_maps_and_drops_pii():
    rec = normalize_austin({
        "permit_number": "AP123",
        "issue_date": "2026-12-01T00:00:00.000",
        "original_address1": "512 sabine  st",
        "original_zip": "78701",
        "permit_type_desc": "Solar Installation",
        "total_job_valuation": "$24,500",
        "link": {"url": "https://example/austin/AP123"},
        "contractor_name": "SOME CONTRACTOR",   # must be dropped
        "contractor_phone": "512-555-1212",     # must be dropped
        ":updated_at": "2026-12-01T00:00:00.000",
    })
    assert rec["permit_id"] == "AP123"
    assert rec["issued"] == "2026-12-01"
    assert rec["address"] == "512 SABINE ST"   # uppercased for indexed LIKE
    assert rec["trade"] == "solar"
    assert rec["value_usd"] == 24500.0
    assert "contractor_name" not in rec and "contractor_phone" not in rec
    assert all("CONTRACTOR" not in str(v) for v in rec.values())


def test_normalize_seattle():
    rec = normalize_seattle({
        "permitnum": "SDI2026-001",
        "issueddate": "2026-12-02T00:00:00.000",
        "originaladdress1": "1200 Pike St",
        "originalzip": "98101",
        "permittypedesc": "Commercial Alterations",
        "description": "replace HVAC units",
        "estprojectcost": "15000",
    })
    assert rec["trade"] == "hvac"
    assert rec["value_usd"] == 15000.0
    assert rec["source_url"] is None


def test_normalize_denver():
    # Real-shape ArcGIS row: epoch-ms dates, fields wrapped by the caller,
    # CONTRACTOR_NAME present in the raw feed and dropped here (privacy).
    rec = normalize_denver({
        "PERMIT_NUM": "2024BLD00789",
        "DATE_ISSUED": 1765843200000,  # 2025-12-16
        "ADDRESS": "2545 N Williams St",
        "CLASS": "Residential Alteration",
        "VALUATION": "45000",
        "CONTRACTOR_NAME": "SOME CONTRACTOR LLC",  # must be dropped
        "NEIGHBORHOOD": "LODO",
    })
    assert rec["permit_id"] == "2024BLD00789"
    assert rec["issued"] == "2025-12-16"
    assert rec["address"] == "2545 N WILLIAMS ST"
    assert rec["zip"] is None  # layer has no postal ZIP; NEIGHBORHOOD is not one
    assert rec["value_usd"] == 45000.0
    assert "FeatureServer/316" in rec["source_url"]
    assert all("CONTRACTOR" not in str(v).upper() for v in rec.values())


def test_normalize_chicago():
    # Real-shape Socrata row: split street fields, reported_cost, permit_
    # as the human id; contact_N_* owner/contractor names dropped (privacy).
    rec = normalize_chicago({
        "permit_": "BP-2026-0012345",
        "id": "abc123internal",
        "issue_date": "2026-12-15T00:00:00.000",
        "street_number": "1234",
        "street_direction": "N",
        "street_name": "W STATE ST",
        "work_type": "Electrical Work",
        "permit_type": "Electrical",
        "work_description": "install new service",
        "reported_cost": "8500",
        "contact_1_name": "SOME OWNER LLC",      # must be dropped
        "contact_2_name": "SOME CONTRACTOR INC",  # must be dropped
    })
    assert rec["permit_id"] == "BP-2026-0012345"
    assert rec["issued"] == "2026-12-15"
    assert rec["address"] == "1234 N W STATE ST"
    assert rec["zip"] is None  # no project ZIP; contact ZIPs are the contractor's
    assert rec["trade"] == "electrical"
    assert rec["value_usd"] == 8500.0
    assert "ydr8-5enu" in rec["source_url"]
    assert all("SOME OWNER" not in str(v) and "SOME CONTRACTOR" not in str(v)
               for v in rec.values())


def test_publishable_gate():
    ok = {"issued": "2026-12-01", "address": "A ST", "permit_id": "X"}
    assert is_publishable(ok)
    assert not is_publishable({**ok, "issued": None})
    assert not is_publishable({**ok, "address": None})
    assert not is_publishable({**ok, "permit_id": None})


# ---------- ingest (fake fetch, no network) ----------

def _austin_raw(n, upd):
    return {
        "permit_number": f"AP{n}",
        "issue_date": "2026-12-01T00:00:00.000",
        "original_address1": f"{100+n} WAI ST",
        "original_zip": "78701",
        "permit_type_desc": "Building Permit",
        ":updated_at": upd,
    }


def test_ingest_first_run_stores_and_sets_watermark():
    with tempfile.TemporaryDirectory() as d:
        conn = open_db(os.path.join(d, "p.db"))
        pages = []

        def fake_fetch(conf, where, offset, limit=50000):
            pages.append(where)
            return [_austin_raw(1, "2026-12-01T05:00:00.000"),
                    _austin_raw(2, "2026-12-02T05:00:00.000")]

        total, kept = ingest_city(conn, "austin", 30, NOW, fetch=fake_fetch)
        assert (total, kept) == (2, 2)
        assert "issue_date >= " in pages[0]  # first run filters on issue date
        wm = conn.execute("SELECT last_updated_at FROM watermarks").fetchone()
        assert wm == ("2026-12-02T05:00:00.000",)

        # second run uses the watermark, is idempotent (same rows re-stored)
        total, kept = ingest_city(conn, "austin", 30, NOW, fetch=fake_fetch)
        assert "updated_at > " in pages[-1].replace(":", "")
        n = conn.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
        assert n == 2


def test_ingest_denver_arcgis_offline():
    # ArcGIS features arrive wrapped in "attributes"; watermark is the max
    # issued date; first-run where-clause uses the SQL timestamp literal.
    def _feat(n, day):
        return {"attributes": {
            "PERMIT_NUM": f"DN{n}",
            "DATE_ISSUED": int(datetime(2026, 12, day, tzinfo=timezone.utc).timestamp() * 1000),
            "ADDRESS": f"{100+n} ELYRIA ST",
            "CLASS": "Solar Installation",
            "VALUATION": 12000,
        }}

    with tempfile.TemporaryDirectory() as d:
        conn = open_db(os.path.join(d, "p.db"))
        pages = []

        def fake_arcgis(conf, where, offset, limit):
            pages.append((where, offset, limit))
            return [_feat(1, 10), _feat(2, 12)] if offset == 0 else []

        total, kept = ingest_city(conn, "denver", 30, NOW, fetch_arcgis=fake_arcgis)
        assert (total, kept) == (2, 2)
        assert "DATE_ISSUED > timestamp" in pages[0][0]
        assert pages[0][2] == 1000  # FeatureServer page size
        wm = conn.execute(
            "SELECT last_updated_at FROM watermarks WHERE city='denver'"
        ).fetchone()
        assert wm == ("2026-12-12",)
        row = conn.execute(
            "SELECT trade, zip FROM permits WHERE permit_id='DN1'"
        ).fetchone()
        assert row == ("solar", None)

        # second run: watermark minus 7-day overlap, still timestamp literal
        def fake_arcgis2(conf, where, offset, limit):
            pages.append((where, offset, limit))
            return []

        ingest_city(conn, "denver", 30, NOW, fetch_arcgis=fake_arcgis2)
        assert "DATE_ISSUED > timestamp '2026-12-05" in pages[-1][0]


def test_ingest_drops_unpublishable_rows():
    with tempfile.TemporaryDirectory() as d:
        conn = open_db(os.path.join(d, "p.db"))
        bad = _austin_raw(9, "2026-12-01T00:00:00.000")
        bad["original_address1"] = None

        def fake_fetch(conf, where, offset, limit=50000):
            return [bad]

        total, kept = ingest_city(conn, "austin", 30, NOW, fetch=fake_fetch)
        assert (total, kept) == (1, 0)


# ---------- query / export ----------

def _seed(db_path):
    conn = open_db(db_path)
    rows = [
        ("austin", "A1", "2026-12-10", "512 SABINE ST", "78701", "Solar", "solar", 24000.0, "u1"),
        ("austin", "A2", "2026-12-09", "100 WAI ST", "78701", "Roof", "roofing", 8000.0, "u2"),
        ("seattle", "S1", "2026-12-08", "1200 PIKE ST", "98101", "Pool", "pool", 30000.0, "u3"),
    ]
    conn.executemany(
        "INSERT INTO permits (city, permit_id, issued, address, zip, work_type,"
        " trade, value_usd, source_url, updated_at, ingested_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [r + ("x", "y") for r in rows],
    )
    conn.commit()
    conn.close()


def test_query_filters():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "p.db")
        _seed(p)
        assert len(query(p)) == 3
        assert len(query(p, city="austin")) == 2
        assert len(query(p, zip_code="78701")) == 2
        assert len(query(p, trade="solar")) == 1
        assert len(query(p, since="2026-12-09")) == 2
        # address prefix is case-insensitive to the caller
        assert query(p, address="512 sabine")[0][1] == "A1"


def test_export_csv():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "p.db")
        _seed(p)
        buf = io.StringIO()
        n = export_csv(p, buf, city="austin")
        assert n == 2
        rows = list(csv.reader(io.StringIO(buf.getvalue())))
        assert rows[0][0] == "city" and len(rows) == 3


def test_license_gate_registry():
    # Every registered city must carry a license note and an issue field.
    for city, conf in CITIES.items():
        assert conf["license"] and conf["attribution"] and conf["issue_field"]
        assert city in ("austin", "seattle", "denver", "chicago")  # only license-verified cities
        if city == "chicago":
            # Chicago's terms REQUIRE this disclaimer sentence verbatim on
            # anything built from the data; it must ride in attribution.
            assert "makes no claims as to the content, accuracy, timeliness" in conf["attribution"]


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failures += 1
                print(f"FAIL {name}: {e}")
    raise SystemExit(1 if failures else 0)
