"""Phase 4a: Generate reference baseline comparisons, 60-point stratified validation sample,
2018 vs. 2025 visual verification chips, 6 contact sheets, and interactive HTML review sheet.
"""

from __future__ import annotations

import base64
import html
import json
import math
from pathlib import Path
from typing import Any

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
import rasterio
from rasterio.windows import Window
from scipy import ndimage

from pipeline.config import (
    CRS_UTM,
    CRS_WGS84,
    DATA_PROC_DIR,
    OUTPUTS_DIR,
    VALIDATION_DIR,
)

CHIPS_DIR = VALIDATION_DIR / "chips"
SHEETS_DIR = VALIDATION_DIR / "contact_sheets"
SEED = 42


def compute_baseline_comparisons() -> dict[str, Any]:
    """Cross-check 10 m outputs against Hansen GFC-2025-v1.13, ESA WorldCover 2021, and Dynamic World V1."""
    print("[4a] Computing automated baseline cross-checks (Hansen GFC, WorldCover, Dynamic World)...", flush=True)

    with rasterio.open(OUTPUTS_DIR / "bostanlyk_loss_year_2019_2025.tif") as s_ly:
        x_ly_10m = s_ly.read(1)
    with rasterio.open(DATA_PROC_DIR / "bostanlyk_hansen_lossyear_30m.tif") as s_h:
        h_ly = s_h.read(1)

    h_valid = h_ly != 255
    x_loss_10m = (x_ly_10m >= 2019) & (x_ly_10m <= 2025)
    h_r, h_c = h_ly.shape  # 4076, 4679 -> exact 1/3 of 12228, 14037
    x_loss_30m = x_loss_10m[: h_r * 3, : h_c * 3].reshape(h_r, 3, h_c, 3).any(axis=(1, 3))
    del x_ly_10m, x_loss_10m

    px30_ha = 0.09
    h_19_25 = h_valid & (h_ly >= 19) & (h_ly <= 25)
    h_18_25 = h_valid & (h_ly >= 18) & (h_ly <= 25)

    inter_exact = h_19_25 & x_loss_30m
    x_dil1 = ndimage.binary_dilation(x_loss_30m, structure=np.ones((3, 3), dtype=bool))
    inter_buf30 = h_19_25 & x_dil1

    # Annual correlation 2019..2025
    df_yr = pd.read_csv(OUTPUTS_DIR / "bostanlyk_loss_summary_by_year.csv")
    if df_yr["total_area_ha"].std() > 0 and df_yr["hansen_gfc_ha"].std() > 0:
        annual_corr = float(df_yr["total_area_ha"].corr(df_yr["hansen_gfc_ha"]))
    else:
        annual_corr = 0.0

    gj = gpd.read_file(OUTPUTS_DIR / "bostanlyk_forest_loss.geojson")
    small_df = gj[(gj["area_ha"] >= 0.1) & (gj["area_ha"] <= 0.5)]
    small_missed_by_hansen = int((~small_df["hansen_overlap"].astype(bool)).sum())
    small_missed_ha = float(small_df.loc[~small_df["hansen_overlap"].astype(bool), "area_ha"].sum())

    # ESA WorldCover 2021 agreement vs 2018 Forest Mask
    with rasterio.open(DATA_PROC_DIR / "bostanlyk_worldcover_10m.tif") as s_wc, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_tree_cover_2018.tif") as s_tc18, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_tree_cover_2025.tif") as s_tc25:
        wc = s_wc.read(1)
        tc18 = s_tc18.read(1)
        tc25 = s_tc25.read(1)

    valid_wc = (wc != 0) & (tc18 != 255)
    wc_t = valid_wc & (wc == 10)
    f18 = valid_wc & (tc18 == 1)
    wc_inter = int(np.sum(wc_t & f18))
    wc_union = int(np.sum(wc_t | f18))
    wc_trees_ha = round(float(np.sum(wc_t) * 0.01), 2)

    # Dynamic World V1 consistency on stable forest vs loss
    with rasterio.open(DATA_PROC_DIR / "dw_2018_10m.tif") as s_dw18, \
         rasterio.open(DATA_PROC_DIR / "dw_2025_10m.tif") as s_dw25:
        dw18_t = s_dw18.read(1)
        dw25_t = s_dw25.read(1)

    stable_mask = (tc18 == 1) & (tc25 == 1) & (dw18_t != 255) & (dw25_t != 255)
    dw_stable_delta = float(np.mean(dw25_t[stable_mask].astype(np.float32) - dw18_t[stable_mask].astype(np.float32)))
    dw_loss_delta = float((gj["dw25_trees"] - gj["dw18_trees"]).mean())
    dw_const_built_delta = float(gj.loc[gj["presumed_cause"] == "construction", "delta_dw_built"].mean()) if (gj["presumed_cause"] == "construction").any() else 0.0
    dw_other_built_delta = float(gj.loc[gj["presumed_cause"] != "construction", "delta_dw_built"].mean())

    del wc, tc18, tc25, dw18_t, dw25_t, stable_mask, f18, wc_t, valid_wc

    baselines = {
        "hansen_gfc_2025_v1_13": {
            "hansen_loss_2018_2025_ha": round(float(np.sum(h_18_25) * px30_ha), 2),
            "hansen_loss_2019_2025_ha": round(float(np.sum(h_19_25) * px30_ha), 2),
            "xolis_loss_at_30m_grid_ha": round(float(np.sum(x_loss_30m) * px30_ha), 2),
            "exact_30m_overlap_ha": round(float(np.sum(inter_exact) * px30_ha), 2),
            "within_30m_buffer_overlap_ha": round(float(np.sum(inter_buf30) * px30_ha), 2),
            "hansen_recall_exact_pct": round(100.0 * float(np.sum(inter_exact)) / max(1, int(np.sum(h_19_25))), 1),
            "hansen_recall_buf30_pct": round(100.0 * float(np.sum(inter_buf30)) / max(1, int(np.sum(h_19_25))), 1),
            "annual_area_pearson_r": round(annual_corr, 3),
            "small_01_05ha_total_patches": int(len(small_df)),
            "small_01_05ha_missed_by_hansen_patches": small_missed_by_hansen,
            "small_01_05ha_missed_by_hansen_ha": round(small_missed_ha, 2),
        },
        "esa_worldcover_2021": {
            "wc_trees_ha": wc_trees_ha,
            "intersection_ha": round(wc_inter * 0.01, 2),
            "union_ha": round(wc_union * 0.01, 2),
            "iou_2018_mask_vs_wc": round(wc_inter / max(1, wc_union), 4),
            "wc_trees_recall_pct": round(100.0 * (wc_inter * 0.01) / max(1.0, wc_trees_ha), 2),
        },
        "dynamic_world_v1": {
            "stable_forest_mean_dw_trees_delta_pct": round(dw_stable_delta, 2),
            "detected_loss_mean_dw_trees_delta_pct": round(dw_loss_delta, 2),
            "construction_mean_dw_built_delta_pct": round(dw_const_built_delta, 2),
            "non_construction_mean_dw_built_delta_pct": round(dw_other_built_delta, 2),
        },
        "glad_radd_coverage_note": (
            "Per Challenge 4 PDF Section 5, GLAD/RADD alerts are primarily calibrated for humid tropical "
            "and primary forest biomes; absence of GLAD/RADD alerts in temperate semi-arid mountain juniper/"
            "deciduous forests of Bostanlyk does not establish absence of forest loss."
        ),
    }
    (DATA_PROC_DIR / "validation_baselines.json").write_text(json.dumps(baselines, indent=2), encoding="utf-8")
    return baselines


