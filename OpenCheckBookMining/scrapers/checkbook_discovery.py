"""Federated Socrata catalog + MA CTHRU discovery and fetch for vendor/checkbook datasets."""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

import requests

from .generic_socrata import CATALOG_URL, SURVEILLANCE_QUERY

CTHRU_DOMAIN = "cthru.data.socrata.com"

CHECKBOOK_KEYWORDS: tuple[str, ...] = (
    "contracts",
    "vendor payments",
    "check register",
    "expenditures",
    "accounts payable",
    "payments",
)

# Federated catalog can match homonyms (e.g. Everett WA). When restricting to MA, drop these domains.
_NON_MA_DOMAIN_MARKERS: tuple[str, ...] = (
    "everettwa.gov",
    ".wa.gov",
    "howardcountymd",
    "maryland.gov",
    "opendata.maryland",
    ".md.gov",
    "data.ny.gov",
    "orcities.org",
    "oregon.gov",
    ".or.gov",
    "data.cityofchicago.org",
    "chicago.org",
    "seattle.gov",
    "data.lacity.org",
    "data.texas.gov",
)


def _metadata_region_strings(result: dict[str, Any]) -> list[str]:
    md = result.get("metadata")
    if not isinstance(md, dict):
        return []
    reg = md.get("regions") or md.get("region")
    if reg is None:
        return []
    if isinstance(reg, str):
        return [reg]
    if isinstance(reg, list):
        return [str(x) for x in reg]
    return []


def _domain_suggests_non_ma(domain: str) -> bool:
    d = domain.lower()
    return any(m in d for m in _NON_MA_DOMAIN_MARKERS)


def _domain_suggests_ma(domain: str) -> bool:
    """Heuristic: host is clearly Massachusetts-related (not substring false positives like maryland)."""
    d = domain.lower()
    if d.endswith("ma.gov"):
        return True
    if "mass.gov" in d or ".mass.gov" in d:
        return True
    if CTHRU_DOMAIN in d:
        return True
    for hint in (
        "springfield-ma",
        "worcesterma",
        "quincyma",
        "lowellma",
        "somervillema",
        "cambridgema",
        "cityofboston",
        "data.boston.gov",
        "boston.gov",
        "newbedfordma",
        "fallriverma",
        "lawrencema",
        "lynnma",
        "chelseama",
        "holyokema",
        "chicopeema",
        "pittsfieldma",
        "tauntonma",
        "westfieldma",
        "haverhillma",
        "fitchburgma",
        "leominsterma",
        "maldenma",
        "reverema",
        "salemma",
        "methuenma",
        "peabodyma",
        "attleboroma",
        "brocktonma",
        "barnstablema",
        "everettma",
    ):
        if hint in d:
            return True
    return False


def _catalog_row_allows_ma_restricted(result: dict[str, Any]) -> bool:
    """True if a federated catalog hit is plausibly Massachusetts (not Everett WA, Howard County MD, etc.)."""
    domain = _result_domain(result)
    if not domain:
        return False
    if _domain_suggests_non_ma(domain):
        return False
    if _domain_suggests_ma(domain):
        return True
    for r in _metadata_region_strings(result):
        if "massachusetts" in r.lower():
            return True
    return False


def _city_domain_token(city: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (city or "").lower())


def _catalog_row_relevant_to_gateway_city(result: dict[str, Any], city: str) -> bool:
    """
    For MA-scoped *federated* search, require the dataset to reference this city (or be CTHRU statewide),
    so we do not treat Framingham's portal as Worcester's or a statewide education portal as Everett's.
    """
    city = (city or "").strip()
    if not city:
        return True
    dom = _result_domain(result).lower()
    if CTHRU_DOMAIN in dom:
        return True
    token = _city_domain_token(city)
    if len(token) >= 4 and token in dom.replace("-", ""):
        return True
    resource = result.get("resource") or {}
    if not isinstance(resource, dict):
        return False
    blob = ((resource.get("name") or "") + " " + (resource.get("description") or "")).lower()
    if city.lower() in blob:
        return True
    return False


# Order matters: CTHRU comptroller datasets often have both `department` (agency) and `city`
# (vendor / payee location). Prefer geographic columns before `department`.
MUNI_COLUMN_CANDIDATES: tuple[str, ...] = (
    "muni",
    "municipality",
    "muni_name",
    "city",
    "muniname",
    "city_name",
    "department",
)


