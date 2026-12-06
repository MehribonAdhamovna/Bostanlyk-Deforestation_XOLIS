import { useState } from "react";
import { BarChart3, Download } from "lucide-react";
import { CAUSE_META, CauseKey, SUBZONE_VIEWS } from "../types";

interface TopBarProps {
  yearStart: number;
  yearEnd: number;
  cause: string;
  subzoneId: string;
  onYearStartChange: (y: number) => void;
  onYearEndChange: (y: number) => void;
  onCauseChange: (c: string) => void;
  onSubzoneChange: (id: string) => void;
  onOpenAnalytics: () => void;
  exportQuery: string;
}

const YEARS = [2019, 2020, 2021, 2022, 2023, 2024, 2025];

export function TopBar({
  yearStart,
  yearEnd,
  cause,
  subzoneId,
  onYearStartChange,
  onYearEndChange,
  onCauseChange,
  onSubzoneChange,
  onOpenAnalytics,
  exportQuery,
}: TopBarProps) {
  const [exportOpen, setExportOpen] = useState(false);

  return (
    <header className="topbar">
      <div className="brand">
        <div>
          <div className="brand-title">Xolis Forest Watch</div>
          <div className="brand-sub">Bostanlyk District (2018 to 2025)</div>
        </div>
      </div>

      <div className="controls-row">
        <div className="select-field" title="Select years to display">
          <label htmlFor="year-start">Years</label>
          <select
            id="year-start"
            value={yearStart}
            onChange={(e) => {
              const v = Number(e.target.value);
              onYearStartChange(v);
              if (v > yearEnd) onYearEndChange(v);
            }}
          >
            {YEARS.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
          <span>to</span>
          <select
            aria-label="End year"
            value={yearEnd}
            onChange={(e) => {
              const v = Number(e.target.value);
              onYearEndChange(v);
              if (v < yearStart) onYearStartChange(v);
            }}
          >
            {YEARS.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </div>

        <div className="select-field" title="Jump to a Bostanlyk area">
          <label htmlFor="area-select">Area</label>
          <select
            id="area-select"
            value={subzoneId}
            onChange={(e) => onSubzoneChange(e.target.value)}
          >
            {SUBZONE_VIEWS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </div>

        <div className="segmented" role="tablist" aria-label="Filter by cause">
          <button
            type="button"
            role="tab"
            aria-selected={cause === "all"}
            className={`seg-item ${cause === "all" ? "active" : ""}`}
            onClick={() => onCauseChange("all")}
          >
            All causes
          </button>
          {(Object.keys(CAUSE_META) as CauseKey[]).map((key) => (
            <button
              type="button"
              role="tab"
              aria-selected={cause === key}
              key={key}
              className={`seg-item ${cause === key ? "active" : ""}`}
              onClick={() => onCauseChange(key)}
              title={CAUSE_META[key].hint}
            >
              <span className="dot" style={{ background: CAUSE_META[key].color }} />
              {CAUSE_META[key].short}
            </button>
          ))}
        </div>

        <button type="button" className="btn" onClick={onOpenAnalytics}>
          <BarChart3 size={15} />
          Accuracy &amp; trends
        </button>

        <div className="export-wrap">
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setExportOpen((v) => !v)}
          >
            <Download size={15} />
            Export
          </button>
          {exportOpen && (
            <div className="dropdown-menu" onMouseLeave={() => setExportOpen(false)}>
              <a
                className="dropdown-item"
                href={`/api/export/geojson?${exportQuery}`}
                download="bostanlyk_forest_loss_filtered.geojson"
                onClick={() => setExportOpen(false)}
              >
                <b>GeoJSON polygons</b>
                <span>For QGIS, web maps, or Python</span>
              </a>
              <a
                className="dropdown-item"
                href={`/api/export/shapefile?${exportQuery}`}
                download="bostanlyk_forest_loss_shp.zip"
                onClick={() => setExportOpen(false)}
              >
                <b>Shapefile (.zip)</b>
                <span>Standard GIS vector package</span>
              </a>
              <a
                className="dropdown-item"
                href={`/api/export/csv?${exportQuery}`}
                download="bostanlyk_forest_loss_filtered.csv"
                onClick={() => setExportOpen(false)}
              >
                <b>Spreadsheet (.csv)</b>
                <span>For Excel and official reports</span>
              </a>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
