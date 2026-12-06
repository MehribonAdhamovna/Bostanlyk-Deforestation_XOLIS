# Xolis Forest Watch — Video & Live Demo Script (≤ 3 Minutes)

**Target Duration:** 2 minutes 45 seconds  
**Live App URL:** `http://127.0.0.1:8000/`

---

## 0:00 – 0:30 | Hook & Problem (30s)
> "Bostanlyk's mountain juniper and deciduous forests protect the Charvak water basin, which supplies Tashkent. Yet standard 30-meter global satellite maps like Hansen GFC only detect **31.4 hectares** of forest loss here between 2018 and 2025 — missing almost all small clearings, illegal logging, cottage construction, and overgrazing patches. We built **Xolis Forest Watch** to give Bostanlyk inspectors 10-meter visibility and an immediate field action workflow."

## 0:30 – 1:15 | Live Map & Minimalist UI Walkthrough (45s)
- **Show:** Full-screen `Xolis Forest Watch` map at `1440×900` (`Chimgan & Charvak` or full Bostanlyk view).
- **Point out:**
  - Summary card: **`1,658` loss patches / `464.68 ha` lost**, with **`1,499` small clearings (`0.1–0.5 ha`)** — `90.4%` of all events.
  - Plain-language legend: **Logging / Clearing**, **Wildfire**, **Construction**, **Natural Decline**.
  - Filter by **Area** (`Chimgan & Charvak`) and toggle **Protected parks** / **NASA fire hotspots** so non-technical users immediately see where protected zones and fire events overlap.

## 1:15 – 1:55 | Evidence, Validation & Charts (40s)
- **Click:** `Accuracy & trends` button in the top bar.
- **Show the 3 verification figures:**
  1. `fig3_validation_confusion.png` — `60` manually inspected validation points: **`86.7%` overall accuracy, `85.7%` F1-score, `92.3%` recall**.
  2. `fig1_annual_loss_comparison.png` — Annual correlation `r = 0.985` with Hansen GFC-2025-v1.13, while Xolis catches `1,495` of `1,499` small `0.1–0.5 ha` patches missed at 30 m.
  3. `fig2_subzone_causes.png` — Sub-zone breakdown across Bostanlyk's 5 valleys, with `93` mountain shadow false alarms rejected using Copernicus DEM + Sentinel-1 SAR.
- **Close modal.**

## 1:55 – 2:35 | Inspector Drawer + Herder Pasture Relocation & Telegram Alert (40s)
- **Click:** A loss polygon on the map (e.g., Patch `#741` in `Chimgan & Charvak`).
- **Show:**
  - 2018 vs. 2025 forest health trend, road distance, slope, and SAR/FIRMS verification.
  - **Compact Herder Pasture Relocation block:** *"When degradation is driven by livestock overgrazing, the engine scans nearby non-forest grassland outside protected parks and recommends a healthy relocation site — here, `1.6 km` away with `NDVI 0.737` and a gentle `6.3°` slope."*
- **Action:** Type a farmer name (optional) and click **`Send inspector + herder move alert`**.
- **Show:** Instant Telegram alert preview containing both the forest-loss evidence and the **Grazing Relocation Directive** + Google Maps link for the farmer.

## 2:35 – 2:45 | Close (10s)
> "Built strictly on Challenge 4 open satellite data, validated on 60 ground-truth points, and reproducible with a single command (`run_pipeline.py`). Thank you — Team Xolis."
