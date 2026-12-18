#!/usr/bin/env bash
# Full refresh: warehouse → derived databases → research (validated) → PDFs → site.
# Optional env: DATA_GOV_IN_KEY, SKIP_NEWS=1 (GDELT), NSE_EQ_START / NSE_FO_START / BSE_START, IMD_Y0 / IMD_Y1.
set -e
cd "$(dirname "$0")"
PY=.venv/bin/python
# --- warehouse (incremental; cached raw files are reused)
(cd scripts/wh && ../../$PY nse_wh.py fo extras equity && ../../$PY misc_wh.py bse wb cpi wpi nas plfs asi && ../../$PY imd_rain.py && ../../$PY nfhs_wh.py && ../../$PY alt_wh.py)
# --- earlier databases
python3 -I scripts/fetch_live.py "$@"
$PY scripts/scrape_latest.py
python3 -I scripts/db/nse.py; python3 -I scripts/db/amfi.py; python3 -I scripts/db/cea.py
$PY scripts/db/sectors.py; python3 -I scripts/db/stats.py; SKIP_NEWS=${SKIP_NEWS:-} python3 -I scripts/db/alt.py
python3 -I scripts/verify_links.py | tail -7
# --- derived views
python3 -I scripts/insights.py
(cd scripts/wh && ../../$PY derive.py derivs monsoon bse micro wbank alt2 longrun catalog)
$PY scripts/build_research.py
(cd research && ../$PY validate_layout.py india-*.html --json validation.json)
$PY scripts/print_pdfs.py
$PY scripts/build.py
