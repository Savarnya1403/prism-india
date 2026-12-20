# PRISM India

India-focused research, models and data library. It merges two reverse-engineered references, both mapped
using the REA approach from github.com/morluto/rea:

- **carbonarc.ai/explore-data**: the catalog comes from `GET https://api.carbonarc.co/v2/public-library/data-library`
  (88 assets, 8 sectors, 1 India asset). This becomes the **Data Library**: 84 Indian assets in the same 8 sectors.
- **semianalysis.com**: a WordPress site (`/wp-json/wp/v2/posts`). Its pillars are research, industry models and tools
  (fab map). These become **Research** (17 exhibit notes), **Models** (18 parsed datasets) and the **Fab Map** (12 ISM units, from PIB).

## Data
- `scripts/fetch_live.py` pulls API series: MoSPI eSankhyiki (GDP, CPI, IIP, PLFS), data.gov.in CPCB PM2.5, World Bank, UN Comtrade.
- `scripts/scrape_latest.py` parses the latest publisher documents: OEA WPI and core-industries PDFs, TRAI PDF, PPAC flash report
  and metro fuel prices, CEA dashboard JSON, NFHS-6 fact sheet, GitHub Innovation Graph, AMFI NAV file, RBI notifications.
  No bot protection is bypassed. NPCI, rbidocs, MCA, Vahan and Google Trends are linked, not scraped; UPI is press-reported NPCI data.
- `data/fabmap.json` holds India Semiconductor Mission units, taken from PIB releases only.
- Raw documents are kept in `data/sources/` for audit.

## Databases (scripts/db/, outputs in data/db/ → site/db/)
- `nse.py`: NSE archive files for ~270 sessions. CM bhavcopy (~3,000 stocks), all-indices close with P/E, P/B, yield (169 indices),
  security-wise delivery (60 sessions), participant-wise OI (FII/DII/Pro/Client).
- `amfi.py`: AMFI NAV history, ~8,700 open-ended plans, returns at 1M/3M/6M/1Y/3Y.
- `cea.py`: CEA MERIT all-India demand and generation by source at 2-minute resolution, with spike filtering.
- `sectors.py`: FADA monthly retail (categories, OEM share annexures), TRAI (headlines; operator tables that pass a checksum),
  RBI current rates, PPAC daily metro fuel prices (since 2017).
- `stats.py`: MoSPI CPI sub-groups and states, IIP by industry, GVA by industry; Comtrade HS chapters; ~35 World Bank indicators.
- `alt.py`: Wikipedia page views for NIFTY 100 (guarded article matching), Apple App Store India charts, GDELT news (rate-limited).
- `scripts/insights.py` builds screeners, breadth, sector rotation, positioning, category medians, heatmaps and attention z-scores.

## Research (strategy-exhibit-reporting system)
- `scripts/build_research.py` computes every title and number from the data.
- `scripts/exhibits.py` renders zoned 16:9 pages; `research/validate_layout.py` must pass on every page (59/59 pages at build time).
- `scripts/print_pdfs.py` prints the PDFs.

## Warehouse (scripts/wh/, outputs in warehouse/, not committed)
About 86.7M rows / 615M values in 22 Parquet tables, queryable with DuckDB. `scripts/wh/derive.py` turns it into `site/db/*.json`.
- `nse_wh.py`: NSE equity bhavcopy since 2016, every F&O contract since Jul 2025, indices, MWPL, participant volumes, ban lists.
  Splits/bonuses are inferred from price ratios (audit table `nse_ca_inferred`); rights issues, demergers and dividends are not adjusted.
- `imd_rain.py`: IMD 0.25° daily gridded rainfall 1991-2025 (Pai et al. 2014), aggregated to states.
- `misc_wh.py`: BSE bhavcopy, World Bank WDI bulk (1,400 indicators), MoSPI CPI/WPI items, NAS, PLFS, ASI.
- `nfhs_wh.py`: NFHS-6 state fact sheets. `alt_wh.py`: Wikidata-verified Wikipedia attention, App Store India charts.

## Semiconductor supply chain (scripts/semis/, Fab Map view)
- `registry.py`: hand-curated units, milestones, ownership, 37 supplier/partner/customer links, China export controls and
  known data gaps. Every fact carries a source URL and a credibility tier (A government/official statistics, B company primary,
  C reputable media only where no A/B exists).
- `trade.py`: UN Comtrade India imports/exports by HS6 x partner, 2019-2025, for chips, discretes, fab tools, wafers, gases, metals.
- USGS Mineral Commodity Summaries 2026 data release: world production by country for 15 chip-critical minerals.
- SIA/BCG (May 2024) Exhibit 2 regional value-added shares, parsed by label position (ambiguous rows left out).
- `site_change.py`: Sentinel-2 L2A (AWS Open Data) dry-season roof-like surface around Dholera, Sanand, Jagiroad, Jewar, 2019-2026.
- `derive.py`: joins the above with NSE prices (event study for CG Power, Kaynes) into `site/db/semis.json`.

    git clone https://github.com/Savarnya1403/prism-india && cd prism-india
    ./setup.sh       # Python environment (the only thing not committed)
    ./serve.sh       # http://localhost:8790

Everything else is committed: the site and its data, the DuckDB/Parquet warehouse (`warehouse/`, ~0.6 GB, e.g.
`duckdb -c "select * from 'warehouse/nse_fo/*.parquet' limit 5"`), intermediate databases (`data/db/`), every raw
source document as downloaded (`data/sources/`, ~2 GB, for audit) and build logs. The clone is about 2.7 GB.
`./refresh.sh` fetches only what is new. Set `DATA_GOV_IN_KEY` to use your own data.gov.in key.

## Expansion themes (scripts/quant/expansion.py, Expansion view)
- 22 build-out themes (5G, 6G, fibre/BharatNet, data centres, semiconductors, solar, wind, storage, green hydrogen, transmission,
  smart meters, nuclear, metro, rail, highways, airports, ports, defence, water, city gas, EV, buildings).
- Company links come from each company's own NSE filing: order-win categories plus press releases/updates that announce an
  order, award or L1 position (2019+); rupee order value and % of market cap where stated (`warehouse/expansion_orders`).
- Official roll-out data: CEA monthly installed-capacity reports since 2014-03 (`warehouse/cea_capacity_monthly`, each month
  checked parts = total); PIB (Ministry of Communications) for 5G BTS, state-wise BTS, the 2022 and 2024 spectrum auctions,
  Bharat 6G Vision and 6G R&D grants, optical-fibre route-km; TRAI for operator subscribers.
- Tests: order-win event studies by theme and by order size vs market cap, point-in-time order-winner baskets, order-flow
  surprise vs next-month returns, co-movers, cross-theme correlations; Benjamini-Hochberg at 10%. Note: india-expansion-themes.

## Disclaimer
All data comes from public official, exchange or institutional sources linked on each page. Not investment advice.

## Run
    ./refresh.sh     # everything
    ./serve.sh       # http://localhost:8790
