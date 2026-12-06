"""Phase 2 (GEE Cloud Compute): Mid-summer Sentinel-2 L2A composites (2019-2025) +
Deliverable #1 (Tree-Cover GeoTIFFs) + Mandatory Minimum (2018 vs. 2025 NDVI loss).

Uses cached 2018 10 m Element84 composite on disk (if present) and computes 2019-2025
July-August median composites on Google Earth Engine (COPERNICUS/S2_SR_HARMONIZED),
downloading tiled arrays directly into compressed GeoTIFFs via high-volume computePixels.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
from pathlib import Path
import threading
import time
from typing import Any

import ee
import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.windows import Window

from pipeline.config import (
    CRS_UTM,
    DATA_PROC_DIR,
    GEE_HIGH_VOLUME_URL,
    GEE_PROJECT_ID,
    YEARS,
)
from pipeline.phase2_sentinel2_composites import (
    NODATA_I16,
    S2_INDICES_DIR,
    S2_RGB_DIR,
    generate_deliverable1_and_minimum,
)


def _mask_s2_sr(img: ee.Image) -> ee.Image:
    """Exclude NoData, Saturated, Cloud Shadow, Clouds, Cirrus, Snow/Ice; keep SCL=2 (dark conifers)."""
    scl = img.select("SCL")
    good = (
        scl.neq(0)
        .And(scl.neq(1))
        .And(scl.neq(3))
        .And(scl.neq(8))
        .And(scl.neq(9))
        .And(scl.neq(10))
        .And(scl.neq(11))
    )
    pos = (
        img.select("B4").gt(0)
        .And(img.select("B8").gt(0))
        .And(img.select("B11").gt(0))
        .And(img.select("B12").gt(0))
    )
    return img.updateMask(good.And(pos))


def build_gee_summer_image(
    year: int,
    roi: ee.Geometry,
    include_evi_rgb: bool,
) -> tuple[ee.Image, list[str], int]:
    """Build harmonized July-August median index image in GEE and return scene count."""
    col = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(roi)
        .filterDate(f"{year}-07-01", f"{year}-09-01")
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 25))
    )
    scene_count = int(col.size().getInfo())
    if scene_count == 0:
        raise RuntimeError(f"GEE returned 0 scenes for {year} July-Aug over Bostanlyk.")

    med = col.map(_mask_s2_sr).median()

    ndvi = (
        med.normalizedDifference(["B8", "B4"])
        .multiply(10000)
        .round()
        .clamp(-20000, 20000)
        .unmask(NODATA_I16)
        .toInt16()
        .rename("ndvi")
    )
    nbr = (
        med.normalizedDifference(["B8", "B12"])
        .multiply(10000)
        .round()
        .clamp(-20000, 20000)
        .unmask(NODATA_I16)
        .toInt16()
        .rename("nbr")
    )
    ndbi = (
        med.normalizedDifference(["B11", "B8"])
        .multiply(10000)
        .round()
        .clamp(-20000, 20000)
        .unmask(NODATA_I16)
        .toInt16()
        .rename("ndbi")
    )

    bands = [ndvi, nbr, ndbi]
    band_names = ["ndvi", "nbr", "ndbi"]

    if include_evi_rgb:
        nir = med.select("B8").divide(10000.0)
        red = med.select("B4").divide(10000.0)
        blue = med.select("B2").divide(10000.0)
        denom = nir.add(red.multiply(6.0)).subtract(blue.multiply(7.5)).add(1.0)
        evi = (
            nir.subtract(red)
            .multiply(2.5)
            .divide(denom)
            .updateMask(denom.abs().gt(0.001))
            .multiply(10000)
            .round()
            .clamp(-10000, 15000)
            .unmask(NODATA_I16)
            .toInt16()
            .rename("evi")
        )
        r_u8 = med.select("B4").divide(3000.0).clamp(0.0, 1.0).multiply(254.0).add(1.0).round().unmask(0).toInt16().rename("r")
        g_u8 = med.select("B3").divide(3000.0).clamp(0.0, 1.0).multiply(254.0).add(1.0).round().unmask(0).toInt16().rename("g")
        b_u8 = med.select("B2").divide(3000.0).clamp(0.0, 1.0).multiply(254.0).add(1.0).round().unmask(0).toInt16().rename("b")
        bands.extend([evi, r_u8, g_u8, b_u8])
        band_names.extend(["evi", "r", "g", "b"])

    return ee.Image.cat(bands), band_names, scene_count


def _fetch_gee_tile(
    img: ee.Image,
    band_names: list[str],
    transform: Affine,
    res_m: float,
    col_off: int,
    row_off: int,
    tw: int,
    th: int,
) -> np.ndarray:
    """Download one tile via GEE computePixels with exponential backoff retry."""
    req = {
        "expression": img,
        "fileFormat": "NUMPY_NDARRAY",
        "bandIds": band_names,
        "grid": {
            "dimensions": {"width": int(tw), "height": int(th)},
            "affineTransform": {
                "scaleX": float(res_m),
                "shearX": 0.0,
                "translateX": float(transform.c + col_off * res_m),
                "shearY": 0.0,
                "scaleY": float(-res_m),
                "translateY": float(transform.f - row_off * res_m),
            },
            "crsCode": CRS_UTM,
        },
    }
    last_err: Exception | None = None
    for attempt in range(4):
        try:
            return ee.data.computePixels(req)
        except Exception as exc:
            last_err = exc
            if attempt < 3:
                time.sleep(2.0 * (2 ** attempt))
    raise RuntimeError(f"GEE computePixels failed at ({col_off},{row_off}) after 4 attempts: {last_err}")


def composite_year_gee(
    year: int,
    roi: ee.Geometry,
    ref_transform: Affine,
    ref_width: int,
    ref_height: int,
    dist_mask_10m: np.ndarray,
    dist_mask_20m: np.ndarray,
    workers: int = 10,
    force: bool = False,
) -> dict[str, Any] | None:
    """Composite one year on GEE and stream tiles straight into compressed GeoTIFFs."""
    is_endpoint = year in (2018, 2025)
    S2_INDICES_DIR.mkdir(parents=True, exist_ok=True)
    if is_endpoint:
        S2_RGB_DIR.mkdir(parents=True, exist_ok=True)
        res_m = 10.0
        grid_h, grid_w = ref_height, ref_width
        grid_transform = ref_transform
        dist_mask = dist_mask_10m
        tile_size = 1024
        out_paths = {
            "ndvi": S2_INDICES_DIR / f"ndvi_{year}_10m.tif",
            "nbr": S2_INDICES_DIR / f"nbr_{year}_10m.tif",
            "ndbi": S2_INDICES_DIR / f"ndbi_{year}_10m.tif",
            "evi": S2_INDICES_DIR / f"evi_{year}_10m.tif",
            "rgb": S2_RGB_DIR / f"rgb_{year}_10m.tif",
        }
    else:
        res_m = 20.0
        grid_h, grid_w = dist_mask_20m.shape
        grid_transform = Affine(20.0, 0.0, ref_transform.c, 0.0, -20.0, ref_transform.f)
        dist_mask = dist_mask_20m
        tile_size = 1536
        out_paths = {
            "ndvi": S2_INDICES_DIR / f"ndvi_{year}_20m.tif",
            "nbr": S2_INDICES_DIR / f"nbr_{year}_20m.tif",
            "ndbi": S2_INDICES_DIR / f"ndbi_{year}_20m.tif",
        }

    if all(p.exists() for p in out_paths.values()) and not force:
        print(f"[{year}] Cached composites found; skipping.", flush=True)
        return None

    t0 = time.time()
    gee_img, band_names, scene_count = build_gee_summer_image(year, roi, include_evi_rgb=is_endpoint)

    active_tiles: list[tuple[int, int, int, int]] = []
    inactive_tiles: list[tuple[int, int, int, int]] = []
    for row_off in range(0, grid_h, tile_size):
        th = min(tile_size, grid_h - row_off)
        for col_off in range(0, grid_w, tile_size):
            tw = min(tile_size, grid_w - col_off)
            if np.any(dist_mask[row_off : row_off + th, col_off : col_off + tw]):
                active_tiles.append((col_off, row_off, tw, th))
            else:
                inactive_tiles.append((col_off, row_off, tw, th))

    print(
        f"[{year}] GEE S2_SR_HARMONIZED ({int(res_m)}m): {scene_count} summer scenes | "
        f"{len(active_tiles)} active tiles (skipping {len(inactive_tiles)} outside tiles)...",
        flush=True,
    )

    i16_profile = {
        "driver": "GTiff",
        "height": grid_h,
        "width": grid_w,
        "count": 1,
        "dtype": "int16",
        "crs": CRS_UTM,
        "transform": grid_transform,
        "nodata": NODATA_I16,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    rgb_profile = {
        "driver": "GTiff",
        "height": grid_h,
        "width": grid_w,
        "count": 3,
        "dtype": "uint8",
        "crs": CRS_UTM,
        "transform": grid_transform,
        "nodata": 0,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }

    index_keys = ["ndvi", "nbr", "ndbi", "evi"] if is_endpoint else ["ndvi", "nbr", "ndbi"]
    tmp_paths = {k: out_paths[k].with_suffix(".tif.part") for k in index_keys}
    writers = {k: rasterio.open(tmp_paths[k], "w", **i16_profile) for k in index_keys}
    rgb_tmp = out_paths["rgb"].with_suffix(".tif.part") if is_endpoint else None
    rgb_writer = rasterio.open(rgb_tmp, "w", **rgb_profile) if is_endpoint else None

    write_lock = threading.Lock()
    try:
        # Fill exterior tiles with nodata once
        for col_off, row_off, tw, th in inactive_tiles:
            win = Window(col_off, row_off, tw, th)
            empty_i16 = np.full((th, tw), NODATA_I16, dtype=np.int16)
            for w in writers.values():
                w.write(empty_i16, 1, window=win)
            if rgb_writer is not None:
                rgb_writer.write(np.zeros((3, th, tw), dtype=np.uint8), window=win)

        done_cnt = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    _fetch_gee_tile, gee_img, band_names, grid_transform, res_m, col_off, row_off, tw, th
                ): (col_off, row_off, tw, th)
                for col_off, row_off, tw, th in active_tiles
            }
            for fut in as_completed(futs):
                col_off, row_off, tw, th = futs[fut]
                arr = fut.result()
                win = Window(col_off, row_off, tw, th)
                tile_dist = dist_mask[row_off : row_off + th, col_off : col_off + tw]

                with write_lock:
                    for k in index_keys:
                        band_arr = arr[k].astype(np.int16, copy=True)
                        band_arr[~tile_dist] = NODATA_I16
                        writers[k].write(band_arr, 1, window=win)
                    if rgb_writer is not None:
                        rgb_arr = np.stack([
                            np.where(tile_dist, np.clip(arr["r"], 0, 255).astype(np.uint8), 0),
                            np.where(tile_dist, np.clip(arr["g"], 0, 255).astype(np.uint8), 0),
                            np.where(tile_dist, np.clip(arr["b"], 0, 255).astype(np.uint8), 0),
                        ], axis=0)
                        rgb_writer.write(rgb_arr, window=win)

                done_cnt += 1
                if done_cnt % 15 == 0 or done_cnt == len(active_tiles):
                    print(f"      [{year}] tiles {done_cnt}/{len(active_tiles)} ({time.time() - t0:.1f}s)", flush=True)
    finally:
        for w in writers.values():
            w.close()
        if rgb_writer is not None:
            rgb_writer.close()

    for k, tmp_p in tmp_paths.items():
        tmp_p.replace(out_paths[k])
    if is_endpoint and rgb_tmp is not None:
        rgb_tmp.replace(out_paths["rgb"])

    elapsed = round(time.time() - t0, 1)
    print(f"[{year}] Finished via GEE in {elapsed}s", flush=True)
    return {
        "source": "COPERNICUS/S2_SR_HARMONIZED (GEE)",
        "resolution_m": int(res_m),
        "summer_window": f"{year}-07-01 to {year}-08-31",
        "scenes_count": scene_count,
        "active_tiles": len(active_tiles),
        "elapsed_s": elapsed,
    }


def fetch_dynamic_world_gee(
    year: int,
    roi: ee.Geometry,
    ref_transform: Affine,
    ref_width: int,
    ref_height: int,
    dist_mask_10m: np.ndarray,
    workers: int = 10,
    force: bool = False,
) -> Path:
    """Download Dynamic World V1 July-Aug median (trees, built, bare %) at 10 m via GEE."""
    out_path = DATA_PROC_DIR / f"dw_{year}_10m.tif"
    if out_path.exists() and not force:
        print(f"[DW {year}] Cached {out_path.name} found; skipping.", flush=True)
        return out_path

    t0 = time.time()
    col = (
        ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1")
        .filterBounds(roi)
        .filterDate(f"{year}-07-01", f"{year}-09-01")
    )
    scene_count = int(col.size().getInfo())
    dw_img = (
        col.select(["trees", "built", "bare"])
        .median()
        .multiply(100.0)
        .round()
        .clamp(0, 100)
        .unmask(255)
        .toUint8()
    )

    tile_size = 2048
    active_tiles: list[tuple[int, int, int, int]] = []
    inactive_tiles: list[tuple[int, int, int, int]] = []
    for row_off in range(0, ref_height, tile_size):
        th = min(tile_size, ref_height - row_off)
        for col_off in range(0, ref_width, tile_size):
            tw = min(tile_size, ref_width - col_off)
            if np.any(dist_mask_10m[row_off : row_off + th, col_off : col_off + tw]):
                active_tiles.append((col_off, row_off, tw, th))
            else:
                inactive_tiles.append((col_off, row_off, tw, th))

    print(
        f"[DW {year}] Fetching Dynamic World V1 ({scene_count} summer scenes, {len(active_tiles)} active tiles)...",
        flush=True,
    )

    profile = {
        "driver": "GTiff",
        "height": ref_height,
        "width": ref_width,
        "count": 3,
        "dtype": "uint8",
        "crs": CRS_UTM,
        "transform": ref_transform,
        "nodata": 255,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    tmp_path = out_path.with_suffix(".tif.part")
    band_names = ["trees", "built", "bare"]
    write_lock = threading.Lock()
    with rasterio.open(tmp_path, "w", **profile) as dst:
        for col_off, row_off, tw, th in inactive_tiles:
            dst.write(np.full((3, th, tw), 255, dtype=np.uint8), window=Window(col_off, row_off, tw, th))

        done_cnt = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    _fetch_gee_tile, dw_img, band_names, ref_transform, 10.0, col_off, row_off, tw, th
                ): (col_off, row_off, tw, th)
                for col_off, row_off, tw, th in active_tiles
            }
            for fut in as_completed(futs):
                col_off, row_off, tw, th = futs[fut]
                arr = fut.result()
                tile_dist = dist_mask_10m[row_off : row_off + th, col_off : col_off + tw]
                stack = np.stack([
                    np.where(tile_dist, arr[b].astype(np.uint8), 255) for b in band_names
                ], axis=0)
                with write_lock:
                    dst.write(stack, window=Window(col_off, row_off, tw, th))
                done_cnt += 1
                if done_cnt % 10 == 0 or done_cnt == len(active_tiles):
                    print(f"      [DW {year}] tiles {done_cnt}/{len(active_tiles)} ({time.time() - t0:.1f}s)", flush=True)

    tmp_path.replace(out_path)
    print(f"[DW {year}] Finished in {time.time() - t0:.1f}s", flush=True)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 2 (GEE): Sentinel-2 summer composites & tree-cover loss.")
    parser.add_argument("--project", default=GEE_PROJECT_ID, help="GEE Google Cloud Project ID")
    parser.add_argument("--years", type=int, nargs="*", default=YEARS, help="Years to process (default: 2018..2025)")
    parser.add_argument("--workers", type=int, default=10, help="Parallel GEE computePixels workers")
    parser.add_argument("--force", action="store_true", help="Recompute existing composites")
    parser.add_argument("--skip-post", action="store_true", help="Skip Deliverable #1 & NDVI diff generation")
    args = parser.parse_args()

    ee.Initialize(project=args.project, opt_url=GEE_HIGH_VOLUME_URL)

    boundary_wgs = gpd.read_file(DATA_PROC_DIR / "bostanlyk_boundary.geojson")
    boundary_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_boundary_utm.gpkg")
    roi = ee.Geometry.Rectangle([float(x) for x in boundary_wgs.total_bounds])
    dist_poly_utm = boundary_utm.geometry.iloc[0]

    with rasterio.open(DATA_PROC_DIR / "bostanlyk_worldcover_10m.tif") as s_wc:
        ref_transform = s_wc.transform
        ref_width = s_wc.width
        ref_height = s_wc.height

    dist_mask_10m = ~geometry_mask(
        [dist_poly_utm],
        out_shape=(ref_height, ref_width),
        transform=ref_transform,
        invert=False,
    )
    h20 = int(math.ceil(ref_height / 2))
    w20 = int(math.ceil(ref_width / 2))
    transform_20m = Affine(20.0, 0.0, ref_transform.c, 0.0, -20.0, ref_transform.f)
    dist_mask_20m = ~geometry_mask(
        [dist_poly_utm],
        out_shape=(h20, w20),
        transform=transform_20m,
        invert=False,
    )

    manifest_path = DATA_PROC_DIR / "phase2_gee_manifest.json"
    manifest: dict[str, Any] = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    )

    for yr in args.years:
        info = composite_year_gee(
            yr, roi, ref_transform, ref_width, ref_height,
            dist_mask_10m, dist_mask_20m,
            workers=args.workers, force=args.force,
        )
        if info is not None:
            manifest[str(yr)] = info
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if not args.skip_post:
        for dw_yr in (2018, 2025):
            fetch_dynamic_world_gee(
                dw_yr, roi, ref_transform, ref_width, ref_height, dist_mask_10m,
                workers=args.workers, force=args.force,
            )
        summary = generate_deliverable1_and_minimum(dist_mask_10m, dist_mask_20m, ref_transform)
        summary_path = DATA_PROC_DIR / "phase2_summary.json"
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nPhase 2 complete! Summary written to {summary_path}", flush=True)


if __name__ == "__main__":
    main()