def _sample_stratified_points() -> pd.DataFrame:
    """Build 60 stratified points: 30 predicted loss (by cause) + 30 negative controls (18 stable, 6 shadow, 6 edge)."""
    rng = np.random.default_rng(SEED)
    gj_wgs = gpd.read_file(OUTPUTS_DIR / "bostanlyk_forest_loss.geojson")
    gj_utm = gj_wgs.to_crs(CRS_UTM)

    # 30 predicted loss points stratified by cause
    loss_quotas = {"fire": 8, "construction": 8, "logging": 10, "natural_degradation": 4}
    rows: list[dict[str, Any]] = []

    for cause, k in loss_quotas.items():
        sub = gj_utm[gj_utm["presumed_cause"] == cause].copy()
        # Sort by area/subzone to spread sample deterministically across strata
        picks = sub.sample(n=min(k, len(sub)), random_state=SEED)
        for _, r in picks.iterrows():
            pt_utm = r.geometry.representative_point()
            pt_wgs = gpd.GeoSeries([pt_utm], crs=CRS_UTM).to_crs(CRS_WGS84).iloc[0]
            rows.append({
                "point_id": "",
                "stratum": f"loss_{cause}",
                "pred_label": 1,
                "loss_id": int(r["loss_id"]),
                "year": int(r["year"]),
                "area_ha": float(r["area_ha"]),
                "presumed_cause": cause,
                "subzone_id": str(r["subzone_id"]),
                "subzone_name": str(r["subzone_name"]),
                "utm_x": round(float(pt_utm.x), 1),
                "utm_y": round(float(pt_utm.y), 1),
                "lat": round(float(pt_wgs.y), 6),
                "lon": round(float(pt_wgs.x), 6),
                "delta_ndvi": float(r["delta_ndvi"]),
                "delta_ndvi_norm": float(r["delta_ndvi_norm"]),
                "dnbr_norm": float(r["dnbr_norm"]),
                "delta_ndbi": float(r["delta_ndbi"]),
                "dw18_trees": float(r["dw18_trees"]),
                "dw25_trees": float(r["dw25_trees"]),
                "dw25_built": float(r["dw25_built"]),
                "slope_deg": float(r["slope_deg"]),
                "road_dist_m": float(r["road_dist_m"]),
                "sar_confirmed": bool(r["sar_confirmed"]),
                "firms_match": bool(r["firms_match"]),
                "shadow_risk_frac": float(r["shadow_risk_frac"]),
            })

    # 30 negative control points (pred_label = 0)
    with rasterio.open(OUTPUTS_DIR / "bostanlyk_tree_cover_2018.tif") as s18, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_tree_cover_2025.tif") as s25, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_loss_2018_2025_min.tif") as sl, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_ndvi_diff_2018_2025.tif") as sd, \
         rasterio.open(DATA_PROC_DIR / "dw_2018_10m.tif") as sdw18, \
         rasterio.open(DATA_PROC_DIR / "dw_2025_10m.tif") as sdw25, \
         rasterio.open(DATA_PROC_DIR / "bostanlyk_shadow_mask_30m.tif") as sshd, \
         rasterio.open(DATA_PROC_DIR / "bostanlyk_dem_30m.tif") as sdem, \
         rasterio.open(DATA_PROC_DIR / "bostanlyk_slope_deg_30m.tif") as sslp:
        ref_t = s18.transform
        h, w = s18.height, s18.width
        tc18 = s18.read(1)
        tc25 = s25.read(1)
        lmin = sl.read(1)
        dndvi = sd.read(1)
        dw18_t = sdw18.read(1)
        dw25_t = sdw25.read(1)
        dw25_b = sdw25.read(2)
        shd = np.repeat(np.repeat(sshd.read(1), 3, axis=0), 3, axis=1)[:h, :w]
        dem = np.repeat(np.repeat(sdem.read(1), 3, axis=0), 3, axis=1)[:h, :w]
        slp = np.repeat(np.repeat(sslp.read(1), 3, axis=0), 3, axis=1)[:h, :w]

    # Margin >= 40 px from edges so 64x64 chips never clip at raster border
    in_bounds = np.zeros((h, w), dtype=bool)
    in_bounds[40 : h - 40, 40 : w - 40] = True
    no_loss_buf = ~ndimage.binary_dilation(lmin == 1, iterations=5)

    mask_stable = in_bounds & (tc18 == 1) & (tc25 == 1) & (shd == 0) & no_loss_buf & np.isfinite(dndvi)
    mask_shadow = in_bounds & (tc18 == 1) & (tc25 == 1) & (shd == 1) & no_loss_buf & np.isfinite(dndvi)
    mask_nonfor = in_bounds & (tc18 == 0) & (lmin == 0) & no_loss_buf & np.isfinite(dndvi) & (dem <= 2800.0) & (dw18_t != 255)

    sub_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_subzones_utm.gpkg")

    neg_specs = [
        ("stable_forest", mask_stable, 18),
        ("steep_shadow_hard_neg", mask_shadow, 6),
        ("non_forest_edge_hard_neg", mask_nonfor, 6),
    ]
    for stratum, mask_arr, k in neg_specs:
        ys, xs = np.where(mask_arr)
        chosen = rng.choice(len(ys), size=k, replace=False)
        for idx in chosen:
            r_px, c_px = int(ys[idx]), int(xs[idx])
            ux, uy = rasterio.transform.xy(ref_t, r_px, c_px, offset="center")
            pt_gdf = gpd.GeoDataFrame(geometry=gpd.points_from_xy([ux], [uy]), crs=CRS_UTM)
            pt_wgs = pt_gdf.to_crs(CRS_WGS84).geometry.iloc[0]
            sz_hit = gpd.sjoin(pt_gdf, sub_utm[["subzone_id", "name", "geometry"]], how="left", predicate="within")
            sz_id = str(sz_hit["subzone_id"].iloc[0]) if len(sz_hit) and pd.notna(sz_hit["subzone_id"].iloc[0]) else "other_bostanlyk"
            sz_nm = str(sz_hit["name"].iloc[0]) if len(sz_hit) and pd.notna(sz_hit["name"].iloc[0]) else "Other Bostanlyk Foothills & Ridges"
            rows.append({
                "point_id": "",
                "stratum": stratum,
                "pred_label": 0,
                "loss_id": 0,
                "year": 0,
                "area_ha": 0.0,
                "presumed_cause": "none",
                "subzone_id": sz_id,
                "subzone_name": sz_nm,
                "utm_x": round(float(ux), 1),
                "utm_y": round(float(uy), 1),
                "lat": round(float(pt_wgs.y), 6),
                "lon": round(float(pt_wgs.x), 6),
                "delta_ndvi": round(float(dndvi[r_px, c_px]), 4),
                "delta_ndvi_norm": round(float(dndvi[r_px, c_px] + 0.0974), 4),
                "dnbr_norm": 0.0,
                "delta_ndbi": 0.0,
                "dw18_trees": float(dw18_t[r_px, c_px]) if dw18_t[r_px, c_px] != 255 else 0.0,
                "dw25_trees": float(dw25_t[r_px, c_px]) if dw25_t[r_px, c_px] != 255 else 0.0,
                "dw25_built": float(dw25_b[r_px, c_px]) if dw25_b[r_px, c_px] != 255 else 0.0,
                "slope_deg": round(float(slp[r_px, c_px]), 1) if np.isfinite(slp[r_px, c_px]) else 0.0,
                "road_dist_m": 0.0,
                "sar_confirmed": False,
                "firms_match": False,
                "shadow_risk_frac": 1.0 if shd[r_px, c_px] == 1 else 0.0,
            })

    df = pd.DataFrame(rows)
    # Shuffle deterministically so positive & negative points are interspersed for blind-friendly inspection
    df = df.sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    df["point_id"] = [f"pt_{i + 1:02d}" for i in range(len(df))]
    df["true_label"] = ""
    df["reviewer_notes"] = ""
    return df


