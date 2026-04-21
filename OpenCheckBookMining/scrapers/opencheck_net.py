"""Fetchers for OpenCheck.net portals (Chicopee, Leominster, etc.)."""

from __future__ import annotations

from io import StringIO
from typing import Any

import pandas as pd
import requests
from bs4 import BeautifulSoup


def _read_csv_from_url(url: str, timeout: float = 30.0) -> list[dict[str, Any]]:
    try:
        r = requests.get(url, timeout=timeout)
    except requests.RequestException:
        return []
    if r.status_code >= 400:
        return []
    text = r.text
    try:
        df = pd.read_csv(StringIO(text))
    except Exception:
        return []
    return df.to_dict(orient="records")


def fetch_opencheck_rows(portal_url: str, *, timeout: float = 30.0) -> list[dict[str, Any]]:
    """Attempt to fetch transaction rows from an OpenCheck portal.

    Strategy:
    1) Try common CSV export endpoints.
    2) Parse homepage for links that look like export/download endpoints.
    3) Fall back to first HTML table.
    """
    base = (portal_url or "").strip().rstrip("/")
    if not base:
        return []

    candidates = [
        f"{base}/exportdata?format=csv",
        f"{base}/exportdata?type=csv",
        f"{base}/export?format=csv",
        f"{base}/download?format=csv",
    ]

    for u in candidates:
        rows = _read_csv_from_url(u, timeout=timeout)
        if rows:
            for row in rows:
                row["_source_url"] = u
            return rows

    try:
        r = requests.get(base + "/", timeout=timeout)
    except requests.RequestException:
        return []
    if r.status_code >= 400:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        low = href.lower()
        if "csv" not in low and "export" not in low and "download" not in low:
            continue
        if href.startswith("http://") or href.startswith("https://"):
            u = href
        elif href.startswith("/"):
            u = base + href
        else:
            u = base + "/" + href
        rows = _read_csv_from_url(u, timeout=timeout)
        if rows:
            for row in rows:
                row["_source_url"] = u
            return rows

    try:
        tables = pd.read_html(StringIO(r.text))
    except ValueError:
        return []
    if not tables:
        return []
    out = tables[0].to_dict(orient="records")
    for row in out:
        row["_source_url"] = base + "/"
    return out
