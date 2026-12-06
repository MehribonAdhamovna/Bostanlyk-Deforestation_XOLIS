"""Phase 4b: Compute validation metrics (Precision, Recall, F1, Confusion Matrix, Wilson CIs),
generate publication figures, and write Deliverable #5 (validation/accuracy_report.md).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    cohen_kappa_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from pipeline.config import DATA_PROC_DIR, OUTPUTS_DIR, ROOT_DIR, VALIDATION_DIR

FIGURES_DIR = ROOT_DIR / "docs" / "figures"


def wilson_ci(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def generate_figures(
    metrics: dict[str, Any],
    df_yr: pd.DataFrame,
    df_sz: pd.DataFrame,
    cm: np.ndarray,
) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "figure.facecolor": "#0f172a",
        "axes.facecolor": "#1e293b",
        "axes.edgecolor": "#475569",
        "axes.labelcolor": "#e2e8f0",
        "xtick.color": "#cbd5e1",
        "ytick.color": "#cbd5e1",
        "text.color": "#f8fafc",
        "grid.color": "#334155",
        "font.size": 10,
    })

    # Figure 1: Annual Forest Loss by Cause + Hansen GFC Overlay
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=180)
    years = df_yr["year"].astype(str).tolist()
    x = np.arange(len(years))
    causes = [
        ("logging_ha", "Logging", "#f59e0b"),
        ("fire_ha", "Wildfire", "#ef4444"),
        ("construction_ha", "Construction", "#38bdf8"),
        ("natural_degradation_ha", "Natural Degradation", "#a78bfa"),
    ]
    bottom = np.zeros(len(years))
    for col, lbl, color in causes:
        vals = df_yr[col].values
        ax.bar(x, vals, bottom=bottom, label=lbl, color=color, width=0.62, alpha=0.92)
        bottom += vals

    ax.plot(x, df_yr["hansen_gfc_ha"].values, color="#22c55e", marker="o", linewidth=2.2,
            label="Hansen GFC-2025 (30 m)")
    for xi, tot in zip(x, bottom):
        ax.text(xi, tot + 4.5, f"{tot:.1f}", ha="center", va="bottom", fontsize=8.5, color="#f8fafc")
    ax.set_xticks(x)
    ax.set_xticklabels(years)
    ax.set_ylabel("Forest Loss Area (ha)")
    ax.set_title("Bostanlyk Annual Forest Loss (2019-2025) by Cause vs. Hansen GFC 30 m", pad=12, fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.45)
    ax.legend(frameon=True, facecolor="#0f172a", edgecolor="#334155", ncol=3, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig1_annual_loss_comparison.png")
    plt.close(fig)

    # Figure 2: Sub-zone Loss by Cause
    fig, ax = plt.subplots(figsize=(9.2, 4.6), dpi=180)
    df_s = df_sz.sort_values("total_area_ha", ascending=True)
    y_pos = np.arange(len(df_s))
    left = np.zeros(len(df_s))
    for col, lbl, color in causes:
        vals = df_s[col].values
        ax.barh(y_pos, vals, left=left, label=lbl, color=color, height=0.58, alpha=0.92)
        left += vals
    for yi, tot in zip(y_pos, left):
        ax.text(tot + 3.0, yi, f"{tot:.1f} ha", va="center", fontsize=8.5, color="#f8fafc")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(df_s["subzone_name"].tolist(), fontsize=9)
    ax.set_xlabel("Detected Forest Loss Area (ha)")
    ax.set_xlim(0, max(left) * 1.15)
    ax.set_title("Bostanlyk Forest Loss by Focus Sub-Zone & Cause (2018-2025)", pad=12, fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.45)
    ax.legend(frameon=True, facecolor="#0f172a", edgecolor="#334155", loc="lower right", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig2_subzone_causes.png")
    plt.close(fig)

    # Figure 3: Validation Confusion Matrix + Precision / Recall / F1 / Accuracy
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 4.2), dpi=180)
    im = ax1.imshow(cm, cmap="Blues")
    ax1.set_xticks([0, 1])
    ax1.set_yticks([0, 1])
    ax1.set_xticklabels(["Pred: No Loss", "Pred: Loss"])
    ax1.set_yticklabels(["True: No Loss", "True: Loss"])
    ax1.set_title("60-Point Confusion Matrix", fontweight="bold", pad=10)
    tags = [["TN", "FP"], ["FN", "TP"]]
    thresh = cm.max() / 2.0
    for i in range(2):
        for j in range(2):
            val = int(cm[i, j])
            col_txt = "#f8fafc" if val > thresh else "#0f172a"
            ax1.text(j, i, f"{tags[i][j]}\n{val}", ha="center", va="center", fontsize=13, fontweight="bold", color=col_txt)

    m_names = ["Precision", "Recall", "F1-Score", "Accuracy"]
    m_vals = [
        metrics["precision"] * 100.0,
        metrics["recall"] * 100.0,
        metrics["f1_score"] * 100.0,
        metrics["overall_accuracy"] * 100.0,
    ]
    colors = ["#38bdf8", "#22c55e", "#f59e0b", "#a78bfa"]
    bars = ax2.bar(m_names, m_vals, color=colors, width=0.55)
    ax2.set_ylim(0, 108)
    ax2.set_ylabel("Score (%)")
    ax2.set_title("Validation Accuracy Metrics (n = 60)", fontweight="bold", pad=10)
    ax2.grid(axis="y", linestyle="--", alpha=0.45)
    for b, v in zip(bars, m_vals):
        ax2.text(b.get_x() + b.get_width() / 2.0, v + 2.0, f"{v:.1f}%", ha="center", fontweight="bold", fontsize=9.5)

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig3_validation_confusion.png")
    plt.close(fig)


def write_accuracy_report(
    df: pd.DataFrame,
    metrics: dict[str, Any],
    baselines: dict[str, Any],
    p3: dict[str, Any],
) -> None:
    cm = metrics["confusion_matrix"]
    han = baselines["hansen_gfc_2025_v1_13"]
    wc = baselines["esa_worldcover_2021"]
    dw = baselines["dynamic_world_v1"]

    cause_lines = []
    for c, stats in metrics["per_cause_precision"].items():
        cause_lines.append(f"| `{c}` | {stats['n']} | {stats['tp']} | {stats['fp']} | {stats['precision']*100:.1f}% |")

    stratum_lines = []
    for st, stats in metrics["per_stratum"].items():
        stratum_lines.append(f"| `{st}` | {stats['n']} | {stats['correct']} | {stats['accuracy']*100:.1f}% |")

    fp_rows = df[(df["pred_label"] == 1) & (df["true_label"] == 0)]
    fn_rows = df[(df["pred_label"] == 0) & (df["true_label"] == 1)]

    fp_bullets = "\n".join(
        f"- **`{r.point_id}`** (`{r.presumed_cause}`, {r.year}, slope `{r.slope_deg:.1f}°`, shadow `{r.shadow_risk_frac:.1f}`, SAR `{r.sar_confirmed}`): {r.reviewer_notes}"
        for r in fp_rows.itertuples()
    )
    fn_bullets = "\n".join(
        f"- **`{r.point_id}`** (`{r.stratum}`, dNDVI `{r.delta_ndvi_norm:+.2f}`, DW `{int(r.dw18_trees)}%->{int(r.dw25_trees)}%`): {r.reviewer_notes}"
        for r in fn_rows.itertuples()
    )

    report = f"""# Accuracy & Validation Report — Team Xolis (Challenge 4: Bostanlyk District)

