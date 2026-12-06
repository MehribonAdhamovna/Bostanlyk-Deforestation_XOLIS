"""Phase 2: Mid-summer Sentinel-2 L2A composites (2018-2025), Tree-Cover GeoTIFF,
and Mandatory Minimum 2018 vs. 2025 NDVI differencing forest loss map for Bostanlyk.

Follows Challenge 4 PDF guidance strictly:
- Mid-summer composites only: July 1 - August 31 (avoids snow & grass senescence).
- Source: Element84 Earth Search STAC (official Copernicus Sentinel-2 L2A COGs).
- Speed & RAM optimizations:
  * Tight per-tile Bostanlyk polygon intersection bounds (skips pixels outside Bostanlyk)
  * Cleanest full-swath primary scene per tile + lazy gap-fill only if <98% valid coverage
  * Explicit 20 m COG overview reads (overview_level=0) for 2019-2024; native 10 m for 2018/2025
  * Disk memmap accumulators for 10 m endpoints; row-strip GeoTIFF I/O
- SCL masking excluding cloud, shadow, cirrus, snow/ice, saturated/nodata; keeps SCL=2
  (dark mountain conifer/juniper pixels) while handling terrain shadows via DEM mask.
- Deliverable #1: bostanlyk_tree_cover_2018.tif & bostanlyk_tree_cover_2025.tif (GeoTIFF).
- Mandatory Minimum: bostanlyk_ndvi_diff_2018_2025.tif & bostanlyk_loss_2018_2025_min.tif.
"""

from __future__ import annotations

import os

# Must be set BEFORE importing rasterio so GDAL picks up HTTP/curl optimizations
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("GDAL_HTTP_MULTIPLEX", "NO")
os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
os.environ.setdefault("CPL_VSIL_CURL_CHUNK_SIZE", "2097152")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "120")
os.environ.setdefault("GDAL_HTTP_CONNECTTIMEOUT", "15")
os.environ.setdefault("GDAL_HTTP_LOW_SPEED_LIMIT", "1024")
os.environ.setdefault("GDAL_HTTP_LOW_SPEED_TIME", "35")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
os.environ.setdefault("GDAL_CACHEMAX", "256")

import argparse
from concurrent.futures import ThreadPoolExecutor
import gc
import hashlib
import json
import math
from pathlib import Path
import shutil
import threading
import time
from typing import Any

import geopandas as gpd
import numpy as np
import pystac_client
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import from_bounds
from scipy import ndimage
from shapely.geometry import box

from pipeline.config import (
    CRS_UTM,
    DATA_PROC_DIR,
    MMU_PIXELS,
    OUTPUTS_DIR,
    SUMMER_WINDOW,
    YEARS,
)

EARTH_SEARCH_STAC = "https://earth-search.aws.element84.com/v1"
S2_INDICES_DIR = DATA_PROC_DIR / "s2_indices"
S2_RGB_DIR = DATA_PROC_DIR / "s2_rgb"
TMP_MMAP_DIR = DATA_PROC_DIR / "_tmp_mmap"

# SCL classes to mask out: 0=NoData, 1=Saturated/Defective, 3=CloudShadow,
# 8=CloudMed, 9=CloudHigh, 10=ThinCirrus, 11=Snow/Ice
SCL_BAD_CLASSES = np.array([0, 1, 3, 8, 9, 10, 11], dtype=np.uint8)
NODATA_I16 = -32768
NODATA_U8 = 255


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _asset_scale_offset(item: Any, asset_key: str) -> tuple[float, float]:
    asset = item.assets.get(asset_key)
    if asset is None:
        return 0.0001, 0.0
    rb = (asset.extra_fields.get("raster:bands") or [{}])[0]
    scale = float(rb.get("scale", 0.0001))
    offset = float(rb.get("offset", 0.0))
    return scale, offset


