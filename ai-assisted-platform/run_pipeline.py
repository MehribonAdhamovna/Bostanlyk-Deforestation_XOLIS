"""Single-command reproducibility runner and provenance manifest generator for Xolis Forest Watch (Bostanlyk)."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
OUTPUTS_DIR = ROOT_DIR / "outputs"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DOCS_FIGURES_DIR = ROOT_DIR / "docs" / "figures"

DELIVERABLES = [
    OUTPUTS_DIR / "bostanlyk_tree_cover_2018.tif",
    OUTPUTS_DIR / "bostanlyk_tree_cover_2025.tif",
    OUTPUTS_DIR / "bostanlyk_ndvi_diff_2018_2025.tif",
    OUTPUTS_DIR / "bostanlyk_loss_2018_2025_min.tif",
    OUTPUTS_DIR / "bostanlyk_loss_year_2019_2025.tif",
    OUTPUTS_DIR / "bostanlyk_forest_loss.geojson",
    OUTPUTS_DIR / "bostanlyk_forest_loss_shp.zip",
    OUTPUTS_DIR / "bostanlyk_loss_summary.csv",
    OUTPUTS_DIR / "bostanlyk_loss_summary_by_year.csv",
    OUTPUTS_DIR / "bostanlyk_loss_summary_by_subzone.csv",
    OUTPUTS_DIR / "validation_metrics.json",
    ROOT_DIR / "validation" / "accuracy_report.md",
    ROOT_DIR / "validation" / "manual_validation_points.csv",
    DOCS_FIGURES_DIR / "fig1_annual_loss_comparison.png",
    DOCS_FIGURES_DIR / "fig2_subzone_causes.png",
    DOCS_FIGURES_DIR / "fig3_validation_confusion.png",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_module(module: str) -> None:
    print(f"\n=== Running {module} ===")
    t0 = time.time()
    proc = subprocess.run([sys.executable, "-m", module], cwd=str(ROOT_DIR))
    if proc.returncode != 0:
        raise SystemExit(f"Module {module} failed with exit code {proc.returncode}")
    print(f"=== Completed {module} in {time.time() - t0:.1f}s ===")


def build_manifest() -> Path:
    files_meta = []
    for p in DELIVERABLES:
        if p.exists():
            files_meta.append(
                {
                    "path": str(p.relative_to(ROOT_DIR)).replace("\\", "/"),
                    "size_bytes": p.stat().st_size,
                    "sha256": sha256_file(p),
                }
            )
        else:
            files_meta.append(
                {
                    "path": str(p.relative_to(ROOT_DIR)).replace("\\", "/"),
                    "missing": True,
                }
            )

    summaries = {}
    for name, p in [
        ("phase1", PROCESSED_DIR / "phase1_summary.json"),
        ("phase2", PROCESSED_DIR / "phase2_summary.json"),
        ("phase3", PROCESSED_DIR / "phase3_summary.json"),
        ("validation", OUTPUTS_DIR / "validation_metrics.json"),
    ]:
        if p.exists():
            summaries[name] = json.loads(p.read_text(encoding="utf-8"))

    manifest = {
        "project": "Xolis Forest Watch — Bostanlyk District (Uzspace Hackathon 2026, Challenge 4)",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "aoi": "Bostanlyk District, Tashkent Region, Uzbekistan",
        "deliverables": files_meta,
        "summaries": summaries,
    }
    out_path = OUTPUTS_DIR / "manifest.json"
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote manifest: {out_path} ({len(files_meta)} deliverables indexed)")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Xolis Forest Watch pipeline or regenerate outputs/manifest.json.")
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="Skip GEE/STAC/detection execution and rebuild outputs/manifest.json from existing artifacts.",
    )
    parser.add_argument(
        "--phases",
        nargs="+",
        type=int,
        default=[1, 2, 3, 4],
        help="Phases to execute (default: 1 2 3 4).",
    )
    args = parser.parse_args()

    if not args.manifest_only:
        if 1 in args.phases:
            run_module("pipeline.phase1_fetch_auxiliary")
        if 2 in args.phases:
            run_module("pipeline.phase2_gee_composites")
        if 3 in args.phases:
            run_module("pipeline.phase3_detect_and_classify")
        if 4 in args.phases:
            run_module("validation.compute_metrics")

    build_manifest()


if __name__ == "__main__":
    main()
