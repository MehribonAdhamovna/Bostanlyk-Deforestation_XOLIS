"""Phase 1: Fetch and preprocess all Challenge 4 auxiliary GIS & EO reference data for Bostanlyk.

Datasets strictly matching Challenge 4 PDF Section 5 & Open Reference Resources:
1. OpenStreetMap Uzbekistan (Nominatim + Geofabrik PBF): Bostanlyk boundary,
   focus sub-zones, Ugam-Chatkal protected areas, and road/trail network.
2. Copernicus DEM GLO-30 (Planetary Computer STAC): Elevation, slope, aspect,
   July-August solar illumination, and steep north-facing terrain shadow mask.
3. ESA WorldCover 2021 10 m (Planetary Computer STAC): Reference tree-cover mask.
4. Hansen Global Forest Change 2000-2025 (GFC-2025-v1.13): treecover2000 & lossyear.
5. NASA FIRMS Archive (MODIS & VIIRS S-NPP, 2018-2025): Active fire hotspots.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import planetary_computer
import pyogrio
import pystac_client
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject
import requests
from shapely.geometry import box, shape

from pipeline.config import (
    BOSTANLYK_OSM_RELATION_ID,
    CRS_UTM,
    CRS_WGS84,
    DATA_PROC_DIR,
    DATA_RAW_FIRMS_DIR,
    DATA_RAW_HANSEN_DIR,
    DATA_RAW_OSM_DIR,
    FIRMS_BASE_URL,
    GEOFABRIK_UZ_PBF_URL,
    HANSEN_BASE_URL,
    HANSEN_TILES,
    HANSEN_VERSION,
    NOMINATIM_LOOKUP_URL,
    PLANETARY_COMPUTER_STAC,
    SOLAR_AZIMUTH_DEG,
    SOLAR_ZENITH_DEG,
    SUBZONE_SPECS,
    USER_AGENT,
    YEARS,
)

REQUEST_HEADERS = {"User-Agent": USER_AGENT}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(
    url: str,
    dest: Path,
    force: bool = False,
    allow_404: bool = False,
    timeout: int = 120,
) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return True

    tmp_dest = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, headers=REQUEST_HEADERS, stream=True, timeout=timeout) as r:
        if r.status_code == 404 and allow_404:
            return False
        r.raise_for_status()
        with tmp_dest.open("wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    tmp_dest.replace(dest)
    return True


def fetch_bostanlyk_boundary(force: bool = False) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Fetch exact Bostanlyk District boundary (OSM relation 2120216)."""
    wgs_path = DATA_PROC_DIR / "bostanlyk_boundary.geojson"
    utm_path = DATA_PROC_DIR / "bostanlyk_boundary_utm.gpkg"

    if wgs_path.exists() and utm_path.exists() and not force:
        return gpd.read_file(wgs_path), gpd.read_file(utm_path)

    print("[1/6] Fetching Bostanlyk boundary (OSM relation 2120216)...")
    params = {
        "osm_ids": f"R{BOSTANLYK_OSM_RELATION_ID}",
        "format": "geojson",
        "polygon_geojson": 1,
    }
    r = requests.get(NOMINATIM_LOOKUP_URL, params=params, headers=REQUEST_HEADERS, timeout=45)
    r.raise_for_status()
    fc = r.json()
    features = fc.get("features", [])
    if not features:
        raise RuntimeError("Nominatim returned no features for Bostanlyk relation.")

    geom = shape(features[0]["geometry"]).buffer(0)
    gdf_wgs = gpd.GeoDataFrame(
        [{"name": "Bostanlyk District", "osm_relation_id": BOSTANLYK_OSM_RELATION_ID}],
        geometry=[geom],
        crs=CRS_WGS84,
    )
    gdf_utm = gdf_wgs.to_crs(CRS_UTM)
    gdf_utm["area_km2"] = gdf_utm.geometry.area / 1e6
    gdf_utm["area_ha"] = gdf_utm.geometry.area / 1e4
    gdf_wgs["area_km2"] = gdf_utm["area_km2"].values
    gdf_wgs["area_ha"] = gdf_utm["area_ha"].values

    DATA_PROC_DIR.mkdir(parents=True, exist_ok=True)
    gdf_wgs.to_file(wgs_path, driver="GeoJSON")
    gdf_utm.to_file(utm_path, driver="GPKG")
    print(f"      Bostanlyk area: {gdf_utm['area_km2'].iloc[0]:.2f} km2 ({gdf_utm['area_ha'].iloc[0]:,.1f} ha)")
    return gdf_wgs, gdf_utm


