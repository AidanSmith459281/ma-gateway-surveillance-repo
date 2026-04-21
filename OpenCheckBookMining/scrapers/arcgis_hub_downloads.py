"""Download tabular data from ArcGIS Hub dataset pages (Informing Worcester, etc.)."""

from __future__ import annotations

import json
import re
from io import StringIO
from typing import Any

import pandas as pd
import requests

_ITEM_ID_RE = re.compile(
    r"/(?:sharing/rest/)?content/items/([a-f0-9]{32})(?:_\d+)?",
    re.IGNORECASE,
)


def _looks_like_html(body: str) -> bool:
    t = (body or "").lstrip()
    return t.startswith("<!DOCTYPE") or t.startswith("<html")


def _hub_origin_and_slug_from_url(url: str) -> tuple[str, str] | None:
    from urllib.parse import urlparse

    p = urlparse((url or "").strip())
    if not p.scheme or not p.netloc:
        return None
    origin = f"{p.scheme}://{p.netloc}"
    parts = [x for x in p.path.strip("/").split("/") if x]
    if "datasets" not in parts:
        return None
    i = parts.index("datasets")
    if i + 1 >= len(parts):
        return None
    return origin, parts[i + 1]


def _fetch_item_json(item_id: str, timeout: float) -> dict[str, Any] | None:
    url = f"https://www.arcgis.com/sharing/rest/content/items/{item_id}?f=json"
    try:
        r = requests.get(url, timeout=timeout)
    except requests.RequestException:
        return None
    if r.status_code >= 400 or not r.text.strip():
        return None
    try:
        data = r.json()
    except json.JSONDecodeError:
        return None
    if data.get("error"):
        return None
    return data


def _feature_service_layer_ids(service_root: str, timeout: float) -> list[int]:
    """Return layer/table ids to query (prefer layers, then tables)."""
    root = service_root.rstrip("/")
    try:
        r = requests.get(f"{root}?f=json", timeout=timeout)
    except requests.RequestException:
        return []
    if r.status_code >= 400:
        return []
    try:
        meta = r.json()
    except json.JSONDecodeError:
        return []
    out: list[int] = []
    for layer in meta.get("layers") or []:
        if "id" in layer:
            out.append(int(layer["id"]))
    if out:
        return out
    for table in meta.get("tables") or []:
        if "id" in table:
            out.append(int(table["id"]))
    return out


def _fetch_feature_query_page(
    query_url: str,
    *,
    timeout: float,
    offset: int,
    page_size: int,
) -> tuple[list[dict[str, Any]], bool]:
    params = {
        "where": "1=1",
        "outFields": "*",
        "returnGeometry": "false",
        "f": "json",
        "resultRecordCount": page_size,
        "resultOffset": offset,
    }
    try:
        r = requests.get(query_url, params=params, timeout=timeout)
    except requests.RequestException:
        return [], False
    if r.status_code >= 400:
        return [], False
    try:
        data = r.json()
    except json.JSONDecodeError:
        return [], False
    feats = data.get("features") or []
    rows: list[dict[str, Any]] = []
    for feat in feats:
        attrs = feat.get("attributes")
        if isinstance(attrs, dict):
            rows.append(dict(attrs))
    exceeded = bool(data.get("exceededTransferLimit"))
    return rows, exceeded


def _fetch_rows_via_feature_service(
    service_url: str,
    *,
    timeout: float,
    max_rows: int | None,
    annotate: dict[str, str],
) -> list[dict[str, Any]]:
    root = service_url.rstrip("/")
    layer_ids = _feature_service_layer_ids(root, timeout)
    if not layer_ids:
        layer_ids = [0]
    layer_id = layer_ids[0]
    query_url = f"{root}/{layer_id}/query"

    page_size = 1000
    offset = 0
    all_rows: list[dict[str, Any]] = []
    while True:
        chunk, _exceeded = _fetch_feature_query_page(
            query_url, timeout=timeout, offset=offset, page_size=page_size
        )
        if not chunk:
            break
        for row in chunk:
            row.update(annotate)
            all_rows.append(row)
            if max_rows is not None and len(all_rows) >= int(max_rows):
                return all_rows[: int(max_rows)]
        if len(chunk) < page_size:
            break
        offset += len(chunk)
    return all_rows


def _rows_from_hub_dataset_page(
    origin: str,
    slug: str,
    *,
    timeout: float,
    max_rows: int | None,
) -> list[dict[str, Any]]:
    about = f"{origin.rstrip('/')}/datasets/{slug}/about"
    try:
        r = requests.get(about, timeout=timeout)
    except requests.RequestException:
        return []
    if r.status_code >= 400 or not r.text:
        return []

    ids: list[str] = []
    for m in _ITEM_ID_RE.finditer(r.text):
        h = m.group(1).lower()
        if h not in ids:
            ids.append(h)

    base = origin.replace("https://", "").replace("http://", "").split("/")[0]
    dl_url = f"{origin.rstrip('/')}/datasets/{slug}/downloads"

    for item_id in ids:
        item = _fetch_item_json(item_id, timeout)
        if not item:
            continue
        svc = (item.get("url") or "").strip().rstrip("/")
        if not svc or "FeatureServer" not in svc and "MapServer" not in svc:
            continue
        annotate = {
            "_source_domain": base,
            "_source_dataset_slug": slug,
            "_source_dataset_id": item_id,
            "_source_url": dl_url,
        }
        return _fetch_rows_via_feature_service(
            svc, timeout=timeout, max_rows=max_rows, annotate=annotate
        )
    return []


def fetch_arcgis_hub_csv_rows(
    origin: str,
    slug: str,
    *,
    timeout: float = 45.0,
    max_rows: int | None = None,
    dataset_page_url: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch rows: try Hub CSV export; if the endpoint returns HTML, query the hosted Feature Service."""
    base = (origin or "").strip().rstrip("/")
    s = (slug or "").strip().strip("/")
    if not base or not s:
        return []

    url = f"{base}/datasets/{s}/downloads"
    r: requests.Response | None = None
    body = ""
    try:
        r = requests.get(url, params={"format": "csv"}, timeout=timeout)
        body = r.text
    except requests.RequestException:
        r = None
        body = ""

    if (
        r is not None
        and r.status_code < 400
        and body.strip()
        and not _looks_like_html(body)
    ):
        try:
            df = pd.read_csv(StringIO(body))
        except Exception:
            df = None
        if df is not None and not df.empty:
            if max_rows is not None:
                df = df.head(int(max_rows))
            rows = df.to_dict(orient="records")
            dom = base.replace("https://", "").replace("http://", "")
            for row in rows:
                row["_source_domain"] = dom
                row["_source_dataset_slug"] = s
                row["_source_dataset_id"] = s
                row["_source_url"] = url
            return rows

    # SPA hubs often serve HTML for ?format=csv — resolve ArcGIS item from /about and use REST query.
    page = dataset_page_url or f"{base}/datasets/{s}/about"
    parsed = _hub_origin_and_slug_from_url(page)
    if parsed:
        o2, slug2 = parsed
        return _rows_from_hub_dataset_page(o2, slug2, timeout=timeout, max_rows=max_rows)
    return _rows_from_hub_dataset_page(base, s, timeout=timeout, max_rows=max_rows)
