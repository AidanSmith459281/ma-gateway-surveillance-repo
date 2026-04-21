"""Heuristic normalization for discovery-based datasets."""

from __future__ import annotations

import re
from typing import Any


def _text(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _parse_amount(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(str(val).replace(",", "").replace("$", ""))
    except ValueError:
        return None


FIELD_PATTERNS: dict[str, tuple[str, ...]] = {
    "vendor_name": ("vendor", "payee", "supplier", "contractor", "company"),
    "amount": ("amount", "award", "cost", "total", "payment", "value", "dollar"),
    "description": ("description", "purpose", "scope", "title", "summary", "service"),
    "agency": ("agency", "department", "dept", "bureau", "office"),
    "start_date": ("start", "begin", "award_date", "effective"),
    "end_date": ("end", "expire", "expiration", "term_end", "close"),
    "industry_code": ("naics", "industry", "commodity", "category", "type"),
    "contract_id": ("contract", "po", "purchase_order", "award_id", "document", "id"),
}


def _detect_column(columns: list[str], field: str) -> str:
    pats = FIELD_PATTERNS[field]
    for col in columns:
        low = col.lower()
        if any(re.search(rf"\b{re.escape(p)}\b", low) for p in pats):
            return col
    return ""


def normalize_generic_row(
    row: dict[str, Any],
    *,
    city: str,
    dataset_id: str,
    source: str,
) -> dict[str, Any]:
    columns = list(row.keys())
    mapped = {field: _detect_column(columns, field) for field in FIELD_PATTERNS}

    contract_id = _text(row.get(mapped["contract_id"]))
    if not contract_id:
        contract_id = f"{dataset_id}:{abs(hash(str(sorted(row.items())))) % 10_000_000}"

    return {
        "vendor_name": _text(row.get(mapped["vendor_name"])),
        "city": city,
        "contract_id": contract_id,
        "description": _text(row.get(mapped["description"])),
        "amount": _parse_amount(row.get(mapped["amount"])),
        "start_date": _text(row.get(mapped["start_date"])),
        "end_date": _text(row.get(mapped["end_date"])),
        "industry_code": _text(row.get(mapped["industry_code"])),
        "agency": _text(row.get(mapped["agency"])),
        "source_type": source,
        "source_dataset_id": dataset_id,
    }


def unmapped_fields(row: dict[str, Any]) -> dict[str, str]:
    columns = list(row.keys())
    mapped = {}
    for field in FIELD_PATTERNS:
        mapped[field] = _detect_column(columns, field)
    return mapped
