"""Surveillance-focused classification and taxonomy."""

from __future__ import annotations

import re
from typing import Any

from classify import (
    AGENCY_BLOCK_PATTERNS,
    BORDER_EXCLUSION,
    EXCLUSION_PHRASES,
    EXCLUSION_WORDS,
    MILITARY_EXCLUSION,
    POLICING_CONTEXT,
)


SURVEILLANCE_CATEGORY_PATTERNS: dict[str, tuple[str, ...]] = {
    "alpr_anpr": ("license plate reader", "alpr", "anpr", "lpr"),
    "facial_recognition": ("facial recognition", "face recognition", "frt"),
    "body_worn_camera": ("body-worn camera", "body worn camera", "bwc"),
    "gunshot_detection": ("shotspotter", "gunshot detection"),
    "predictive_policing": ("predictive policing", "crime forecasting"),
    "social_media_monitoring": ("social media monitoring", "social listening"),
    "cell_site_simulator": ("cell site simulator", "stingray", "imsi catcher"),
    "drone_aerial": ("drone", "uav", "aerial surveillance"),
    "fusion_center": ("fusion center",),
    "electronic_monitoring": ("electronic monitoring", "ankle monitor"),
    "biometric": ("biometric surveillance", "iris recognition", "voiceprint"),
    "data_broker_fusion": (
        "palantir",
        "lexisnexis",
        "thomson reuters clear",
        "clear database",
        "data broker",
    ),
    "jail_telecom": ("inmate calling", "jail telecom", "corrections telecom"),
}

SURVEILLANCE_VENDOR_BRANDS: dict[str, tuple[str, ...]] = {
    "alpr_anpr": (
        "flock safety",
        "vigilant solutions",
        "rekor",
        "motorola vigilant",
        "neology",
        "perceptics",
    ),
    "facial_recognition": ("clearview", "nec face", "idemia", "dataworks plus", "paravision"),
    "body_worn_camera": (
        "axon",
        "watchguard video",
        "getac video",
        "utility associates",
        "reveal media",
    ),
    "gunshot_detection": ("shotspotter", "sst inc", "soundthinking"),
    "cell_site_simulator": ("harris stingray", "digital receiver technology", "drt"),
    "social_media_monitoring": ("dataminr", "babel street", "zerofox", "geofeedia", "media sonar"),
    "drone_aerial": ("skydio", "draganfly", "brinc", "teal drones", "aerovironment"),
    "data_broker_fusion": (
        "palantir",
        "lexisnexis",
        "thomson reuters",
        "equifax",
        "accurint",
        "clear investigations",
    ),
    "jail_telecom": ("securus", "globaltel", "viapath", "icsolutions", "ncic inmate"),
    "predictive_policing": ("predpol", "geolitica", "hunchlab", "civiclogic"),
    "biometric": ("morphotrust", "idemia biometric", "thales biometric"),
    "general_surveillance": (
        "motorola solutions",
        "nice systems",
        "verint",
        "genetec",
        "milestone systems",
        "avigilon",
        "cellebrite",
    ),
}


def _csv_field(val: Any) -> str:
    """Normalize CSV/pandas round-trip values (NaN floats, None) to strings."""
    if val is None:
        return ""
    if isinstance(val, float) and val != val:
        return ""
    s = str(val).strip()
    if s.lower() == "nan":
        return ""
    return s


def _corpus(record: dict[str, Any]) -> str:
    parts = [
        _csv_field(record.get("description")),
        _csv_field(record.get("agency")),
        _csv_field(record.get("vendor_name")),
        _csv_field(record.get("industry_code")),
    ]
    return " ".join(parts).lower()


def _word_match(haystack: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word.lower())}\b", haystack) is not None


def classify_record_surveillance(record: dict[str, Any]) -> dict[str, str]:
    agency = _csv_field(record.get("agency"))
    corpus = _corpus(record)

    matched: list[str] = []
    categories: set[str] = set()

    keyword_hit = False
    for category, phrases in SURVEILLANCE_CATEGORY_PATTERNS.items():
        for phrase in phrases:
            if " " in phrase:
                if phrase in corpus:
                    matched.append(phrase)
                    categories.add(category)
                    keyword_hit = True
            elif _word_match(corpus, phrase):
                matched.append(phrase)
                categories.add(category)
                keyword_hit = True

    for category, brands in SURVEILLANCE_VENDOR_BRANDS.items():
        for brand in brands:
            if brand in corpus:
                matched.append(brand)
                categories.add(category)
                keyword_hit = True

    for phrase in EXCLUSION_PHRASES:
        if phrase in corpus:
            matched.append(phrase)
            categories.add("general_surveillance")
            keyword_hit = True

    for phrase in BORDER_EXCLUSION:
        if phrase in corpus:
            matched.append(phrase)
            categories.add("general_surveillance")
            keyword_hit = True

    for phrase in MILITARY_EXCLUSION:
        if phrase in corpus:
            matched.append(phrase)
            categories.add("general_surveillance")
            keyword_hit = True

    for phrase in POLICING_CONTEXT:
        if phrase in corpus:
            matched.append(phrase)
            categories.add("policing_adjacent")
            keyword_hit = True

    for word in EXCLUSION_WORDS:
        if _word_match(corpus, word):
            matched.append(word)
            categories.add("general_surveillance")
            keyword_hit = True

    agency_block = bool(agency and AGENCY_BLOCK_PATTERNS.search(agency))
    if agency_block:
        categories.add("policing_agency")

    unique_signals = list(dict.fromkeys(matched))
    if keyword_hit:
        cls = "surveillance"
    elif agency_block:
        cls = "surveillance_adjacent"
    else:
        cls = "not_surveillance"

    category_value = ",".join(sorted(categories))
    return {
        "classification": cls,
        "surveillance_category": category_value,
        "signals_matched": ";".join(unique_signals),
        "agency_block_reason": "agency_block" if agency_block else "",
    }


def classify_records_surveillance(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rec in records:
        cls = classify_record_surveillance(rec)
        out.append({**rec, **cls})
    return out
