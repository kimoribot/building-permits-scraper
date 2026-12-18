"""City registry with a license gate.

A city may only be added here after its data license is verified as allowing
commercial reuse. Public Domain and open licenses (CC0, Public Domain
Mark, U.S. Government Works, CC BY with attribution) pass. Share-alike or
unclear terms do not.
Every page or export built from these datasets must carry `attribution`.
"""

CITIES = {
    "austin": {
        "name": "Austin, TX",
        "endpoint": "https://data.austintexas.gov/resource/3syk-w9eu.json",
        "license": "Public Domain (U.S. Government Works)",
        "attribution": "City of Austin, Texas — data.austintexas.gov",
        "issue_field": "issue_date",
    },
    "seattle": {
        "name": "Seattle, WA",
        "endpoint": "https://data.seattle.gov/resource/76t5-zqzr.json",
        "license": "Public Domain",
        "attribution": "City of Seattle — data.seattle.gov",
        "issue_field": "issueddate",
    },
    "denver": {
        # ArcGIS FeatureServer, not Socrata: ingest pages it with
        # resultOffset and watermarks on the issued date (see ingest.py).
        # Scope: 2-9-unit residential construction permits; the layer has
        # no ZIP and no per-record permalink (rows link the layer).
        "name": "Denver, CO",
        "endpoint": (
            "https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/arcgis/rest/"
            "services/ODC_DEV_RESIDENTIALCONSTPERMIT_P/FeatureServer/316"
        ),
        "license": "CC BY 3.0",
        "attribution": (
            "City and County of Denver Open Data Catalog (CC BY 3.0) — "
            "2–9-unit residential construction permits"
        ),
        "issue_field": "DATE_ISSUED",
        "arcgis": True,
    },
    "chicago": {
        # City of Chicago Data Terms of Use (readable 2026-12-18 at
        # chicago.gov/city/en/narr/foia/data_disclaimer.html, linked from
        # the portal footer): no commercial-use restriction; derivative
        # applications permitted WITH a required disclaimer, carried
        # verbatim in `attribution` below and required on anything you
        # build from these rows.
        # Scope: all city building permits, one row per permit record.
        # No project ZIP (contact ZIPs are the contractor's — never used);
        # no per-record permalink, rows link the dataset page.
        "name": "Chicago, IL",
        "endpoint": "https://data.cityofchicago.org/resource/ydr8-5enu.json",
        "license": "City of Chicago Data Terms of Use (commercial use permitted; required disclaimer)",
        "attribution": (
            "City of Chicago \u2014 data.cityofchicago.org. "
            "This site provides applications using data that has been "
            "modified for use from its original source, "
            "www.cityofchicago.org, the official website of the City of "
            "Chicago. The City of Chicago makes no claims as to the "
            "content, accuracy, timeliness, or completeness of any of the "
            "data provided at this site. The data provided at this site "
            "is subject to change at any time. It is understood that the "
            "data provided at this site is being used at one's own risk."
        ),
        "issue_field": "issue_date",
    },
}
