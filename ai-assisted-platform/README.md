# Team Xolis — Bostanlyk Forest Loss & Degradation Monitor

**Uzspace Hackathon 2026 | Challenge 4: Deforestation Detection — Satellite Monitoring of Forest Loss and Degradation**  
**Target Area:** Bostanlyk District, Tashkent Region, Uzbekistan (`4,915.72 km²` / `491,572.44 ha` across 5 non-overlapping sub-zones: Pskem Valley, Koksu Valley, Chatkal Valley, Chimgan/Beldersay/Charvak Shore, and Ugam Valley & Other)

---

## 1. Team Name & Selected Challenge
- **Team Name:** Team Xolis
- **Selected Challenge:** Challenge 4 — *Deforestation Detection: Satellite Monitoring of Forest Loss and Degradation*
- **Target District:** Bostanlyk District (`Bo'stonliq Tumani`), Tashkent Region, Uzbekistan

## 2. Team Members & Roles
- **Bekmurod Ergashev (Captain)** — Team Leader, Product Manager & Data Analyst (Tashkent State University of Economics, TSUE)
- **Gulruxsor Jamoliddinova** — AI & Python Backend Engineer (New Uzbekistan University)
- **Mehribon Hakimjonova** — Quantitative & Geospatial Data Analyst (New Uzbekistan University)
- **Sardorbek Khakimjanov** — Product Designer & UX Lead (Central Asian University)
- **Dilnoza Ergasheva** — Cybersecurity & Data Integrity Specialist (Najot Ta'lim)

## 3. Project Description & Proposed Solution
Mountain juniper (*archa*) and deciduous forests cover less than 8% of Uzbekistan's territory, playing a critical role in Charvak basin water protection and erosion control. In Bostanlyk district, illegal logging, recreational/cottage construction, livestock overgrazing, and summer wildfires threaten forest ecosystems while ground inspections lag by months.

Team Xolis built **Xolis Forest Watch**, an end-to-end satellite monitoring, attribution, and field-response platform that:
1. Detects forest cover and **small-scale forest loss (`0.1–0.5 ha`)** between **2018 and 2025** at **10 m resolution** using strictly **mid-summer (July–August)** Sentinel-2 L2A composites and Dynamic World V1 tree-cover probabilities:
   - **2018 baseline tree cover:** `38,074.58 ha` | **2025 tree cover:** `37,594.42 ha`
   - **Final verified loss (2018–2025):** **`464.68 ha`** across **`1,658` patches** (of which **`1,499` patches / `90.4%`** are `0.1–0.5 ha` small clearings, and **`1,495/1,499`** were missed by 30 m Hansen GFC-2025-v1.13).
2. Suppresses steep north-facing mountain shadow false positives using **Copernicus DEM GLO-30** solar illumination masks and **Sentinel-1 GRD SAR** backscatter verification (`93` shadow artifacts / `15.48 ha` rejected; `64.3%` of accepted patches SAR-confirmed).
3. Dates loss events annually (`2019–2025`) and classifies probable causes (**Logging / Clearing**, **Wildfire**, **Construction**, **Natural Decline**) by combining spectral indices (`NDVI`, `NBR`/`dNBR`, `NDBI`) with **NASA FIRMS** (`131` FIRMS-matched patches) and **OpenStreetMap** road proximity (`11,691` segments).
4. **Actionable Field Response — Herder Pasture Relocation & Telegram Alert:** For degraded/overgrazed forest patches, the backend evaluates nearby non-forest open grassland (`NDVI >= 0.35`, gentle slope `<= 15°`, outside protected park polygons) and suggests a concrete relocation coordinate (`lat/lon`, distance, available hectares, slope, NDVI). Inspectors can dispatch a single Telegram alert containing both the forest-loss evidence and a **Grazing Relocation Directive** to forward directly to the herder/farmer.

## 4. Methodology & Open Data Sources
All datasets strictly follow the Challenge 4 open reference specification:
- **Sentinel-2 L2A (`10 m` / `20 m`, 2018–2025):** Mid-summer (July–August) cloud/snow-masked (`SCL` + `QA60`) composites via Google Earth Engine (`COPERNICUS/S2_SR_HARMONIZED`).
- **Dynamic World V1 (`10 m`, 2018 & 2025):** Mid-summer tree-cover probability (`GOOGLE/DYNAMICWORLD/V1`) via Google Earth Engine.
- **Sentinel-1 GRD SAR (`20 m`, 2018 & 2025):** Summer VV/VH backscatter cross-verification (`COPERNICUS/S1_GRD`) via Google Earth Engine.
- **Hansen Global Forest Change (`GFC-2025-v1.13`, `30 m`):** `treecover2000` and `lossyear` baseline comparison via UMD GLAD public GeoTIFFs (`r = 0.985` annual correlation with Xolis, while Xolis detects `14.8x` more area: `464.68 ha` vs `31.41 ha`).
- **ESA WorldCover 2021 (`10 m`):** Tree cover (`class 10`, `37,244.31 ha`) reference mask via Microsoft Planetary Computer (`esa-worldcover`).
- **Copernicus DEM GLO-30 (`30 m`):** Elevation (`566.6–4,384.2 m`), slope, aspect, and July–August solar illumination mask via Planetary Computer (`cop-dem-glo-30`).
- **NASA FIRMS Archive (MODIS & VIIRS S-NPP, 2018–2025):** `412` active fire hotspots inside Bostanlyk (`firms.modaps.eosdis.nasa.gov`).
- **OpenStreetMap Uzbekistan (Geofabrik):** District boundary (`relation 2120216`), `20` Ugam-Chatkal protected area polygons, and `11,691` road/trail segments (`uzbekistan-latest.osm.pbf`).

## 5. Software Dependencies & Installation
- **Python:** 3.12+ (managed via `uv` in `.venv`)
- **Frontend:** Node.js 18+ (`frontend/` Vite + React + TypeScript + Leaflet)

### Setup
```bash
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
cd frontend && npm install && npm run build
```

## 6. Instructions for Running & Reproducing Results
### Run Full Pipeline (Phases 1–4) + Provenance Manifest
```bash
.venv/Scripts/python.exe run_pipeline.py
```
To regenerate `outputs/manifest.json` (with SHA-256 hashes of all deliverables) from existing outputs without re-fetching GEE/STAC data:
```bash
.venv/Scripts/python.exe run_pipeline.py --manifest-only
```

### Individual Phase Commands
```bash
.venv/Scripts/python.exe -m pipeline.phase1_fetch_auxiliary
.venv/Scripts/python.exe -m pipeline.phase2_gee_composites
.venv/Scripts/python.exe -m pipeline.phase3_detect_and_classify
.venv/Scripts/python.exe -m validation.compute_metrics
```

### Launch Interactive Web App (FastAPI + Built Frontend)
```bash
.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000/` in a browser.

### Key Deliverables & Verified Validation Metrics
- **Outputs:** `outputs/bostanlyk_tree_cover_2018.tif`, `bostanlyk_tree_cover_2025.tif`, `bostanlyk_ndvi_diff_2018_2025.tif`, `bostanlyk_loss_2018_2025_min.tif`, `bostanlyk_loss_year_2019_2025.tif`, `bostanlyk_forest_loss.geojson`, `bostanlyk_forest_loss_shp.zip`, `bostanlyk_loss_summary.csv`, `bostanlyk_loss_summary_by_year.csv`, `bostanlyk_loss_summary_by_subzone.csv`, `outputs/validation_metrics.json`, `outputs/manifest.json`.
- **Manual Validation (`n = 60` stratified points, `validation/accuracy_report.md`):**
  - **Precision:** `80.0%` | **Recall:** `92.3%` | **F1-score:** `85.7%`
  - **Overall Accuracy:** `86.7%` | **Cohen's Kappa:** `0.733` (`TP=24, FP=6, TN=28, FN=2`)

## 7. Disclosure of Significant AI-Assisted Components
In accordance with Uzspace Hackathon AI transparency rules:
- AI coding assistance was used to scaffold Python geospatial/API modules, React/Leaflet UI components, and draft documentation.
- All challenge framing, Bostanlyk focus sub-zone definitions, EO thresholding/validation choices, manual high-resolution point verification (`n = 60`), error analysis, and presentation materials were reviewed, executed, and validated on real satellite data by Team Xolis.