def select_summer_candidates(year: int, bbox_wgs: list[float]) -> dict[str, list[dict[str, Any]]]:
    """Query Element84 Earth Search STAC and return up to 3 cleanest distinct-date scenes per MGRS tile."""
    client = pystac_client.Client.open(EARTH_SEARCH_STAC)
    start_mmdd, end_mmdd = SUMMER_WINDOW
    dt_range = f"{year}-{start_mmdd}/{year}-{end_mmdd}"

    items = list(
        client.search(
            collections=["sentinel-2-l2a"],
            bbox=bbox_wgs,
            datetime=dt_range,
            query={"eo:cloud_cover": {"lt": 15}},
        ).items()
    )
    if not items:
        raise RuntimeError(f"No Sentinel-2 L2A scenes found on Earth Search for {year} ({dt_range}).")

    by_tile: dict[str, list[Any]] = {}
    for it in items:
        tile = str(it.properties.get("grid:code") or it.properties.get("s2:mgrs_tile") or "UNKNOWN")
        by_tile.setdefault(tile, []).append(it)

    candidates_by_tile: dict[str, list[dict[str, Any]]] = {}
    for tile, tile_items in sorted(by_tile.items()):
        pool = [it for it in tile_items if float(it.properties.get("s2:nodata_pixel_percentage", 0.0)) < 10.0]
        if not pool:
            pool = [it for it in tile_items if float(it.properties.get("s2:nodata_pixel_percentage", 0.0)) < 50.0]
        if not pool:
            pool = tile_items

        pool.sort(key=lambda it: float(it.properties.get("eo:cloud_cover", 100.0)))

        chosen: list[Any] = []
        seen_dates: set[str] = set()
        for it in pool:
            d = str(it.datetime.date()) if it.datetime else str(it.properties.get("datetime", ""))[:10]
            if d in seen_dates:
                continue
            seen_dates.add(d)
            chosen.append(it)
            if len(chosen) >= 3:
                break

        band_keys = ("red", "nir", "blue", "green", "swir16", "swir22", "scl")
        tile_list = []
        for it in chosen:
            minx_utm, miny_utm, maxx_utm, maxy_utm = transform_bounds("EPSG:4326", CRS_UTM, *it.bbox)
            assets = {k: it.assets[k].href for k in band_keys if k in it.assets}
            scales = {k: _asset_scale_offset(it, k) for k in assets if k != "scl"}
            tile_list.append(
                {
                    "id": it.id,
                    "datetime": it.datetime.isoformat() if it.datetime else str(it.properties.get("datetime", "")),
                    "mgrs_tile": tile,
                    "cloud_cover": float(it.properties.get("eo:cloud_cover", 0.0)),
                    "nodata_pct": float(it.properties.get("s2:nodata_pixel_percentage", 0.0)),
                    "processing_baseline": str(it.properties.get("s2:processing_baseline", "")),
                    "bbox_utm": [minx_utm, miny_utm, maxx_utm, maxy_utm],
                    "assets": assets,
                    "scales": scales,
                }
            )
        candidates_by_tile[tile] = tile_list
    return candidates_by_tile


def _compute_tight_grid_overlap(
    scene_bbox_utm: list[float],
    dist_poly_utm: Any,
    grid_transform: Affine,
    grid_width: int,
    grid_height: int,
    res_m: float,
) -> tuple[int, int, int, int, tuple[float, float, float, float], Affine, Any] | None:
    """Intersect scene footprint with Bostanlyk polygon (tight bounds) and map to target grid slice."""
    inter = dist_poly_utm.intersection(box(*scene_bbox_utm))
    if inter.is_empty:
        return None
    s_left, s_bottom, s_right, s_top = inter.bounds

    g_left = grid_transform.c
    g_top = grid_transform.f
    g_right = g_left + grid_width * res_m
    g_bottom = g_top - grid_height * res_m

    i_left = max(g_left, s_left)
    i_bottom = max(g_bottom, s_bottom)
    i_right = min(g_right, s_right)
    i_top = min(g_top, s_top)

    if i_right <= i_left or i_top <= i_bottom:
        return None

    c0 = max(0, int(math.floor((i_left - g_left) / res_m)))
    c1 = min(grid_width, int(math.ceil((i_right - g_left) / res_m)))
    r0 = max(0, int(math.floor((g_top - i_top) / res_m)))
    r1 = min(grid_height, int(math.ceil((g_top - i_bottom) / res_m)))
    if c1 <= c0 or r1 <= r0:
        return None

    w_left = g_left + c0 * res_m
    w_right = g_left + c1 * res_m
    w_top = g_top - r0 * res_m
    w_bottom = g_top - r1 * res_m
    w_transform = Affine(res_m, 0.0, w_left, 0.0, -res_m, w_top)
    return r0, r1, c0, c1, (w_left, w_bottom, w_right, w_top), w_transform, inter


def _read_band_window(
    href: str,
    win_bounds_utm: tuple[float, float, float, float],
    win_transform: Affine,
    out_shape: tuple[int, int],
    resampling: Resampling,
    dtype: str,
    use_overview_20m: bool = False,
) -> np.ndarray:
    """Open band COG once and read only the tight Bostanlyk intersection window."""
    h, w = out_shape
    l, b, r, t = win_bounds_utm

    def _open_src():
        if use_overview_20m:
            try:
                return rasterio.open(href, overview_level=0)
            except Exception:
                return rasterio.open(href)
        return rasterio.open(href)

    last_err: Exception | None = None
    for attempt in range(3):
        try:
            with _open_src() as src:
                if str(src.crs) == CRS_UTM:
                    win = from_bounds(l, b, r, t, src.transform)
                    arr = src.read(
                        1,
                        window=win,
                        out_shape=(h, w),
                        boundless=True,
                        fill_value=0,
                        resampling=resampling,
                    )
                    return arr.astype(dtype, copy=False)

                dst = np.zeros((h, w), dtype=dtype)
                reproject(
                    source=rasterio.band(src, 1),
                    destination=dst,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    src_nodata=0,
                    dst_transform=win_transform,
                    dst_crs=CRS_UTM,
                    dst_nodata=0,
                    resampling=resampling,
                )
                return dst
        except rasterio.errors.RasterioIOError as exc:
            last_err = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Failed reading {href} after 3 attempts: {last_err}")


