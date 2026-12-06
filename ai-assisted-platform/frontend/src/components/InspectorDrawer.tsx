import { useEffect, useState } from "react";
import { Bell, Download, ExternalLink, X } from "lucide-react";
import { CAUSE_META, LossFeature, explainWhyFlagged } from "../types";

interface InspectorDrawerProps {
  feature: LossFeature;
  onClose: () => void;
}

interface PastureRec {
  found: boolean;
  rec_lat?: number;
  rec_lon?: number;
  distance_km?: number;
  ndvi_2025?: number;
  slope_deg?: number;
  available_pasture_ha?: number;
  google_maps_url?: string;
}

const SERIES_YEARS = [2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025];

function NdviSparkline({ series, lossYear }: { series: (number | null)[]; lossYear: number }) {
  const valid = series
    .map((v, i) => ({ yr: SERIES_YEARS[i], val: v }))
    .filter((d) => d.val !== null) as Array<{ yr: number; val: number }>;
  if (valid.length < 2) return null;

  const w = 340;
  const h = 92;
  const padL = 30;
  const padR = 12;
  const padT = 12;
  const padB = 22;
  const minV = Math.min(0.0, ...valid.map((d) => d.val));
  const maxV = Math.max(0.75, ...valid.map((d) => d.val));

  const xPos = (yr: number) => padL + ((yr - 2018) / 7) * (w - padL - padR);
  const yPos = (v: number) => padT + (1 - (v - minV) / (maxV - minV || 1)) * (h - padT - padB);

  const pts = valid.map((d) => `${xPos(d.yr).toFixed(1)},${yPos(d.val).toFixed(1)}`).join(" ");
  const lx = xPos(lossYear);

  return (
    <svg
      width="100%"
      viewBox={`0 0 ${w} ${h}`}
      style={{ background: "#f4f6f4", borderRadius: 8, border: "1px solid #dfe4df" }}
    >
      <line x1={lx} x2={lx} y1={padT} y2={h - padB} stroke="#ef4444" strokeDasharray="3 3" strokeWidth="1.2" />
      <polyline fill="none" stroke="#0f3d2e" strokeWidth="2.2" points={pts} />
      {valid.map((d) => (
        <g key={d.yr}>
          <circle
            cx={xPos(d.yr)}
            cy={yPos(d.val)}
            r={d.yr === lossYear ? 4.2 : 2.8}
            fill={d.yr === lossYear ? "#ef4444" : "#0f3d2e"}
          />
          <text x={xPos(d.yr)} y={h - 6} textAnchor="middle" fontSize="10" fill="#4b5563">
            {String(d.yr).slice(2)}
          </text>
        </g>
      ))}
      <text x={4} y={padT + 6} fontSize="9.5" fill="#4b5563">
        {maxV.toFixed(1)}
      </text>
      <text x={4} y={h - padB} fontSize="9.5" fill="#4b5563">
        {minV.toFixed(1)}
      </text>
    </svg>
  );
}