def _stretch_rgb(rgb_chw: np.ndarray) -> np.ndarray:
    """Convert stored uint8 RGB (1..255, 0=nodata) into crisp display RGB."""
    hwc = np.transpose(rgb_chw, (1, 2, 0)).astype(np.float32)
    hwc[hwc == 0] = np.nan
    # Stored mapping: 1..255 represents 0..0.30 reflectance; forest scenes typically 0.02..0.18 -> boost ~1.6x for crisp display
    disp = np.clip((hwc - 1.0) * 1.55, 0.0, 255.0)
    return np.nan_to_num(disp, nan=30.0).astype(np.uint8)


def _draw_target_box(img: Image.Image, scale: int = 3) -> Image.Image:
    draw = ImageDraw.Draw(img)
    cx, cy = img.width // 2, img.height // 2
    r = 6 * scale  # 60 m radius box around center
    draw.rectangle([cx - r, cy - r, cx + r, cy + r], outline=(255, 45, 45), width=2)
    draw.line([cx - 4, cy, cx + 4, cy], fill=(255, 255, 0), width=1)
    draw.line([cx, cy - 4, cx, cy + 4], fill=(255, 255, 0), width=1)
    return img


def render_chips_and_sheets(df: pd.DataFrame) -> None:
    """Render 640x640 m (64x64 px -> 192x192 px) 3-panel chips and 6 contact sheets."""
    CHIPS_DIR.mkdir(parents=True, exist_ok=True)
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)

    cmap = plt.get_cmap("RdYlGn")
    scale = 3
    half = 32  # 64 x 64 px @ 10m = 640m x 640m

    with rasterio.open(DATA_PROC_DIR / "s2_rgb/rgb_2018_10m.tif") as s18, \
         rasterio.open(DATA_PROC_DIR / "s2_rgb/rgb_2025_10m.tif") as s25, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_ndvi_diff_2018_2025.tif") as sdiff:
        t_ref = s18.transform
        h, w = s18.height, s18.width

        chip_paths: list[Path] = []
        for _, row in df.iterrows():
            r_px, c_px = rasterio.transform.rowcol(t_ref, row["utm_x"], row["utm_y"])
            r0 = max(0, min(h - 64, int(r_px) - half))
            c0 = max(0, min(w - 64, int(c_px) - half))
            win = Window(c0, r0, 64, 64)

            rgb18 = _stretch_rgb(s18.read(window=win))
            rgb25 = _stretch_rgb(s25.read(window=win))
            diff = sdiff.read(1, window=win)

            norm = np.clip((np.nan_to_num(diff, nan=0.0) - (-0.45)) / (0.20 - (-0.45)), 0.0, 1.0)
            diff_rgba = (cmap(norm)[:, :, :3] * 255.0).astype(np.uint8)

            panels = []
            for arr, lbl in [(rgb18, "2018 RGB"), (rgb25, "2025 RGB"), (diff_rgba, "dNDVI")]:
                im = Image.fromarray(arr).resize((64 * scale, 64 * scale), Image.Resampling.NEAREST)
                _draw_target_box(im, scale=scale)
                d = ImageDraw.Draw(im)
                d.rectangle([0, 0, 74, 16], fill=(0, 0, 0))
                d.text((4, 2), lbl, fill=(255, 255, 255))
                panels.append(im)

            chip_w = 3 * (64 * scale) + 8
            chip_h = 64 * scale + 28
            canvas = Image.new("RGB", (chip_w, chip_h), (20, 24, 32))
            for idx, p in enumerate(panels):
                canvas.paste(p, (idx * (64 * scale + 4), 26))

            draw = ImageDraw.Draw(canvas)
            if int(row["pred_label"]) == 1:
                hdr = f"{row['point_id']} | PRED=LOSS | {row['presumed_cause']} ({int(row['year'])}) | {row['area_ha']:.2f}ha | dNDVI={row['delta_ndvi_norm']:+.2f} | DW:{int(row['dw18_trees'])}->{int(row['dw25_trees'])}%"
                col_hdr = (255, 180, 120)
            else:
                hdr = f"{row['point_id']} | PRED=NO_LOSS ({row['stratum']}) | dNDVI={row['delta_ndvi_norm']:+.2f} | DW:{int(row['dw18_trees'])}->{int(row['dw25_trees'])}% | slp={row['slope_deg']:.0f}d"
                col_hdr = (160, 235, 180)
            draw.text((6, 6), hdr, fill=col_hdr)

            out_chip = CHIPS_DIR / f"{row['point_id']}.png"
            canvas.save(out_chip)
            chip_paths.append(out_chip)

    # Assemble 6 contact sheets (10 chips per sheet: 5 rows x 2 cols)
    for sheet_idx in range(6):
        chunk = chip_paths[sheet_idx * 10 : (sheet_idx + 1) * 10]
        if not chunk:
            continue
        sample_im = Image.open(chunk[0])
        cw, ch = sample_im.size
        sheet = Image.new("RGB", (cw * 2 + 16, ch * 5 + 48), (12, 15, 20))
        d_s = ImageDraw.Draw(sheet)
        d_s.text((12, 10), f"Team Xolis Bostanlyk Validation Sheet {sheet_idx + 1}/6 (Points {sheet_idx*10+1:02d}-{sheet_idx*10+len(chunk):02d})", fill=(240, 240, 240))
        for j, cp in enumerate(chunk):
            r_i, c_i = divmod(j, 2)
            with Image.open(cp) as cim:
                sheet.paste(cim, (6 + c_i * (cw + 6), 34 + r_i * (ch + 2)))
        sheet.save(SHEETS_DIR / f"sheet_{sheet_idx + 1}.png")