def _scale_sr(raw: np.ndarray, scale: float, offset: float) -> np.ndarray:
    valid = raw > 0
    sr = np.full(raw.shape, np.nan, dtype=np.float32)
    sr[valid] = np.clip(raw[valid].astype(np.float32) * np.float32(scale) + np.float32(offset), 0.0, 1.0)
    return sr


def _fetch_scene_slice(
    scene: dict[str, Any],
    win_bounds_utm: tuple[float, float, float, float],
    win_transform: Affine,
    out_shape: tuple[int, int],
    full_10m_mode: bool,
    max_band_workers: int,
) -> dict[str, np.ndarray] | None:
    """Fetch all required bands of one scene in parallel and compute masked indices."""
    assets = scene["assets"]
    scales = scene["scales"]
    use_ov = not full_10m_mode

    bands_needed = [
        ("scl", Resampling.nearest, "uint8", False),
        ("red", Resampling.nearest, "uint16", use_ov),
        ("nir", Resampling.nearest, "uint16", use_ov),
        ("swir16", Resampling.bilinear, "uint16", False),
        ("swir22", Resampling.bilinear, "uint16", False),
    ]
    if full_10m_mode:
        bands_needed.extend([
            ("blue", Resampling.bilinear, "uint16", True),
            ("green", Resampling.bilinear, "uint16", True),
        ])

    raw_bands: dict[str, np.ndarray] = {}
    with ThreadPoolExecutor(max_workers=max_band_workers) as pool:
        futs = {
            bname: pool.submit(
                _read_band_window, assets[bname], win_bounds_utm, win_transform, out_shape, resamp, dt, ov
            )
            for bname, resamp, dt, ov in bands_needed
        }
        for bname, fut in futs.items():
            raw_bands[bname] = fut.result()

    scl = raw_bands.pop("scl")
    good = ~np.isin(scl, SCL_BAD_CLASSES)
    del scl
    if not np.any(good):
        return None

    red = _scale_sr(raw_bands.pop("red"), *scales["red"])
    nir = _scale_sr(raw_bands.pop("nir"), *scales["nir"])
    swir16 = _scale_sr(raw_bands.pop("swir16"), *scales["swir16"])
    swir22 = _scale_sr(raw_bands.pop("swir22"), *scales["swir22"])

    valid = good & np.isfinite(red) & np.isfinite(nir) & np.isfinite(swir16) & np.isfinite(swir22)

    if full_10m_mode:
        blue = _scale_sr(raw_bands.pop("blue"), *scales["blue"])
        green = _scale_sr(raw_bands.pop("green"), *scales["green"])
        valid &= np.isfinite(blue) & np.isfinite(green)
        denom = nir + np.float32(6.0) * red - np.float32(7.5) * blue + np.float32(1.0)
        evi = np.full(out_shape, np.nan, dtype=np.float32)
        evi_ok = valid & (np.abs(denom) > 1e-3)
        evi[evi_ok] = np.clip(np.float32(2.5) * (nir[evi_ok] - red[evi_ok]) / denom[evi_ok], -1.0, 1.5)
        valid &= np.isfinite(evi)

    if not np.any(valid):
        return None

    eps = np.float32(1e-6)
    ndvi = np.full(out_shape, np.nan, dtype=np.float32)
    nbr = np.full(out_shape, np.nan, dtype=np.float32)
    ndbi = np.full(out_shape, np.nan, dtype=np.float32)

    ndvi[valid] = np.clip((nir[valid] - red[valid]) / (nir[valid] + red[valid] + eps), -1.0, 1.0)
    nbr[valid] = np.clip((nir[valid] - swir22[valid]) / (nir[valid] + swir22[valid] + eps), -1.0, 1.0)
    ndbi[valid] = np.clip((swir16[valid] - nir[valid]) / (swir16[valid] + nir[valid] + eps), -1.0, 1.0)

    out: dict[str, np.ndarray] = {"valid": valid, "ndvi": ndvi, "nbr": nbr, "ndbi": ndbi}
    if full_10m_mode:
        out["evi"] = evi
        out["r"] = np.where(valid, red, np.nan)
        out["g"] = np.where(valid, green, np.nan)
        out["b"] = np.where(valid, blue, np.nan)
    return out