def build_subzones(boundary_utm: gpd.GeoDataFrame, force: bool = False) -> gpd.GeoDataFrame:
    """Partition Bostanlyk cleanly into PDF focus sub-zones without overlap."""
    wgs_path = DATA_PROC_DIR / "bostanlyk_subzones.geojson"
    utm_path = DATA_PROC_DIR / "bostanlyk_subzones_utm.gpkg"

    if wgs_path.exists() and utm_path.exists() and not force:
        return gpd.read_file(utm_path)

    print("[1/6] Building non-overlapping Bostanlyk focus sub-zones...")
    dist_geom = boundary_utm.geometry.iloc[0]
    remaining = dist_geom
    rows = []

    for spec in SUBZONE_SPECS:
        minx, miny, maxx, maxy = spec["bbox"]
        box_utm = gpd.GeoSeries([box(minx, miny, maxx, maxy)], crs=CRS_WGS84).to_crs(CRS_UTM).iloc[0]
        clipped = remaining.intersection(box_utm).buffer(0)
        if not clipped.is_empty and clipped.area > 0:
            rows.append(
                {
                    "subzone_id": spec["id"],
                    "name": spec["name"],
                    "focus": spec["focus"],
                    "area_ha": clipped.area / 1e4,
                    "geometry": clipped,
                }
            )
            remaining = remaining.difference(clipped).buffer(0)

    if not remaining.is_empty and remaining.area > 1e4:
        rows.append(
            {
                "subzone_id": "other_bostanlyk",
                "name": "Other Bostanlyk Foothills & Ridges",
                "focus": "Remaining district forest & mountain buffer zones",
                "area_ha": remaining.area / 1e4,
                "geometry": remaining,
            }
        )

    sub_utm = gpd.GeoDataFrame(rows, crs=CRS_UTM)
    sub_wgs = sub_utm.to_crs(CRS_WGS84)
    sub_utm.to_file(utm_path, driver="GPKG")
    sub_wgs.to_file(wgs_path, driver="GeoJSON")
    return sub_utm


def _extract_osm_from_pbf(pbf_path: Path, bbox_wgs: tuple[float, float, float, float]) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Read lines (roads) and multipolygons (protected areas) from Geofabrik PBF using GDAL OSM driver."""
    os.environ["OGR_INTERLEAVED_READING"] = "YES"
    os.environ["OSM_USE_CUSTOM_INDEXING"] = "NO"

    # GDAL OSM driver reads sequential PBF cleanly when queried per layer with bbox + SQL/columns.
    # To avoid OGR_INTERLEAVED_READING empty-buffer surprises in single-layer reads, disable interleaved
    # when reading small country PBFs or test read_dataframe with fallback.
    os.environ.pop("OGR_INTERLEAVED_READING", None)

    roads_gdf = pyogrio.read_dataframe(
        pbf_path,
        layer="lines",
        bbox=bbox_wgs,
        columns=["osm_id", "name", "highway"],
        where="highway IS NOT NULL",
    )

    mp_gdf = pyogrio.read_dataframe(
        pbf_path,
        layer="multipolygons",
        bbox=bbox_wgs,
        columns=["osm_id", "name", "boundary", "leisure", "other_tags"],
    )
    return roads_gdf, mp_gdf


def _extract_osm_via_overpass(bbox_wgs: tuple[float, float, float, float]) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Fallback Overpass extraction if local PBF GDAL read fails."""
    minx, miny, maxx, maxy = bbox_wgs
    s, w, n, e = miny, minx, maxy, maxx
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ]
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }

    def query_overpass(ql: str) -> dict[str, Any]:
        for ep in endpoints:
            try:
                r = requests.post(ep, data={"data": ql}, headers=headers, timeout=120)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                continue
        raise RuntimeError("All Overpass endpoints failed.")

    from shapely.geometry import LineString, Polygon

    road_ql = f'[out:json][timeout:90];way["highway"]({s},{w},{n},{e});out geom;'
    road_data = query_overpass(road_ql)
    road_rows = []
    for el in road_data.get("elements", []):
        pts = el.get("geometry", [])
        if len(pts) >= 2:
            coords = [(p["lon"], p["lat"]) for p in pts]
            tags = el.get("tags", {})
            road_rows.append(
                {
                    "osm_id": str(el.get("id")),
                    "name": tags.get("name"),
                    "highway": tags.get("highway"),
                    "geometry": LineString(coords),
                }
            )
    roads_gdf = gpd.GeoDataFrame(road_rows, crs=CRS_WGS84)

    pa_ql = (
        f'[out:json][timeout:90];'
        f'(relation["boundary"="protected_area"]({s},{w},{n},{e});'
        f'relation["leisure"="nature_reserve"]({s},{w},{n},{e});'
        f'way["boundary"="protected_area"]({s},{w},{n},{e}););out geom;'
    )
    pa_data = query_overpass(pa_ql)
    pa_rows = []
    for el in pa_data.get("elements", []):
        tags = el.get("tags", {})
        if el.get("type") == "way" and len(el.get("geometry", [])) >= 4:
            coords = [(p["lon"], p["lat"]) for p in el["geometry"]]
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            pa_rows.append(
                {
                    "osm_id": str(el.get("id")),
                    "name": tags.get("name"),
                    "boundary": tags.get("boundary"),
                    "leisure": tags.get("leisure"),
                    "geometry": Polygon(coords),
                }
            )
    pa_gdf = gpd.GeoDataFrame(pa_rows, crs=CRS_WGS84) if pa_rows else gpd.GeoDataFrame(columns=["osm_id", "name", "boundary", "leisure", "geometry"], crs=CRS_WGS84)
    return roads_gdf, pa_gdf


