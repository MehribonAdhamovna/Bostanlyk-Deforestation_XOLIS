import { useState } from "react";
import { ChevronDown, ChevronUp, Info } from "lucide-react";
import { CAUSE_META, CauseKey } from "../types";

interface MapCardProps {
  count: number;
  totalHa: number;
  smallCount: number;
  basemap: "satellite" | "clean";
  showTreeCover: boolean;
  showProtected: boolean;
  showRoads: boolean;
  showFirms: boolean;
  onBasemapChange: (b: "satellite" | "clean") => void;
  onToggleTreeCover: () => void;
  onToggleProtected: () => void;
  onToggleRoads: () => void;
  onToggleFirms: () => void;
}

export function MapCard({
  count,
  totalHa,
  smallCount,
  basemap,
  showTreeCover,
  showProtected,
  showRoads,
  showFirms,
  onBasemapChange,
  onToggleTreeCover,
  onToggleProtected,
  onToggleRoads,
  onToggleFirms,
}: MapCardProps) {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <aside className="left-card">
      <div className="card-head">
        <h2 className="card-heading">Bostanlyk summary</h2>
        <button
          type="button"
          className="btn"
          style={{ padding: "4px 8px" }}
          onClick={() => setCollapsed((v) => !v)}
          aria-label="Toggle summary panel"
        >
          {collapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
        </button>
      </div>

      <div className="kpi-strip">
        <div>
          <div className="kpi-val">{count.toLocaleString()}</div>
          <div className="kpi-lbl">Loss patches</div>
        </div>
        <div>
          <div className="kpi-val">{totalHa.toFixed(1)} ha</div>
          <div className="kpi-lbl">Forest lost</div>
        </div>
        <div className="kpi-subline">
          <b>{smallCount.toLocaleString()} small clearings (0.1 to 0.5 ha)</b>
          <span>Roughly 1 to 5 small house plots in size</span>
        </div>
      </div>

      {!collapsed && (
        <>
          <h3 className="section-heading">Map background</h3>
          <div className="segmented" role="tablist" aria-label="Map background" style={{ width: "100%" }}>
            <button
              type="button"
              role="tab"
              aria-selected={basemap === "satellite"}
              className={`seg-item ${basemap === "satellite" ? "active" : ""}`}
              style={{ flex: 1, justifyContent: "center" }}
              onClick={() => onBasemapChange("satellite")}
            >
              Satellite
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={basemap === "clean"}
              className={`seg-item ${basemap === "clean" ? "active" : ""}`}
              style={{ flex: 1, justifyContent: "center" }}
              onClick={() => onBasemapChange("clean")}
            >
              Clean map
            </button>
          </div>

          <h3 className="section-heading">Map layers</h3>
          <label className="toggle-row">
            <span>2018 forest cover</span>
            <input type="checkbox" checked={showTreeCover} onChange={onToggleTreeCover} />
          </label>
          <label className="toggle-row">
            <span>Protected parks</span>
            <input type="checkbox" checked={showProtected} onChange={onToggleProtected} />
          </label>
          <label className="toggle-row">
            <span>Roads and trails</span>
            <input type="checkbox" checked={showRoads} onChange={onToggleRoads} />
          </label>
          <label className="toggle-row">
            <span>NASA fire hotspots</span>
            <input type="checkbox" checked={showFirms} onChange={onToggleFirms} />
          </label>

          <h3 className="section-heading">What the colors mean</h3>
          {(Object.keys(CAUSE_META) as CauseKey[]).map((key) => (
            <div key={key} className="legend-item">
              <span className="dot" style={{ background: CAUSE_META[key].color, marginTop: 5 }} />
              <div>
                <b>{CAUSE_META[key].label}</b>
                <span className="desc">{CAUSE_META[key].hint}</span>
              </div>
            </div>
          ))}

          <div className="hint-box">
            <Info size={14} style={{ verticalAlign: "-2px", marginRight: 6 }} />
            Click any colored patch on the map to view 2018 vs. 2025 satellite photos and why it was flagged.
          </div>
        </>
      )}
    </aside>
  );
}