def _write_strip_geotiff(
    path: Path,
    arr_fn,
    height: int,
    width: int,
    transform: Affine,
    nodata: float | int,
    dtype: str,
    count: int = 1,
    strip_rows: int = 2048,
) -> None:
    """Write a GeoTIFF strip-by-strip to keep peak RAM tiny."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tif.part")
    profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": count,
        "dtype": dtype,
        "crs": CRS_UTM,
        "transform": transform,
        "nodata": nodata,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    with rasterio.open(tmp, "w", **profile) as dst:
        for r0 in range(0, height, strip_rows):
            r1 = min(height, r0 + strip_rows)
            win = rasterio.windows.Window(0, r0, width, r1 - r0)
            block = arr_fn(r0, r1)
            if count == 1:
                dst.write(block.astype(dtype, copy=False), 1, window=win)
            else:
                dst.write(block.astype(dtype, copy=False), window=win)
    tmp.replace(path)


def composite_year(
    year: int,
    bbox_wgs: list[float],
    dist_poly_utm: Any,
    ref_transform: Affine,
    ref_width: int,
    ref_height: int,
    dist_mask_10m: np.ndarray,
    dist_mask_20m: np.ndarray,
    band_workers: int = 7,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Composite one July-August year with primary scene + lazy gap-fill per MGRS tile."""
    is_endpoint = year in (2018, 2025)
    S2_INDICES_DIR.mkdir(parents=True, exist_ok=True)
    if is_endpoint:
        S2_RGB_DIR.mkdir(parents=True, exist_ok=True)
        res_m = 10.0
        grid_h, grid_w = ref_height, ref_width
        grid_transform = ref_transform
        dist_mask = dist_mask_10m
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
        out_paths = {
            "ndvi": S2_INDICES_DIR / f"ndvi_{year}_20m.tif",
            "nbr": S2_INDICES_DIR / f"nbr_{year}_20m.tif",
            "ndbi": S2_INDICES_DIR / f"ndbi_{year}_20m.tif",
        }

    if all(p.exists() for p in out_paths.values()) and not force:
        print(f"[{year}] Cached composites found; skipping.", flush=True)
        return []

    t0 = time.time()
    candidates_by_tile = select_summer_candidates(year, bbox_wgs)
    print(f"[{year}] Compositing ({int(res_m)}m) across {len(candidates_by_tile)} MGRS tiles (lazy gap-fill)...", flush=True)

    keys = ["ndvi", "nbr", "ndbi", "evi", "r", "g", "b"] if is_endpoint else ["ndvi", "nbr", "ndbi"]
    mmap_dir = TMP_MMAP_DIR / str(year)
    if is_endpoint:
        if mmap_dir.exists():
            shutil.rmtree(mmap_dir)
        mmap_dir.mkdir(parents=True, exist_ok=True)
        sums = {
            k: np.memmap(mmap_dir / f"{k}.dat", dtype=np.float32, mode="w+", shape=(grid_h, grid_w))
            for k in keys
        }
        counts = np.memmap(mmap_dir / "count.dat", dtype=np.uint8, mode="w+", shape=(grid_h, grid_w))
    else:
        sums = {k: np.zeros((grid_h, grid_w), dtype=np.float32) for k in keys}
        counts = np.zeros((grid_h, grid_w), dtype=np.uint8)

    used_scenes: list[dict[str, Any]] = []
    acc_lock = threading.Lock()

    def _process_tile(tile: str, tile_scenes: list[dict[str, Any]]) -> None:
        prev_cov = 0.0
        tile_mask_cache = None
        for attempt_idx, sc in enumerate(tile_scenes):
            overlap = _compute_tight_grid_overlap(
                sc["bbox_utm"], dist_poly_utm, grid_transform, grid_w, grid_h, res_m
            )
            if overlap is None:
                break
            r0, r1, c0, c1, w_bounds, w_transform, inter_poly = overlap
            out_shape = (r1 - r0, c1 - c0)
            slice_dist = dist_mask[r0:r1, c0:c1]
            if tile_mask_cache is None or tile_mask_cache.shape != out_shape:
                tile_mask_cache = slice_dist & (
                    ~geometry_mask([inter_poly], out_shape=out_shape, transform=w_transform, invert=False)
                )
            tile_dist = tile_mask_cache
            dist_px = int(np.sum(tile_dist))
            if dist_px == 0:
                break

            with acc_lock:
                cur_cov = 100.0 * float(np.sum(counts[r0:r1, c0:c1][tile_dist] > 0)) / dist_px
            if attempt_idx >= 1 and cur_cov >= 95.0:
                break
            prev_cov = cur_cov

            ts = time.time()
            data = _fetch_scene_slice(
                sc, w_bounds, w_transform, out_shape,
                full_10m_mode=is_endpoint,
                max_band_workers=band_workers if is_endpoint else min(5, band_workers),
            )
            if data is None:
                print(f"      [{year}] {tile} #{attempt_idx + 1} ({sc['datetime'][:10]}): 0 valid px", flush=True)
                continue

            valid = data["valid"] & slice_dist
            with acc_lock:
                for k in keys:
                    sums[k][r0:r1, c0:c1][valid] += data[k][valid]
                counts[r0:r1, c0:c1][valid] += 1
                cov_after = 100.0 * float(np.sum(counts[r0:r1, c0:c1][tile_dist] > 0)) / dist_px
                used_scenes.append({k: v for k, v in sc.items() if k not in ("assets", "scales")})

            gain = cov_after - prev_cov
            print(
                f"      [{year}] {tile} #{attempt_idx + 1} ({sc['datetime'][:10]}, "
                f"cloud={sc['cloud_cover']:.2f}%): {time.time() - ts:.1f}s | tile_cov={cov_after:.1f}%",
                flush=True,
            )
            del data, valid
            gc.collect()

            if attempt_idx == 0 and ((sc["cloud_cover"] < 1.5 and cov_after >= 90.0) or cov_after >= 96.0):
                break
            if attempt_idx >= 1 and (cov_after >= 95.0 or gain < 1.0):
                break

    try:
        tile_items = sorted(candidates_by_tile.items())
        if is_endpoint:
            for tile, tile_scenes in tile_items:
                _process_tile(tile, tile_scenes)
        else:
            with ThreadPoolExecutor(max_workers=2) as tile_pool:
                futs = [tile_pool.submit(_process_tile, t, ts_list) for t, ts_list in tile_items]
                for f in futs:
                    f.result()

        # Write compressed GeoTIFFs strip-by-strip
        index_keys = ["ndvi", "nbr", "ndbi", "evi"] if is_endpoint else ["ndvi", "nbr", "ndbi"]
        for k in index_keys:
            def _make_i16_strip(r_start: int, r_end: int, key=k) -> np.ndarray:
                c_strip = counts[r_start:r_end, :]
                d_strip = dist_mask[r_start:r_end, :]
                ok = d_strip & (c_strip > 0)
                out = np.full((r_end - r_start, grid_w), NODATA_I16, dtype=np.int16)
                mean_vals = np.zeros((r_end - r_start, grid_w), dtype=np.float32)
                mean_vals[ok] = sums[key][r_start:r_end, :][ok] / c_strip[ok].astype(np.float32)
                out[ok] = np.rint(np.clip(mean_vals[ok], -2.0, 2.0) * 10000.0).astype(np.int16)
                return out

            _write_strip_geotiff(out_paths[k], _make_i16_strip, grid_h, grid_w, grid_transform, NODATA_I16, "int16", count=1)

        if is_endpoint:
            def _make_rgb_strip(r_start: int, r_end: int) -> np.ndarray:
                c_strip = counts[r_start:r_end, :]
                d_strip = dist_mask[r_start:r_end, :]
                ok = d_strip & (c_strip > 0)
                out = np.zeros((3, r_end - r_start, grid_w), dtype=np.uint8)
                for b_idx, bk in enumerate(("r", "g", "b")):
                    mean_b = np.zeros((r_end - r_start, grid_w), dtype=np.float32)
                    mean_b[ok] = sums[bk][r_start:r_end, :][ok] / c_strip[ok].astype(np.float32)
                    scaled = np.clip(mean_b[ok] / 0.30, 0.0, 1.0) * 254.0 + 1.0
                    out[b_idx][ok] = np.rint(scaled).astype(np.uint8)
                return out

            _write_strip_geotiff(out_paths["rgb"], _make_rgb_strip, grid_h, grid_w, grid_transform, 0, "uint8", count=3)

    finally:
        sums.clear()
        del counts
        gc.collect()
        if is_endpoint and mmap_dir.exists():
            shutil.rmtree(mmap_dir, ignore_errors=True)

    print(f"[{year}] Finished in {time.time() - t0:.1f}s ({len(used_scenes)} scenes used)", flush=True)
    return used_scenes


