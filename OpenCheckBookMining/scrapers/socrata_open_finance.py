"""Socrata/Open Finance helpers for MA gateway checkbook pulls."""

from __future__ import annotations

from typing import Any

from .checkbook_discovery import discover_federated, pick_best_federated_hit
from .generic_socrata import discover_socrata_datasets, fetch_socrata_rows

CHECKBOOK_DISCOVERY_KEYWORDS: list[str] = [
    "open checkbook",
    "checkbook",
    "vendor payment",
    "expenditure",
    "accounts payable",
]


def fetch_socrata_open_finance_rows(
    domain: str,
    *,
    dataset_ids: list[str] | None = None,
    max_rows_per_dataset: int = 5000,
    max_datasets: int = 8,
    federated_fallback_city: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch rows from a Socrata/Open Finance host.

    If dataset_ids are not provided, discover likely checkbook datasets first.
    """
    host = (domain or "").strip()
    if not host and not federated_fallback_city:
        return []

    ids: list[str] = []
    hosts: list[str] = []

    if dataset_ids:
        ids = [x.strip() for x in dataset_ids if x and x.strip()]
        hosts = [host] * len(ids)
    elif host:
        discovered = discover_socrata_datasets(host, CHECKBOOK_DISCOVERY_KEYWORDS, limit=25)
        ids = [str(d.get("dataset_id", "")).strip() for d in discovered if str(d.get("dataset_id", "")).strip()]
        ids = ids[: max(1, int(max_datasets))]
        hosts = [host] * len(ids)

    if not ids and federated_fallback_city:
        hits = discover_federated(federated_fallback_city, restrict_to_state="MA")
        best = pick_best_federated_hit(hits, city=federated_fallback_city)
        if best and best.get("domain") and best.get("dataset_id"):
            ids = [str(best["dataset_id"])]
            hosts = [str(best["domain"])]

    if not ids:
        return []

    max_ds = max(1, int(max_datasets))
    ids = ids[:max_ds]
    if len(hosts) != len(ids):
        hosts = [host] * len(ids)
    hosts = hosts[: len(ids)]

    dedup: dict[str, dict[str, Any]] = {}
    for ds_id, h in zip(ids, hosts):
        rows = fetch_socrata_rows(
            h,
            ds_id,
            max_rows=max_rows_per_dataset,
            use_surveillance_q=False,
        )
        for row in rows:
            key = f"{ds_id}:{hash(str(sorted(row.items())))}"
            out = dict(row)
            out["_source_domain"] = h
            out["_source_dataset_id"] = ds_id
            dedup[key] = out

    return list(dedup.values())