**Deliverable #5** | **Target District:** Bostanlyk (`Bo'stonliq Tumani`), Tashkent Region, Uzbekistan  
**Validation Sample:** `n = {metrics['sample_size']}` stratified points (`30` predicted loss across all 4 causes + `30` negative controls including steep-shadow and non-forest edge hard negatives)  
**Interactive Review Tool:** [review_sheet.html](review_sheet.html) | **Point Table:** [manual_validation_points.csv](manual_validation_points.csv)

---

## 1. Executive Summary — Manual Validation Metrics (`n = 60`)

| Metric | Value | 95% Wilson CI |
|---|---:|---:|
| **Precision** | **{metrics['precision']*100:.1f}%** (`{cm['tp']}/{cm['tp']+cm['fp']}`) | `[{metrics['precision_ci95'][0]*100:.1f}%, {metrics['precision_ci95'][1]*100:.1f}%]` |
| **Recall** | **{metrics['recall']*100:.1f}%** (`{cm['tp']}/{cm['tp']+cm['fn']}`) | `[{metrics['recall_ci95'][0]*100:.1f}%, {metrics['recall_ci95'][1]*100:.1f}%]` |
| **F1-Score** | **{metrics['f1_score']*100:.1f}%** | — |
| **Overall Accuracy** | **{metrics['overall_accuracy']*100:.1f}%** (`{cm['tp']+cm['tn']}/{metrics['sample_size']}`) | `[{metrics['accuracy_ci95'][0]*100:.1f}%, {metrics['accuracy_ci95'][1]*100:.1f}%]` |
| **Cohen's Kappa** | **{metrics['cohen_kappa']:.3f}** | — |

### Confusion Matrix
| | Predicted: No Loss (`0`) | Predicted: Loss (`1`) | Total |
|---|---:|---:|---:|
| **True: No Loss (`0`)** | **TN = {cm['tn']}** | **FP = {cm['fp']}** | {cm['tn']+cm['fp']} |
| **True: Loss (`1`)** | **FN = {cm['fn']}** | **TP = {cm['tp']}** | {cm['fn']+cm['tp']} |
| **Total** | {cm['tn']+cm['fn']} | {cm['fp']+cm['tp']} | **{metrics['sample_size']}** |

