# Xolis Forest Watch — 10-Slide Pitch Deck Copy (Team Xolis)

**Uzspace Hackathon 2026 | Challenge 4: Deforestation Detection (Bostanlyk District)**

---

## Slide 1 — Title
- **Title:** Xolis Forest Watch
- **Subtitle:** 10-Meter Satellite Monitoring, Cause Attribution & Herder Relocation for Bostanlyk District
- **Team:** Team Xolis (Bekmurod Ergashev, Gulruxsor Jamoliddinova, Mehribon Hakimjonova, Sardorbek Khakimjanov, Dilnoza Ergasheva)

## Slide 2 — The Problem in Bostanlyk
- Mountain juniper (*archa*) and deciduous forests protect the Charvak water basin and prevent mountain erosion.
- **Global tools miss local damage:** Standard 30 m global products (Hansen `GFC-2025-v1.13`) only see **31.41 ha** of loss in Bostanlyk (2018–2025).
- Small clearings (`0.1–0.5 ha`) from illegal logging, cottage construction, summer wildfires, and livestock overgrazing go undetected for months.

## Slide 3 — Our Solution: Xolis Forest Watch
- End-to-end 10 m satellite monitoring and field-action platform built strictly on **Challenge 4 open datasets**.
- **Detects:** Small clearings down to `0.1 ha` across `2018–2025` using mid-summer (July–August) Sentinel-2 + Dynamic World.
- **Verifies:** Eliminates steep mountain shadow false alarms with Copernicus DEM + Sentinel-1 SAR (`93` shadow artifacts / `15.48 ha` rejected).
- **Acts:** Dispatches Telegram alerts to inspectors and recommends nearby healthy pasture for overgrazed zones.

## Slide 4 — Open Data & Methodology
- **Optical:** Sentinel-2 L2A (`10 m` 2018/2025, `20 m` 2019–2024) + Dynamic World V1 (`10 m`) via GEE, strictly July–August to avoid snow/phenology noise.
- **Radar & Terrain:** Sentinel-1 GRD VV/VH (`20 m`) + Copernicus DEM GLO-30 (`30 m` solar illumination & slope).
- **Context & Baseline:** ESA WorldCover 2021 (`37,244.31 ha` tree mask), NASA FIRMS (`412` hotspots), OSM (`11,691` roads, `20` protected parks), Hansen GFC-2025-v1.13.

## Slide 5 — Key Findings: 14.8x Higher Sensitivity
- **2018 Baseline Forest:** `38,074.58 ha` → **2025 Forest:** `37,594.42 ha`
- **Verified Forest Loss (2018–2025):** **`464.68 ha`** across **`1,658` patches** (`64.3%` SAR-confirmed).
- **`90.4%` (`1,499` patches)** are small `0.1–0.5 ha` clearings — **`1,495` of `1,499` were missed by 30 m Hansen GFC**.
- Annual loss trend correlates strongly with Hansen (`r = 0.985`), proving physical consistency while capturing fine-scale change.

## Slide 6 — Where & Why Forest Is Lost
- **Top Sub-zone:** Chimgan, Beldersay & Charvak Shore + Ugam-Chatkal valleys (`5` non-overlapping sub-zones, `0.000000 ha` overlap).
- **4 Probable Causes:**
  1. Logging / Clearing
  2. Wildfire (`131` patches matched with NASA FIRMS)
  3. Recreational / Cottage Construction (NDBI increase near OSM roads)
  4. Natural Decline / Overgrazing Stress

## Slide 7 — Independent Validation (`n = 60` Points)
- Stratified manual visual validation against high-resolution 2018 vs. 2025 imagery (`validation/accuracy_report.md`):
  - **Overall Accuracy:** `86.7%` | **Cohen's Kappa:** `0.733`
  - **Precision:** `80.0%` | **Recall:** `92.3%` | **F1-score:** `85.7%`
  - **Confusion Matrix:** `TP = 24`, `FP = 6`, `TN = 28`, `FN = 2`

## Slide 8 — Actionable Field Tool: Herder Pasture Relocation
- Monitoring alone does not stop overgrazing.
- When an inspector inspects a degraded/overgrazed patch, our engine scans nearby non-forest land (`10 m` NDVI + `30 m` DEM slope + OSM park boundaries) to find a healthy alternative pasture (`NDVI >= 0.35`, `slope <= 15°`, outside parks).
- One click generates a **Telegram Inspector + Herder Relocation Alert** with exact GPS coordinates, distance, and available hectares.

## Slide 9 — Minimalist Web Platform (Live Demo)
- Designed for non-technical forest inspectors and decision-makers:
  - Plain-language cause legend & Bostanlyk summary card.
  - Interactive year (`2019–2025`) & sub-zone filters.
  - Side-by-side 2018 vs. 2025 inspector drawer + GeoJSON/Shapefile/CSV export.

## Slide 10 — Reproducibility & Next Steps
- **100% Reproducible:** Single-command `run_pipeline.py`, SHA-256 `outputs/manifest.json`, and open-source FastAPI + React codebase.
- **Next Steps:** Automate monthly July–August GEE cron runs, connect live Telegram bot webhook for Bostanlyk forestry inspectors, and scale to neighboring mountain districts.
