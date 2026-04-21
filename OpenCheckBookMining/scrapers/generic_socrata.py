"""Discovery and fetch for Socrata contract-like datasets."""

from __future__ import annotations

import os
from typing import Any

import requests

CATALOG_URL = "https://api.us.socrata.com/api/catalog/v1"
SURVEILLANCE_QUERY = (
    "surveillance OR facial recognition OR license plate OR predictive policing OR "
    "shotspotter OR fusion center OR body worn camera OR social media monitoring"
)


def discover_socrata_datasets(domain: str, keywords: list[str], limit: int = 25) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for kw in keywords:
        params = {"domains": domain, "q": kw, "only": "dataset", "limit": limit}
        try:
            resp = requests.get(CATALOG_URL, params=params, timeout=30)
        except requests.RequestException:
            continue
        if not resp.ok:
            continue
        try:
            data = resp.json()
        except ValueError:
            continue
        for r in data.get("results", []):
            resource = r.get("resource", {})
            ds_id = resource.get("id")
            name = resource.get("name") or ""
            if not ds_id:
                continue
            out.append({"domain": domain, "dataset_id": ds_id, "name": name, "keyword": kw})
    dedup: dict[str, dict[str, Any]] = {}
    for item in out:
        dedup[item["dataset_id"]] = item
    return list(dedup.values())


def fetch_socrata_rows(
    domain: str,
    dataset_id: str,
    *,
    max_rows: int = 5000,
    page_size: int = 1000,
    use_surveillance_q: bool = True,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    token = os.environ.get("SOCRATA_APP_TOKEN")
    headers = {"X-App-Token": token} if token else {}
    while len(rows) < max_rows:
        params: dict[str, Any] = {
            "$limit": min(page_size, max_rows - len(rows)),
            "$offset": offset,
        }
        if use_surveillance_q:
            params["$q"] = SURVEILLANCE_QUERY
        url = f"https://{domain}/resource/{dataset_id}.json"
        resp = requests.get(url, params=params, headers=headers, timeout=60)
        if resp.status_code >= 400:
            break
        batch = resp.json()
        if not isinstance(batch, list) or not batch:
            break
        rows.extend(batch)
        offset += len(batch)
        if len(batch) < params["$limit"]:
            break
    return rows
