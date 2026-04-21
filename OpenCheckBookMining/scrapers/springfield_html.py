"""Springfield MA open checkbook HTML table fetcher."""

from __future__ import annotations

from io import StringIO
from typing import Any

import pandas as pd
import requests

SPRINGFIELD_OTPS_URL = "https://www.springfield-ma.gov/finance/checkbook"
SPRINGFIELD_PAYROLL_URL = "https://www.springfield-ma.gov/finance/checkbook-payroll"


def _tables_from_url(url: str, timeout: float = 30.0) -> list[pd.DataFrame]:
    try:
        r = requests.get(url, timeout=timeout)
    except requests.RequestException:
        return []
    if r.status_code >= 400:
        return []
    try:
        return pd.read_html(StringIO(r.text))
    except ValueError:
        return []


def fetch_springfield_checkbook_rows(timeout: float = 30.0) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for kind, url in (
        ("otps", SPRINGFIELD_OTPS_URL),
        ("payroll", SPRINGFIELD_PAYROLL_URL),
    ):
        for t in _tables_from_url(url, timeout=timeout):
            recs = t.to_dict(orient="records")
            for rec in recs:
                rec["_source_kind"] = kind
                rec["_source_url"] = url
            rows.extend(recs)
    return rows
