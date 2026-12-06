# Accuracy & Validation Report — Team Xolis (Challenge 4: Bostanlyk District)

**Deliverable #5** | **Target District:** Bostanlyk (`Bo'stonliq Tumani`), Tashkent Region, Uzbekistan  
**Validation Sample:** `n = 60` stratified points (`30` predicted loss across all 4 causes + `30` negative controls including steep-shadow and non-forest edge hard negatives)  
**Interactive Review Tool:** [review_sheet.html](review_sheet.html) | **Point Table:** [manual_validation_points.csv](manual_validation_points.csv)

---

## 1. Executive Summary — Manual Validation Metrics (`n = 60`)

| Metric | Value | 95% Wilson CI |
|---|---:|---:|
| **Precision** | **80.0%** (`24/30`) | `[62.7%, 90.5%]` |
| **Recall** | **92.3%** (`24/26`) | `[75.9%, 97.9%]` |
| **F1-Score** | **85.7%** | — |
| **Overall Accuracy** | **86.7%** (`52/60`) | `[75.8%, 93.1%]` |
| **Cohen's Kappa** | **0.733** | — |

### Confusion Matrix
| | Predicted: No Loss (`0`) | Predicted: Loss (`1`) | Total |
|---|---:|---:|---:|
| **True: No Loss (`0`)** | **TN = 28** | **FP = 6** | 34 |
| **True: Loss (`1`)** | **FN = 2** | **TP = 24** | 26 |
| **Total** | 30 | 30 | **60** |

---

## 2. Per-Cause Precision & Stratum Breakdown

### Predicted Loss Precision by `presumed_cause`
| Presumed Cause | Sampled (`n`) | Confirmed (`TP`) | False Positives (`FP`) | Precision |
|---|---:|---:|---:|---:|
| `fire` | 8 | 8 | 0 | 100.0% |
| `construction` | 8 | 8 | 0 | 100.0% |
| `logging` | 10 | 6 | 4 | 60.0% |
| `natural_degradation` | 4 | 2 | 2 | 50.0% |

### Accuracy Across All Validation Strata (Including Hard Negatives)
| Stratum | Sampled (`n`) | Correct | Accuracy |
|---|---:|---:|---:|
| `loss_construction` | 8 | 8 | 100.0% |
| `loss_fire` | 8 | 8 | 100.0% |
| `loss_logging` | 10 | 6 | 60.0% |
| `loss_natural_degradation` | 4 | 2 | 50.0% |
| `non_forest_edge_hard_neg` | 6 | 6 | 100.0% |
| `stable_forest` | 18 | 17 | 94.4% |
| `steep_shadow_hard_neg` | 6 | 5 | 83.3% |

- **Hard-Negative Performance:** On `steep_shadow_hard_neg` (`slope` up to `53.7°`), `5/6` were correctly suppressed; on `non_forest_edge_hard_neg`, `6/6` were correctly excluded.

---

## 3. Cross-Check Against Open Reference Baselines

### 3.1 Hansen Global Forest Change 2000–2025 (`GFC-2025-v1.13`, 30 m)
- **Hansen Total Loss (2019–2025) in Bostanlyk:** `30.78 ha` (`31.41 ha` for 2018–2025).
- **Team Xolis 10 m Detected Loss (2019–2025):** `464.68 ha` across `1,658` patches (`1,499` patches = `90.4%` in the `0.1–0.5 ha` target range).
- **Annual Trend Correlation (`2019–2025`):** Pearson **`r = 0.985`** — both datasets capture the major `2019` disturbance spike and the `2024–2025` resurgence.
- **Spatial Overlap with Hansen:** `42.1%` exact 30 m pixel recall (`12.96 ha`) and **`57.0%`** within a 1-pixel (30 m) registration buffer (`17.55 ha`).
- **Why 10 m Sentinel-2 Finds More Loss:** Of our `1,499` small clearings (`0.1–0.5 ha`), **`1,495` patches (`274.54 ha`)** are completely missed by 30 m Hansen GFC because 30 m Landsat pixels dilute narrow dacha clearings, riparian cuts, and sparse mountain juniper (*archa*) canopy openings.

