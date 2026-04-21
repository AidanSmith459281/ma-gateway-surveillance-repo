"""Helpers for ClearGov-hosted or embedded transparency pages."""

from __future__ import annotations

import re
from typing import Any

import requests


def fetch_cleargov_rows(portal_url: str, *, timeout: float = 30.0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Try to extract transaction-like payloads from a ClearGov page.

    Returns `(rows, metadata)` where metadata includes whether only aggregate
    transparency content appears to be available.
    """
    url = (portal_url or "").strip()
    if not url:
        return [], {"aggregate_only": True, "reason": "empty_url"}

    try:
        r = requests.get(url, timeout=timeout)
    except requests.RequestException as e:
        return [], {"aggregate_only": True, "reason": f"request_error:{e}"}
    if r.status_code >= 400:
        return [], {"aggregate_only": True, "reason": f"http_{r.status_code}"}

    html = r.text
    html_l = html.lower()
    if "cleargov" not in html_l:
        return [], {"aggregate_only": True, "reason": "no_cleargov_signature"}

    # Some ClearGov pages expose JSON script blobs with transaction fields.
    # Keep this conservative and only extract obvious payment-like rows.
    rows: list[dict[str, Any]] = []
    for m in re.finditer(r"\{[^{}]*(vendor|payee|amount|department)[^{}]*\}", html, flags=re.I):
        snippet = m.group(0)
        rows.append({"payload_snippet": snippet[:500]})
        if len(rows) >= 200:
            break

    if rows:
        return rows, {"aggregate_only": False, "reason": "embedded_transaction_payload"}
    return [], {"aggregate_only": True, "reason": "no_transaction_payload_found"}
