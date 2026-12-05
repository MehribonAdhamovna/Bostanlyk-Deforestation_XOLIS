"""Creates FAKE loss shapes so the app can be tested before real results exist.
DO NOT submit this as real data. Real results replace outputs/loss_polygons.geojson."""
import os
import random
import geopandas as gpd
from shapely.geometry import Point

random.seed(1)  # same fake data every time

rows = []
for i in range(60):
    lon = random.uniform(69.95, 70.10)   # random spot inside the Bostanlyk box
    lat = random.uniform(41.50, 41.70)
    shape = Point(lon, lat).buffer(random.uniform(0.0005, 0.003))  # small round patch
    rows.append({
        "year": random.randint(2018, 2025),
        "presumed_cause": random.choice(["logging", "fire", "construction", "natural"]),
        "geometry": shape,
    })

gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326")
# area in hectares, measured in a metric coordinate system (UTM zone 42N)
gdf["area_ha"] = (gdf.to_crs(32642).area / 10000).round(2)

os.makedirs("outputs", exist_ok=True)
gdf.to_file("outputs/loss_polygons.geojson", driver="GeoJSON")
print("Saved", len(gdf), "FAKE loss shapes to outputs/loss_polygons.geojson")