def fetch_osm_layers(
    boundary_wgs: gpd.GeoDataFrame,
    boundary_utm: gpd.GeoDataFrame,
    force: bool = False,
) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Download Geofabrik Uzbekistan PBF and extract Bostanlyk roads & protected areas."""
    roads_utm_path = DATA_PROC_DIR / "bostanlyk_roads_utm.gpkg"
    roads_wgs_path = DATA_PROC_DIR / "bostanlyk_roads.geojson"
    pa_utm_path = DATA_PROC_DIR / "bostanlyk_protected_areas_utm.gpkg"
    pa_wgs_path = DATA_PROC_DIR / "bostanlyk_protected_areas.geojson"

    if (
        roads_utm_path.exists()
        and roads_wgs_path.exists()
        and pa_utm_path.exists()
        and pa_wgs_path.exists()
        and not force
    ):
        return gpd.read_file(roads_utm_path), gpd.read_file(pa_utm_path)

    print("[2/6] Downloading Geofabrik Uzbekistan OSM PBF (~126 MB) & extracting roads/protected areas...")
    pbf_path = DATA_RAW_OSM_DIR / "uzbekistan-latest.osm.pbf"
    download_file(GEOFABRIK_UZ_PBF_URL, pbf_path, force=force, timeout=300)

    bbox_wgs = tuple(float(x) for x in boundary_wgs.total_bounds)
    try:
        roads_raw, mp_raw = _extract_osm_from_pbf(pbf_path, bbox_wgs)
        if len(roads_raw) == 0:
            raise RuntimeError("PBF returned 0 roads; switching to Overpass fallback.")
    except Exception as exc:
        print(f"      PBF read notice ({exc}); falling back to Overpass API...")
        roads_raw, mp_raw = _extract_osm_via_overpass(bbox_wgs)

    dist_utm = boundary_utm.geometry.iloc[0]

    # Filter & clip roads
    roads_raw = roads_raw[roads_raw["highway"].notna()].copy()
    roads_utm = roads_raw.to_crs(CRS_UTM)
    roads_utm = gpd.clip(roads_utm, dist_utm)
    roads_utm = roads_utm[~roads_utm.is_empty].reset_index(drop=True)
    roads_utm.to_file(roads_utm_path, driver="GPKG")

    # Save web-friendly GeoJSON (drivable/track classes + simplified geometry)
    keep_hw = {
        "motorway", "trunk", "primary", "secondary", "tertiary",
        "unclassified", "residential", "service", "track", "path",
    }
    roads_web = roads_utm[roads_utm["highway"].isin(keep_hw)].copy()
    if len(roads_web) == 0:
        roads_web = roads_utm.copy()
    roads_web["geometry"] = roads_web.geometry.simplify(15.0, preserve_topology=True)
    roads_web = roads_web.to_crs(CRS_WGS84)
    roads_web.to_file(roads_wgs_path, driver="GeoJSON")

    # Filter & clip protected areas
    pa_pattern = re.compile(r"ugam|chatkal|угам|чаткал|чатқол|national|milliy|zapovednik|biosphere", re.I)
    if len(mp_raw) > 0:
        is_pa = (
            mp_raw.get("boundary", pd.Series(dtype=str)).isin(["protected_area", "national_park"])
            | mp_raw.get("leisure", pd.Series(dtype=str)).isin(["nature_reserve", "park"])
            | mp_raw.get("other_tags", pd.Series("", index=mp_raw.index)).fillna("").str.contains("protected_area|nature_reserve|national_park", case=False)
            | mp_raw.get("name", pd.Series("", index=mp_raw.index)).fillna("").str.contains(pa_pattern)
        )
        pa_raw = mp_raw[is_pa].copy()
    else:
        pa_raw = mp_raw.copy()

    if len(pa_raw) > 0:
        pa_utm = pa_raw.to_crs(CRS_UTM)
        pa_utm = gpd.clip(pa_utm, dist_utm)
        pa_utm = pa_utm[~pa_utm.is_empty].reset_index(drop=True)
    else:
        pa_utm = gpd.GeoDataFrame(columns=["osm_id", "name", "boundary", "leisure", "geometry"], crs=CRS_UTM)

    # Keep only polygon geometries in PA output
    if len(pa_utm) > 0:
        pa_utm = pa_utm[pa_utm.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
        pa_utm["area_ha"] = pa_utm.geometry.area / 1e4
    pa_utm.to_file(pa_utm_path, driver="GPKG")
    pa_utm.to_crs(CRS_WGS84).to_file(pa_wgs_path, driver="GeoJSON")

    print(f"      Extracted {len(roads_utm):,} road segments & {len(pa_utm)} protected area polygons.")
    return roads_utm, pa_utm


def make_utm_grid(boundary_utm: gpd.GeoDataFrame, res_m: int, buffer_m: int = 1000) -> tuple[Affine, int, int]:
    """Create a snapped EPSG:32642 grid covering Bostanlyk + buffer."""
    minx, miny, maxx, maxy = boundary_utm.total_bounds
    minx = math.floor((minx - buffer_m) / 30.0) * 30.0
    miny = math.floor((miny - buffer_m) / 30.0) * 30.0
    maxx = math.ceil((maxx + buffer_m) / 30.0) * 30.0
    maxy = math.ceil((maxy + buffer_m) / 30.0) * 30.0
    width = int(round((maxx - minx) / res_m))
    height = int(round((maxy - miny) / res_m))
    transform = Affine(res_m, 0.0, minx, 0.0, -res_m, maxy)
    return transform, width, height


def reproject_sources_to_grid(
    sources: list[str | Path],
    transform: Affine,
    width: int,
    height: int,
    dtype: str,
    nodata: float | int,
    resampling: Resampling,
    clip_geom_utm: Any,
) -> np.ndarray:
    """Stream-reproject multiple rasters directly onto one aligned UTM grid without full unclipped mosaicking."""
    dst = np.full((height, width), nodata, dtype=dtype)
    for src_ref in sources:
        with rasterio.open(src_ref) as src:
            src_nodata = src.nodata
            tmp = np.full((height, width), nodata, dtype=dtype)
            reproject(
                source=rasterio.band(src, 1),
                destination=tmp,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=src_nodata,
                dst_transform=transform,
                dst_crs=CRS_UTM,
                dst_nodata=nodata,
                resampling=resampling,
            )
            valid = (tmp != nodata) if not np.isnan(nodata) else ~np.isnan(tmp)
            fill_slot = (dst == nodata) if not np.isnan(nodata) else np.isnan(dst)
            mask_write = valid & fill_slot
            dst[mask_write] = tmp[mask_write]

    # Mask outside Bostanlyk (+ buffer geometry passed in)
    outside = geometry_mask([clip_geom_utm], out_shape=(height, width), transform=transform, invert=False)
    dst[outside] = nodata
    return dst


def write_geotiff(
    path: Path,
    arr: np.ndarray,
    transform: Affine,
    nodata: float | int,
    dtype: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "height": arr.shape[0],
        "width": arr.shape[1],
        "count": 1,
        "dtype": dtype,
        "crs": CRS_UTM,
        "transform": transform,
        "nodata": nodata,
        "compress": "DEFLATE",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr.astype(dtype), 1)


def process_copernicus_dem(
    pc_client: pystac_client.Client,
    bbox_wgs: list[float],
    boundary_utm: gpd.GeoDataFrame,
    grid_30m: tuple[Affine, int, int],
    force: bool = False,
) -> dict[str, Any]:
    """Fetch Copernicus DEM GLO-30 and derive slope, aspect, illumination & shadow mask."""
    dem_path = DATA_PROC_DIR / "bostanlyk_dem_30m.tif"
    slope_path = DATA_PROC_DIR / "bostanlyk_slope_deg_30m.tif"
    aspect_path = DATA_PROC_DIR / "bostanlyk_aspect_deg_30m.tif"
    illum_path = DATA_PROC_DIR / "bostanlyk_illumination_30m.tif"
    shadow_path = DATA_PROC_DIR / "bostanlyk_shadow_mask_30m.tif"

    if all(p.exists() for p in [dem_path, slope_path, aspect_path, illum_path, shadow_path]) and not force:
        with rasterio.open(dem_path) as s_dem, rasterio.open(slope_path) as s_slp, rasterio.open(shadow_path) as s_shd:
            d = s_dem.read(1)
            slp = s_slp.read(1)
            shd = s_shd.read(1)
            valid = ~np.isnan(d)
            return {
                "dem_min_m": float(np.nanmin(d[valid])),
                "dem_max_m": float(np.nanmax(d[valid])),
                "mean_slope_deg": float(np.nanmean(slp[valid])),
                "shadow_risk_pct": float(100.0 * np.sum(shd[valid] == 1) / np.sum(valid)),
            }

    print("[3/6] Processing Copernicus DEM GLO-30 & terrain shadow masks...")
    items = list(pc_client.search(collections=["cop-dem-glo-30"], bbox=bbox_wgs).items())
    if not items:
        raise RuntimeError("No Copernicus DEM GLO-30 items returned from Planetary Computer.")
    urls = [item.assets["data"].href for item in items]

    transform, width, height = grid_30m
    clip_geom = boundary_utm.geometry.iloc[0].buffer(1000.0)
    dem = reproject_sources_to_grid(
        urls, transform, width, height, "float32", np.nan, Resampling.bilinear, clip_geom
    )

    valid = ~np.isnan(dem)
    dem_filled = np.where(valid, dem, np.nanmedian(dem))

    # Row 0 is North; dZ/dNorth = -dZ/dRow; dZ/dEast = dZ/dCol
    dz_dnorth = -np.gradient(dem_filled, 30.0, axis=0)
    dz_deast = np.gradient(dem_filled, 30.0, axis=1)

    slope_rad = np.arctan(np.hypot(dz_deast, dz_dnorth))
    slope_deg = np.degrees(slope_rad).astype(np.float32)

    aspect_rad = np.mod(np.arctan2(-dz_deast, -dz_dnorth), 2.0 * np.pi)
    aspect_deg = np.degrees(aspect_rad).astype(np.float32)

    zen_rad = math.radians(SOLAR_ZENITH_DEG)
    az_rad = math.radians(SOLAR_AZIMUTH_DEG)
    cos_i = (
        math.cos(zen_rad) * np.cos(slope_rad)
        + math.sin(zen_rad) * np.sin(slope_rad) * np.cos(az_rad - aspect_rad)
    )
    illum = np.clip(cos_i, 0.0, 1.0).astype(np.float32)

    north_facing = (aspect_deg <= 45.0) | (aspect_deg >= 315.0)
    shadow = np.where((illum < 0.65) | ((slope_deg > 30.0) & north_facing), 1, 0).astype(np.uint8)

    # Apply strict district mask for shadow/terrain derivatives
    strict_outside = geometry_mask([boundary_utm.geometry.iloc[0]], out_shape=(height, width), transform=transform, invert=False)
    for arr in (slope_deg, aspect_deg, illum):
        arr[~valid | strict_outside] = np.nan
    shadow[~valid | strict_outside] = 255
    dem[strict_outside] = np.nan

    write_geotiff(dem_path, dem, transform, np.nan, "float32")
    write_geotiff(slope_path, slope_deg, transform, np.nan, "float32")
    write_geotiff(aspect_path, aspect_deg, transform, np.nan, "float32")
    write_geotiff(illum_path, illum, transform, np.nan, "float32")
    write_geotiff(shadow_path, shadow, transform, 255, "uint8")

    strict_valid = ~np.isnan(dem)
    stats = {
        "tiles_used": len(urls),
        "dem_min_m": float(np.nanmin(dem[strict_valid])),
        "dem_max_m": float(np.nanmax(dem[strict_valid])),
        "mean_slope_deg": float(np.nanmean(slope_deg[strict_valid])),
        "shadow_risk_pct": float(100.0 * np.sum(shadow[strict_valid] == 1) / np.sum(strict_valid)),
    }
    print(
        f"      DEM {stats['dem_min_m']:.0f}m - {stats['dem_max_m']:.0f}m | "
        f"mean slope {stats['mean_slope_deg']:.1f} deg | shadow-risk {stats['shadow_risk_pct']:.1f}%"
    )
    return stats


def process_worldcover(
    pc_client: pystac_client.Client,
    bbox_wgs: list[float],
    boundary_utm: gpd.GeoDataFrame,
    grid_10m: tuple[Affine, int, int],
    force: bool = False,
) -> dict[str, Any]:
    """Fetch ESA WorldCover 2021 (10 m) clipped strictly to Bostanlyk."""
    wc_path = DATA_PROC_DIR / "bostanlyk_worldcover_10m.tif"
    if wc_path.exists() and not force:
        with rasterio.open(wc_path) as s:
            arr = s.read(1)
            trees_ha = float(np.sum(arr == 10) * 0.01)
            valid_ha = float(np.sum(arr != 0) * 0.01)
            return {"trees_ha": trees_ha, "valid_area_ha": valid_ha}

    print("[4/6] Processing ESA WorldCover 2021 (10 m)...")
    items = list(pc_client.search(collections=["esa-worldcover"], bbox=bbox_wgs).items())
    items_2021 = [it for it in items if str(it.properties.get("esa_worldcover:product_version", "")).startswith("2") or "2021" in it.id]
    selected = items_2021 if items_2021 else items
    if not selected:
        raise RuntimeError("No ESA WorldCover items returned from Planetary Computer.")
    urls = [it.assets["map"].href for it in selected]

    transform, width, height = grid_10m
    wc = reproject_sources_to_grid(
        urls, transform, width, height, "uint8", 0, Resampling.nearest, boundary_utm.geometry.iloc[0]
    )
    write_geotiff(wc_path, wc, transform, 0, "uint8")

    trees_ha = float(np.sum(wc == 10) * 0.01)
    valid_ha = float(np.sum(wc != 0) * 0.01)
    print(f"      ESA WorldCover Trees (class 10): {trees_ha:,.1f} ha (of {valid_ha:,.1f} ha)")
    return {"tiles_used": len(urls), "trees_ha": trees_ha, "valid_area_ha": valid_ha}


def process_hansen_gfc(
    boundary_utm: gpd.GeoDataFrame,
    grid_30m: tuple[Affine, int, int],
    force: bool = False,
) -> dict[str, Any]:
    """Download Hansen GFC-2025-v1.13 treecover2000 & lossyear and clip to Bostanlyk."""
    tc_out = DATA_PROC_DIR / "bostanlyk_hansen_treecover2000_30m.tif"
    ly_out = DATA_PROC_DIR / "bostanlyk_hansen_lossyear_30m.tif"

    if tc_out.exists() and ly_out.exists() and not force:
        with rasterio.open(tc_out) as s_tc, rasterio.open(ly_out) as s_ly:
            tc = s_tc.read(1)
            ly = s_ly.read(1)
    else:
        print("[5/6] Downloading & clipping Hansen GFC-2025-v1.13 (30 m)...")
        tc_files, ly_files = [], []
        for tile in HANSEN_TILES:
            tc_url = f"{HANSEN_BASE_URL}/Hansen_{HANSEN_VERSION}_treecover2000_{tile}.tif"
            ly_url = f"{HANSEN_BASE_URL}/Hansen_{HANSEN_VERSION}_lossyear_{tile}.tif"
            tc_local = DATA_RAW_HANSEN_DIR / f"Hansen_{HANSEN_VERSION}_treecover2000_{tile}.tif"
            ly_local = DATA_RAW_HANSEN_DIR / f"Hansen_{HANSEN_VERSION}_lossyear_{tile}.tif"
            download_file(tc_url, tc_local, force=force, timeout=300)
            download_file(ly_url, ly_local, force=force, timeout=300)
            tc_files.append(tc_local)
            ly_files.append(ly_local)

        transform, width, height = grid_30m
        dist_geom = boundary_utm.geometry.iloc[0]
        tc = reproject_sources_to_grid(tc_files, transform, width, height, "uint8", 255, Resampling.nearest, dist_geom)
        ly = reproject_sources_to_grid(ly_files, transform, width, height, "uint8", 255, Resampling.nearest, dist_geom)
        write_geotiff(tc_out, tc, transform, 255, "uint8")
        write_geotiff(ly_out, ly, transform, 255, "uint8")

    valid = tc != 255
    px_ha = (30.0 * 30.0) / 1e4  # 0.09 ha per 30 m pixel
    tc10_ha = float(np.sum(valid & (tc >= 10)) * px_ha)
    tc30_ha = float(np.sum(valid & (tc >= 30)) * px_ha)
    loss_by_year = {
        str(yr): round(float(np.sum((ly == (yr - 2000)) & valid) * px_ha), 2)
        for yr in range(2018, 2026)
    }
    print(
        f"      Hansen TC>=10%: {tc10_ha:,.1f} ha | TC>=30%: {tc30_ha:,.1f} ha | "
        f"Loss 2018-2025 total: {sum(loss_by_year.values()):,.2f} ha"
    )
    return {
        "version": HANSEN_VERSION,
        "treecover2000_ge10_ha": tc10_ha,
        "treecover2000_ge30_ha": tc30_ha,
        "loss_2018_2025_ha_by_year": loss_by_year,
        "loss_2018_2025_total_ha": round(sum(loss_by_year.values()), 2),
    }


def fetch_firms_hotspots(boundary_utm: gpd.GeoDataFrame, force: bool = False) -> dict[str, Any]:
    """Download NASA FIRMS MODIS & VIIRS S-NPP Uzbekistan archives (2018-2025) and clip to Bostanlyk."""
    geojson_out = DATA_PROC_DIR / "bostanlyk_firms_2018_2025.geojson"
    csv_out = DATA_PROC_DIR / "bostanlyk_firms_2018_2025.csv"

    if geojson_out.exists() and csv_out.exists() and not force:
        df = pd.read_csv(csv_out)
        by_year = {str(k): int(v) for k, v in df["year"].value_counts().sort_index().items()} if len(df) else {}
        return {"total_hotspots": int(len(df)), "by_year": by_year}

    print("[6/6] Downloading NASA FIRMS MODIS & VIIRS S-NPP Uzbekistan archives (2018-2025)...")
    frames = []
    downloaded_sources = []
    for sensor in ["modis", "viirs-snpp"]:
        for yr in YEARS:
            fname = f"{sensor}_{yr}_Uzbekistan.csv"
            url = f"{FIRMS_BASE_URL}/{sensor}/{yr}/{fname}"
            local_csv = DATA_RAW_FIRMS_DIR / fname
            ok = download_file(url, local_csv, force=force, allow_404=True, timeout=60)
            if ok and local_csv.stat().st_size > 0:
                df_part = pd.read_csv(local_csv)
                df_part["sensor"] = sensor
                df_part["year"] = yr
                frames.append(df_part)
                downloaded_sources.append(fname)

    if not frames:
        empty_df = pd.DataFrame(columns=["latitude", "longitude", "acq_date", "acq_time", "confidence", "frp", "sensor", "year"])
        empty_df.to_csv(csv_out, index=False)
        gpd.GeoDataFrame(empty_df, geometry=[], crs=CRS_WGS84).to_file(geojson_out, driver="GeoJSON")
        return {"total_hotspots": 0, "by_year": {}, "sources_loaded": []}

    all_df = pd.concat(frames, ignore_index=True)
    keep_cols = [c for c in ["latitude", "longitude", "acq_date", "acq_time", "confidence", "frp", "bright_ti4", "brightness", "sensor", "year"] if c in all_df.columns]
    all_df = all_df[keep_cols].copy()

    gdf_wgs = gpd.GeoDataFrame(
        all_df,
        geometry=gpd.points_from_xy(all_df["longitude"], all_df["latitude"]),
        crs=CRS_WGS84,
    )
    gdf_utm = gdf_wgs.to_crs(CRS_UTM)
    buf_geom = boundary_utm.geometry.iloc[0].buffer(1000.0)
    mask = gdf_utm.geometry.within(buf_geom)
    clipped_wgs = gdf_wgs[mask].copy().reset_index(drop=True)

    clipped_wgs.drop(columns="geometry").to_csv(csv_out, index=False)
    clipped_wgs.to_file(geojson_out, driver="GeoJSON")

    by_year = {str(k): int(v) for k, v in clipped_wgs["year"].value_counts().sort_index().items()} if len(clipped_wgs) else {}
    by_sensor = {str(k): int(v) for k, v in clipped_wgs["sensor"].value_counts().items()} if len(clipped_wgs) else {}
    print(f"      FIRMS hotspots in Bostanlyk (+1km buffer): {len(clipped_wgs):,} | by year: {by_year}")
    return {
        "total_hotspots": int(len(clipped_wgs)),
        "by_year": by_year,
        "by_sensor": by_sensor,
        "source_files_loaded": len(downloaded_sources),
    }


def collect_provenance() -> dict[str, Any]:
    files = {}
    for p in sorted(DATA_PROC_DIR.iterdir()):
        if not p.is_file() or p.name == "phase1_summary.json":
            continue
        info: dict[str, Any] = {
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        if p.suffix.lower() == ".tif":
            with rasterio.open(p) as s:
                info["crs"] = str(s.crs)
                info["shape"] = [s.height, s.width]
                info["res_m"] = [abs(s.transform.a), abs(s.transform.e)]
                info["dtype"] = str(s.dtypes[0])
        files[p.name] = info
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 1 auxiliary data ingestion for Bostanlyk.")
    parser.add_argument("--force", action="store_true", help="Re-download and regenerate existing files.")
    args = parser.parse_args()

    boundary_wgs, boundary_utm = fetch_bostanlyk_boundary(force=args.force)
    subzones_utm = build_subzones(boundary_utm, force=args.force)
    roads_utm, pa_utm = fetch_osm_layers(boundary_wgs, boundary_utm, force=args.force)

    grid_30m = make_utm_grid(boundary_utm, res_m=30, buffer_m=1000)
    grid_10m = make_utm_grid(boundary_utm, res_m=10, buffer_m=1000)

    pc_client = pystac_client.Client.open(
        PLANETARY_COMPUTER_STAC,
        modifier=planetary_computer.sign_inplace,
    )
    bbox_wgs = [float(x) for x in boundary_wgs.total_bounds]

    dem_stats = process_copernicus_dem(pc_client, bbox_wgs, boundary_utm, grid_30m, force=args.force)
    wc_stats = process_worldcover(pc_client, bbox_wgs, boundary_utm, grid_10m, force=args.force)
    hansen_stats = process_hansen_gfc(boundary_utm, grid_30m, force=args.force)
    firms_stats = fetch_firms_hotspots(boundary_utm, force=args.force)

    summary = {
        "target_district": "Bostanlyk District (Bo'stonliq Tumani)",
        "crs_metric": CRS_UTM,
        "bostanlyk_area_km2": round(float(boundary_utm["area_km2"].iloc[0]), 2),
        "bostanlyk_area_ha": round(float(boundary_utm["area_ha"].iloc[0]), 1),
        "subzones": [
            {"id": r.subzone_id, "name": r.name, "area_ha": round(float(r.area_ha), 1)}
            for r in subzones_utm.itertuples()
        ],
        "osm": {
            "roads_count": int(len(roads_utm)),
            "protected_areas_count": int(len(pa_utm)),
            "protected_area_names": sorted({str(x) for x in pa_utm.get("name", pd.Series(dtype=str)).dropna().tolist()}),
        },
        "copernicus_dem_glo30": dem_stats,
        "esa_worldcover_2021": wc_stats,
        "hansen_gfc": hansen_stats,
        "nasa_firms": firms_stats,
        "processed_files": collect_provenance(),
    }

    summary_path = DATA_PROC_DIR / "phase1_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nPhase 1 complete! Summary written to {summary_path}")


if __name__ == "__main__":
    main()