def _read_i16_strip(path: Path, r0: int, r1: int) -> np.ndarray:
    with rasterio.open(path) as s:
        raw = s.read(1, window=rasterio.windows.Window(0, r0, s.width, r1 - r0))
    out = np.full(raw.shape, np.nan, dtype=np.float32)
    valid = raw != NODATA_I16
    out[valid] = raw[valid].astype(np.float32) * np.float32(1e-4)
    return out


def _read_30m_as_10m_strip(path_30m: Path, r0: int, r1: int, target_w: int) -> np.ndarray:
    with rasterio.open(path_30m) as s:
        sr0 = r0 // 3
        sr1 = min(int(math.ceil(r1 / 3)), s.height)
        arr = s.read(1, window=rasterio.windows.Window(0, sr0, s.width, sr1 - sr0))
    up = np.repeat(np.repeat(arr, 3, axis=0), 3, axis=1)
    offset = r0 - sr0 * 3
    return up[offset : offset + (r1 - r0), :target_w]


def _remove_small_components(mask: np.ndarray, min_pixels: int) -> tuple[np.ndarray, list[int]]:
    struct = np.ones((3, 3), dtype=np.uint8)
    labeled, num = ndimage.label(mask, structure=struct)
    if num == 0:
        return mask.copy(), []
    counts = np.bincount(labeled.ravel())
    keep_ids = np.where(counts >= min_pixels)[0]
    keep_ids = keep_ids[keep_ids != 0]
    keep_lut = np.zeros(num + 1, dtype=bool)
    keep_lut[keep_ids] = True
    filtered = keep_lut[labeled]
    sizes = counts[keep_ids].tolist()
    del labeled
    gc.collect()
    return filtered, sizes