export function InspectorDrawer({ feature, onClose }: InspectorDrawerProps) {
  const p = feature.properties;
  const meta = CAUSE_META[p.presumed_cause];
  const [alertMsg, setAlertMsg] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [farmerName, setFarmerName] = useState("");
  const [pastureRec, setPastureRec] = useState<PastureRec | null>(null);

  useEffect(() => {
    setAlertMsg(null);
    setPastureRec(null);
    fetch(`/api/pasture-recommend/${p.loss_id}`)
      .then((r) => r.json())
      .then((d: PastureRec) => setPastureRec(d))
      .catch(() => setPastureRec(null));
  }, [p.loss_id]);

  const gmapsUrl = `https://www.google.com/maps/@${p.centroid_lat},${p.centroid_lon},17z/data=!3m1!1e3`;
  const bullets = explainWhyFlagged(p);

  const handleAlert = async () => {
    setSending(true);
    try {
      const res = await fetch("/api/alerts/telegram", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          loss_id: p.loss_id,
          farmer_name: farmerName,
          include_pasture_relocation: true,
        }),
      });
      const data = await res.json();
      setAlertMsg(
        data.mode === "sent"
          ? `Sent to Telegram:\n\n${data.message}`
          : `Telegram inspector + herder alert preview:\n\n${data.message}`
      );
    } finally {
      setSending(false);
    }
  };

  const handleDownloadOne = () => {
    const blob = new Blob(
      [JSON.stringify({ type: "FeatureCollection", features: [feature] }, null, 2)],
      { type: "application/geo+json" }
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `bostanlyk_loss_${p.loss_id}.geojson`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <aside className="inspector">
      <div className="inspector-head">
        <div>
          <div className="inspector-meta">
            <span className="dot" style={{ background: meta.color }} />
            <span>
              {meta.label} in {p.year}
            </span>
          </div>
          <h2 className="card-heading">
            Patch #{p.loss_id}: {p.area_ha.toFixed(2)} ha lost
          </h2>
          <div style={{ fontSize: "0.8125rem", color: "#4b5563", marginTop: 2 }}>
            {p.subzone_name}, {p.confidence} confidence
          </div>
        </div>
        <button type="button" className="btn" style={{ padding: 6 }} onClick={onClose} aria-label="Close details">
          <X size={16} />
        </button>
      </div>

      <h3 className="section-heading">Before and after satellite photos (640 x 640 m)</h3>
      <img
        className="chip-img"
        src={`/api/chips/${p.loss_id}.png`}
        alt={`Satellite comparison for patch ${p.loss_id}`}
      />
      <div style={{ fontSize: "0.8125rem", color: "#4b5563" }}>
        Left: 2018 summer. Middle: 2025 summer. Right: vegetation change (red means loss).
      </div>

      <div className="stat-row">
        <div className="stat-cell">
          <b>{p.area_ha.toFixed(2)} ha</b>
          <span>Area lost</span>
        </div>
        <div className="stat-cell">
          <b>{Math.round(p.road_dist_m)} m</b>
          <span>From road</span>
        </div>
        <div className="stat-cell">
          <b>{Math.round(p.slope_deg)}°</b>
          <span>Slope</span>
        </div>
      </div>

      <h3 className="section-heading">Why this was flagged</h3>
      <ul className="why-list">
        {bullets.map((b, i) => (
          <li key={i}>{b}</li>
        ))}
      </ul>

      <h3 className="section-heading">Forest health trend (2018 to 2025)</h3>
      <NdviSparkline series={p.ndvi_series} lossYear={p.year} />

      {pastureRec?.found && (
        <div
          style={{
            marginTop: 12,
            paddingTop: 10,
            borderTop: "1px solid #dfe4df",
            fontSize: "0.8125rem",
            color: "#111827",
          }}
        >
          <div style={{ fontWeight: 700, marginBottom: 4 }}>Herder pasture relocation (for overgrazed zones)</div>
          <div style={{ color: "#4b5563", lineHeight: 1.45 }}>
            Suggested healthy grassland: <b>{pastureRec.distance_km} km</b> away (~{pastureRec.available_pasture_ha} ha open,
            NDVI {pastureRec.ndvi_2025}, slope {pastureRec.slope_deg}°, outside parks).{" "}
            <a href={pastureRec.google_maps_url} target="_blank" rel="noreferrer" style={{ color: "#0f3d2e" }}>
              View site
            </a>
          </div>
          <input
            type="text"
            placeholder="Farmer / herder name (optional)"
            value={farmerName}
            onChange={(e) => setFarmerName(e.target.value)}
            style={{
              width: "100%",
              marginTop: 6,
              padding: "6px 9px",
              borderRadius: 6,
              border: "1px solid #dfe4df",
              fontSize: "0.8125rem",
              fontFamily: "inherit",
            }}
          />
        </div>
      )}

      <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
        <a
          href={gmapsUrl}
          target="_blank"
          rel="noreferrer"
          className="btn"
          style={{ flex: 1, justifyContent: "center" }}
        >
          <ExternalLink size={14} />
          Google Maps
        </a>
        <button type="button" className="btn" onClick={handleDownloadOne} style={{ flex: 1, justifyContent: "center" }}>
          <Download size={14} />
          Save polygon
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={handleAlert}
          disabled={sending}
          style={{ width: "100%", justifyContent: "center" }}
        >
          <Bell size={14} />
          {sending ? "Preparing alert..." : "Send inspector + herder move alert"}
        </button>
      </div>

      {alertMsg && <div className="alert-preview">{alertMsg}</div>}
    </aside>
  );
}
