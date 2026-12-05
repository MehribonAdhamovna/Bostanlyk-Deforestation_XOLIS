import os
import streamlit as st
import geopandas as gpd
import folium
from streamlit_folium import st_folium

DATA_FILE = "outputs/loss_polygons.geojson"
USING_DEMO_DATA = True   # <-- set to False when the real file from the notebook team is in place

st.set_page_config(page_title="Bostanlyk Forest Loss Monitor", layout="wide")
st.title("Forest Loss Monitor: Bostanlyk district")
if USING_DEMO_DATA:
    st.error("DEMO DATA: these shapes are fake and are only used to test the app.")
st.caption("Satellite-based detection of likely forest loss. 'Presumed cause' is a best guess, not proof.")

if not os.path.exists(DATA_FILE):
    st.error(f"File not found: {DATA_FILE}. Run 'python make_dummy_data.py' first.")
    st.stop()

# 1. Load the shapes from the file
gdf = gpd.read_file(DATA_FILE)

# 2. Sidebar controls
st.sidebar.header("Filters")
min_y, max_y = int(gdf["year"].min()), int(gdf["year"].max())
if min_y == max_y:
    years = (min_y, max_y)
    st.sidebar.write(f"Only year {min_y} in data")
else:
    years = st.sidebar.slider("Period (years)", min_y, max_y, (min_y, max_y))
all_causes = sorted(gdf["presumed_cause"].unique())
causes = st.sidebar.multiselect("Presumed cause", all_causes, default=all_causes)

with st.sidebar.expander("Limitations", expanded=True):
    st.write(
        "- Presumed cause is a rule-based guess, not proof.\n"
        "- Shadows on steep slopes and sparse trees can cause errors.\n"
        "- Accuracy numbers describe only the checked sample points, "
        "not the whole district.\n"
        "- Small patches below the minimum mapping size are not shown."
    )

# 3. Keep only the shapes the user selected
f = gdf[(gdf["year"] >= years[0]) & (gdf["year"] <= years[1]) & (gdf["presumed_cause"].isin(causes))]

if f.empty:
    st.warning("No loss shapes for this selection.")
    st.stop()

# 4. Big numbers
c1, c2 = st.columns(2)
c1.metric("Loss patches", len(f))
c2.metric("Total area lost (ha)", f"{f['area_ha'].sum():.1f}")

# 5. Map
colors = {"logging": "orange", "fire": "red", "construction": "purple", "natural": "green"}
minx, miny, maxx, maxy = f.total_bounds
m = folium.Map(location=[(miny + maxy) / 2, (minx + maxx) / 2], zoom_start=11, tiles=None)
folium.TileLayer(
    tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    attr="Esri World Imagery", name="Satellite").add_to(m)
folium.TileLayer("OpenStreetMap", name="Street map").add_to(m)
folium.GeoJson(
    f[["year", "area_ha", "presumed_cause", "geometry"]],
    name="Forest loss",
    style_function=lambda feat: {
        "color": colors.get(feat["properties"]["presumed_cause"], "blue"),
        "weight": 2, "fillOpacity": 0.5},
    tooltip=folium.GeoJsonTooltip(fields=["year", "area_ha", "presumed_cause"]),
).add_to(m)
folium.LayerControl().add_to(m)
st_folium(m, height=550, use_container_width=True, returned_objects=[])

# 6. Summary tables
left, right = st.columns(2)
with left:
    st.subheader("Loss by year")
    st.dataframe(f.groupby("year").agg(patches=("area_ha", "size"), area_ha=("area_ha", "sum")).round(2))
with right:
    st.subheader("Loss by presumed cause")
    st.dataframe(f.groupby("presumed_cause").agg(patches=("area_ha", "size"), area_ha=("area_ha", "sum")).round(2))

# 7. Downloads
st.download_button("Download shapes (GeoJSON)", f.to_json(), "forest_loss_selection.geojson", "application/geo+json")
st.download_button("Download table (CSV)", f.drop(columns="geometry").to_csv(index=False), "forest_loss_selection.csv", "text/csv")
