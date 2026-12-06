"""Phase 3: Annual loss dating (2019-2025), Sentinel-1 GRD SAR verification,
GIS enrichment, cause classification, and export of Deliverables #2 and #3.

Outputs:
- data/processed/s1_sar_2018_20m.tif & s1_sar_2025_20m.tif (GEE COPERNICUS/S1_GRD)
- outputs/bostanlyk_loss_year_2019_2025.tif (uint16 dated loss raster, EPSG:32642)
- outputs/bostanlyk_forest_loss.geojson (Deliverable #2, EPSG:4326)
- outputs/bostanlyk_forest_loss_shp.zip (Deliverable #2 Shapefile, EPSG:4326)
- outputs/bostanlyk_loss_summary.csv (Deliverable #3 by year x subzone x cause)
- outputs/bostanlyk_loss_summary_by_year.csv (Deliverable #3 annual + Hansen GFC)
- outputs/bostanlyk_loss_summary_by_subzone.csv (Deliverable #3 by subzone)
- data/processed/phase3_summary.json
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import math
from pathlib import Path
import shutil
import threading
import time
from typing import Any
import zipfile

import ee
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask, shapes
from rasterio.transform import Affine
from rasterio.windows import Window
from scipy import ndimage
from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

from pipeline.config import (
    CRS_UTM,
    CRS_WGS84,
    DATA_PROC_DIR,
    GEE_HIGH_VOLUME_URL,
    GEE_PROJECT_ID,
    MMU_PIXELS,
    OUTPUTS_DIR,
    YEARS,
)
from pipeline.phase2_gee_composites import _fetch_gee_tile
from pipeline.phase2_sentinel2_composites import NODATA_I16, S2_INDICES_DIR


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_sentinel1_sar_gee(
    year: int,
    roi: ee.Geometry,
    transform_20m: Affine,
    w20: int,
    h20: int,
    dist_mask_20m: np.ndarray,
    workers: int = 10,
    force: bool = False,
) -> Path:
    """Fetch July-Aug Sentinel-1 GRD IW VV/VH median composite at 20 m via GEE."""
    out_path = DATA_PROC_DIR / f"s1_sar_{year}_20m.tif"
    if out_path.exists() and not force:
        print(f"[S1 {year}] Cached {out_path.name} found; skipping.", flush=True)
        return out_path

    t0 = time.time()
    col = (
        ee.ImageCollection("COPERNICUS/S1_GRD")
        .filterBounds(roi)
        .filterDate(f"{year}-07-01", f"{year}-09-01")
        .filter(ee.Filter.eq("instrumentMode", "IW"))
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH"))
    )
    scene_count = int(col.size().getInfo())
    if scene_count == 0:
        raise RuntimeError(f"GEE returned 0 COPERNICUS/S1_GRD scenes for {year} July-Aug.")

    sar_img = col.select(["VV", "VH"]).median().unmask(-9999.0).toFloat()

    tile_size = 1536
    active_tiles: list[tuple[int, int, int, int]] = []
    inactive_tiles: list[tuple[int, int, int, int]] = []
    for row_off in range(0, h20, tile_size):
        th = min(tile_size, h20 - row_off)
        for col_off in range(0, w20, tile_size):
            tw = min(tile_size, w20 - col_off)
            if np.any(dist_mask_20m[row_off : row_off + th, col_off : col_off + tw]):
                active_tiles.append((col_off, row_off, tw, th))
            else:
                inactive_tiles.append((col_off, row_off, tw, th))

    print(
        f"[S1 {year}] Fetching Sentinel-1 GRD ({scene_count} summer scenes, {len(active_tiles)} active tiles)...",
        flush=True,
    )

    profile = {
        "driver": "GTiff",
        "height": h20,
        "width": w20,
        "count": 2,
        "dtype": "float32",
        "crs": CRS_UTM,
        "transform": transform_20m,
        "nodata": -9999.0,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    tmp_path = out_path.with_suffix(".tif.part")
    band_names = ["VV", "VH"]
    write_lock = threading.Lock()
    with rasterio.open(tmp_path, "w", **profile) as dst:
        for col_off, row_off, tw, th in inactive_tiles:
            dst.write(np.full((2, th, tw), -9999.0, dtype=np.float32), window=Window(col_off, row_off, tw, th))

        done_cnt = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    _fetch_gee_tile, sar_img, band_names, transform_20m, 20.0, col_off, row_off, tw, th
                ): (col_off, row_off, tw, th)
                for col_off, row_off, tw, th in active_tiles
            }
            for fut in as_completed(futs):
                col_off, row_off, tw, th = futs[fut]
                arr = fut.result()
                tile_dist = dist_mask_20m[row_off : row_off + th, col_off : col_off + tw]
                stack = np.stack([
                    np.where(tile_dist, arr[b].astype(np.float32), -9999.0) for b in band_names
                ], axis=0)
                with write_lock:
                    dst.write(stack, window=Window(col_off, row_off, tw, th))
                done_cnt += 1
                if done_cnt % 5 == 0 or done_cnt == len(active_tiles):
                    print(f"      [S1 {year}] tiles {done_cnt}/{len(active_tiles)} ({time.time() - t0:.1f}s)", flush=True)

    tmp_path.replace(out_path)
    print(f"[S1 {year}] Finished in {time.time() - t0:.1f}s", flush=True)
    return out_path


def _zonal_mean_at_coords(
    rows: np.ndarray,
    cols: np.ndarray,
    pix_labels: np.ndarray,
    n_labels: int,
    raster_path: Path,
    band: int = 1,
    scale: float = 1.0,
    nodata: float | int | None = None,
    downsample_factor: int = 1,
) -> np.ndarray:
    """Compute exact per-label zonal mean using pre-indexed loss pixel coordinates."""
    with rasterio.open(raster_path) as s:
        arr = s.read(band)
        file_nodata = s.nodata

    rr = rows // downsample_factor
    cc = cols // downsample_factor
    rr = np.clip(rr, 0, arr.shape[0] - 1)
    cc = np.clip(cc, 0, arr.shape[1] - 1)
    vals = arr[rr, cc].astype(np.float64)

    valid = np.isfinite(vals)
    nd = nodata if nodata is not None else file_nodata
    if nd is not None and not (isinstance(nd, float) and math.isnan(nd)):
        valid &= arr[rr, cc] != nd

    vals_s = vals[valid] * scale
    lbls = pix_labels[valid]

    sums = np.bincount(lbls, weights=vals_s, minlength=n_labels + 1)
    cnts = np.bincount(lbls, minlength=n_labels + 1)
    out = np.full(n_labels + 1, np.nan, dtype=np.float64)
    ok = cnts > 0
    out[ok] = sums[ok] / cnts[ok]
    return out[1:]


def _zonal_wc_trees_median(raster_path: Path, wc_trees_mask: np.ndarray, nodata: int = NODATA_I16, scale: float = 1e-4) -> float:
    with rasterio.open(raster_path) as s:
        arr = s.read(1)
    ok = wc_trees_mask & (arr != nodata)
    return float(np.median(arr[ok].astype(np.float32) * np.float32(scale)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 3: Date, verify (SAR), classify, and export Bostanlyk loss.")
    parser.add_argument("--project", default=GEE_PROJECT_ID, help="GEE Cloud Project ID")
    parser.add_argument("--workers", type=int, default=10, help="Parallel GEE computePixels workers")
    parser.add_argument("--force-sar", action="store_true", help="Re-fetch Sentinel-1 SAR composites")
    args = parser.parse_args()

    t_start = time.time()
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    boundary_wgs = gpd.read_file(DATA_PROC_DIR / "bostanlyk_boundary.geojson")
    boundary_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_boundary_utm.gpkg")
    dist_poly_utm = boundary_utm.geometry.iloc[0]

    with rasterio.open(DATA_PROC_DIR / "bostanlyk_worldcover_10m.tif") as s_wc:
        ref_transform = s_wc.transform
        ref_width = s_wc.width
        ref_height = s_wc.height
        wc_full = s_wc.read(1)

    dist_mask_10m = ~geometry_mask(
        [dist_poly_utm], out_shape=(ref_height, ref_width), transform=ref_transform, invert=False
    )
    h20 = int(math.ceil(ref_height / 2))
    w20 = int(math.ceil(ref_width / 2))
    transform_20m = Affine(20.0, 0.0, ref_transform.c, 0.0, -20.0, ref_transform.f)
    dist_mask_20m = ~geometry_mask(
        [dist_poly_utm], out_shape=(h20, w20), transform=transform_20m, invert=False
    )

    # 1. Sentinel-1 GRD SAR (2018 & 2025)
    ee.Initialize(project=args.project, opt_url=GEE_HIGH_VOLUME_URL)
    roi = ee.Geometry.Rectangle([float(x) for x in boundary_wgs.total_bounds])
    s1_18_path = fetch_sentinel1_sar_gee(2018, roi, transform_20m, w20, h20, dist_mask_20m, workers=args.workers, force=args.force_sar)
    s1_25_path = fetch_sentinel1_sar_gee(2025, roi, transform_20m, w20, h20, dist_mask_20m, workers=args.workers, force=args.force_sar)

    # 2. Label 8-connected loss patches >= 0.1 ha (10 pixels)
    print("[Phase 3] Extracting patch trajectories & multi-source features...", flush=True)
    with rasterio.open(OUTPUTS_DIR / "bostanlyk_loss_2018_2025_min.tif") as s_loss:
        loss_mask = s_loss.read(1) == 1

    labeled_raw, n_raw = ndimage.label(loss_mask, structure=np.ones((3, 3), dtype=np.uint8))
    raw_counts = np.bincount(labeled_raw.ravel())
    keep_ids = np.where(raw_counts >= MMU_PIXELS)[0]
    keep_ids = keep_ids[keep_ids != 0]

    # Relabel densely 1..n_patches
    remap = np.zeros(n_raw + 1, dtype=np.int32)
    remap[keep_ids] = np.arange(1, len(keep_ids) + 1, dtype=np.int32)
    labeled = remap[labeled_raw]
    n_patches = len(keep_ids)
    del labeled_raw, loss_mask

    rows, cols = np.where(labeled > 0)
    pix_labels = labeled[rows, cols]
    pixel_counts = np.bincount(pix_labels, minlength=n_patches + 1)[1:]
    print(f"      Candidate patches (>=0.1 ha): {n_patches:,} ({len(rows):,} pixels)", flush=True)

    # 3. Extract 8-year Sentinel-2 indices & phenological medians over stable WC Trees
    wc_trees_10m = dist_mask_10m & (wc_full == 10)
    wc_trees_20m = dist_mask_20m & (wc_full[::2, ::2] == 10)
    del wc_full, dist_mask_10m, dist_mask_20m

    ndvi_raw_yr: dict[int, np.ndarray] = {}
    nbr_raw_yr: dict[int, np.ndarray] = {}
    ndbi_raw_yr: dict[int, np.ndarray] = {}
    wc_med_ndvi: dict[int, float] = {}
    wc_med_nbr: dict[int, float] = {}

    for yr in YEARS:
        res_tag = "10m" if yr in (2018, 2025) else "20m"
        ds = 1 if yr in (2018, 2025) else 2
        wc_mask = wc_trees_10m if ds == 1 else wc_trees_20m

        p_ndvi = S2_INDICES_DIR / f"ndvi_{yr}_{res_tag}.tif"
        p_nbr = S2_INDICES_DIR / f"nbr_{yr}_{res_tag}.tif"
        p_ndbi = S2_INDICES_DIR / f"ndbi_{yr}_{res_tag}.tif"

        ndvi_raw_yr[yr] = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, p_ndvi, 1, 1e-4, NODATA_I16, ds)
        nbr_raw_yr[yr] = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, p_nbr, 1, 1e-4, NODATA_I16, ds)
        ndbi_raw_yr[yr] = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, p_ndbi, 1, 1e-4, NODATA_I16, ds)

        wc_med_ndvi[yr] = _zonal_wc_trees_median(p_ndvi, wc_mask)
        wc_med_nbr[yr] = _zonal_wc_trees_median(p_nbr, wc_mask)

    del wc_trees_10m, wc_trees_20m

    ref_ndvi_med = float(np.median([wc_med_ndvi[y] for y in range(2019, 2026)]))
    ref_nbr_med = float(np.median([wc_med_nbr[y] for y in range(2019, 2026)]))

    ndvi_norm = np.stack([ndvi_raw_yr[y] + (ref_ndvi_med - wc_med_ndvi[y]) for y in YEARS], axis=1)
    nbr_norm = np.stack([nbr_raw_yr[y] + (ref_nbr_med - wc_med_nbr[y]) for y in YEARS], axis=1)
    ndvi_raw_mat = np.stack([ndvi_raw_yr[y] for y in YEARS], axis=1)
    nbr_raw_mat = np.stack([nbr_raw_yr[y] for y in YEARS], axis=1)
    ndbi_raw_mat = np.stack([ndbi_raw_yr[y] for y in YEARS], axis=1)

    # 4. Extract Dynamic World V1 (10 m)
    dw18_p = DATA_PROC_DIR / "dw_2018_10m.tif"
    dw25_p = DATA_PROC_DIR / "dw_2025_10m.tif"
    dw18_trees = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, dw18_p, 1, 1.0, 255, 1)
    dw18_built = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, dw18_p, 2, 1.0, 255, 1)
    dw18_bare = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, dw18_p, 3, 1.0, 255, 1)
    dw25_trees = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, dw25_p, 1, 1.0, 255, 1)
    dw25_built = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, dw25_p, 2, 1.0, 255, 1)
    dw25_bare = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, dw25_p, 3, 1.0, 255, 1)

    # 5. Extract Copernicus DEM & Shadow Risk (30 m -> downsample_factor=3)
    elev_m = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, DATA_PROC_DIR / "bostanlyk_dem_30m.tif", 1, 1.0, None, 3)
    slope_deg = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, DATA_PROC_DIR / "bostanlyk_slope_deg_30m.tif", 1, 1.0, None, 3)
    aspect_deg = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, DATA_PROC_DIR / "bostanlyk_aspect_deg_30m.tif", 1, 1.0, None, 3)
    illum = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, DATA_PROC_DIR / "bostanlyk_illumination_30m.tif", 1, 1.0, None, 3)
    shadow_risk = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, DATA_PROC_DIR / "bostanlyk_shadow_mask_30m.tif", 1, 1.0, 255, 3)

    # 6. Extract Sentinel-1 SAR (20 m -> downsample_factor=2)
    vv_18 = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, s1_18_path, 1, 1.0, -9999.0, 2)
    vh_18 = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, s1_18_path, 2, 1.0, -9999.0, 2)
    vv_25 = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, s1_25_path, 1, 1.0, -9999.0, 2)
    vh_25 = _zonal_mean_at_coords(rows, cols, pix_labels, n_patches, s1_25_path, 2, 1.0, -9999.0, 2)
    s1_dvv = vv_25 - vv_18
    s1_dvh = vh_25 - vh_18
    s1_dvh_vv = (vh_25 - vv_25) - (vh_18 - vv_18)
    sar_confirmed = (s1_dvh <= -1.0) | (s1_dvh_vv <= -0.8) | (s1_dvv >= 1.2)
    sar_confirmed = np.where(np.isfinite(s1_dvh), sar_confirmed, False)

    # 7. Hansen GFC-2025-v1.13 overlap (30 m)
    with rasterio.open(DATA_PROC_DIR / "bostanlyk_hansen_lossyear_30m.tif") as s_han:
        han_ly = s_han.read(1)
    han_vals = han_ly[np.clip(rows // 3, 0, han_ly.shape[0] - 1), np.clip(cols // 3, 0, han_ly.shape[1] - 1)]
    han_loss_hit = (han_vals >= 18) & (han_vals <= 25)
    han_hit_cnt = np.bincount(pix_labels[han_loss_hit], minlength=n_patches + 1)[1:]
    hansen_overlap = han_hit_cnt > 0
    hansen_overlap_ha = han_hit_cnt * 0.01
    del han_ly

    # 8. Annual loss dating (2019..2025) & shadow-artifact filtering
    loss_years = np.zeros(n_patches, dtype=np.int32)
    max_1yr_dndvi = np.zeros(n_patches, dtype=np.float64)
    max_1yr_dnbr = np.zeros(n_patches, dtype=np.float64)

    for i in range(n_patches):
        nv = ndvi_norm[i]
        nb = nbr_norm[i]
        best_yr = 2019
        best_score = -1e9
        for k_idx, yr in enumerate(range(2019, 2026), start=1):
            b_n = np.nanmean(nv[:k_idx])
            a_n = np.nanmean(nv[k_idx:])
            b_b = np.nanmean(nb[:k_idx])
            a_b = np.nanmean(nb[k_idx:])
            jump = (nv[k_idx - 1] - nv[k_idx]) if (np.isfinite(nv[k_idx - 1]) and np.isfinite(nv[k_idx])) else 0.0
            score = (b_n - a_n) + 0.5 * (b_b - a_b) + 0.25 * jump
            if np.isfinite(score) and score > best_score:
                best_score = score
                best_yr = yr
        loss_years[i] = best_yr
        diffs_n = np.diff(nv)
        diffs_b = np.diff(nb)
        max_1yr_dndvi[i] = float(np.nanmin(diffs_n)) if np.any(np.isfinite(diffs_n)) else 0.0
        max_1yr_dnbr[i] = float(np.nanmin(diffs_b)) if np.any(np.isfinite(diffs_b)) else 0.0

    dndvi_raw = ndvi_raw_mat[:, -1] - ndvi_raw_mat[:, 0]
    dndvi_norm_tot = ndvi_norm[:, -1] - ndvi_norm[:, 0]
    dnbr_raw = nbr_raw_mat[:, -1] - nbr_raw_mat[:, 0]
    dnbr_norm_tot = nbr_norm[:, -1] - nbr_norm[:, 0]
    dndbi_raw = ndbi_raw_mat[:, -1] - ndbi_raw_mat[:, 0]
    delta_dw_built = dw25_built - dw18_built
    delta_dw_bare = dw25_bare - dw18_bare

    shadow_reject = (
        (np.nan_to_num(shadow_risk, nan=0.0) >= 0.85)
        & (~sar_confirmed)
        & (dndvi_norm_tot > -0.22)
        & (np.nan_to_num(delta_dw_built, nan=0.0) < 10.0)
    )
    accepted_mask = ~shadow_reject
    n_rejected = int(np.sum(shadow_reject))
    rejected_ha = round(float(np.sum(pixel_counts[shadow_reject]) * 0.01), 2)
    print(f"      Shadow-artifact filter rejected {n_rejected} patches ({rejected_ha:.2f} ha); accepted {int(np.sum(accepted_mask)):,} patches.", flush=True)

    # Write clean dated loss raster (uint16)
    year_lut = np.zeros(n_patches + 1, dtype=np.uint16)
    for idx_0 in range(n_patches):
        if accepted_mask[idx_0]:
            year_lut[idx_0 + 1] = np.uint16(loss_years[idx_0])

    # Keep only accepted labels in labeled_acc
    acc_lut = np.zeros(n_patches + 1, dtype=np.int32)
    acc_lut[1:] = np.where(accepted_mask, np.arange(1, n_patches + 1, dtype=np.int32), 0)
    labeled_acc = acc_lut[labeled]
    del labeled, rows, cols, pix_labels

    print("[Phase 3] Writing dated annual loss GeoTIFF & polygonizing...", flush=True)
    with rasterio.open(OUTPUTS_DIR / "bostanlyk_loss_2018_2025_min.tif") as s_min:
        min_raw = s_min.read(1)
    loss_year_arr = year_lut[labeled_acc]
    loss_year_arr[min_raw == 255] = np.uint16(65535)
    del min_raw

    p_loss_yr = OUTPUTS_DIR / "bostanlyk_loss_year_2019_2025.tif"
    tmp_ly = p_loss_yr.with_suffix(".tif.part")
    ly_profile = {
        "driver": "GTiff",
        "height": ref_height,
        "width": ref_width,
        "count": 1,
        "dtype": "uint16",
        "crs": CRS_UTM,
        "transform": ref_transform,
        "nodata": 65535,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    with rasterio.open(tmp_ly, "w", **ly_profile) as dst:
        dst.write(loss_year_arr, 1)
    tmp_ly.replace(p_loss_yr)
    del loss_year_arr

    # 9. Polygonize accepted patches cleanly
    geom_by_id: dict[int, list[Any]] = {}
    mask_acc = labeled_acc > 0
    for geom_dict, val in shapes(labeled_acc, mask=mask_acc, transform=ref_transform, connectivity=8):
        lid = int(val)
        geom_by_id.setdefault(lid, []).append(shape(geom_dict))
    del labeled_acc, mask_acc

    poly_rows = []
    for lid, parts in sorted(geom_by_id.items()):
        geom = unary_union(parts) if len(parts) > 1 else parts[0]
        if not geom.is_valid:
            geom = geom.buffer(0)
        idx0 = lid - 1
        area_ha = geom.area / 1e4
        perim = max(1.0, geom.length)
        comp = min(1.0, (4.0 * math.pi * geom.area) / (perim * perim))
        poly_rows.append({"orig_id": lid, "idx0": idx0, "area_ha": area_ha, "compactness": comp, "geometry": geom})

    gdf_utm = gpd.GeoDataFrame(poly_rows, crs=CRS_UTM).reset_index(drop=True)
    gdf_utm["loss_id"] = np.arange(1, len(gdf_utm) + 1, dtype=int)

    # Centroids in WGS84
    centroids_wgs = gpd.GeoSeries(gdf_utm.geometry.centroid, crs=CRS_UTM).to_crs(CRS_WGS84)
    gdf_utm["centroid_lon"] = np.round(centroids_wgs.x.values, 6)
    gdf_utm["centroid_lat"] = np.round(centroids_wgs.y.values, 6)

    # 10. GIS Enrichment: Sub-zones, Protected Areas, OSM Road Distance, NASA FIRMS
    print("[Phase 3] Enriching polygons with sub-zones, protected areas, OSM roads, and NASA FIRMS...", flush=True)
    sub_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_subzones_utm.gpkg")
    pa_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_protected_areas_utm.gpkg")
    roads_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_roads_utm.gpkg")
    firms_wgs = gpd.read_file(DATA_PROC_DIR / "bostanlyk_firms_2018_2025.geojson")
    firms_utm = firms_wgs.to_crs(CRS_UTM) if len(firms_wgs) > 0 else gpd.GeoDataFrame(columns=["year", "acq_date", "geometry"], crs=CRS_UTM)

    # Subzone join via centroid within -> fallback nearest
    cent_gdf = gpd.GeoDataFrame({"loss_id": gdf_utm["loss_id"]}, geometry=gdf_utm.geometry.centroid, crs=CRS_UTM)
    sz_join = gpd.sjoin(cent_gdf, sub_utm[["subzone_id", "name", "geometry"]], how="left", predicate="within")
    sz_join = sz_join.drop_duplicates(subset=["loss_id"]).set_index("loss_id")
    if sz_join["subzone_id"].isna().any():
        miss = cent_gdf[cent_gdf["loss_id"].isin(sz_join[sz_join["subzone_id"].isna()].index)]
        near_sz = gpd.sjoin_nearest(miss, sub_utm[["subzone_id", "name", "geometry"]], how="left").drop_duplicates("loss_id").set_index("loss_id")
        sz_join.loc[near_sz.index, ["subzone_id", "name"]] = near_sz[["subzone_id", "name"]]
    gdf_utm["subzone_id"] = gdf_utm["loss_id"].map(sz_join["subzone_id"]).fillna("other_bostanlyk")
    gdf_utm["subzone_name"] = gdf_utm["loss_id"].map(sz_join["name"]).fillna("Other Bostanlyk Foothills & Ridges")

    # Protected area intersection
    if len(pa_utm) > 0:
        pa_join = gpd.sjoin(gdf_utm[["loss_id", "geometry"]], pa_utm[["name", "geometry"]], how="left", predicate="intersects")
        pa_agg = (
            pa_join.dropna(subset=["index_right"])
            .groupby("loss_id")["name"]
            .apply(lambda s: next((str(x) for x in s if pd.notna(x) and str(x).strip()), "Protected Area"))
        )
        gdf_utm["in_protected_area"] = gdf_utm["loss_id"].isin(pa_agg.index)
        gdf_utm["protected_area_name"] = gdf_utm["loss_id"].map(pa_agg).fillna("")
    else:
        gdf_utm["in_protected_area"] = False
        gdf_utm["protected_area_name"] = ""

    # Nearest OSM road distance via STRtree
    road_geoms = [g for g in roads_utm.geometry if g is not None and not g.is_empty]
    road_tree = STRtree(road_geoms)
    road_dists = np.empty(len(gdf_utm), dtype=np.float64)
    for k_i, g in enumerate(gdf_utm.geometry):
        nearest_idx = road_tree.nearest(g)
        road_dists[k_i] = float(g.distance(road_geoms[nearest_idx]))
    gdf_utm["road_dist_m"] = np.round(road_dists, 1)

    # FIRMS spatial-temporal matching (within 1,000 m & |firms_year - loss_year| <= 1)
    firms_match = np.zeros(len(gdf_utm), dtype=bool)
    firms_min_dist = np.full(len(gdf_utm), np.nan, dtype=np.float64)
    firms_date = [""] * len(gdf_utm)

    if len(firms_utm) > 0:
        f_geoms = list(firms_utm.geometry)
        f_years = firms_utm["year"].astype(int).values
        f_dates = firms_utm["acq_date"].astype(str).values
        f_tree = STRtree(f_geoms)

        for k_i, (g, idx0) in enumerate(zip(gdf_utm.geometry, gdf_utm["idx0"].values)):
            ly = int(loss_years[idx0])
            cand_indices = f_tree.query(g.buffer(1000.0))
            best_d = 1e9
            best_date = ""
            for fi in cand_indices:
                if abs(int(f_years[fi]) - ly) <= 1:
                    d = float(g.distance(f_geoms[fi]))
                    if d <= 1000.0 and d < best_d:
                        best_d = d
                        best_date = f_dates[fi]
            if best_d <= 1000.0:
                firms_match[k_i] = True
                firms_min_dist[k_i] = round(best_d, 1)
                firms_date[k_i] = best_date

    # 11. Populate spectral/terrain attributes & classify presumed_cause
    records = []
    for k_i, row in gdf_utm.iterrows():
        i = int(row["idx0"])
        ly = int(loss_years[i])
        area_ha = round(float(row["area_ha"]), 3)
        comp = round(float(row["compactness"]), 3)
        r_dist = float(row["road_dist_m"])
        sz_id = str(row["subzone_id"])

        el = round(float(elev_m[i]), 1) if np.isfinite(elev_m[i]) else 0.0
        slp = round(float(slope_deg[i]), 1) if np.isfinite(slope_deg[i]) else 0.0
        asp = round(float(aspect_deg[i]), 1) if np.isfinite(aspect_deg[i]) else 0.0
        shd = round(float(shadow_risk[i]), 3) if np.isfinite(shadow_risk[i]) else 0.0

        dn_raw = round(float(dndvi_raw[i]), 4)
        dn_norm = round(float(dndvi_norm_tot[i]), 4)
        db_raw = round(float(dnbr_raw[i]), 4)
        db_norm = round(float(dnbr_norm_tot[i]), 4)
        dbi_raw = round(float(dndbi_raw[i]), 4)

        m1_n = round(float(max_1yr_dndvi[i]), 4)
        m1_b = round(float(max_1yr_dnbr[i]), 4)

        dw18_t = round(float(dw18_trees[i]), 1) if np.isfinite(dw18_trees[i]) else 0.0
        dw25_t = round(float(dw25_trees[i]), 1) if np.isfinite(dw25_trees[i]) else 0.0
        dw25_b = round(float(dw25_built[i]), 1) if np.isfinite(dw25_built[i]) else 0.0
        d_dw_b = round(float(delta_dw_built[i]), 1) if np.isfinite(delta_dw_built[i]) else 0.0
        d_dw_bare = round(float(delta_dw_bare[i]), 1) if np.isfinite(delta_dw_bare[i]) else 0.0

        dvv = round(float(s1_dvv[i]), 2) if np.isfinite(s1_dvv[i]) else 0.0
        dvh = round(float(s1_dvh[i]), 2) if np.isfinite(s1_dvh[i]) else 0.0
        sar_ok = bool(sar_confirmed[i])
        f_hit = bool(firms_match[k_i])
        f_dist = None if np.isnan(firms_min_dist[k_i]) else float(firms_min_dist[k_i])
        han_ov = bool(hansen_overlap[i])

        # Auditable priority-ordered cause attribution (Challenge 4 Section 7)
        if (f_hit and db_norm <= -0.15) or (db_norm <= -0.32 and m1_b <= -0.22 and dw25_b < 10.0):
            cause = "fire"
        elif (
            (dbi_raw >= 0.06 and r_dist <= 600.0 and (d_dw_b >= 8.0 or dw25_b >= 15.0 or (d_dw_bare >= 15.0 and sz_id == "chimgan_beldersay_charvak")))
            or (dw25_b >= 25.0 and d_dw_b >= 10.0 and r_dist <= 1000.0)
        ):
            cause = "construction"
        elif (m1_n <= -0.14 or (sar_ok and dvh <= -1.0) or (area_ha <= 1.5 and comp >= 0.25)) and (slp <= 38.0 or r_dist <= 1500.0):
            cause = "logging"
        else:
            cause = "natural_degradation"

        conf_score = (
            0.35 * min(1.0, max(0.0, (-dn_norm - 0.15) / 0.25))
            + 0.25 * (1.0 if dw25_t < 35.0 else 0.3)
            + 0.20 * max(0.0, 1.0 - shd)
            + 0.20 * (1.0 if (sar_ok or f_hit) else 0.25)
        )
        conf_score = round(float(conf_score), 3)
        conf_lbl = "high" if conf_score >= 0.72 else ("medium" if conf_score >= 0.48 else "low")

        records.append({
            "loss_id": int(row["loss_id"]),
            "year": ly,
            "area_ha": area_ha,
            "presumed_cause": cause,
            "subzone_id": sz_id,
            "subzone_name": str(row["subzone_name"]),
            "in_protected_area": bool(row["in_protected_area"]),
            "protected_area_name": str(row["protected_area_name"]),
            "centroid_lat": float(row["centroid_lat"]),
            "centroid_lon": float(row["centroid_lon"]),
            "elevation_m": el,
            "slope_deg": slp,
            "aspect_deg": asp,
            "road_dist_m": r_dist,
            "compactness": comp,
            "delta_ndvi": dn_raw,
            "delta_ndvi_norm": dn_norm,
            "dnbr": db_raw,
            "dnbr_norm": db_norm,
            "delta_ndbi": dbi_raw,
            "max_1yr_dndvi": m1_n,
            "max_1yr_dnbr": m1_b,
            "dw18_trees": dw18_t,
            "dw25_trees": dw25_t,
            "dw25_built": dw25_b,
            "delta_dw_built": d_dw_b,
            "delta_dw_bare": d_dw_bare,
            "firms_match": f_hit,
            "firms_min_dist_m": f_dist,
            "firms_date": firms_date[k_i],
            "s1_dvv": dvv,
            "s1_dvh": dvh,
            "sar_confirmed": sar_ok,
            "shadow_risk_frac": shd,
            "hansen_overlap": han_ov,
            "confidence_score": conf_score,
            "confidence": conf_lbl,
            "ndvi_series": [round(float(x), 4) if np.isfinite(x) else None for x in ndvi_raw_mat[i]],
            "nbr_series": [round(float(x), 4) if np.isfinite(x) else None for x in nbr_raw_mat[i]],
            "ndbi_series": [round(float(x), 4) if np.isfinite(x) else None for x in ndbi_raw_mat[i]],
        })

    attr_df = pd.DataFrame(records)
    gdf_wgs = gpd.GeoDataFrame(attr_df, geometry=gdf_utm.to_crs(CRS_WGS84).geometry.values, crs=CRS_WGS84)

    # 12. Export Deliverable #2: GeoJSON (native JSON lists) + Zipped Shapefile
    p_geojson = OUTPUTS_DIR / "bostanlyk_forest_loss.geojson"
    features = []
    for rec, geom in zip(records, gdf_wgs.geometry):
        props = dict(rec)
        features.append({"type": "Feature", "properties": props, "geometry": mapping(geom)})
    fc = {"type": "FeatureCollection", "name": "bostanlyk_forest_loss", "features": features}
    tmp_gj = p_geojson.with_suffix(".geojson.part")
    tmp_gj.write_text(json.dumps(fc), encoding="utf-8")
    tmp_gj.replace(p_geojson)

    # Shapefile with <=10 char DBF field names
    shp_df = pd.DataFrame({
        "loss_id": attr_df["loss_id"],
        "year": attr_df["year"],
        "area_ha": attr_df["area_ha"],
        "cause": attr_df["presumed_cause"],
        "subzone": attr_df["subzone_id"],
        "in_pa": attr_df["in_protected_area"].astype(int),
        "elev_m": attr_df["elevation_m"],
        "slope_deg": attr_df["slope_deg"],
        "aspect_deg": attr_df["aspect_deg"],
        "road_m": attr_df["road_dist_m"],
        "dndvi": attr_df["delta_ndvi"],
        "dnbr": attr_df["dnbr"],
        "dndbi": attr_df["delta_ndbi"],
        "firms_hit": attr_df["firms_match"].astype(int),
        "sar_conf": attr_df["sar_confirmed"].astype(int),
        "hansen_ov": attr_df["hansen_overlap"].astype(int),
        "conf_score": attr_df["confidence_score"],
        "confidence": attr_df["confidence"],
    })
    gdf_shp = gpd.GeoDataFrame(shp_df, geometry=gdf_wgs.geometry.values, crs=CRS_WGS84)
    tmp_shp_dir = OUTPUTS_DIR / "_tmp_shp"
    if tmp_shp_dir.exists():
        shutil.rmtree(tmp_shp_dir)
    tmp_shp_dir.mkdir(parents=True)
    shp_base = tmp_shp_dir / "bostanlyk_forest_loss.shp"
    gdf_shp.to_file(shp_base, driver="ESRI Shapefile")

    p_shp_zip = OUTPUTS_DIR / "bostanlyk_forest_loss_shp.zip"
    tmp_zip = p_shp_zip.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in tmp_shp_dir.iterdir():
            zf.write(f, arcname=f.name)
    tmp_zip.replace(p_shp_zip)
    shutil.rmtree(tmp_shp_dir, ignore_errors=True)

    # 13. Export Deliverable #3: Summary Loss Tables (CSV)
    attr_df["is_small_01_05"] = (attr_df["area_ha"] >= 0.1) & (attr_df["area_ha"] <= 0.5)
    attr_df["small_area_ha"] = np.where(attr_df["is_small_01_05"], attr_df["area_ha"], 0.0)
    attr_df["pa_area_ha"] = np.where(attr_df["in_protected_area"], attr_df["area_ha"], 0.0)

    sum_full = (
        attr_df.groupby(["year", "subzone_id", "subzone_name", "presumed_cause"], as_index=False)
        .agg(
            patch_count=("loss_id", "count"),
            total_area_ha=("area_ha", "sum"),
            small_01_05ha_count=("is_small_01_05", "sum"),
            small_01_05ha_area_ha=("small_area_ha", "sum"),
            in_protected_area_ha=("pa_area_ha", "sum"),
            sar_confirmed_count=("sar_confirmed", "sum"),
            firms_matched_count=("firms_match", "sum"),
        )
        .sort_values(["year", "subzone_id", "presumed_cause"])
    )
    for col in ("total_area_ha", "small_01_05ha_area_ha", "in_protected_area_ha"):
        sum_full[col] = sum_full[col].round(2)
    p_sum_full = OUTPUTS_DIR / "bostanlyk_loss_summary.csv"
    sum_full.to_csv(p_sum_full, index=False)

    # Load Hansen annual loss from Phase 1 summary for comparison column
    p1_sum = json.loads((DATA_PROC_DIR / "phase1_summary.json").read_text(encoding="utf-8"))
    han_by_yr = p1_sum["hansen_gfc"]["loss_2018_2025_ha_by_year"]

    causes = ["fire", "construction", "logging", "natural_degradation"]
    yr_piv = attr_df.pivot_table(index="year", columns="presumed_cause", values="area_ha", aggfunc="sum", fill_value=0.0)
    for c in causes:
        if c not in yr_piv.columns:
            yr_piv[c] = 0.0
    yr_rows = []
    for yr in range(2019, 2026):
        sub = attr_df[attr_df["year"] == yr]
        row_d = {"year": yr}
        for c in causes:
            row_d[f"{c}_ha"] = round(float(yr_piv.loc[yr, c]) if yr in yr_piv.index else 0.0, 2)
        row_d["total_area_ha"] = round(float(sub["area_ha"].sum()), 2)
        row_d["patch_count"] = int(len(sub))
        row_d["hansen_gfc_ha"] = float(han_by_yr.get(str(yr), 0.0))
        yr_rows.append(row_d)
    p_sum_yr = OUTPUTS_DIR / "bostanlyk_loss_summary_by_year.csv"
    pd.DataFrame(yr_rows).to_csv(p_sum_yr, index=False)

    sz_piv = attr_df.pivot_table(index="subzone_name", columns="presumed_cause", values="area_ha", aggfunc="sum", fill_value=0.0)
    for c in causes:
        if c not in sz_piv.columns:
            sz_piv[c] = 0.0
    sz_rows = []
    for sz_name in sz_piv.index:
        sub = attr_df[attr_df["subzone_name"] == sz_name]
        row_d = {"subzone_name": sz_name}
        for c in causes:
            row_d[f"{c}_ha"] = round(float(sz_piv.loc[sz_name, c]), 2)
        row_d["total_area_ha"] = round(float(sub["area_ha"].sum()), 2)
        row_d["patch_count"] = int(len(sub))
        sz_rows.append(row_d)
    p_sum_sz = OUTPUTS_DIR / "bostanlyk_loss_summary_by_subzone.csv"
    pd.DataFrame(sz_rows).sort_values("total_area_ha", ascending=False).to_csv(p_sum_sz, index=False)

    # 14. Phase 3 Summary JSON
    cause_summary = {
        c: {
            "patch_count": int((attr_df["presumed_cause"] == c).sum()),
            "area_ha": round(float(attr_df.loc[attr_df["presumed_cause"] == c, "area_ha"].sum()), 2),
        }
        for c in causes
    }
    phase3_summary = {
        "accepted_patches": int(len(attr_df)),
        "total_loss_area_ha": round(float(attr_df["area_ha"].sum()), 2),
        "small_01_05ha_patches": int(attr_df["is_small_01_05"].sum()),
        "small_01_05ha_pct": round(100.0 * float(attr_df["is_small_01_05"].mean()), 1),
        "shadow_artifacts_rejected_count": n_rejected,
        "shadow_artifacts_rejected_ha": rejected_ha,
        "sar_confirmed_patches": int(attr_df["sar_confirmed"].sum()),
        "sar_confirmed_pct": round(100.0 * float(attr_df["sar_confirmed"].mean()), 1),
        "firms_matched_patches": int(attr_df["firms_match"].sum()),
        "in_protected_area_patches": int(attr_df["in_protected_area"].sum()),
        "in_protected_area_ha": round(float(attr_df["pa_area_ha"].sum()), 2),
        "hansen_overlap_patches": int(attr_df["hansen_overlap"].sum()),
        "hansen_overlap_ha": round(float(hansen_overlap_ha[accepted_mask].sum()), 2),
        "by_cause": cause_summary,
        "by_year": yr_rows,
        "by_subzone": sz_rows,
        "elapsed_s": round(time.time() - t_start, 1),
        "outputs": {
            p.name: {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
            for p in (p_loss_yr, p_geojson, p_shp_zip, p_sum_full, p_sum_yr, p_sum_sz)
        },
    }
    p3_path = DATA_PROC_DIR / "phase3_summary.json"
    p3_path.write_text(json.dumps(phase3_summary, indent=2), encoding="utf-8")

    print(f"\nPhase 3 complete in {phase3_summary['elapsed_s']}s!")
    print(f"Accepted patches: {phase3_summary['accepted_patches']:,} | Total area: {phase3_summary['total_loss_area_ha']:,.2f} ha")
    print("By cause:", json.dumps(cause_summary))


if __name__ == "__main__":
    main()
