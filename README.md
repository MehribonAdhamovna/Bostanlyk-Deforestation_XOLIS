# Bostanlyk Deforestation Monitor — Team Xolis (Uzspace Hackathon 2026, Challenge 4)

This repository contains **two clearly separated implementations** of Team Xolis's solution for **Challenge 4: Deforestation Detection (Bostanlyk District, Tashkent Region, Uzbekistan, 2018–2025)**:

| Folder | Track | Description |
| :--- | :--- | :--- |
| [`manual-version/`](./manual-version/) | **Manual Prototype** | Initial prototype built **manually** by Team Xolis (`app.py` Streamlit UI, `make_dummy_data.py`, `AI_LOG.md`, `requirements.txt`, and original `README.md`). |
| [`ai-assisted-platform/`](./ai-assisted-platform/) | **AI-Assisted Full Platform** | Full **AI-assisted** 10 m satellite monitoring pipeline & interactive web platform (`pipeline/`, `backend/` FastAPI, `frontend/` React + Leaflet, `validation/`, `docs/`, `outputs/`, and `run_pipeline.py`). |

> **Why two folders?**  
> In accordance with Uzspace Hackathon transparency guidelines, we preserved our original manually written prototype in [`manual-version/`](./manual-version/) separately from our full AI-assisted satellite pipeline and web application in [`ai-assisted-platform/`](./ai-assisted-platform/), so reviewers can inspect both tracks independently.

---

## Quick Overview of `ai-assisted-platform/` (Main Submission)
- **AOI:** Bostanlyk District (`4,915.72 km²` / `491,572.44 ha`, 5 non-overlapping valleys/sub-zones).
- **Open Satellite & GIS Sources (Challenge 4 PDF only):** Sentinel-2 L2A (`10 m`/`20 m`, July–August composites), Dynamic World V1 (`10 m`), Sentinel-1 GRD SAR (`20 m`), ESA WorldCover 2021 (`10 m`), Copernicus DEM GLO-30 (`30 m`), Hansen `GFC-2025-v1.13` (`30 m`), NASA FIRMS (`412` hotspots), OpenStreetMap (`11,691` roads, `20` protected parks).
- **Verified Results (2018–2025):**
  - **2018 Tree Cover:** `38,074.58 ha` → **2025 Tree Cover:** `37,594.42 ha`
  - **Final Verified Loss:** **`464.68 ha`** across **`1,658` patches** (`90.4%` / `1,499` small `0.1–0.5 ha` clearings; `1,495/1,499` missed by 30 m Hansen GFC; `r = 0.985` annual correlation).
  - **Shadow Rejection:** `93` steep-slope shadow artifacts (`15.48 ha`) rejected using Copernicus DEM + Sentinel-1 SAR (`64.3%` SAR-confirmed).
  - **60-Point Stratified Validation:** **Precision `80.0%`**, **Recall `92.3%`**, **F1 `85.7%`**, **Overall Accuracy `86.7%`**, **Cohen's Kappa `0.733`**.
  - **Field Action Feature:** **Herder Pasture Relocation** recommender + **Telegram Inspector → Farmer Alert** for overgrazed zones.

See [`ai-assisted-platform/README.md`](./ai-assisted-platform/README.md) for full setup, reproduction commands (`run_pipeline.py`), deliverables, and AI disclosure, and [`manual-version/README.md`](./manual-version/README.md) for the manual prototype.