def _catalog_get(params: dict[str, Any]) -> dict[str, Any] | None:
    try:
        resp = requests.get(CATALOG_URL, params=params, timeout=30)
    except requests.RequestException:
        return None
    if not resp.ok:
        return None
    try:
        return resp.json()
    except ValueError:
        return None


def _result_domain(r: dict[str, Any]) -> str:
    metadata = r.get("metadata") or {}
    if isinstance(metadata, dict) and metadata.get("domain"):
        return str(metadata["domain"]).strip()
    resource = r.get("resource") or {}
    if isinstance(resource, dict) and resource.get("domain"):
        return str(resource["domain"]).strip()
    link = (
        r.get("link")
        or (resource.get("link") if isinstance(resource, dict) else "")
        or (resource.get("permalink") if isinstance(resource, dict) else "")
        or ""
    )
    if link:
        netloc = urlparse(str(link)).netloc
        if netloc:
            return netloc
    return ""


def _item_from_catalog_result(r: dict[str, Any], *, match_kind: str) -> dict[str, Any] | None:
    if not isinstance(r, dict):
        return None
    resource = r.get("resource") or {}
    if not isinstance(resource, dict):
        return None
    ds_id = resource.get("id")
    if not ds_id:
        return None
    name = resource.get("name") or ""
    domain = _result_domain(r)
    if not domain:
        return None
    return {
        "domain": domain,
        "dataset_id": ds_id,
        "name": name,
        "match_kind": match_kind,
    }


