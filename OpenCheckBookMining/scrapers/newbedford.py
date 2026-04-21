"""New Bedford open checkbook scraper."""

from __future__ import annotations

from io import StringIO
from typing import Any

import pandas as pd
import requests

NEW_BEDFORD_OPENCHECKBOOK_URL = "https://www.newbedford-ma.gov/auditors-office/opencheckbook/"


def fetch_newbedford_checkbook_rows(url: str = NEW_BEDFORD_OPENCHECKBOOK_URL) -> list[dict[str, Any]]:
    """Fetch table-like data from New Bedford's open checkbook page."""
    try:
        r = requests.get(url, timeout=30)
    except requests.RequestException:
        return []
    if r.status_code >= 400:
        return []
    try:
        tables = pd.read_html(StringIO(r.text))
    except ValueError:
        return []

    rows: list[dict[str, Any]] = []
    for t in tables:
        recs = t.to_dict(orient="records")
        for rec in recs:
            rec["_source_url"] = url
        rows.extend(recs)
    return rows