def generate_deliverable1_and_minimum(
    dist_mask_10m: np.ndarray,
    dist_mask_20m: np.ndarray,
    ref_transform: Affine,
) -> dict[str, Any]:
    """Generate Deliverable #1 (Tree-Cover GeoTIFFs) and Mandatory Minimum (2018 vs 2025 NDVI loss) RAM-safely."""
    print("[Post] Generating Deliverable #1 (Tree Cover) & Mandatory Minimum (2018 vs 2025 NDVI loss)...", flush=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    h, w = dist_mask_10m.shape
    strip = 2048

    wc_path = DATA_PROC_DIR / "bostanlyk_worldcover_10m.tif"
    dw18_path = DATA_PROC_DIR / "dw_2018_10m.tif"
    dw25_path = DATA_PROC_DIR / "dw_2025_10m.tif"
    dem_path = DATA_PROC_DIR / "bostanlyk_dem_30m.tif"
    shd_path = DATA_PROC_DIR / "bostanlyk_shadow_mask_30m.tif"
    htc_path = DATA_PROC_DIR / "bostanlyk_hansen_treecover2000_30m.tif"

    ndvi18_p = S2_INDICES_DIR / "ndvi_2018_10m.tif"
    nbr18_p = S2_INDICES_DIR / "nbr_2018_10m.tif"
    ndvi25_p = S2_INDICES_DIR / "ndvi_2025_10m.tif"
    nbr25_p = S2_INDICES_DIR / "nbr_2025_10m.tif"

    # Pass 1: Compute exact district-wide phenological offsets over stable ESA WorldCover Trees (class 10)
    ndvi_diffs_wc: list[np.ndarray] = []
    nbr_diffs_wc: list[np.ndarray] = []
    with rasterio.open(wc_path) as s_wc:
        for r0 in range(0, h, strip):
            r1 = min(h, r0 + strip)
            win = rasterio.windows.Window(0, r0, w, r1 - r0)
            wc = s_wc.read(1, window=win)
            n18 = _read_i16_strip(ndvi18_p, r0, r1)
            n25 = _read_i16_strip(ndvi25_p, r0, r1)
            b18 = _read_i16_strip(nbr18_p, r0, r1)
            b25 = _read_i16_strip(nbr25_p, r0, r1)
            ok = dist_mask_10m[r0:r1, :] & (wc == 10) & np.isfinite(n18) & np.isfinite(n25) & np.isfinite(b18) & np.isfinite(b25)
            if np.any(ok):
                ndvi_diffs_wc.append(n25[ok] - n18[ok])
                nbr_diffs_wc.append(b25[ok] - b18[ok])
    pheno_ndvi_offset = float(np.median(np.concatenate(ndvi_diffs_wc)))
    pheno_nbr_offset = float(np.median(np.concatenate(nbr_diffs_wc)))
    del ndvi_diffs_wc, nbr_diffs_wc
    print(f"      Phenology offset (2025 - 2018 on WC Trees): dNDVI={pheno_ndvi_offset:+.4f}, dNBR={pheno_nbr_offset:+.4f}", flush=True)

    wc_trees_mask = np.zeros((h, w), dtype=bool)
    extra_cand = np.zeros((h, w), dtype=bool)
    valid18 = np.zeros((h, w), dtype=bool)
    valid25 = np.zeros((h, w), dtype=bool)
    cand_loss = np.zeros((h, w), dtype=bool)

    p_diff = OUTPUTS_DIR / "bostanlyk_ndvi_diff_2018_2025.tif"
    tmp_diff = p_diff.with_suffix(".tif.part")
    diff_profile = {
        "driver": "GTiff",
        "height": h,
        "width": w,
        "count": 1,
        "dtype": "float32",
        "crs": CRS_UTM,
        "transform": ref_transform,
        "nodata": np.nan,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }

    with rasterio.open(wc_path) as s_wc, \
         rasterio.open(dw18_path) as s_dw18, \
         rasterio.open(dw25_path) as s_dw25, \
         rasterio.open(tmp_diff, "w", **diff_profile) as dst_diff:
        for r0 in range(0, h, strip):
            r1 = min(h, r0 + strip)
            win = rasterio.windows.Window(0, r0, w, r1 - r0)
            d_s = dist_mask_10m[r0:r1, :]
            wc = s_wc.read(1, window=win)
            dw18_t = s_dw18.read(1, window=win)
            dw25_t = s_dw25.read(1, window=win)
            dem = _read_30m_as_10m_strip(dem_path, r0, r1, w)
            shd = _read_30m_as_10m_strip(shd_path, r0, r1, w)
            htc = _read_30m_as_10m_strip(htc_path, r0, r1, w)

            n18 = _read_i16_strip(ndvi18_p, r0, r1)
            b18 = _read_i16_strip(nbr18_p, r0, r1)
            n25 = _read_i16_strip(ndvi25_p, r0, r1)
            b25 = _read_i16_strip(nbr25_p, r0, r1)

            v18 = d_s & np.isfinite(n18) & np.isfinite(b18)
            v25 = d_s & np.isfinite(n25) & np.isfinite(b25)
            v_both = v18 & v25

            valid18[r0:r1, :] = v18
            valid25[r0:r1, :] = v25

            excluded_wc = np.isin(wc, [40, 50, 70, 80])
            below_tl = np.isnan(dem) | (dem <= 3100.0)
            unshd = shd == 0

            wc_t = (wc == 10) & (n18 >= 0.25) & below_tl & v18
            dw_t = (dw18_t != 255) & (dw18_t >= 45) & (n18 >= 0.35) & (b18 >= 0.15) & unshd & below_tl & (~excluded_wc) & v18
            han_t = (htc != 255) & (htc >= 25) & (n18 >= 0.40) & (b18 >= 0.20) & unshd & below_tl & (~excluded_wc) & v18

            wc_trees_mask[r0:r1, :] = wc_t
            extra_cand[r0:r1, :] = (dw_t | han_t) & (~wc_t)

            dndvi = np.full((r1 - r0, w), np.nan, dtype=np.float32)
            dndvi[v_both] = n25[v_both] - n18[v_both]
            dnbr = np.full((r1 - r0, w), np.nan, dtype=np.float32)
            dnbr[v_both] = b25[v_both] - b18[v_both]
            dst_diff.write(dndvi, 1, window=win)

            dndvi_norm = dndvi - np.float32(pheno_ndvi_offset)
            dnbr_norm = dnbr - np.float32(pheno_nbr_offset)
            dw_drop = ((dw25_t != 255) & (dw25_t < 35)) | (dndvi_norm <= -0.25)

            cand_loss[r0:r1, :] = (
                (wc_t | dw_t | han_t)
                & v_both
                & (dndvi_norm <= -0.18)
                & (dnbr_norm <= -0.12)
                & (n25 < 0.36)
                & dw_drop
            )
    tmp_diff.replace(p_diff)

    extra_clean, _ = _remove_small_components(extra_cand, min_pixels=3)
    del extra_cand
    forest_2018 = valid18 & (wc_trees_mask | extra_clean)
    f18_wc_ha = round(float(np.sum(wc_trees_mask & valid18) * 0.01), 2)
    f18_extra_ha = round(float(np.sum(extra_clean & valid18) * 0.01), 2)
    del wc_trees_mask, extra_clean

    cand_loss &= forest_2018
    loss_min, patch_sizes_px = _remove_small_components(cand_loss, min_pixels=MMU_PIXELS)
    del cand_loss

    forest_2025 = forest_2018 & (~loss_min)

    p_tc18 = OUTPUTS_DIR / "bostanlyk_tree_cover_2018.tif"
    p_tc25 = OUTPUTS_DIR / "bostanlyk_tree_cover_2025.tif"
    p_loss = OUTPUTS_DIR / "bostanlyk_loss_2018_2025_min.tif"

    _write_strip_geotiff(
        p_tc18,
        lambda r0, r1: np.where(valid18[r0:r1], forest_2018[r0:r1].astype(np.uint8), NODATA_U8),
        h, w, ref_transform, NODATA_U8, "uint8",
    )
    _write_strip_geotiff(
        p_tc25,
        lambda r0, r1: np.where(valid25[r0:r1], forest_2025[r0:r1].astype(np.uint8), NODATA_U8),
        h, w, ref_transform, NODATA_U8, "uint8",
    )
    _write_strip_geotiff(
        p_loss,
        lambda r0, r1: np.where(valid18[r0:r1] & valid25[r0:r1], loss_min[r0:r1].astype(np.uint8), NODATA_U8),
        h, w, ref_transform, NODATA_U8, "uint8",
    )

    f18_ha = round(float(np.sum(forest_2018) * 0.01), 2)
    f25_ha = round(float(np.sum(forest_2025) * 0.01), 2)
    loss_ha = round(float(np.sum(loss_min) * 0.01), 2)

    with rasterio.open(wc_path) as s_wc:
        wc_full = s_wc.read(1)
    loss_in_wc_ha = round(float(np.sum(loss_min & (wc_full == 10)) * 0.01), 2)
    loss_in_other_ha = round(float(np.sum(loss_min & (wc_full != 10)) * 0.01), 2)
    del forest_2018, forest_2025, loss_min, valid18, valid25
    gc.collect()

    # Harmonization & coverage diagnostics across all 8 years
    wc_trees_10m = dist_mask_10m & (wc_full == 10)
    wc_trees_20m = dist_mask_20m & (wc_full[::2, ::2] == 10)
    del wc_full
    px_10m_tot = int(np.sum(dist_mask_10m))
    px_20m_tot = int(np.sum(dist_mask_20m))

    annual_diag = {}
    for yr in YEARS:
        if yr in (2018, 2025):
            p_n = S2_INDICES_DIR / f"ndvi_{yr}_10m.tif"
            d_m, t_m, px_tot = dist_mask_10m, wc_trees_10m, px_10m_tot
            res_tag = "10m"
        else:
            p_n = S2_INDICES_DIR / f"ndvi_{yr}_20m.tif"
            d_m, t_m, px_tot = dist_mask_20m, wc_trees_20m, px_20m_tot
            res_tag = "20m"
        if not p_n.exists():
            continue
        with rasterio.open(p_n) as s_n:
            raw = s_n.read(1)
        valid_yr = d_m & (raw != NODATA_I16)
        tree_ok = t_m & (raw != NODATA_I16)
        tree_vals = raw[tree_ok].astype(np.float32) * np.float32(1e-4)
        annual_diag[str(yr)] = {
            "resolution": res_tag,
            "valid_coverage_pct": round(100.0 * float(np.sum(valid_yr)) / px_tot, 2),
            "wc_trees_coverage_pct": round(100.0 * float(np.sum(tree_ok)) / int(np.sum(t_m)), 2),
            "wc_trees_mean_ndvi": round(float(np.mean(tree_vals)), 4),
            "wc_trees_median_ndvi": round(float(np.median(tree_vals)), 4),
        }
        del raw, valid_yr, tree_vals

    patch_areas_ha = [px * 0.01 for px in patch_sizes_px]
    small_patches = [a for a in patch_areas_ha if 0.1 <= a <= 0.5]

    summary = {
        "forest_2018_ha": f18_ha,
        "forest_2025_ha": f25_ha,
        "loss_2018_2025_min_ha": loss_ha,
        "pheno_ndvi_offset": round(pheno_ndvi_offset, 4),
        "pheno_nbr_offset": round(pheno_nbr_offset, 4),
        "forest_2018_breakdown_ha": {
            "wc_trees": f18_wc_ha,
            "dw_or_hansen_extra": f18_extra_ha,
        },
        "loss_breakdown_ha": {
            "in_wc_trees": loss_in_wc_ha,
            "in_other_woodland": loss_in_other_ha,
        },
        "loss_patch_count_ge_01ha": len(patch_areas_ha),
        "small_patch_01_to_05ha_count": len(small_patches),
        "small_patch_01_to_05ha_pct": round(100.0 * len(small_patches) / max(1, len(patch_areas_ha)), 1),
        "annual_diagnostics": annual_diag,
        "outputs": {
            p.name: {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
            for p in (p_tc18, p_tc25, p_diff, p_loss)
        },
    }
    print(
        f"      Forest 2018: {f18_ha:,.1f} ha | Forest 2025: {f25_ha:,.1f} ha | "
        f"2018-2025 Loss (>=0.1 ha): {loss_ha:,.2f} ha ({len(patch_areas_ha)} patches)",
        flush=True,
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 2: Element84 Sentinel-2 summer composites & tree-cover loss.")
    parser.add_argument("--years", type=int, nargs="*", default=YEARS, help="Years to composite (default: 2018..2025)")
    parser.add_argument("--band-workers", type=int, default=7, help="Parallel band fetch workers per scene")
    parser.add_argument("--force", action="store_true", help="Recompute existing composites")
    parser.add_argument("--skip-post", action="store_true", help="Skip Deliverable #1 & NDVI diff generation")
    args = parser.parse_args()

    boundary_wgs = gpd.read_file(DATA_PROC_DIR / "bostanlyk_boundary.geojson")
    boundary_utm = gpd.read_file(DATA_PROC_DIR / "bostanlyk_boundary_utm.gpkg")
    bbox_wgs = [float(x) for x in boundary_wgs.total_bounds]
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

    scenes_path = DATA_PROC_DIR / "phase2_scenes.json"
    scenes_manifest: dict[str, Any] = (
        json.loads(scenes_path.read_text(encoding="utf-8")) if scenes_path.exists() else {}
    )

    for yr in args.years:
        yr_scenes = composite_year(
            yr, bbox_wgs, dist_poly_utm, ref_transform, ref_width, ref_height,
            dist_mask_10m, dist_mask_20m,
            band_workers=args.band_workers, force=args.force,
        )
        if yr_scenes:
            scenes_manifest[str(yr)] = yr_scenes
            scenes_path.write_text(json.dumps(scenes_manifest, indent=2), encoding="utf-8")

    if not args.skip_post:
        summary = generate_deliverable1_and_minimum(dist_mask_10m, dist_mask_20m, ref_transform)
        summary_path = DATA_PROC_DIR / "phase2_summary.json"
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nPhase 2 complete! Summary written to {summary_path}", flush=True)


if __name__ == "__main__":
    main()
