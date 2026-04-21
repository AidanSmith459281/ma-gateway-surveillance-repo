"""Keyword / NAICS classification: Gates A–B and Pass C (exclusions)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

# --- Gate A: technology relevance ---
TECH_PHRASES = [
    "software",
    "saas",
    "software as a service",
    "platform",
    "cloud",
    "database",
    "analytics",
    "data warehouse",
    "business intelligence",
    "api ",
    " api",
    "integration",
    "it services",
    "i.t. services",
    "information technology",
    "systems integration",
    "system implementation",
    "digital services",
    "technology consulting",
    "gis",
    "geographic information",
    "open source",
    "web application",
    "mobile application",
    "enterprise resource planning",
    "erp",
    "cybersecurity",
    "computer",
    "server",
    "network infrastructure",
    "telecommunications services",
    "hosted service",
    "subscription software",
    "license software",
    "sql",
    "etl",
    # Data-oriented / modernization (broader recall)
    "data management",
    "data processing",
    "data migration",
    "data governance",
    "data center",
    "modernization",
    "digital transformation",
    "reporting",
    "dashboard",
    "visualization",
    "records management",
    "document management",
]

# Only count these if awarding agency matches AGENCY_DOMAIN_MAP (avoids generic consultants)
TECH_PHRASES_AGENCY_CONDITIONAL = [
    "managed services",
    "consulting services",
]

NAICS_PREFIXES = ("5112", "5182", "5415", "5413", "5416", "5191")

# Suppress specific tech keyword hits when corpus suggests a false positive
_TECH_FP_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("cloud", ("cloudburst",)),
    ("platform", ("platform scale", "platform lift")),
]

# --- Gate B: agency-to-domain inference (substring match on agency name, lowercased) ---
AGENCY_DOMAIN_MAP: dict[str, tuple[str, ...]] = {
    "government_it": (
        "information technology",
        "telecommunication",
        "doitt",
        "chief information",
        "cio",
        "digital service",
        "technology service",
        "office of innovation",
        "data analytics office",
    ),
    "transit": (
        "transit",
        "transportation",
        "department of transportation",
        "mta",
        "metro",
        "aviation",
        "airport",
    ),
    "energy": (
        "energy",
        "sustainability",
        "climate",
        "environment",
        "utilities",
        "water and power",
    ),
    "housing": (
        "housing",
        "homeless",
        "shelter",
        "community development",
        "nycha",
    ),
    "health": (
        "health",
        "mental hygiene",
        "hospital",
        "public health",
    ),
    "open_gov": (
        "311",
        "open data",
        "digital equity",
        "transparency",
    ),
    "education": (
        "education",
        "school",
        "youth",
        "university",
    ),
    "environment": (
        "environmental protection",
        "sanitation",
        "water bureau",
        "parks",
        "clean air",
        "waste",
        "department of environmental",
    ),
    "benefits": (
        "social services",
        "human services",
        "aging",
        "family support",
    ),
}

# --- Gate B: progressive domains (corpus keywords) ---
DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "government_it": [
        "systems integration",
        "it purchasing",
        "citywide it",
        "enterprise agreement",
        "master agreement software",
        "voip",
        "cabling services",
        "managed security",
    ],
    "transit": [
        "transit",
        "public transportation",
        "paratransit",
        "bus service",
        "rail service",
        "subway",
        "bike share",
        "active transportation",
        "fare collection",
        "scheduling system",
        "route planning",
        "mobility",
        "transportation planning",
    ],
    "energy": [
        "renewable",
        "solar energy",
        "energy efficiency",
        "building decarbonization",
        "electrification",
        "demand response",
        "climate action",
        "emissions",
        "grid modernization",
    ],
    "housing": [
        "affordable housing",
        "homelessness",
        "hmis",
        "housing voucher",
        "rental assistance",
        "tenant services",
        "housing development",
    ],
    "benefits": [
        "benefits enrollment",
        "eligibility system",
        "medicaid",
        "snap",
        "211",
        "case management system",
    ],
    "health": [
        "community health",
        "telehealth",
        "mental health",
        "harm reduction",
        "health equity",
    ],
    "open_gov": [
        "open data",
        "transparency portal",
        "311",
        "permit system",
        "resident portal",
        "section 508",
    ],
    "education": [
        "education technology",
        "learning management",
        "workforce development",
        "adult education",
    ],
    "environment": [
        "water quality",
        "air quality",
        "waste diversion",
        "environmental monitoring",
        "recycling program",
    ],
}

# --- Pass C: exclusions ---
EXCLUSION_PHRASES = [
    "surveillance",
    "facial recognition",
    "license plate reader",
    "alpr",
    "anpr",
    "cell site simulator",
    "stingray",
    "imsi catcher",
    "predictive policing",
    "shotspotter",
    "gunshot detection",
    "social media monitoring",
    "fusion center",
    "electronic monitoring",
    "ankle monitor",
    "body-worn camera",
    "body worn camera",
    "wiretap",
    "biometric surveillance",
]

EXCLUSION_WORDS = [
    "lpr",
    "frt",
    "bwc",
]

BORDER_EXCLUSION = [
    "ice enforcement",
    "u.s. immigration and customs",
    "customs and border protection",
    "border patrol",
    "cbp technology",
]

POLICING_CONTEXT = [
    "police department",
    "law enforcement",
    "sheriff department",
    "department of correction",
    "department of corrections",
    "correctional facility",
    "detention center",
    "county jail",
    "state prison",
    "probation department",
    "carceral",
    "district attorney",
    "office of criminal justice",
]

MILITARY_EXCLUSION = [
    "defense contractor",
    "weapons system",
    "munition",
    "armored vehicle procurement",
]

AGENCY_BLOCK_PATTERNS = re.compile(
    r"(police|correction|sheriff|detention|probation|"
    r"criminal justice|district attorney|"
    r"prosecutor|marshal\b)",
    re.I,
)


@dataclass
class ClassifyConfig:
    min_domain_keywords: int = 1
    exclude_border_immigration: bool = True
    use_agency_block: bool = True


def _digits_only(s: str) -> str:
    return re.sub(r"\D", "", s)


def _contains_phrase(haystack: str, phrase: str) -> bool:
    return phrase.lower() in haystack


def _word_match(haystack: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word.lower())}\b", haystack) is not None


def _corpus(record: dict) -> str:
    parts = [
        record.get("description") or "",
        record.get("agency") or "",
        record.get("vendor_name") or "",
        record.get("industry_code") or "",
    ]
    return " ".join(parts).lower()


def _naics_match(industry: str) -> bool:
    d = _digits_only(industry)
    if len(d) < 4:
        return False
    prefix6 = d[:6] if len(d) >= 6 else d.ljust(6, "0")[:6]
    for p in NAICS_PREFIXES:
        if prefix6.startswith(p) or d.startswith(p):
            return True
    return False


def _agency_matches_any_mapped_domain(agency: str) -> bool:
    if not agency:
        return False
    a_low = agency.lower()
    for patterns in AGENCY_DOMAIN_MAP.values():
        for pat in patterns:
            if pat in a_low:
                return True
    return False


def _agency_inferred_domains(agency: str) -> dict[str, list[str]]:
    if not agency:
        return {}
    a_low = agency.lower()
    hits: dict[str, list[str]] = {}
    for domain, patterns in AGENCY_DOMAIN_MAP.items():
        matched = [p for p in patterns if p in a_low]
        if matched:
            hits[domain] = [f"agency:{m}" for m in matched[:5]]
    return hits


def _apply_tech_false_positive_rules(signals: list[str], corpus_l: str) -> list[str]:
    out: list[str] = []
    for sig in signals:
        drop = False
        for keyword, deny_phrases in _TECH_FP_RULES:
            if sig == keyword and any(d in corpus_l for d in deny_phrases):
                drop = True
                break
        if not drop:
            out.append(sig)
    return out


def _tech_signals(corpus_l: str, industry: str, agency: str) -> list[str]:
    found: list[str] = []
    for ph in TECH_PHRASES:
        if _contains_phrase(corpus_l, ph):
            found.append(ph)
    if _agency_matches_any_mapped_domain(agency):
        for ph in TECH_PHRASES_AGENCY_CONDITIONAL:
            if _contains_phrase(corpus_l, ph):
                found.append(ph)
    if _naics_match(industry):
        found.append("naics_prefix")
    found = _apply_tech_false_positive_rules(found, corpus_l)
    return list(dict.fromkeys(found))


def _domain_matches(corpus_l: str) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {}
    for domain, phrases in DOMAIN_KEYWORDS.items():
        matched: list[str] = []
        for ph in phrases:
            if " " in ph or len(ph) > 5:
                if _contains_phrase(corpus_l, ph):
                    matched.append(ph)
            elif _word_match(corpus_l, ph):
                matched.append(ph)
        if matched:
            hits[domain] = matched
    return hits


def _merge_domain_hits(
    corpus_hits: dict[str, list[str]],
    agency_hits: dict[str, list[str]],
) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {k: list(v) for k, v in corpus_hits.items()}
    for domain, inferred in agency_hits.items():
        if domain not in merged:
            merged[domain] = []
        merged[domain].extend(inferred)
    return {k: v for k, v in merged.items() if v}


def _exclusion_reason(corpus_l: str, agency: str, cfg: ClassifyConfig) -> str | None:
    for ph in EXCLUSION_PHRASES:
        if _contains_phrase(corpus_l, ph):
            return f"exclusion_keyword:{ph}"
    for w in EXCLUSION_WORDS:
        if _word_match(corpus_l, w):
            return f"exclusion_word:{w}"

    if cfg.exclude_border_immigration:
        for ph in BORDER_EXCLUSION:
            if _contains_phrase(corpus_l, ph):
                return f"border_immigration:{ph}"

    for ph in MILITARY_EXCLUSION:
        if _contains_phrase(corpus_l, ph):
            return f"military:{ph}"

    if cfg.use_agency_block and agency and AGENCY_BLOCK_PATTERNS.search(agency):
        return "agency_block"

    for ph in POLICING_CONTEXT:
        if _contains_phrase(corpus_l, ph):
            return "policing_or_carceral_context"

    return None


def classify_record_keyword(
    record: dict,
    cfg: ClassifyConfig | None = None,
) -> dict:
    cfg = cfg or ClassifyConfig()
    agency = (record.get("agency") or "").strip()
    c = _corpus(record)
    industry = (record.get("industry_code") or "").strip()

    exclude_reason = _exclusion_reason(c, agency, cfg)
    if exclude_reason:
        return {
            "classification": "excluded_surveillance_policing",
            "matched_domain": "",
            "tech_signals_matched": "",
            "exclude_reason": exclude_reason,
        }

    tech = _tech_signals(c, industry, agency)
    if not tech:
        return {
            "classification": "not_in_scope",
            "matched_domain": "",
            "tech_signals_matched": "",
            "exclude_reason": "failed_gate_a_tech",
        }

    corpus_domains = _domain_matches(c)
    agency_domains = _agency_inferred_domains(agency)
    domains = _merge_domain_hits(corpus_domains, agency_domains)

    if sum(len(v) for v in domains.values()) < cfg.min_domain_keywords:
        domain_str = ""
        return {
            "classification": "potential_data_partner",
            "matched_domain": domain_str,
            "tech_signals_matched": ";".join(tech),
            "exclude_reason": "no_progressive_domain_match",
        }

    domain_str = ",".join(sorted(domains.keys()))
    return {
        "classification": "progressive_tech_vendor",
        "matched_domain": domain_str,
        "tech_signals_matched": ";".join(tech),
        "exclude_reason": "",
    }


def classify_records(
    records: list[dict],
    cfg: ClassifyConfig | None = None,
    llm_fn: Callable[[list[dict]], list[dict]] | None = None,
    classify_method: str = "keyword",
) -> list[dict]:
    if classify_method == "llm" and llm_fn is not None:
        return llm_fn(records)

    if classify_method == "hybrid" and llm_fn is not None:
        keyword_results = [classify_record_keyword(r, cfg) for r in records]
        merged: list[dict] = []
        retry_indices: list[int] = []
        for i, (rec, kr) in enumerate(zip(records, keyword_results)):
            cls = kr["classification"]
            if cls == "not_in_scope":
                retry_indices.append(i)
            merged.append({**rec, **kr})
        if not retry_indices:
            return merged
        retried = llm_fn([records[i] for i in retry_indices])
        for idx_pos, full_row in enumerate(retried):
            src_i = retry_indices[idx_pos]
            merged[src_i] = full_row
        return merged

    out = []
    for rec in records:
        cls = classify_record_keyword(rec, cfg)
        out.append({**rec, **cls})
    return out
