#!/usr/bin/env python3
"""CLI: fetch open checkbook contracts, normalize, classify, export."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path
from datetime import date
from urllib.parse import urlparse
import yaml
import pandas as pd

from classify import ClassifyConfig, classify_records
from classify_surveillance import classify_records_surveillance
from classify_llm import classify_with_openai
from enrich import EnrichConfig, enrich_vendors
from export import (
    export_enriched_prospects_xlsx,
    export_outreach_sidecars,
    export_results,
    export_surveillance_results,
)
from filter_vendors import (
    OutreachFilterConfig,
    annotate_outreach_fields,
    filter_records_for_enrichment,
    unique_vendors_for_enrichment,
)
from normalize import (
    normalize_austin_row,
    normalize_boston_row,
    normalize_chicago_row,
    normalize_houston_row,
    normalize_la_row,
    normalize_nyc_row,
    normalize_sf_row,
)
from normalize_generic import normalize_generic_row, unmapped_fields
from scrapers import (
    discover_ckan_packages,
    discover_socrata_datasets,
    discover_cthru,
    discover_federated,
    fetch_austin_contracts,
    fetch_boston_contracts,
    fetch_chicago_contracts,
    fetch_ckan_csv_rows,
    fetch_cthru_rows,
    fetch_houston_contracts,
    fetch_la_checkbook,
    fetch_nyc_contracts,
    fetch_socrata_rows,
    fetch_sf_contracts,
    fetch_socrata_open_finance_rows,
    fetch_opencheck_rows,
    fetch_cleargov_rows,
    fetch_springfield_checkbook_rows,
    fetch_newbedford_checkbook_rows,
    fetch_cthru_fallback_rows,
    fetch_arcgis_hub_csv_rows,
)


def _run_portal_discovery(
    portals: list,
    args: argparse.Namespace,
    all_rows: list,
    discovery_rows: list,
    discovery_warnings: list,
    rows_by_city: dict,
) -> None:
    """Socrata/CKAN discovery over a portal seed list (all-socrata or ma-gateway)."""
    ma_gateway = "ma-gateway" in args.cities
    use_surv_q = args.mode == "surveillance"
    max_pull = args.max_records or 2500
    max_federated_ds = 8
    max_cthru_ds = 5

    for entry in portals:
        city_start_len = len(all_rows)
        city_name = (entry.get("city") or "").strip()
        state_abbr = (entry.get("state_abbr") or "").strip()
        city_slug = city_name.lower().replace(" ", "_")
        socrata_domain = (entry.get("socrata_domain") or "").strip()
        ckan_url = (entry.get("ckan_url") or "").strip()
        federated_search = entry.get("federated_search", True)
        if isinstance(federated_search, str) and federated_search.lower() in ("false", "no", "0"):
            federated_search = False
        cthru_municipality = (entry.get("cthru_municipality") or city_name).strip().upper()

        if socrata_domain:
            datasets = discover_socrata_datasets(socrata_domain, args.discovery_keywords)
            for ds in datasets:
                ds_id = ds["dataset_id"]
                rows = fetch_socrata_rows(
                    socrata_domain,
                    ds_id,
                    max_rows=max_pull,
                    use_surveillance_q=use_surv_q,
                )
                if rows:
                    sample_unmapped = unmapped_fields(rows[0])
                    discovery_warnings.append(
                        {
                            "place_name": city_name,
                            "state_abbr": state_abbr,
                            "source": "socrata",
                            "dataset_id": ds_id,
                            **{f"map_{k}": v for k, v in sample_unmapped.items()},
                        }
                    )
                for row in rows:
                    all_rows.append(
                        normalize_generic_row(
                            row,
                            city=city_slug,
                            dataset_id=ds_id,
                            source="socrata",
                        )
                    )
                rows_by_city[city_slug] = rows_by_city.get(city_slug, 0) + len(rows)
                discovery_rows.append(
                    {
                        "place_name": city_name,
                        "state_abbr": state_abbr,
                        "source_type": "socrata",
                        "domain_or_url": socrata_domain,
                        "dataset_id": ds_id,
                        "row_count": len(rows),
                    }
                )

        if ckan_url:
            packages = discover_ckan_packages(ckan_url, args.discovery_keywords)
            for pkg_item in packages:
                pkg = pkg_item["package"]
                pkg_name = pkg.get("name", "")
                resources = pkg.get("resources", [])
                for res in resources:
                    if str(res.get("format", "")).lower() != "csv":
                        continue
                    res_url = res.get("url")
                    if not res_url:
                        continue
                    rows = fetch_ckan_csv_rows(res_url, max_rows=args.max_records or 2000)
                    if rows:
                        sample_unmapped = unmapped_fields(rows[0])
                        discovery_warnings.append(
                            {
                                "place_name": city_name,
                                "state_abbr": state_abbr,
                                "source": "ckan",
                                "dataset_id": pkg_name,
                                **{f"map_{k}": v for k, v in sample_unmapped.items()},
                            }
                        )
                    for row in rows:
                        all_rows.append(
                            normalize_generic_row(
                                row,
                                city=city_slug,
                                dataset_id=pkg_name,
                                source="ckan",
                            )
                        )
                    rows_by_city[city_slug] = rows_by_city.get(city_slug, 0) + len(rows)
                    discovery_rows.append(
                        {
                            "place_name": city_name,
                            "state_abbr": state_abbr,
                            "source_type": "ckan",
                            "domain_or_url": ckan_url,
                            "dataset_id": pkg_name,
                            "row_count": len(rows),
                        }
                    )

        # MA Gateway: federated Socrata + CTHRU when no seed portal in YAML.
        if ma_gateway and not socrata_domain and not ckan_url and federated_search:
            fed_hits = discover_federated(city_name, restrict_to_state=state_abbr or None)
            for ds in fed_hits[:max_federated_ds]:
                dom = ds.get("domain") or ""
                ds_id = ds.get("dataset_id") or ""
                if not dom or not ds_id:
                    continue
                rows = fetch_socrata_rows(
                    dom,
                    ds_id,
                    max_rows=max_pull,
                    use_surveillance_q=use_surv_q,
                )
                if rows:
                    sample_unmapped = unmapped_fields(rows[0])
                    discovery_warnings.append(
                        {
                            "place_name": city_name,
                            "state_abbr": state_abbr,
                            "source": "federated_socrata",
                            "dataset_id": ds_id,
                            **{f"map_{k}": v for k, v in sample_unmapped.items()},
                        }
                    )
                for row in rows:
                    all_rows.append(
                        normalize_generic_row(
                            row,
                            city=city_slug,
                            dataset_id=ds_id,
                            source="federated_socrata",
                        )
                    )
                rows_by_city[city_slug] = rows_by_city.get(city_slug, 0) + len(rows)
                discovery_rows.append(
                    {
                        "place_name": city_name,
                        "state_abbr": state_abbr,
                        "source_type": "federated_socrata",
                        "domain_or_url": dom,
                        "dataset_id": ds_id,
                        "row_count": len(rows),
                    }
                )

        if ma_gateway and not socrata_domain and not ckan_url:
            cthru_hits = discover_cthru(city_name, restrict_to_state=state_abbr or None)
            for ds in cthru_hits[:max_cthru_ds]:
                ds_id = ds.get("dataset_id") or ""
                if not ds_id:
                    continue
                rows = fetch_cthru_rows(
                    ds_id,
                    cthru_municipality,
                    surveillance=use_surv_q,
                    max_rows=max_pull,
                )
                if rows:
                    sample_unmapped = unmapped_fields(rows[0])
                    discovery_warnings.append(
                        {
                            "place_name": city_name,
                            "state_abbr": state_abbr,
                            "source": "cthru",
                            "dataset_id": ds_id,
                            **{f"map_{k}": v for k, v in sample_unmapped.items()},
                        }
                    )
                for row in rows:
                    all_rows.append(
                        normalize_generic_row(
                            row,
                            city=city_slug,
                            dataset_id=ds_id,
                            source="cthru",
                        )
                    )
                rows_by_city[city_slug] = rows_by_city.get(city_slug, 0) + len(rows)
                discovery_rows.append(
                    {
                        "place_name": city_name,
                        "state_abbr": state_abbr,
                        "source_type": "cthru",
                        "domain_or_url": "cthru.data.socrata.com",
                        "dataset_id": ds_id,
                        "row_count": len(rows),
                    }
                )

        if not socrata_domain and not ckan_url and len(all_rows) == city_start_len:
            discovery_warnings.append(
                {
                    "place_name": city_name,
                    "state_abbr": state_abbr,
                    "source": "seed",
                    "dataset_id": "",
                    "reason": "no_known_portal",
                }
            )


def _load_gateway_inventory(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _normalize_ma_gateway_row(row: dict, *, city: str, source: str, dataset_id: str) -> dict:
    return normalize_generic_row(
        row,
        city=city.lower().replace(" ", "_"),
        dataset_id=dataset_id,
        source=source,
    )


# Coverage CSV uses Census-style names; inventory uses statutory short names.
COVERAGE_PLACE_SLUG_ALIASES: dict[str, str] = {
    "barnstable_town": "barnstable",
}


def _looks_like_socrata_dataset_id(value: str) -> bool:
    s = (value or "").strip()
    if not s or "/" in s or " " in s:
        return False
    return True


def _parse_arcgis_hub_dataset_url(url: str) -> tuple[str, str] | None:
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


def _write_ma_gateway_surveillance_views(out_dir: Path) -> None:
    """Classify MA gateway CSV outputs and write surveillance-focused slices.

    Reads ``ma_gateway_city_checkbook.csv`` and ``ma_gateway_cthru_fallback.csv``,
    runs ``classify_records_surveillance`` (keyword/vendor heuristics from
    classify_surveillance), and writes rows classified as ``surveillance`` or
    ``surveillance_adjacent`` to sibling ``*_surveillance.csv`` files.
    """
    city_path = out_dir / "ma_gateway_city_checkbook.csv"
    fallback_path = out_dir / "ma_gateway_cthru_fallback.csv"
    city_out = out_dir / "ma_gateway_city_checkbook_surveillance.csv"
    fallback_out = out_dir / "ma_gateway_cthru_fallback_surveillance.csv"
    positive = {"surveillance", "surveillance_adjacent"}

    if city_path.exists():
        city_df = pd.read_csv(city_path)
        city_rows = city_df.to_dict(orient="records")
        city_cls = classify_records_surveillance(city_rows)
        city_cls_df = pd.DataFrame.from_records(city_cls)
        if "classification" in city_cls_df.columns:
            city_cls_df = city_cls_df[city_cls_df["classification"].isin(positive)]
        city_cls_df.to_csv(city_out, index=False)
        print(
            f"MA gateway surveillance slice: {city_out.name} ({len(city_cls_df)} rows from {city_path.name})",
            file=sys.stderr,
        )
    else:
        print(f"WARN ma-gateway surveillance filter: missing {city_path}", file=sys.stderr)

    if fallback_path.exists():
        fb_df = pd.read_csv(fallback_path)
        fb_rows = fb_df.to_dict(orient="records")
        fb_cls = classify_records_surveillance(fb_rows)
        fb_cls_df = pd.DataFrame.from_records(fb_cls)
        if "classification" in fb_cls_df.columns:
            fb_cls_df = fb_cls_df[fb_cls_df["classification"].isin(positive)]
        fb_cls_df.to_csv(fallback_out, index=False)
        print(
            f"MA gateway surveillance slice: {fallback_out.name} ({len(fb_cls_df)} rows from {fallback_path.name})",
            file=sys.stderr,
        )
    else:
        print(f"WARN ma-gateway surveillance filter: missing {fallback_path}", file=sys.stderr)


def _run_ma_gateway_checkbooks(args: argparse.Namespace) -> None:
    inv_path = Path(__file__).resolve().parent.parent / "SurveillanceTechResearch" / "data" / "ma_gateway_checkbook_inventory.csv"
    if not inv_path.exists():
        raise FileNotFoundError(f"Missing inventory file: {inv_path}")

    inventory = _load_gateway_inventory(inv_path)
    city_rows: list[dict] = []
    fallback_rows: list[dict] = []

    max_pull = args.max_records if args.max_records is not None else 5000

    for rec in inventory:
        city = (rec.get("city") or "").strip()
        tier = (rec.get("tier") or "").strip()
        platform = (rec.get("platform") or "").strip()
        portal_url = (rec.get("portal_url") or "").strip()
        ds_hint = (rec.get("dataset_id_or_path") or "").strip()
        dataset_endpoint = (rec.get("dataset_endpoint") or "").strip()

        try:
            if tier == "1":
                pulled: list[dict] = []
                if platform == "arcgis_hub":
                    arcgis_src = dataset_endpoint or portal_url
                    parsed = _parse_arcgis_hub_dataset_url(arcgis_src)
                    if parsed:
                        origin, slug = parsed
                        pulled = fetch_arcgis_hub_csv_rows(origin, slug, max_rows=max_pull)
                    else:
                        pulled = []
                elif platform == "socrata_open_finance":
                    domain = portal_url.replace("https://", "").replace("http://", "").split("/")[0]
                    ids = [ds_hint] if ds_hint and _looks_like_socrata_dataset_id(ds_hint) else None
                    pulled = fetch_socrata_open_finance_rows(
                        domain,
                        dataset_ids=ids,
                        max_rows_per_dataset=max_pull,
                        max_datasets=8,
                        federated_fallback_city=city,
                    )
                elif platform == "opencheck_net":
                    pulled = fetch_opencheck_rows(portal_url, timeout=25.0)
                elif platform == "cleargov":
                    pulled, _meta = fetch_cleargov_rows(portal_url)
                elif platform == "html_checkbook":
                    pulled = fetch_springfield_checkbook_rows()
                elif platform == "custom_opencheckbook":
                    pulled = fetch_newbedford_checkbook_rows(portal_url)
                elif platform == "archival_data_gov":
                    # Keep archival as fallback-like rows to avoid mixing with live city checkbook pulls.
                    fallback_rows.append(
                        {
                            "city": city,
                            "specificity": "archival_city_to_vendor",
                            "source_type": "data_gov_archival",
                            "source_dataset_id": portal_url,
                            "notes": "Historical dataset reference from inventory; no live API pull in this run.",
                        }
                    )
                    pulled = []

                for row in pulled:
                    city_rows.append(
                        _normalize_ma_gateway_row(
                            row,
                            city=city,
                            source=f"ma_gateway_{platform}",
                            dataset_id=str(row.get("_source_dataset_id") or platform),
                        )
                    )

            elif tier == "2":
                c_rows = fetch_cthru_fallback_rows(city, state_abbr="MA", max_rows=max_pull)
                for row in c_rows:
                    n = _normalize_ma_gateway_row(
                        row,
                        city=city,
                        source="cthru_fallback",
                        dataset_id=str(row.get("_source_dataset_id") or "cthru"),
                    )
                    n["specificity"] = "state_to_city"
                    fallback_rows.append(n)
        except Exception as e:
            print(f"WARN ma-gateway-checkbooks {city or '?'}: {e}", file=sys.stderr)

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame.from_records(city_rows).to_csv(out_dir / "ma_gateway_city_checkbook.csv", index=False)
    pd.DataFrame.from_records(fallback_rows).to_csv(out_dir / "ma_gateway_cthru_fallback.csv", index=False)
    _write_ma_gateway_surveillance_views(out_dir)

    # Keep the research coverage report in sync with fresh run counts.
    coverage_path = Path(__file__).resolve().parent.parent / "SurveillanceTechResearch" / "data" / "coverage_report_ma_gateway.csv"
    cov = pd.read_csv(coverage_path)
    if "dataset_ids" in cov.columns:
        cov["dataset_ids"] = cov["dataset_ids"].map(lambda x: "" if pd.isna(x) else str(x)).replace({"nan": ""})
    if "surveillance_rows_found" in cov.columns:
        cov["surveillance_rows_found"] = pd.to_numeric(cov["surveillance_rows_found"], errors="coerce").fillna(0).astype(int)
    by_city = {}
    for r in city_rows:
        by_city[r.get("city", "")] = by_city.get(r.get("city", ""), 0) + 1
    for i, r in cov.iterrows():
        place_slug = str(r.get("place_name", "")).strip().lower().replace(" ", "_")
        city_slug = COVERAGE_PLACE_SLUG_ALIASES.get(place_slug, place_slug)
        cnt = int(by_city.get(city_slug, 0))
        cov.at[i, "has_discovered_contract_dataset"] = bool(cnt > 0)
        cov.at[i, "surveillance_rows_found"] = cnt
        cov.at[i, "dataset_ids"] = "ma_gateway_city_checkbook" if cnt > 0 else ""
    cov.to_csv(coverage_path, index=False)

    # Write a simple gaps log in research folder.
    gaps_path = Path(__file__).resolve().parent.parent / "SurveillanceTechResearch" / "data" / "ma_gateway_gaps.md"
    lines = [
        "# MA Gateway Gaps",
        "",
        f"Generated: {date.today().isoformat()}",
        "",
        "Cities without city-level checkbook are tracked via CTHRU fallback.",
        "",
        "| City | Why gap | CTHRU URL pattern | Next step |",
        "| --- | --- | --- | --- |",
    ]
    for rec in inventory:
        if (rec.get("tier") or "").strip() != "2":
            continue
        city = (rec.get("city") or "").strip()
        lines.append(
            f"| {city} | No city-level public checkbook dataset found | `https://cthruspending.mass.gov/` vendor=`CITY OF {city.upper()}` | File records request with city finance/auditor office |"
        )
    gaps_path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Mine progressive-aligned tech vendors from open checkbook / contract data.",
    )
    cities_choices = [
        "nyc",
        "chicago",
        "sf",
        "la",
        "austin",
        "boston",
        "houston",
        "all-socrata",
        "ma-gateway",
        "ma-gateway-checkbooks",
        "ma-gateway-surveillance-filter",
    ]
    p.add_argument(
        "--cities",
        nargs="+",
        choices=cities_choices,
        default=["nyc", "chicago", "sf"],
    )
    p.add_argument(
        "--fiscal-year",
        type=str,
        default=None,
        help="Filter when supported: NYC FY; Chicago calendar start; SF FY (July–June); LA calendar FY number; Austin efbgn_dt calendar year; Boston fy begin; Houston expiration year (approx).",
    )
    p.add_argument("--output", type=str, default="results", help="Output directory.")
    p.add_argument(
        "--mode",
        choices=["outreach", "surveillance"],
        default="outreach",
        help="outreach preserves existing behavior; surveillance exports surveillance datasets.",
    )
    p.add_argument(
        "--classify-method",
        choices=["keyword", "llm", "hybrid"],
        default="keyword",
    )
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.add_argument(
        "--max-records",
        type=int,
        default=None,
        help="Cap rows per city (for testing; full pulls can be very large).",
    )
    p.add_argument(
        "--no-agency-block",
        action="store_true",
        help="Disable excluding contracts from police/corrections/etc. agencies.",
    )
    p.add_argument(
        "--include-border-immigration",
        action="store_true",
        help="Do not apply ICE/CBP/border exclusion heuristics.",
    )
    p.add_argument(
        "--no-excluded-file",
        action="store_true",
        help="Skip writing excluded_surveillance_policing export.",
    )
    p.add_argument(
        "--enrich",
        action="store_true",
        help="After export: filter to startup/mid-size outreach targets, scrape emails, write prospects_enriched.xlsx.",
    )
    p.add_argument(
        "--enrich-max-vendors",
        type=int,
        default=None,
        help="Cap unique vendors to enrich (for testing; full run omits this).",
    )
    p.add_argument(
        "--enrich-no-apollo",
        action="store_true",
        help="Do not call Apollo.io (website scrape + domain guess only).",
    )
    p.add_argument(
        "--outreach-large-contract-threshold",
        type=float,
        default=10_000_000.0,
        help="Contract amounts >= this value mark vendor as low outreach priority (default 10M).",
    )
    p.add_argument(
        "--outreach-min-cities-deprioritize",
        type=int,
        default=4,
        help="Vendors appearing in this many cities are deprioritized (default 4).",
    )
    p.add_argument(
        "--discovery-portals-file",
        type=str,
        default="scrapers/portals.yaml",
        help="YAML file with city/domain/portal seeds for discovery mode.",
    )
    p.add_argument(
        "--discovery-keywords",
        nargs="+",
        default=["contract", "checkbook", "vendor payment", "expenditure", "purchase order"],
        help="Keywords used for Socrata/CKAN dataset discovery.",
    )
    p.add_argument(
        "--surveillance-sample",
        action="store_true",
        help="Allow sampling in surveillance mode when --max-records is set.",
    )

    args = p.parse_args(argv)
    if "ma-gateway" in args.cities and len(args.cities) != 1:
        p.error("--cities ma-gateway must be used alone (no other city selections).")
    if "ma-gateway-checkbooks" in args.cities and len(args.cities) != 1:
        p.error("--cities ma-gateway-checkbooks must be used alone (no other city selections).")
    if "ma-gateway-surveillance-filter" in args.cities and len(args.cities) != 1:
        p.error("--cities ma-gateway-surveillance-filter must be used alone (no other city selections).")
    if args.mode == "surveillance" and args.max_records is not None and not args.surveillance_sample:
        p.error(
            "--max-records in surveillance mode requires --surveillance-sample. "
            "Sampling caps input rows and can severely undercount surveillance spending."
        )
    if args.mode == "surveillance" and args.max_records is not None and args.surveillance_sample:
        print(
            "WARNING: --max-records caps input rows in surveillance mode; results are sampled and may undercount."
        )
    cfg = ClassifyConfig(
        use_agency_block=not args.no_agency_block,
        exclude_border_immigration=not args.include_border_immigration,
    )

    all_rows: list[dict] = []
    discovery_rows: list[dict] = []
    discovery_warnings: list[dict] = []
    rows_by_city: dict[str, int] = {}

    if "ma-gateway-checkbooks" in args.cities:
        _run_ma_gateway_checkbooks(args)
        return 0

    if "ma-gateway-surveillance-filter" in args.cities:
        _write_ma_gateway_surveillance_views(Path(args.output))
        return 0

    if "nyc" in args.cities:
        raw = fetch_nyc_contracts(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["nyc"] = len(raw)
        all_rows.extend(normalize_nyc_row(r) for r in raw)

    if "chicago" in args.cities:
        raw = fetch_chicago_contracts(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["chicago"] = len(raw)
        all_rows.extend(normalize_chicago_row(r) for r in raw)

    if "sf" in args.cities:
        raw = fetch_sf_contracts(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["sf"] = len(raw)
        all_rows.extend(normalize_sf_row(r) for r in raw)

    if "la" in args.cities:
        raw = fetch_la_checkbook(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["la"] = len(raw)
        all_rows.extend(normalize_la_row(r) for r in raw)

    if "austin" in args.cities:
        raw = fetch_austin_contracts(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["austin"] = len(raw)
        all_rows.extend(normalize_austin_row(r) for r in raw)

    if "boston" in args.cities:
        raw = fetch_boston_contracts(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["boston"] = len(raw)
        all_rows.extend(normalize_boston_row(r) for r in raw)

    if "houston" in args.cities:
        raw = fetch_houston_contracts(
            fiscal_year=args.fiscal_year,
            max_total=args.max_records,
            surveillance_mode=args.mode == "surveillance",
        )
        rows_by_city["houston"] = len(raw)
        all_rows.extend(normalize_houston_row(r) for r in raw)

    if "all-socrata" in args.cities:
        with Path(args.discovery_portals_file).open("r", encoding="utf-8") as f:
            portals = yaml.safe_load(f) or []
        _run_portal_discovery(portals, args, all_rows, discovery_rows, discovery_warnings, rows_by_city)

    if "ma-gateway" in args.cities:
        ma_yaml = Path(__file__).resolve().parent / "scrapers" / "ma_gateway_cities.yaml"
        with ma_yaml.open("r", encoding="utf-8") as f:
            portals = yaml.safe_load(f) or []
        _run_portal_discovery(portals, args, all_rows, discovery_rows, discovery_warnings, rows_by_city)

    if args.mode == "surveillance":
        classified = classify_records_surveillance(all_rows)
    else:
        if args.classify_method == "keyword":
            classified = classify_records(all_rows, cfg=cfg, classify_method="keyword")
        elif args.classify_method == "llm":
            if not os.environ.get("OPENAI_API_KEY"):
                p.error("OPENAI_API_KEY is required for --classify-method llm")
            classified = classify_records(
                all_rows,
                cfg=cfg,
                classify_method="llm",
                llm_fn=classify_with_openai,
            )
        else:
            if not os.environ.get("OPENAI_API_KEY"):
                p.error("OPENAI_API_KEY is required for --classify-method hybrid")
            classified = classify_records(
                all_rows,
                cfg=cfg,
                classify_method="hybrid",
                llm_fn=classify_with_openai,
            )

    outreach_cfg = OutreachFilterConfig(
        large_contract_threshold=args.outreach_large_contract_threshold,
        min_cities_for_deprioritize=args.outreach_min_cities_deprioritize,
    )
    classified = annotate_outreach_fields(classified, outreach_cfg)

    if args.mode == "surveillance":
        export_surveillance_results(classified, Path(args.output))
    else:
        export_results(
            classified,
            Path(args.output),
            fmt=args.format,
            write_excluded=not args.no_excluded_file,
        )

    if args.enrich and args.mode != "surveillance":
        included, excluded = filter_records_for_enrichment(classified, outreach_cfg)
        export_outreach_sidecars(included, excluded, Path(args.output))
        unique = unique_vendors_for_enrichment(included)
        if args.enrich_max_vendors is not None:
            unique = unique[: args.enrich_max_vendors]
        enrich_cfg = EnrichConfig(use_apollo=not args.enrich_no_apollo)
        enriched = enrich_vendors(unique, cfg=enrich_cfg)
        export_enriched_prospects_xlsx(enriched, Path(args.output))

    if discovery_rows or ("all-socrata" in args.cities or "ma-gateway" in args.cities):
        out_dir = Path(args.output)
        out_dir.mkdir(parents=True, exist_ok=True)
        if discovery_rows:
            pd.DataFrame.from_records(discovery_rows).to_csv(out_dir / "discovery_cache.csv", index=False)
        elif "all-socrata" in args.cities or "ma-gateway" in args.cities:
            pd.DataFrame(
                columns=[
                    "place_name",
                    "state_abbr",
                    "source_type",
                    "domain_or_url",
                    "dataset_id",
                    "row_count",
                ]
            ).to_csv(out_dir / "discovery_cache.csv", index=False)
    if discovery_warnings:
        out_dir = Path(args.output)
        out_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame.from_records(discovery_warnings).to_csv(
            out_dir / "discovery_warnings.csv",
            index=False,
        )

    if args.mode == "surveillance":
        df_cls = pd.DataFrame.from_records(classified)
        stats_rows: list[dict] = []
        for city, raw_count in sorted(rows_by_city.items()):
            city_df = df_cls[df_cls["city"] == city] if not df_cls.empty else pd.DataFrame()
            stats_rows.append(
                {
                    "city": city,
                    "raw_rows_fetched": int(raw_count),
                    "after_fiscal_filter": int(raw_count),
                    "positive_rows": int(len(city_df[city_df["classification"].isin(["surveillance", "surveillance_adjacent"])]))
                    if not city_df.empty
                    else 0,
                    "surveillance_rows": int(len(city_df[city_df["classification"] == "surveillance"]))
                    if not city_df.empty
                    else 0,
                    "surveillance_adjacent_rows": int(
                        len(city_df[city_df["classification"] == "surveillance_adjacent"])
                    )
                    if not city_df.empty
                    else 0,
                }
            )
        out_dir = Path(args.output)
        out_dir.mkdir(parents=True, exist_ok=True)
        stats_df = pd.DataFrame.from_records(stats_rows)
        stats_df.to_csv(out_dir / "run_stats.csv", index=False)
        if not stats_df.empty:
            print(stats_df.to_string(index=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