def _parse_catalog_results(data: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not data:
        return []
    out: list[dict[str, Any]] = []
    for r in data.get("results", []):
        item = _item_from_catalog_result(r, match_kind="federated")
        if item:
            out.append(item)
    return out


def probe_socrata_domain_alive(domain: str) -> bool:
    """True if the Socrata catalog returns at least one dataset for this host."""
    domain = (domain or "").strip()
    if not domain:
        return False
    data = _catalog_get({"domains": domain, "only": "dataset", "limit": 1})
    if not data:
        return False
    return len(data.get("results", [])) > 0


def discover_federated(
    city: str,
    keywords: list[str] | None = None,
    *,
    limit: int = 10,
    restrict_to_state: str | None = None,
) -> list[dict[str, Any]]:
    """
    Search the federated Socrata catalog (no domains filter) for city + checkbook keywords.

    When ``restrict_to_state`` is ``\"MA\"``, the query includes \"Massachusetts\" and catalog
    rows must pass MA geography heuristics (avoids Everett WA, Howard County MD, etc.).
    """
    city = (city or "").strip()
    if not city:
        return []
    kws = keywords if keywords is not None else list(CHECKBOOK_KEYWORDS)
    dedup: dict[str, dict[str, Any]] = {}
    restrict_ma = (restrict_to_state or "").strip().upper() == "MA"
    for kw in kws:
        q = f"{city} Massachusetts {kw}" if restrict_ma else f"{city} {kw}"
        data = _catalog_get({"q": q, "only": "dataset", "limit": limit})
        if not data:
            continue
        for r in data.get("results", []):
            if not isinstance(r, dict):
                continue
            if restrict_ma and not _catalog_row_allows_ma_restricted(r):
                continue
            if restrict_ma and not _catalog_row_relevant_to_gateway_city(r, city):
                continue
            # CTHRU is fetched via discover_cthru + fetch_cthru_rows (municipality filter).
            if restrict_ma and CTHRU_DOMAIN in _result_domain(r).lower():
                continue
            item = _item_from_catalog_result(r, match_kind="federated")
            if not item:
                continue
            item["keyword"] = kw
            item["match_kind"] = "federated"
            dedup[str(item["dataset_id"])] = item
    return list(dedup.values())


def discover_cthru(
    city: str,
    keywords: list[str] | None = None,
    *,
    limit: int = 10,
    restrict_to_state: str | None = None,
) -> list[dict[str, Any]]:
    """Search CTHRU Socrata host for datasets matching city + checkbook keywords."""
    city = (city or "").strip()
    if not city:
        return []
    kws = keywords if keywords is not None else list(CHECKBOOK_KEYWORDS)
    dedup: dict[str, dict[str, Any]] = {}
    restrict_ma = (restrict_to_state or "").strip().upper() == "MA"
    for kw in kws:
        q = f"{city} Massachusetts {kw}" if restrict_ma else f"{city} {kw}"
        data = _catalog_get(
            {"domains": CTHRU_DOMAIN, "q": q, "only": "dataset", "limit": limit}
        )
        if not data:
            continue
        for r in data.get("results", []):
            if not isinstance(r, dict):
                continue
            if restrict_ma and not _catalog_row_allows_ma_restricted(r):
                continue
            item = _item_from_catalog_result(r, match_kind="cthru")
            if not item:
                continue
            item["domain"] = CTHRU_DOMAIN
            item["keyword"] = kw
            item["match_kind"] = "cthru"
            dedup[str(item["dataset_id"])] = item
    return list(dedup.values())


def _detect_muni_column(sample_row: dict[str, Any]) -> str | None:
    if not sample_row:
        return None
    keys_lower: dict[str, str] = {str(k).lower(): str(k) for k in sample_row.keys()}
    for cand in MUNI_COLUMN_CANDIDATES:
        if cand in keys_lower:
            return keys_lower[cand]
    return None


def _soql_identifier(col: str) -> str:
    c = col.strip()
    if c.replace("_", "").isalnum():
        return c
    return f"`{c}`"


def _escape_soql_string(s: str) -> str:
    return s.replace("'", "''")


def fetch_cthru_rows(
    dataset_id: str,
    municipality: str,
    *,
    surveillance: bool = False,
    max_rows: int = 5000,
    page_size: int = 1000,
) -> list[dict[str, Any]]:
    """
    Fetch rows from a CTHRU dataset filtered to municipality (uppercase match).
    When surveillance=True, applies the same full-text $q as generic_socrata.fetch_socrata_rows.
    """
    dataset_id = (dataset_id or "").strip()
    municipality = (municipality or "").strip().upper()
    if not dataset_id or not municipality:
        return []

    token = os.environ.get("SOCRATA_APP_TOKEN")
    headers = {"X-App-Token": token} if token else {}
    base_url = f"https://{CTHRU_DOMAIN}/resource/{dataset_id}.json"

    # Sample row for column detection
    try:
        resp = requests.get(
            base_url,
            params={"$limit": 1},
            headers=headers,
            timeout=60,
        )
    except requests.RequestException:
        return []
    if resp.status_code >= 400:
        return []
    try:
        sample_batch = resp.json()
    except ValueError:
        return []
    if not isinstance(sample_batch, list) or not sample_batch:
        return []
    sample = sample_batch[0]
    if not isinstance(sample, dict):
        return []

    muni_col = _detect_muni_column(sample)
    if not muni_col:
        return []

    ident = _soql_identifier(muni_col)
    muni_esc = _escape_soql_string(municipality)
    where_clause = f"upper({ident})='{muni_esc}'"

    rows: list[dict[str, Any]] = []
    offset = 0
    while len(rows) < max_rows:
        params: dict[str, Any] = {
            "$limit": min(page_size, max_rows - len(rows)),
            "$offset": offset,
            "$where": where_clause,
        }
        if surveillance:
            params["$q"] = SURVEILLANCE_QUERY
        try:
            r2 = requests.get(base_url, params=params, headers=headers, timeout=60)
        except requests.RequestException:
            break
        if r2.status_code >= 400:
            break
        try:
            batch = r2.json()
        except ValueError:
            break
        if not isinstance(batch, list) or not batch:
            break
        rows.extend(batch)
        offset += len(batch)
        if len(batch) < params["$limit"]:
            break
    return rows


def pick_best_federated_hit(
    hits: list[dict[str, Any]],
    *,
    city: str | None = None,
) -> dict[str, Any] | None:
    """Prefer datasets whose name suggests vendor/spend data; boost when the city name appears in the title."""
    if not hits:
        return None
    priority = ("checkbook", "vendor", "payment", "expenditure", "contract", "purchase", "spend")
    city_norm = (city or "").strip().lower()
    best = hits[0]
    best_score = -1
    for h in hits:
        name = (h.get("name") or "").lower()
        score = sum(1 for p in priority if p in name)
        if city_norm and city_norm in name:
            score += 5
        if score > best_score:
            best_score = score
            best = h
    return best
