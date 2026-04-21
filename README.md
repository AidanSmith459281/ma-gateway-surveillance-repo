# MA Gateway Surveillance Snapshot

This repository contains a focused snapshot of the MA Gateway city checkbook work:

- Core pipeline and scraper code needed for MA Gateway checkbook collection.
- Current important result outputs (raw + surveillance-focused slices).
- Supporting coverage and gap/inventory research artifacts.

## Included Folders

- `OpenCheckBookMining/`
  - `main.py`
  - `classify.py`
  - `classify_surveillance.py`
  - `normalize_generic.py`
  - `requirements.txt`
  - `scrapers/` (MA gateway related scrapers and config)
  - `results_ma_gateway/` (raw + surveillance CSV outputs)
- `SurveillanceTechResearch/data/`
  - `coverage_report_ma_gateway.csv`
  - `ma_gateway_checkbook_inventory.csv`
  - `ma_gateway_checkbook_inventory.md`
  - `ma_gateway_gaps.md`

## Quick Start

```bash
cd OpenCheckBookMining
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py --cities ma-gateway-checkbooks --output results_ma_gateway
```

To re-run only surveillance filtering on existing outputs:

```bash
python main.py --cities ma-gateway-surveillance-filter --output results_ma_gateway
```