### 3.2 ESA WorldCover 2021 (10 m) & Dynamic World V1 (10 m)
- **2018 Forest Mask vs. ESA WorldCover Trees (`class 10`):** `IoU = 0.9640`, WorldCover Tree Recall = **`99.29%`** (`36,958.74 ha` overlap + pre-2021/Dynamic World extra woodland).
- **Dynamic World V1 (`2018 → 2025`) Consistency:**
  - Inside stable forest: mean `dw_trees` change = **`+3.70%`**.
  - Inside detected loss patches: mean `dw_trees` change = **`-8.92%`**.
  - Inside `construction` polygons: mean `dw_built` increase = **`+19.50%`** (vs. `+0.93%` for non-construction losses).

### 3.3 GLAD & RADD Disturbance Alerts Coverage Note
- Per Challenge 4 PDF Section 5, GLAD/RADD alerts are primarily calibrated for humid tropical and primary forest biomes; absence of GLAD/RADD alerts in temperate semi-arid mountain juniper/deciduous forests of Bostanlyk does not establish absence of forest loss.

---

## 4. Honest Error Analysis & Methodological Limitations

### False Positives Observed (`FP = 6`)
- **`pt_16`** (`logging`, 2025, slope `18.7°`, shadow `0.0`, SAR `False`): FP: Sparse valley shrub/grass phenology (DW trees 5%->4%); no distinct tree canopy loss
- **`pt_28`** (`natural_degradation`, 2025, slope `46.1°`, shadow `1.0`, SAR `False`): FP: Steep 46.1-deg shadowed slope (shadow=1.0, no SAR); uniform slope drying not distinct clearing
- **`pt_31`** (`natural_degradation`, 2019, slope `38.5°`, shadow `1.0`, SAR `True`): FP: Steep 38.5-deg shadowed slope (shadow=1.0, DW trees rose 24%->26%); false positive
- **`pt_32`** (`logging`, 2019, slope `35.3°`, shadow `1.0`, SAR `False`): FP: Diffuse browning on 35.3-deg shadowed slope without SAR confirmation or sharp scar
- **`pt_52`** (`logging`, 2019, slope `34.8°`, shadow `1.0`, SAR `False`): FP: Steep shadowed slope (shadow=1.0, DW trees rose 22%->28%, no SAR); seasonal/shadow artifact
- **`pt_54`** (`logging`, 2019, slope `42.8°`, shadow `1.0`, SAR `True`): FP: Steep 42.8-deg shadowed ridge (shadow=1.0, DW flat 23%->22%); terrain/cloud-edge artifact

### False Negatives Observed (`FN = 2`)
- **`pt_37`** (`steep_shadow_hard_neg`, dNDVI `-0.39`, DW `55%->35%`): FN: Real small canopy thinning/clearing visible on slope (dNDVI=-0.39, DW 55%->35%) missed by MMU/shadow mask
- **`pt_41`** (`stable_forest`, dNDVI `-0.33`, DW `30%->4%`): FN: Clear valley tree/orchard plot cleared to bare soil (dNDVI=-0.33, DW 30%->4%) missed by WC/dNBR filter

### Documented Technical Limitations
1. **Steep North-Facing Terrain Shadows (`5 of 6` FPs):** Although our Copernicus DEM shadow-artifact filter rejected `93` likely shadow patches (`15.48 ha`) and Sentinel-1 SAR confirmed `64.3%` of accepted patches, steep slopes (`> 34°`) with `shadow_risk = 1.0` still account for most residual false positives when `dNDVI_norm <= -0.22`.
2. **2018 GEE `S2_SR_HARMONIZED` Early-Summer Phenology Shift:** Only 7 Sentinel-2 L2A scenes exist in GEE for Bostanlyk in July–August 2018 (4 from July 1), creating a `-0.0974` phenological `NDVI` offset relative to 2025. We mitigated this by normalizing against stable WorldCover tree medians and fusing Dynamic World V1 (`100` summer scenes in 2018), though some 2019-dated gradual thinning (`pt_31, pt_32, pt_52`) still reflects residual early-July 2018 greenness.
3. **20 m Resolution on Intermediate Years (`2019–2024`):** Endpoints (`2018` and `2025`) run at full **10 m**, while `2019–2024` trajectories run at **20 m** for GEE bandwidth efficiency; narrow `< 20 m` linear road cuts can have slightly blurred exact-year step boundaries between adjacent years.
4. **Cause Attribution Ambiguity:** `fire` vs. `logging` near settlements (`pt_01, pt_02`) can overlap when post-fire clearing or agricultural burning occurs near roads within `1 km` of NASA FIRMS detections.

*(All 60 validation points include 640×640 m 2018 RGB, 2025 RGB, and dNDVI verification chips plus direct Google Maps satellite links in [review_sheet.html](review_sheet.html) for independent field/inspector review.)*
