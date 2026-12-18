"""Normalize raw Socrata permit rows to one common schema.

Schema (every consumer uses ONLY these fields):
  city, permit_id, issued (YYYY-MM-DD), address, zip, work_type,
  trade, value_usd (float|None), source_url, updated_at

Privacy: contractor/applicant names and phone numbers present in some raw
feeds are deliberately DROPPED here and must never reach a page or export.
"""
import re
from datetime import datetime, timezone

TRADES = ["roofing", "solar", "hvac", "pool", "electrical"]

# Ordered: first match wins. Matched against lowercased text.
# Solar precedes roofing so "rooftop PV array" buckets as solar, not roofing.
_TRADE_RULES = [
    ("solar", re.compile(r"solar|photovoltaic|\bpv\b")),
    ("roofing", re.compile(r"roof")),
    ("pool", re.compile(r"\bpool\b|\bspa\b")),
    ("hvac", re.compile(r"hvac|mechanical|heating|air.?condition|furnace")),
    ("electrical", re.compile(r"electric|wiring")),
]

# Work types that name a trade we do not track. When the work type itself is
# one of these, no other field may re-bucket it: a "Plumbing Permit" whose
# description mentions a roof drain is plumbing, not roofing.
_OFF_TRADE_WORK = re.compile(
    r"plumbing|drain|demolition|sign|fence|grading|rip.?rap|right.of.way|land.disturbance"
)


def classify_trade(*texts):
    """Bucket a permit into one of TRADES, else 'general'.

    Fields are tried in trust order (work type first, description last):
    the first field that names a trade wins. A work type that names an
    off-trade is 'general' no matter what later fields mention. Only a
    neutral work type ("Building Permit") lets a later field decide.
    """
    for text in texts:
        t = (text or "").lower()
        if not t:
            continue
        for trade, rx in _TRADE_RULES:
            if rx.search(t):
                return trade
        if _OFF_TRADE_WORK.search(t):
            return "general"
    return "general"


def _date(v):
    """Socrata ISO datetime/date -> YYYY-MM-DD or None."""
    if not v:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(v))
    return m.group(1) if m else None


def _money(v):
    try:
        f = float(str(v).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def _link(v):
    if isinstance(v, dict):
        return v.get("url")
    return v or None


def _ems(v):
    """ArcGIS epoch-milliseconds -> YYYY-MM-DD or None."""
    if not v:
        return None
    try:
        return datetime.fromtimestamp(int(v) / 1000, timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return None


def _clean(s):
    return re.sub(r"\s+", " ", str(s)).strip() if s else None


def _addr(s):
    # Addresses are stored uppercase so queries can use a case-sensitive
    # LIKE, which a (city, address) index can serve; case-insensitive LIKE
    # cannot and falls back to a full scan.
    s = _clean(s)
    return s.upper() if s else None


def normalize_austin(row):
    return {
        "city": "austin",
        "permit_id": row.get("permit_number"),
        "issued": _date(row.get("issue_date") or row.get("applieddate")),
        "address": _addr(row.get("original_address1") or row.get("permit_location")),
        "zip": _clean(row.get("original_zip")),
        "work_type": _clean(row.get("permit_type_desc") or row.get("permit_class")),
        "trade": classify_trade(
            row.get("permit_type_desc"), row.get("work_class"),
            row.get("contractor_trade"), row.get("description"),
        ),
        "value_usd": _money(row.get("total_job_valuation")),
        "source_url": _link(row.get("link")),
        "updated_at": row.get(":updated_at") or row.get("statusdate"),
    }


def normalize_seattle(row):
    return {
        "city": "seattle",
        "permit_id": row.get("permitnum"),
        "issued": _date(row.get("issueddate") or row.get("applieddate")),
        "address": _addr(row.get("originaladdress1")),
        "zip": _clean(row.get("originalzip")),
        "work_type": _clean(row.get("permittypedesc") or row.get("permittypemapped")),
        "trade": classify_trade(
            row.get("permittypedesc"), row.get("permittypemapped"),
            row.get("description"),
        ),
        "value_usd": _money(row.get("estprojectcost")),
        "source_url": _link(row.get("link")),
        "updated_at": row.get(":updated_at") or row.get("issueddate"),
    }


def normalize_denver(row):
    """Denver ArcGIS row. CONTRACTOR_NAME is dropped here (privacy rule).

    Scope: 2-9-unit residential construction permits. The layer has no ZIP
    (NEIGHBORHOOD is not a postal ZIP) and no per-record permalink, so rows
    link the layer endpoint itself — that IS the city's public endpoint.
    """
    issued = _ems(row.get("DATE_ISSUED"))
    return {
        "city": "denver",
        "permit_id": _clean(row.get("PERMIT_NUM")),
        "issued": issued,
        "address": _addr(row.get("ADDRESS")),
        "zip": None,
        "work_type": _clean(row.get("CLASS")),
        "trade": classify_trade(row.get("CLASS"), row.get("PERMIT_NUM")),
        "value_usd": _money(row.get("VALUATION")),
        "source_url": (
            "https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/arcgis/rest/"
            "services/ODC_DEV_RESIDENTIALCONSTPERMIT_P/FeatureServer/316"
        ),
        "updated_at": f"{issued}T00:00:00" if issued else None,
    }


CHICAGO_SOURCE = "https://data.cityofchicago.org/Buildings/Building-Permits/ydr8-5enu"


def normalize_chicago(row):
    """Chicago Socrata row (ydr8-5enu). Owner/contractor contact_N_* names
    are dropped here (privacy rule).

    Scope: no project ZIP in the source (contact ZIPs are the contractor's
    \u2014 never used), so zip stays None. No per-record permalink; every row
    links the dataset page (that IS the city's public record search).
    permit_id prefers the human permit number (permit_); falls back to the
    internal id.
    """
    parts = [row.get("street_number"), row.get("street_direction"), row.get("street_name")]
    street = " ".join(p for p in parts if p)
    issued = _date(row.get("issue_date"))
    return {
        "city": "chicago",
        "permit_id": _clean(row.get("permit_") or row.get("id")),
        "issued": issued,
        "address": _addr(street),
        "zip": None,
        "work_type": _clean(row.get("work_type") or row.get("permit_type")),
        "trade": classify_trade(row.get("work_type"), row.get("permit_type"),
                                row.get("work_description")),
        "value_usd": _money(row.get("reported_cost")),
        "source_url": CHICAGO_SOURCE,
        "updated_at": row.get(":updated_at") or row.get("issue_date"),
    }


NORMALIZERS = {"austin": normalize_austin, "seattle": normalize_seattle,
               "denver": normalize_denver, "chicago": normalize_chicago}


def is_publishable(rec):
    """A row is stored only if it has the minimum honest fields."""
    return bool(rec.get("issued") and rec.get("address") and rec.get("permit_id"))
