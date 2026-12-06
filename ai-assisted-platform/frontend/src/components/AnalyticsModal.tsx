import { X } from "lucide-react";
import { OverviewData } from "../types";

interface AnalyticsModalProps {
  overview: OverviewData;
  onClose: () => void;
}

export function AnalyticsModal({ overview, onClose }: AnalyticsModalProps) {
  const v = overview.validation;
  const han = v.baselines.hansen_gfc_2025_v1_13;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="analytics-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <h2 id="analytics-modal-title" style={{ margin: 0, fontSize: "1.25rem", letterSpacing: "-0.02em" }}>
              Accuracy, trends, and methodology
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: "#4b5563" }}>
              Verified on {v.sample_size} manually inspected satellite points and cross-checked with Hansen GFC-2025 and ESA WorldCover.
            </p>
          </div>
          <button type="button" className="btn" onClick={onClose} aria-label="Close modal">
            <X size={16} />
          </button>
        </div>

        <div className="metrics-grid">
          <div className="metric-item">
            <div className="num">{(v.precision * 100).toFixed(1)}%</div>
            <div className="lbl">Precision (24/30)</div>
          </div>
          <div className="metric-item">
            <div className="num">{(v.recall * 100).toFixed(1)}%</div>
            <div className="lbl">Recall (24/26)</div>
          </div>
          <div className="metric-item">
            <div className="num">{(v.f1_score * 100).toFixed(1)}%</div>
            <div className="lbl">F1-score</div>
          </div>
          <div className="metric-item">
            <div className="num">r = {han.annual_area_pearson_r.toFixed(2)}</div>
            <div className="lbl">Trend vs. Hansen GFC</div>
          </div>
        </div>

        <div style={{ display: "grid", gap: 16, marginBottom: 16 }}>
          <img
            src="/api/figures/fig3_validation_confusion.png"
            alt="60-point validation confusion matrix and Precision, Recall, F1, Accuracy"
            style={{ width: "100%", borderRadius: 10, border: "1px solid #dfe4df" }}
          />
          <img
            src="/api/figures/fig1_annual_loss_comparison.png"
            alt="Bostanlyk annual forest loss 2019-2025 by cause vs Hansen GFC 30 m"
            style={{ width: "100%", borderRadius: 10, border: "1px solid #dfe4df" }}
          />
          <img
            src="/api/figures/fig2_subzone_causes.png"
            alt="Bostanlyk forest loss by focus sub-zone and cause"
            style={{ width: "100%", borderRadius: 10, border: "1px solid #dfe4df" }}
          />
        </div>

        <div
          style={{
            borderTop: "1px solid #dfe4df",
            paddingTop: 12,
            fontSize: "0.8125rem",
            color: "#4b5563",
          }}
        >
          <b style={{ color: "#111827" }}>Honest limitations</b>
          <ul style={{ margin: "6px 0 0", paddingLeft: 18, lineHeight: 1.5 }}>
            <li>5 of 6 false positives in manual review occurred on steep (&gt;34°) north-facing mountain shadows despite DEM and Sentinel-1 SAR filtering.</li>
            <li>July to August 2018 had only 7 Sentinel-2 L2A scenes in GEE; we normalized phenology via Dynamic World V1 and stable-forest medians.</li>
            <li>Intermediate annual dating (2019 to 2024) uses 20 m composites while 2018 and 2025 endpoints run at full 10 m.</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