def write_review_html(df: pd.DataFrame) -> None:
    """Create a standalone interactive HTML verification sheet for Team Xolis visual review."""
    rows_html = []
    for _, r in df.iterrows():
        chip_rel = f"chips/{r['point_id']}.png"
        gmaps = f"https://www.google.com/maps/@{r['lat']},{r['lon']},17z/data=!3m1!1e3"
        badge = "LOSS" if int(r["pred_label"]) == 1 else "NO LOSS"
        badge_cls = "loss" if int(r["pred_label"]) == 1 else "noloss"
        rows_html.append(f"""
        <div class="card" data-pid="{html.escape(str(r['point_id']))}">
          <div class="head">
            <span><b>{html.escape(str(r['point_id']))}</b> <span class="badge {badge_cls}">Pred: {badge}</span>
            | {html.escape(str(r['stratum']))} | {html.escape(str(r['subzone_name']))}</span>
            <a href="{gmaps}" target="_blank">Open Google Maps Satellite ({r['lat']:.5f}, {r['lon']:.5f})</a>
          </div>
          <img src="{chip_rel}" alt="{html.escape(str(r['point_id']))}" />
          <div class="meta">
            Year: <b>{int(r['year'])}</b> | Area: <b>{r['area_ha']:.2f} ha</b> | Cause: <b>{html.escape(str(r['presumed_cause']))}</b> |
            dNDVI_norm: <b>{r['delta_ndvi_norm']:+.3f}</b> | DW Trees: <b>{int(r['dw18_trees'])}% -> {int(r['dw25_trees'])}%</b> |
            SAR: <b>{bool(r['sar_confirmed'])}</b> | FIRMS: <b>{bool(r['firms_match'])}</b>
          </div>
        </div>""")

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Team Xolis — Bostanlyk 60-Point Validation Review</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; margin: 24px; }}
  h1 {{ margin-bottom: 6px; }}
  .sub {{ color: #94a3b8; margin-bottom: 20px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(600px, 1fr)); gap: 16px; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 12px; }}
  .head {{ display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 8px; gap: 8px; flex-wrap: wrap; }}
  .head a {{ color: #38bdf8; text-decoration: none; }}
  .card img {{ width: 100%; border-radius: 6px; image-rendering: pixelated; }}
  .meta {{ font-size: 12px; color: #cbd5e1; margin-top: 8px; }}
  .badge {{ padding: 2px 6px; border-radius: 4px; font-weight: 600; font-size: 11px; }}
  .loss {{ background: #7f1d1d; color: #fecaca; }}
  .noloss {{ background: #14532d; color: #bbf7d0; }}
</style>
</head>
<body>
  <h1>Team Xolis — Bostanlyk 60-Point Visual Validation Review</h1>
  <p class="sub">Each card shows 640m x 640m (10 m/px) 2018 True-Color RGB, 2025 True-Color RGB, and dNDVI (2018-2025) with direct Google Maps high-res links.</p>
  <div class="grid">{"".join(rows_html)}</div>
</body>
</html>"""
    (VALIDATION_DIR / "review_sheet.html").write_text(page, encoding="utf-8")


def main() -> None:
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    baselines = compute_baseline_comparisons()
    df = _sample_stratified_points()
    csv_path = VALIDATION_DIR / "manual_validation_points.csv"
    df.to_csv(csv_path, index=False)
    render_chips_and_sheets(df)
    write_review_html(df)
    print(f"[4a] Generated {len(df)} stratified points -> {csv_path}")
    print(f"[4a] Rendered 60 chips, 6 contact sheets, and validation/review_sheet.html")
    print("[4a] Baselines:", json.dumps(baselines, indent=2))


if __name__ == "__main__":
    main()