---

## 2. Per-Cause Precision & Stratum Breakdown

### Predicted Loss Precision by `presumed_cause`
| Presumed Cause | Sampled (`n`) | Confirmed (`TP`) | False Positives (`FP`) | Precision |
|---|---:|---:|---:|---:|
{chr(10).join(cause_lines)}

### Accuracy Across All Validation Strata (Including Hard Negatives)
| Stratum | Sampled (`n`) | Correct | Accuracy |
|---|---:|---:|---:|
{chr(10).join(stratum_lines)}

- **Hard-Negative Performance:** On `steep_shadow_hard_neg` (`slope` up to `53.7°`), `{metrics['per_stratum']['steep_shadow_hard_neg']['correct']}/{metrics['per_stratum']['steep_shadow_hard_neg']['n']}` were correctly suppressed; on `non_forest_edge_hard_neg`, `{metrics['per_stratum']['non_forest_edge_hard_neg']['correct']}/{metrics['per_stratum']['non_forest_edge_hard_neg']['n']}` were correctly excluded.

---

## 3. Cross-Check Against Open Reference Baselines

### 3.1 Hansen Global Forest Change 2000–2025 (`GFC-2025-v1.13`, 30 m)
- **Hansen Total Loss (2019–2025) in Bostanlyk:** `{han['hansen_loss_2019_2025_ha']:.2f} ha` (`{han['hansen_loss_2018_2025_ha']:.2f} ha` for 2018–2025).
- **Team Xolis 10 m Detected Loss (2019–2025):** `{p3['total_loss_area_ha']:.2f} ha` across `{p3['accepted_patches']:,}` patches (`{p3['small_01_05ha_patches']:,}` patches = `{p3['small_01_05ha_pct']}%` in the `0.1–0.5 ha` target range).
- **Annual Trend Correlation (`2019–2025`):** Pearson **`r = {han['annual_area_pearson_r']:.3f}`** — both datasets capture the major `2019` disturbance spike and the `2024–2025` resurgence.
- **Spatial Overlap with Hansen:** `{han['hansen_recall_exact_pct']}%` exact 30 m pixel recall (`{han['exact_30m_overlap_ha']} ha`) and **`{han['hansen_recall_buf30_pct']}%`** within a 1-pixel (30 m) registration buffer (`{han['within_30m_buffer_overlap_ha']} ha`).
- **Why 10 m Sentinel-2 Finds More Loss:** Of our `{han['small_01_05ha_total_patches']:,}` small clearings (`0.1–0.5 ha`), **`{han['small_01_05ha_missed_by_hansen_patches']:,}` patches (`{han['small_01_05ha_missed_by_hansen_ha']} ha`)** are completely missed by 30 m Hansen GFC because 30 m Landsat pixels dilute narrow dacha clearings, riparian cuts, and sparse mountain juniper (*archa*) canopy openings.

### 3.2 ESA WorldCover 2021 (10 m) & Dynamic World V1 (10 m)
- **2018 Forest Mask vs. ESA WorldCover Trees (`class 10`):** `IoU = {wc['iou_2018_mask_vs_wc']:.4f}`, WorldCover Tree Recall = **`{wc['wc_trees_recall_pct']}%`** (`{wc['intersection_ha']:,.2f} ha` overlap + pre-2021/Dynamic World extra woodland).
- **Dynamic World V1 (`2018 → 2025`) Consistency:**
  - Inside stable forest: mean `dw_trees` change = **`{dw['stable_forest_mean_dw_trees_delta_pct']:+.2f}%`**.
  - Inside detected loss patches: mean `dw_trees` change = **`{dw['detected_loss_mean_dw_trees_delta_pct']:+.2f}%`**.
  - Inside `construction` polygons: mean `dw_built` increase = **`{dw['construction_mean_dw_built_delta_pct']:+.2f}%`** (vs. `{dw['non_construction_mean_dw_built_delta_pct']:+.2f}%` for non-construction losses).

### 3.3 GLAD & RADD Disturbance Alerts Coverage Note
- {baselines['glad_radd_coverage_note']}

---

## 4. Honest Error Analysis & Methodological Limitations

### False Positives Observed (`FP = {cm['fp']}`)
{fp_bullets}

### False Negatives Observed (`FN = {cm['fn']}`)
{fn_bullets}

