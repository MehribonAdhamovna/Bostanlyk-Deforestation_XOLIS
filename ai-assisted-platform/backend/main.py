"""FastAPI backend for Team Xolis — Bostanlyk Forest Loss & Degradation Monitor."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
import zipfile

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw
from pydantic import BaseModel
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject, transform_bounds
from rasterio.windows import Window
import requests

from pyproj import Transformer
from shapely.geometry import Point

from pipeline.config import CRS_UTM, CRS_WGS84, DATA_PROC_DIR, OUTPUTS_DIR, ROOT_DIR

load_dotenv(ROOT_DIR / ".env")

APP_CACHE_DIR = DATA_PROC_DIR / "web_cache"
CHIPS_CACHE_DIR = APP_CACHE_DIR / "chips"
TREE_OVERLAY_PNG = APP_CACHE_DIR / "tree_cover_2018_wgs84.png"
TREE_OVERLAY_META = APP_CACHE_DIR / "tree_cover_2018_meta.json"
FIGURES_DIR = ROOT_DIR / "docs" / "figures"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

ALLOWED_FIGURES = {
    "fig1_annual_loss_comparison.png",
    "fig2_subzone_causes.png",
    "fig3_validation_confusion.png",
}

PASTURE_REC_CACHE: dict[int, dict[str, Any]] = {}
PA_UTM_GEOMS = (
    [g for g in gpd.read_file(DATA_PROC_DIR / "bostanlyk_protected_areas_utm.gpkg").geometry if g is not None]
    if (DATA_PROC_DIR / "bostanlyk_protected_areas_utm.gpkg").exists()
    else []
)
TO_UTM = Transformer.from_crs(CRS_WGS84, CRS_UTM, always_xy=True)
TO_WGS = Transformer.from_crs(CRS_UTM, CRS_WGS84, always_xy=True)

app = FastAPI(
    title="Team Xolis — Bostanlyk Forest Watch API",
    version="1.0.0",
    description="Satellite monitoring of forest loss and degradation in Bostanlyk District (2018-2025).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AlertRequest(BaseModel):
    loss_id: int
    farmer_name: str = ""
    include_pasture_relocation: bool = True


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# Load primary datasets once at startup for fast filtering
LOSS_FC: dict[str, Any] = _load_json(OUTPUTS_DIR / "bostanlyk_forest_loss.geojson")
LOSS_FEATURES: list[dict[str, Any]] = LOSS_FC["features"]
LOSS_BY_ID: dict[int, dict[str, Any]] = {
    int(f["properties"]["loss_id"]): f for f in LOSS_FEATURES
}
VALIDATION_METRICS: dict[str, Any] = _load_json(OUTPUTS_DIR / "validation_metrics.json")
PHASE2_SUMMARY: dict[str, Any] = _load_json(DATA_PROC_DIR / "phase2_summary.json")
PHASE3_SUMMARY: dict[str, Any] = _load_json(DATA_PROC_DIR / "phase3_summary.json")

LAYER_PATHS = {
    "boundary": DATA_PROC_DIR / "bostanlyk_boundary.geojson",
    "subzones": DATA_PROC_DIR / "bostanlyk_subzones.geojson",
    "protected_areas": DATA_PROC_DIR / "bostanlyk_protected_areas.geojson",
    "roads": DATA_PROC_DIR / "bostanlyk_roads.geojson",
    "firms": DATA_PROC_DIR / "bostanlyk_firms_2018_2025.geojson",
}


def _ensure_tree_overlay() -> dict[str, Any]:
    """Generate a lightweight WGS84 PNG overlay for 2018 Forest Baseline once and cache it."""
    APP_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if TREE_OVERLAY_PNG.exists() and TREE_OVERLAY_META.exists():
        return _load_json(TREE_OVERLAY_META)

    src_tif = OUTPUTS_DIR / "bostanlyk_tree_cover_2018.tif"
    with rasterio.open(src_tif) as src:
        dst_transform, dst_w, dst_h = calculate_default_transform(
            src.crs, CRS_WGS84, src.width, src.height, *src.bounds, dst_width=1400, dst_height=1200
        )
        dst_arr = np.full((dst_h, dst_w), 255, dtype=np.uint8)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=255,
            dst_transform=dst_transform,
            dst_crs=CRS_WGS84,
            dst_nodata=255,
            resampling=Resampling.nearest,
        )
        bounds_wgs = rasterio.transform.array_bounds(dst_h, dst_w, dst_transform)

    rgba = np.zeros((dst_h, dst_w, 4), dtype=np.uint8)
    trees = dst_arr == 1
    rgba[trees] = [34, 197, 94, 125]  # Semi-transparent emerald green
    Image.fromarray(rgba, mode="RGBA").save(TREE_OVERLAY_PNG, optimize=True)

    meta = {
        "bounds": [[bounds_wgs[1], bounds_wgs[0]], [bounds_wgs[3], bounds_wgs[2]]],
        "width": dst_w,
        "height": dst_h,
    }
    TREE_OVERLAY_META.write_text(json.dumps(meta), encoding="utf-8")
    return meta


def _filter_features(
    year_start: int = 2019,
    year_end: int = 2025,
    cause: str = "all",
    subzone_id: str = "all",
    min_area: float = 0.0,
    max_area: float = 1000.0,
) -> list[dict[str, Any]]:
    causes = {c.strip() for c in cause.split(",") if c.strip()} if cause != "all" else None
    out = []
    for feat in LOSS_FEATURES:
        p = feat["properties"]
        yr = int(p["year"])
        ar = float(p["area_ha"])
        if yr < year_start or yr > year_end:
            continue
        if causes is not None and p["presumed_cause"] not in causes:
            continue
        if subzone_id != "all" and p["subzone_id"] != subzone_id:
            continue
        if ar < min_area or ar > max_area:
            continue
        out.append(feat)
    return out


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "patches_loaded": len(LOSS_FEATURES)}


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    return {
        "district": "Bostanlyk District",
        "forest_2018_ha": PHASE2_SUMMARY["forest_2018_ha"],
        "forest_2025_ha": PHASE2_SUMMARY["forest_2025_ha"],
        "total_patches": PHASE3_SUMMARY["accepted_patches"],
        "total_loss_ha": PHASE3_SUMMARY["total_loss_area_ha"],
        "small_01_05ha_patches": PHASE3_SUMMARY["small_01_05ha_patches"],
        "small_01_05ha_pct": PHASE3_SUMMARY["small_01_05ha_pct"],
        "shadow_rejected_count": PHASE3_SUMMARY["shadow_artifacts_rejected_count"],
        "shadow_rejected_ha": PHASE3_SUMMARY["shadow_artifacts_rejected_ha"],
        "sar_confirmed_pct": PHASE3_SUMMARY["sar_confirmed_pct"],
        "firms_matched_patches": PHASE3_SUMMARY["firms_matched_patches"],
        "by_cause": PHASE3_SUMMARY["by_cause"],
        "by_year": PHASE3_SUMMARY["by_year"],
        "by_subzone": PHASE3_SUMMARY["by_subzone"],
        "validation": VALIDATION_METRICS,
        "tree_overlay": _ensure_tree_overlay(),
    }


@app.get("/api/losses")
def get_losses(
    year_start: int = Query(2019, ge=2019, le=2025),
    year_end: int = Query(2025, ge=2019, le=2025),
    cause: str = Query("all"),
    subzone_id: str = Query("all"),
    min_area: float = Query(0.0, ge=0.0),
    max_area: float = Query(1000.0, ge=0.0),
) -> dict[str, Any]:
    feats = _filter_features(year_start, year_end, cause, subzone_id, min_area, max_area)
    total_ha = round(sum(float(f["properties"]["area_ha"]) for f in feats), 2)
    small_cnt = sum(1 for f in feats if 0.1 <= float(f["properties"]["area_ha"]) <= 0.5)
    return {
        "type": "FeatureCollection",
        "summary": {
            "count": len(feats),
            "total_area_ha": total_ha,
            "small_01_05ha_count": small_cnt,
        },
        "features": feats,
    }


@app.get("/api/layers/{layer_name}")
def get_layer(layer_name: str) -> Response:
    path = LAYER_PATHS.get(layer_name)
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail=f"Layer '{layer_name}' not found")
    return FileResponse(path, media_type="application/geo+json")


@app.get("/api/raster/tree-cover.png")
def get_tree_cover_png() -> FileResponse:
    _ensure_tree_overlay()
    return FileResponse(TREE_OVERLAY_PNG, media_type="image/png")


def _stretch_rgb(rgb_chw: np.ndarray) -> np.ndarray:
    hwc = np.transpose(rgb_chw, (1, 2, 0)).astype(np.float32)
    hwc[hwc == 0] = np.nan
    disp = np.clip((hwc - 1.0) * 1.55, 0.0, 255.0)
    return np.nan_to_num(disp, nan=30.0).astype(np.uint8)


@app.get("/api/chips/{loss_id}.png")
def get_loss_chip(loss_id: int) -> FileResponse:
    """Dynamically render & cache 2018 RGB | 2025 RGB | dNDVI 640x640m chip for any loss_id."""
    feat = LOSS_BY_ID.get(loss_id)
    if feat is None:
        raise HTTPException(status_code=404, detail=f"Loss ID {loss_id} not found")

    CHIPS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    chip_path = CHIPS_CACHE_DIR / f"loss_{loss_id}.png"
    if chip_path.exists():
        return FileResponse(chip_path, media_type="image/png")

    props = feat["properties"]
    lon, lat = float(props["centroid_lon"]), float(props["centroid_lat"])

    with rasterio.open(DATA_PROC_DIR / "s2_rgb/rgb_2018_10m.tif") as s18, \
         rasterio.open(DATA_PROC_DIR / "s2_rgb/rgb_2025_10m.tif") as s25, \
         rasterio.open(OUTPUTS_DIR / "bostanlyk_ndvi_diff_2018_2025.tif") as sdiff:
        from pyproj import Transformer
        tr = Transformer.from_crs(CRS_WGS84, s18.crs, always_xy=True)
        ux, uy = tr.transform(lon, lat)
        r_px, c_px = rasterio.transform.rowcol(s18.transform, ux, uy)
        r0 = max(0, min(s18.height - 64, int(r_px) - 32))
        c0 = max(0, min(s18.width - 64, int(c_px) - 32))
        win = Window(c0, r0, 64, 64)

        rgb18 = _stretch_rgb(s18.read(window=win))
        rgb25 = _stretch_rgb(s25.read(window=win))
        diff = sdiff.read(1, window=win)

    cmap = plt.get_cmap("RdYlGn")
    norm = np.clip((np.nan_to_num(diff, nan=0.0) + 0.45) / 0.65, 0.0, 1.0)
    diff_rgb = (cmap(norm)[:, :, :3] * 255.0).astype(np.uint8)

    scale = 3
    panels = []
    for arr, label in [(rgb18, "2018 Summer"), (rgb25, "2025 Summer"), (diff_rgb, "Change (dNDVI)")]:
        im = Image.fromarray(arr).resize((64 * scale, 64 * scale), Image.Resampling.NEAREST)
        d = ImageDraw.Draw(im)
        cx, cy = im.width // 2, im.height // 2
        r = 6 * scale
        d.rectangle([cx - r, cy - r, cx + r, cy + r], outline=(239, 68, 68), width=2)
        d.rectangle([0, 0, 112, 18], fill=(15, 23, 42))
        d.text((5, 3), label, fill=(248, 250, 252))
        panels.append(im)

    canvas = Image.new("RGB", (3 * 64 * scale + 8, 64 * scale), (15, 23, 42))
    for i, p in enumerate(panels):
        canvas.paste(p, (i * (64 * scale + 4), 0))
    canvas.save(chip_path, optimize=True)
    return FileResponse(chip_path, media_type="image/png")


@app.get("/api/export/geojson")
def export_geojson(
    year_start: int = Query(2019, ge=2019, le=2025),
    year_end: int = Query(2025, ge=2019, le=2025),
    cause: str = Query("all"),
    subzone_id: str = Query("all"),
    min_area: float = Query(0.0, ge=0.0),
    max_area: float = Query(1000.0, ge=0.0),
) -> Response:
    feats = _filter_features(year_start, year_end, cause, subzone_id, min_area, max_area)
    payload = json.dumps({"type": "FeatureCollection", "features": feats})
    return Response(
        content=payload,
        media_type="application/geo+json",
        headers={"Content-Disposition": 'attachment; filename="bostanlyk_forest_loss_filtered.geojson"'},
    )


@app.get("/api/export/csv")
def export_csv(
    year_start: int = Query(2019, ge=2019, le=2025),
    year_end: int = Query(2025, ge=2019, le=2025),
    cause: str = Query("all"),
    subzone_id: str = Query("all"),
    min_area: float = Query(0.0, ge=0.0),
    max_area: float = Query(1000.0, ge=0.0),
) -> StreamingResponse:
    feats = _filter_features(year_start, year_end, cause, subzone_id, min_area, max_area)
    rows = []
    for f in feats:
        p = {k: v for k, v in f["properties"].items() if not isinstance(v, list)}
        rows.append(p)
    df = pd.DataFrame(rows)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="bostanlyk_forest_loss_filtered.csv"'},
    )


@app.get("/api/export/shapefile")
def export_shapefile(
    year_start: int = Query(2019, ge=2019, le=2025),
    year_end: int = Query(2025, ge=2019, le=2025),
    cause: str = Query("all"),
    subzone_id: str = Query("all"),
    min_area: float = Query(0.0, ge=0.0),
    max_area: float = Query(1000.0, ge=0.0),
) -> Response:
    if (
        year_start == 2019
        and year_end == 2025
        and cause == "all"
        and subzone_id == "all"
        and min_area == 0.0
        and max_area >= 100.0
    ):
        return FileResponse(
            OUTPUTS_DIR / "bostanlyk_forest_loss_shp.zip",
            media_type="application/zip",
            filename="bostanlyk_forest_loss_shp.zip",
        )

    feats = _filter_features(year_start, year_end, cause, subzone_id, min_area, max_area)
    if not feats:
        raise HTTPException(status_code=404, detail="No polygons match the selected filter.")

    from shapely.geometry import shape as shp_shape
    rows = []
    geoms = []
    for f in feats:
        p = f["properties"]
        rows.append({
            "loss_id": int(p["loss_id"]),
            "year": int(p["year"]),
            "area_ha": float(p["area_ha"]),
            "cause": str(p["presumed_cause"]),
            "subzone": str(p["subzone_id"]),
            "road_m": float(p["road_dist_m"]),
            "sar_conf": int(bool(p["sar_confirmed"])),
            "confidence": str(p["confidence"]),
        })
        geoms.append(shp_shape(f["geometry"]))

    gdf = gpd.GeoDataFrame(rows, geometry=geoms, crs=CRS_WGS84)
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        gdf.to_file(tmp_dir / "bostanlyk_filtered.shp", driver="ESRI Shapefile")
        mem = io.BytesIO()
        with zipfile.ZipFile(mem, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in tmp_dir.iterdir():
                zf.write(item, arcname=item.name)
        mem.seek(0)
        return Response(
            content=mem.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="bostanlyk_forest_loss_filtered_shp.zip"'},
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.get("/api/figures/{filename}")
def get_figure(filename: str) -> FileResponse:
    if filename not in ALLOWED_FIGURES:
        raise HTTPException(status_code=404, detail="Figure not found")
    path = FIGURES_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Figure file missing")
    return FileResponse(path, media_type="image/png")


def _compute_pasture_recommendation(loss_id: int) -> dict[str, Any]:
    if loss_id in PASTURE_REC_CACHE:
        return PASTURE_REC_CACHE[loss_id]

    feat = LOSS_BY_ID.get(loss_id)
    if feat is None:
        raise HTTPException(status_code=404, detail=f"Loss ID {loss_id} not found")

    p = feat["properties"]
    ux, uy = TO_UTM.transform(float(p["centroid_lon"]), float(p["centroid_lat"]))

    wc_p = DATA_PROC_DIR / "bostanlyk_worldcover_10m.tif"
    ndvi_p = DATA_PROC_DIR / "s2_indices" / "ndvi_2025_10m.tif"
    slp_p = DATA_PROC_DIR / "bostanlyk_slope_deg_30m.tif"
    dem_p = DATA_PROC_DIR / "bostanlyk_dem_30m.tif"

    with rasterio.open(wc_p) as s_wc, rasterio.open(ndvi_p) as s_nv, rasterio.open(slp_p) as s_slp, rasterio.open(dem_p) as s_dem:
        r_c, c_c = rasterio.transform.rowcol(s_wc.transform, ux, uy)
        for radius_px, min_ndvi, max_slope in [(600, 0.25, 20.0), (900, 0.18, 26.0)]:
            r0 = max(0, (int(r_c) - radius_px) // 3 * 3)
            c0 = max(0, (int(c_c) - radius_px) // 3 * 3)
            r1 = min(s_wc.height, ((int(r_c) + radius_px) // 3) * 3)
            c1 = min(s_wc.width, ((int(c_c) + radius_px) // 3) * 3)
            win10 = Window(c0, r0, c1 - c0, r1 - r0)
            wc = s_wc.read(1, window=win10)[::3, ::3]
            nv_raw = s_nv.read(1, window=win10)[::3, ::3]

            sr0, sc0 = r0 // 3, c0 // 3
            sh, sw = wc.shape
            win30 = Window(sc0, sr0, min(s_slp.width - sc0, sw), min(s_slp.height - sr0, sh))
            slp = s_slp.read(1, window=win30)
            dem = s_dem.read(1, window=win30)
            mh = min(wc.shape[0], slp.shape[0], dem.shape[0])
            mw = min(wc.shape[1], slp.shape[1], dem.shape[1])
            wc, nv_raw, slp, dem = wc[:mh, :mw], nv_raw[:mh, :mw], slp[:mh, :mw], dem[:mh, :mw]

            nv = np.where(nv_raw != -32768, nv_raw.astype(np.float32) * 1e-4, np.nan)
            rr_idx, cc_idx = np.meshgrid(np.arange(mh), np.arange(mw), indexing="ij")
            cand_x = s_wc.transform.c + (c0 + cc_idx * 3 + 1.5) * 10.0
            cand_y = s_wc.transform.f - (r0 + rr_idx * 3 + 1.5) * 10.0
            dist_m = np.hypot(cand_x - ux, cand_y - uy)

            valid = (
                (wc == 30)
                & np.isfinite(nv) & (nv >= min_ndvi)
                & np.isfinite(slp) & (slp <= max_slope)
                & np.isfinite(dem) & (dem <= 2600.0)
                & (dist_m >= 800.0) & (dist_m <= radius_px * 10.0)
            )
            if not np.any(valid):
                continue

            score = np.where(valid, nv - 0.01 * slp - 0.04 * (dist_m / 1000.0), -1e9)
            # Pick top non-protected candidate
            flat_order = np.argsort(score.ravel())[::-1]
            chosen = None
            for idx in flat_order[:40]:
                ri, ci = divmod(int(idx), mw)
                if not valid[ri, ci]:
                    break
                px_x, px_y = float(cand_x[ri, ci]), float(cand_y[ri, ci])
                pt = Point(px_x, px_y)
                if any(g.contains(pt) for g in PA_UTM_GEOMS):
                    continue
                local_area = float(np.sum(valid & (np.hypot(cand_x - px_x, cand_y - px_y) <= 450.0)) * 0.09)
                chosen = (px_x, px_y, float(dist_m[ri, ci]), float(nv[ri, ci]), float(slp[ri, ci]), float(dem[ri, ci]), local_area)
                break
            if chosen is not None:
                px_x, px_y, dm, nvv, slpv, demv, area_av = chosen
                rec_lon, rec_lat = TO_WGS.transform(px_x, px_y)
                res = {
                    "loss_id": loss_id,
                    "found": True,
                    "rec_lat": round(float(rec_lat), 6),
                    "rec_lon": round(float(rec_lon), 6),
                    "distance_km": round(dm / 1000.0, 2),
                    "ndvi_2025": round(nvv, 3),
                    "slope_deg": round(slpv, 1),
                    "elevation_m": round(demv, 0),
                    "available_pasture_ha": round(area_av, 1),
                    "google_maps_url": f"https://www.google.com/maps/@{rec_lat:.6f},{rec_lon:.6f},16z",
                }
                PASTURE_REC_CACHE[loss_id] = res
                return res

    res = {"loss_id": loss_id, "found": False}
    PASTURE_REC_CACHE[loss_id] = res
    return res


@app.get("/api/pasture-recommend/{loss_id}")
def pasture_recommend(loss_id: int) -> dict[str, Any]:
    return _compute_pasture_recommendation(loss_id)


@app.post("/api/alerts/telegram")
def send_telegram_alert(req: AlertRequest) -> dict[str, Any]:
    """Send a formatted Telegram alert if configured in .env, otherwise return a live preview."""
    feat = LOSS_BY_ID.get(req.loss_id)
    if feat is None:
        raise HTTPException(status_code=404, detail=f"Loss ID {req.loss_id} not found")
    p = feat["properties"]
    gmaps = f"https://www.google.com/maps/@{p['centroid_lat']},{p['centroid_lon']},17z"
    farmer = req.farmer_name.strip() or "Local Herder / Pasture User"

    reloc_block = ""
    if req.include_pasture_relocation:
        rec = _compute_pasture_recommendation(req.loss_id)
        if rec.get("found"):
            reloc_block = (
                f"\n\n🐑 *Grazing Relocation Directive*\n"
                f"• *To Herder:* {farmer}\n"
                f"• *Action:* Move cattle/sheep away from degraded forest patch #{p['loss_id']}.\n"
                f"• *Recommended Pasture:* {rec['rec_lat']:.5f}, {rec['rec_lon']:.5f} ({rec['distance_km']} km away)\n"
                f"• *Pasture Quality:* NDVI {rec['ndvi_2025']} | Slope {rec['slope_deg']}° | ~{rec['available_pasture_ha']} ha open grassland\n"
                f"• *Relocation Map:* {rec['google_maps_url']}"
            )

    msg = (
        f"🌲 *Xolis Forest Watch — Bostanlyk Inspector Alert*\n"
        f"• *Event ID:* #{p['loss_id']} ({p['year']}) | *Area:* {p['area_ha']:.2f} ha\n"
        f"• *Cause:* {p['presumed_cause'].replace('_', ' ').title()} ({p['confidence']} confidence)\n"
        f"• *Zone:* {p['subzone_name']}\n"
        f"• *Road Distance:* {p['road_dist_m']:.0f} m | *Slope:* {p['slope_deg']:.1f}°\n"
        f"• *Verification:* SAR={'Yes' if p['sar_confirmed'] else 'No'}, FIRMS={'Yes' if p['firms_match'] else 'No'}\n"
        f"• *Patch Map:* {gmaps}"
        f"{reloc_block}"
    )

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if token and chat_id:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": msg, "parse_mode": "Markdown"},
            timeout=10,
        )
        return {"mode": "sent", "status_code": r.status_code, "message": msg}
    return {"mode": "preview", "message": msg}


# Serve built frontend SPA if present
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
