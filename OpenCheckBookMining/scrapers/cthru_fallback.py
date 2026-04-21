"""CTHRU fallback fetcher for MA gateway cities without city-level checkbooks."""

from __future__ import annotations

from typing import Any

from .checkbook_discovery import discover_cthru, fetch_cthru_rows


def fetch_cthru_fallback_rows(city_name: str, *, state_abbr: str = "MA", max_rows: int = 5000) -> list[dict[str, Any]]:
    """Fetch best-available CTHRU records for a city.

    These rows represent state-to-city spending visibility (not city-to-vendor).
    """
    city = (city_name or "").strip()
    if not city:
        return []

    hits = discover_cthru(city, restrict_to_state=state_abbr)
    rows: list[dict[str, Any]] = []
    municipality = city.upper()
    for ds in hits[:1]:
        ds_id = str(ds.get("dataset_id") or "").strip()
        if not ds_id:
            continue
        batch = fetch_cthru_rows(
            ds_id,
            municipality,
            surveillance=False,
            max_rows=max_rows,
        )
        for row in batch:
            out = dict(row)
            out["_source_domain"] = "cthru.data.socrata.com"
            out["_source_dataset_id"] = ds_id
            out["specificity"] = "state_to_city"
            rows.append(out)
    return rows
