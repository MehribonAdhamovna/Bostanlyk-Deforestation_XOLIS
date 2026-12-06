"""Central configuration for Team Xolis Challenge 4 (Bostanlyk District)."""

import os
from pathlib import Path

# Directory layout
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DATA_RAW_DIR = DATA_DIR / "raw"
DATA_RAW_OSM_DIR = DATA_RAW_DIR / "osm"
DATA_RAW_HANSEN_DIR = DATA_RAW_DIR / "hansen"
DATA_RAW_FIRMS_DIR = DATA_RAW_DIR / "firms"
DATA_PROC_DIR = DATA_DIR / "processed"
OUTPUTS_DIR = ROOT_DIR / "outputs"
VALIDATION_DIR = ROOT_DIR / "validation"

# Coordinate Reference Systems
CRS_WGS84 = "EPSG:4326"
CRS_UTM = "EPSG:32642"  # UTM Zone 42N (Tashkent / Bostanlyk)

# Bostanlyk District (Bo'stonliq Tumani) OSM Relation & Reference BBox [minx, miny, maxx, maxy]
BOSTANLYK_OSM_RELATION_ID = 2120216
BOSTANLYK_BBOX_WGS84 = [69.5863, 41.2239, 71.2691, 42.2951]

# Temporal scope & strict mid-summer window (Challenge 4 Section 7)
YEARS = list(range(2018, 2026))
SUMMER_WINDOW = ("07-01", "08-31")

# Minimum Mapping Unit for 0.1 - 0.5 ha forest loss detection at 10 m resolution
PIXEL_SIZE_S2_M = 10
MMU_HA = 0.1
MMU_PIXELS = 10  # 10 * (10m * 10m) = 1,000 m^2 = 0.1 ha

# Solar geometry for July-August ~10:30 local overpass over Bostanlyk (~41.7N)
SOLAR_ZENITH_DEG = 28.0   # Solar elevation = 62 deg
SOLAR_AZIMUTH_DEG = 140.0

# Focus sub-zones inside Bostanlyk (Challenge 4 Section 7)
# Priority order ensures non-overlapping partitioning when clipped sequentially to Bostanlyk.
SUBZONE_SPECS = [
    {
        "id": "chimgan_beldersay_charvak",
        "name": "Chimgan, Beldersay & Charvak Shore",
        "bbox": [69.85, 41.45, 70.25, 41.78],
        "focus": "Recreational/cottage construction footprint near roads & reservoir",
    },
    {
        "id": "pskem_valley",
        "name": "Pskem Valley (Ugam-Chatkal NP)",
        "bbox": [70.10, 41.78, 71.05, 42.30],
        "focus": "Remote slope logging, grazing trails, summer wildfires",
    },
    {
        "id": "koksu_valley",
        "name": "Koksu Valley (Ugam-Chatkal NP)",
        "bbox": [70.18, 41.60, 70.75, 41.80],
        "focus": "Remote slope logging, grazing trails, summer wildfires",
    },
    {
        "id": "chatkal_valley",
        "name": "Chatkal Valley (Ugam-Chatkal NP)",
        "bbox": [70.20, 41.22, 71.27, 41.68],
        "focus": "Remote slope logging, grazing trails, summer wildfires",
    },
]

# Open Reference Endpoints (Challenge 4 PDF Section 5)
PLANETARY_COMPUTER_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
NOMINATIM_LOOKUP_URL = "https://nominatim.openstreetmap.org/lookup"
GEOFABRIK_UZ_PBF_URL = "https://download.geofabrik.de/asia/uzbekistan-latest.osm.pbf"
HANSEN_VERSION = "GFC-2025-v1.13"
HANSEN_BASE_URL = f"https://storage.googleapis.com/earthenginepartners-hansen/{HANSEN_VERSION}"
HANSEN_TILES = ["50N_060E", "50N_070E"]
FIRMS_BASE_URL = "https://firms.modaps.eosdis.nasa.gov/data/country"

USER_AGENT = "TeamXolis-UzspaceHackathon/1.0"

# Google Earth Engine configuration
GEE_PROJECT_ID = os.getenv("GEE_PROJECT_ID", "good-ai-505316")
GEE_HIGH_VOLUME_URL = "https://earthengine-highvolume.googleapis.com"
