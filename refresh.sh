#!/usr/bin/env bash
# Full refresh: warehouse → derived databases → research (validated) → PDFs → site.
# Optional env: SKIP_SAT=1 (Sentinel-2 site series, ~30 min), DATA_GOV_IN_KEY, SKIP_NEWS=1 (GDELT), NSE_EQ_START / NSE_FO_START / BSE_START, IMD_Y0 / IMD_Y1.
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
# --- semiconductor supply chain (registry is hand-curated and source-linked; trade + satellite are fetched)
$PY scripts/semis/registry.py && $PY scripts/semis/trade.py
if [ -z "${SKIP_SAT:-}" ]; then for w in dholera sanand jagiroad jewar; do $PY scripts/semis/site_change.py $w & done; wait; $PY scripts/semis/site_change.py merge; fi
$PY scripts/semis/derive.py
# --- satellite alternative data (incremental): FIRMS fires (run daily to grow history), CWC weekly bulletins, Sentinel-2 site monitors
$PY scripts/sat/fires.py; $PY scripts/sat/cwc.py
if [ -z "${SKIP_SAT:-}" ]; then $PY scripts/sat/engine.py --workers=30; fi
$PY scripts/sat/derive.py
# --- events & mobility (incremental): OpenSky snapshot, NSE deals, mandi prices, USGS, GDACS, DGCA, GDELT daily files
$PY scripts/events/fetch.py && $PY scripts/events/derive.py
# --- fundamentals (CGA subsidies, FDA, ClinicalTrials.gov, SEC, Pink Sheet, NASA POWER), factor models, metro growth grid
$PY scripts/alt2/fetch.py && $PY scripts/alt2/derive.py && $PY scripts/quant/factors.py
if [ -z "${SKIP_SAT:-}" ]; then $PY scripts/sat/urban.py; $PY scripts/sat/derive.py; fi
# --- trading proxies: NSE archives (incremental), PortWatch, Comtrade monthly, AMFI, BIS, Tranco, NASA RE; MODIS and Landsat thermal grids
$PY scripts/alt3/nse_hist.py poi fiistats mto pr && $PY scripts/alt3/fetch.py
if [ -z "${SKIP_SAT:-}" ]; then $PY scripts/alt3/modis.py ndvi; $PY scripts/alt3/modis.py lst; $PY scripts/alt3/thermal.py; fi
$PY scripts/alt3/derive.py
$PY scripts/wh/normalize.py          # one schema per table across backfilled partitions
$PY scripts/alt4/fetch.py nse_lists cboe treasury ecb comtrade_oil wiki ports firms   # shipping, fires, attention, cross-asset
$PY scripts/alt4/ppac.py && $PY scripts/alt4/derive.py   # PPAC oil statistics; FIRMS fire summaries
$PY scripts/wh/normalize.py
$PY scripts/quant/tests.py            # quant test battery -> site/db/quant_tests.json, warehouse/quant_tests
$PY scripts/quant/pead.py             # post-earnings drift deep dive -> site/db/pead.json
$PY scripts/quant/oil.py              # oil supply chain and factor tests -> site/db/oil.json
$PY scripts/quant/corr.py             # betas, peers, clusters, sensitivities, regimes, pairs -> site/db/corr.json
$PY scripts/quant/expansion.py        # build-out themes: CEA capacity, 5G/6G (PIB), order filings, event tests -> site/db/expansion.json
$PY scripts/build_research.py
(cd research && ../$PY validate_layout.py india-*.html --json validation.json)
$PY scripts/print_pdfs.py
$PY scripts/build.py