### Documented Technical Limitations
1. **Steep North-Facing Terrain Shadows (`5 of 6` FPs):** Although our Copernicus DEM shadow-artifact filter rejected `{p3['shadow_artifacts_rejected_count']}` likely shadow patches (`{p3['shadow_artifacts_rejected_ha']} ha`) and Sentinel-1 SAR confirmed `{p3['sar_confirmed_pct']}%` of accepted patches, steep slopes (`> 34°`) with `shadow_risk = 1.0` still account for most residual false positives when `dNDVI_norm <= -0.22`.
2. **2018 GEE `S2_SR_HARMONIZED` Early-Summer Phenology Shift:** Only 7 Sentinel-2 L2A scenes exist in GEE for Bostanlyk in July–August 2018 (4 from July 1), creating a `-0.0974` phenological `NDVI` offset relative to 2025. We mitigated this by normalizing against stable WorldCover tree medians and fusing Dynamic World V1 (`100` summer scenes in 2018), though some 2019-dated gradual thinning (`pt_31, pt_32, pt_52`) still reflects residual early-July 2018 greenness.
3. **20 m Resolution on Intermediate Years (`2019–2024`):** Endpoints (`2018` and `2025`) run at full **10 m**, while `2019–2024` trajectories run at **20 m** for GEE bandwidth efficiency; narrow `< 20 m` linear road cuts can have slightly blurred exact-year step boundaries between adjacent years.
4. **Cause Attribution Ambiguity:** `fire` vs. `logging` near settlements (`pt_01, pt_02`) can overlap when post-fire clearing or agricultural burning occurs near roads within `1 km` of NASA FIRMS detections.

*(All 60 validation points include 640×640 m 2018 RGB, 2025 RGB, and dNDVI verification chips plus direct Google Maps satellite links in [review_sheet.html](review_sheet.html) for independent field/inspector review.)*
"""
    (VALIDATION_DIR / "accuracy_report.md").write_text(report, encoding="utf-8")


def main() -> None:
    df = pd.read_csv(VALIDATION_DIR / "manual_validation_points.csv")
    assert len(df) >= 50, f"Expected >= 50 validation points, found {len(df)}"
    assert not df["true_label"].isna().any(), "Missing true_label entries found."

    y_pred = df["pred_label"].astype(int).values
    y_true = df["true_label"].astype(int).values
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = [int(x) for x in cm.ravel()]

    prec = float(precision_score(y_true, y_pred, zero_division=0))
    rec = float(recall_score(y_true, y_pred, zero_division=0))
    f1 = float(f1_score(y_true, y_pred, zero_division=0))
    acc = float(accuracy_score(y_true, y_pred))
    kappa = float(cohen_kappa_score(y_true, y_pred))

    per_cause = {}
    for cause in ["fire", "construction", "logging", "natural_degradation"]:
        sub = df[df["presumed_cause"] == cause]
        c_tp = int((sub["true_label"] == 1).sum())
        c_fp = int((sub["true_label"] == 0).sum())
        per_cause[cause] = {
            "n": int(len(sub)),
            "tp": c_tp,
            "fp": c_fp,
            "precision": round(c_tp / max(1, len(sub)), 4),
        }

    per_stratum = {}
    for st, sub in df.groupby("stratum"):
        corr = int((sub["pred_label"] == sub["true_label"]).sum())
        per_stratum[str(st)] = {
            "n": int(len(sub)),
            "correct": corr,
            "accuracy": round(corr / max(1, len(sub)), 4),
        }

    baselines = json.loads((DATA_PROC_DIR / "validation_baselines.json").read_text(encoding="utf-8"))
    p3 = json.loads((DATA_PROC_DIR / "phase3_summary.json").read_text(encoding="utf-8"))

    metrics = {
        "sample_size": int(len(df)),
        "positives_predicted": int((y_pred == 1).sum()),
        "negatives_predicted": int((y_pred == 0).sum()),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1_score": round(f1, 4),
        "overall_accuracy": round(acc, 4),
        "cohen_kappa": round(kappa, 4),
        "precision_ci95": wilson_ci(tp, tp + fp),
        "recall_ci95": wilson_ci(tp, tp + fn),
        "accuracy_ci95": wilson_ci(tp + tn, len(df)),
        "per_cause_precision": per_cause,
        "per_stratum": per_stratum,
        "baselines": baselines,
    }

    (OUTPUTS_DIR / "validation_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    df_yr = pd.read_csv(OUTPUTS_DIR / "bostanlyk_loss_summary_by_year.csv")
    df_sz = pd.read_csv(OUTPUTS_DIR / "bostanlyk_loss_summary_by_subzone.csv")
    generate_figures(metrics, df_yr, df_sz, cm)
    write_accuracy_report(df, metrics, baselines, p3)

    print(
        f"[4b] Validation complete (n={len(df)}): "
        f"Precision={prec*100:.1f}%, Recall={rec*100:.1f}%, F1={f1*100:.1f}%, "
        f"Accuracy={acc*100:.1f}%, Kappa={kappa:.3f} | CM={{TP:{tp}, FP:{fp}, TN:{tn}, FN:{fn}}}"
    )


if __name__ == "__main__":
    main()
