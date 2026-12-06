import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import { CAUSE_META, CauseKey, LossCollection, LossFeature, OverviewData, SUBZONE_VIEWS } from "./types";
import { TopBar } from "./components/TopBar";
import { MapCard } from "./components/MapCard";
import { InspectorDrawer } from "./components/InspectorDrawer";
import { AnalyticsModal } from "./components/AnalyticsModal";

export default function App() {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const baseSatRef = useRef<L.TileLayer | null>(null);
  const baseCleanRef = useRef<L.TileLayer | null>(null);
  const treeOverlayRef = useRef<L.ImageOverlay | null>(null);
  const protectedLayerRef = useRef<L.GeoJSON | null>(null);
  const roadsLayerRef = useRef<L.GeoJSON | null>(null);
  const firmsLayerRef = useRef<L.GeoJSON | null>(null);
  const lossLayerRef = useRef<L.GeoJSON | null>(null);

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [losses, setLosses] = useState<LossCollection | null>(null);
  const [selected, setSelected] = useState<LossFeature | null>(null);
  const [analyticsOpen, setAnalyticsOpen] = useState(false);

  const [yearStart, setYearStart] = useState(2019);
  const [yearEnd, setYearEnd] = useState(2025);
  const [cause, setCause] = useState("all");
  const [subzoneId, setSubzoneId] = useState("all");

  const [basemap, setBasemap] = useState<"satellite" | "clean">("satellite");
  const [showTreeCover, setShowTreeCover] = useState(false);
  const [showProtected, setShowProtected] = useState(true);
  const [showRoads, setShowRoads] = useState(false);
  const [showFirms, setShowFirms] = useState(false);

  const filterQuery = useMemo(() => {
    const params = new URLSearchParams({
      year_start: String(yearStart),
      year_end: String(yearEnd),
      cause,
      subzone_id: subzoneId,
    });
    return params.toString();
  }, [yearStart, yearEnd, cause, subzoneId]);

  // Initialize Leaflet map once
  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [41.74, 70.18],
      zoom: 10,
      zoomControl: false,
    });
    L.control.zoom({ position: "bottomright" }).addTo(map);

    const sat = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      { attribution: "Esri World Imagery", maxZoom: 18 }
    ).addTo(map);

    const clean = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
      { attribution: "&copy; OpenStreetMap &copy; CARTO", maxZoom: 19 }
    );

    baseSatRef.current = sat;
    baseCleanRef.current = clean;
    mapRef.current = map;

    // Load Bostanlyk boundary
    fetch("/api/layers/boundary")
      .then((r) => r.json())
      .then((gj) => {
        L.geoJSON(gj, {
          style: { color: "#ffffff", weight: 2, dashArray: "6 4", fillOpacity: 0 },
          interactive: false,
        }).addTo(map);
      });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Load overview metadata + tree cover overlay bounds
  useEffect(() => {
    fetch("/api/overview")
      .then((r) => r.json())
      .then((data: OverviewData) => {
        setOverview(data);
        if (mapRef.current && data.tree_overlay?.bounds) {
          treeOverlayRef.current = L.imageOverlay("/api/raster/tree-cover.png", data.tree_overlay.bounds, {
            opacity: 0.65,
            interactive: false,
          });
        }
      });
  }, []);

  // Basemap switch
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !baseSatRef.current || !baseCleanRef.current) return;
    if (basemap === "satellite") {
      if (map.hasLayer(baseCleanRef.current)) map.removeLayer(baseCleanRef.current);
      if (!map.hasLayer(baseSatRef.current)) map.addLayer(baseSatRef.current);
    } else {
      if (map.hasLayer(baseSatRef.current)) map.removeLayer(baseSatRef.current);
      if (!map.hasLayer(baseCleanRef.current)) map.addLayer(baseCleanRef.current);
    }
  }, [basemap]);

  // Tree cover overlay toggle
  useEffect(() => {
    const map = mapRef.current;
    const ov = treeOverlayRef.current;
    if (!map || !ov) return;
    if (showTreeCover && !map.hasLayer(ov)) ov.addTo(map);
    if (!showTreeCover && map.hasLayer(ov)) map.removeLayer(ov);
  }, [showTreeCover, overview]);

  // Protected areas toggle
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!showProtected) {
      if (protectedLayerRef.current && map.hasLayer(protectedLayerRef.current)) {
        map.removeLayer(protectedLayerRef.current);
      }
      return;
    }
    if (protectedLayerRef.current) {
      protectedLayerRef.current.addTo(map);
      return;
    }
    fetch("/api/layers/protected_areas")
      .then((r) => r.json())
      .then((gj) => {
        const layer = L.geoJSON(gj, {
          style: { color: "#10b981", weight: 1.5, fillColor: "#10b981", fillOpacity: 0.08 },
          interactive: false,
        }).addTo(map);
        protectedLayerRef.current = layer;
      });
  }, [showProtected]);

  // Roads toggle
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!showRoads) {
      if (roadsLayerRef.current && map.hasLayer(roadsLayerRef.current)) map.removeLayer(roadsLayerRef.current);
      return;
    }
    if (roadsLayerRef.current) {
      roadsLayerRef.current.addTo(map);
      return;
    }
    fetch("/api/layers/roads")
      .then((r) => r.json())
      .then((gj) => {
        const layer = L.geoJSON(gj, {
          style: { color: "#facc15", weight: 1.2, opacity: 0.7 },
          interactive: false,
        }).addTo(map);
        roadsLayerRef.current = layer;
      });
  }, [showRoads]);

  // FIRMS toggle
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!showFirms) {
      if (firmsLayerRef.current && map.hasLayer(firmsLayerRef.current)) map.removeLayer(firmsLayerRef.current);
      return;
    }
    if (firmsLayerRef.current) {
      firmsLayerRef.current.addTo(map);
      return;
    }
    fetch("/api/layers/firms")
      .then((r) => r.json())
      .then((gj) => {
        const layer = L.geoJSON(gj, {
          pointToLayer: (_f, latlng) =>
            L.circleMarker(latlng, {
              radius: 4,
              color: "#dc2626",
              fillColor: "#fb923c",
              fillOpacity: 0.85,
              weight: 1,
            }),
          onEachFeature: (f, l) => {
            l.bindTooltip(`NASA Fire Hotspot (${f.properties.acq_date})`);
          },
        }).addTo(map);
        firmsLayerRef.current = layer;
      });
  }, [showFirms]);

  // Fetch & render filtered loss polygons
  useEffect(() => {
    fetch(`/api/losses?${filterQuery}`)
      .then((r) => r.json())
      .then((data: LossCollection) => {
        setLosses(data);
        const map = mapRef.current;
        if (!map) return;
        if (lossLayerRef.current && map.hasLayer(lossLayerRef.current)) {
          map.removeLayer(lossLayerRef.current);
        }
        const layer = L.geoJSON(data as unknown as GeoJSON.FeatureCollection, {
          style: (feat) => {
            const c = (feat?.properties?.presumed_cause || "logging") as CauseKey;
            const col = CAUSE_META[c]?.color || "#f59e0b";
            return {
              color: col,
              weight: 2,
              fillColor: col,
              fillOpacity: 0.58,
            };
          },
          onEachFeature: (feat, lyr) => {
            const p = (feat as unknown as LossFeature).properties;
            const m = CAUSE_META[p.presumed_cause];
            lyr.bindTooltip(
              `<b>${m.short} (${p.year})</b> • ${p.area_ha.toFixed(2)} ha<br/><small>Click to inspect</small>`,
              { sticky: true }
            );
            lyr.on("click", () => {
              setSelected(feat as unknown as LossFeature);
              map.flyTo([p.centroid_lat, p.centroid_lon], Math.max(map.getZoom(), 14), { duration: 0.5 });
            });
          },
        }).addTo(map);
        lossLayerRef.current = layer;
      });
  }, [filterQuery]);

  const handleSubzoneChange = (id: string) => {
    setSubzoneId(id);
    const view = SUBZONE_VIEWS.find((s) => s.id === id);
    if (view && mapRef.current) {
      mapRef.current.flyTo(view.center, view.zoom, { duration: 0.6 });
    }
  };

  return (
    <div className="app-shell">
      <TopBar
        yearStart={yearStart}
        yearEnd={yearEnd}
        cause={cause}
        subzoneId={subzoneId}
        onYearStartChange={setYearStart}
        onYearEndChange={setYearEnd}
        onCauseChange={setCause}
        onSubzoneChange={handleSubzoneChange}
        onOpenAnalytics={() => setAnalyticsOpen(true)}
        exportQuery={filterQuery}
      />

      <main className={selected ? "map-stage has-selection" : "map-stage"}>
        <div ref={mapContainerRef} style={{ width: "100%", height: "100%" }} />

        <MapCard
          count={losses?.summary.count ?? overview?.total_patches ?? 0}
          totalHa={losses?.summary.total_area_ha ?? overview?.total_loss_ha ?? 0}
          smallCount={losses?.summary.small_01_05ha_count ?? overview?.small_01_05ha_patches ?? 0}
          basemap={basemap}
          showTreeCover={showTreeCover}
          showProtected={showProtected}
          showRoads={showRoads}
          showFirms={showFirms}
          onBasemapChange={setBasemap}
          onToggleTreeCover={() => setShowTreeCover((v) => !v)}
          onToggleProtected={() => setShowProtected((v) => !v)}
          onToggleRoads={() => setShowRoads((v) => !v)}
          onToggleFirms={() => setShowFirms((v) => !v)}
        />

        {selected && <InspectorDrawer feature={selected} onClose={() => setSelected(null)} />}
      </main>

      {analyticsOpen && overview && (
        <AnalyticsModal overview={overview} onClose={() => setAnalyticsOpen(false)} />
      )}
    </div>
  );
}
