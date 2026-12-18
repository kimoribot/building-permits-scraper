"""City registry with a license gate.

A city may only be added here after its data license is verified as allowing
commercial reuse. Public Domain and open licenses (CC0, Public Domain
Mark, U.S. Government Works) pass. Share-alike or unclear terms do not.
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
}
