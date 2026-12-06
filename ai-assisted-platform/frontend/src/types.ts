export type CauseKey = "logging" | "fire" | "construction" | "natural_degradation";

export interface LossProperties {
  loss_id: number;
  year: number;
  area_ha: number;
  presumed_cause: CauseKey;
  subzone_id: string;
  subzone_name: string;
  in_protected_area: boolean;
  protected_area_name: string;
  centroid_lat: number;
  centroid_lon: number;
  elevation_m: number;
  slope_deg: number;
  aspect_deg: number;
  road_dist_m: number;
  compactness: number;
  delta_ndvi: number;
  delta_ndvi_norm: number;
  dnbr: number;
  dnbr_norm: number;
  delta_ndbi: number;
  dw18_trees: number;
  dw25_trees: number;
  dw25_built: number;
  delta_dw_built: number;
  delta_dw_bare: number;
  firms_match: boolean;
  firms_min_dist_m: number | null;
  firms_date: string;
  s1_dvv: number;
  s1_dvh: number;
  sar_confirmed: boolean;
  shadow_risk_frac: number;
  hansen_overlap: boolean;
  confidence_score: number;
  confidence: "high" | "medium" | "low";
  ndvi_series: (number | null)[];
  nbr_series: (number | null)[];
  ndbi_series: (number | null)[];
}

export interface LossFeature {
  type: "Feature";
  properties: LossProperties;
  geometry: GeoJSON.Geometry;
}

export interface LossCollection {
  type: "FeatureCollection";
  summary: {
    count: number;
    total_area_ha: number;
    small_01_05ha_count: number;
  };
  features: LossFeature[];
}

export interface OverviewData {
  district: string;
  forest_2018_ha: number;
  forest_2025_ha: number;
  total_patches: number;
  total_loss_ha: number;
  small_01_05ha_patches: number;
  small_01_05ha_pct: number;
  shadow_rejected_count: number;
  shadow_rejected_ha: number;
  sar_confirmed_pct: number;
  firms_matched_patches: number;
  by_cause: Record<CauseKey, { patch_count: number; area_ha: number }>;
  by_year: Array<{
    year: number;
    fire_ha: number;
    construction_ha: number;
    logging_ha: number;
    natural_degradation_ha: number;
    total_area_ha: number;
    patch_count: number;
    hansen_gfc_ha: number;
  }>;
  by_subzone: Array<{
    subzone_name: string;
    fire_ha: number;
    construction_ha: number;
    logging_ha: number;
    natural_degradation_ha: number;
    total_area_ha: number;
    patch_count: number;
  }>;
  validation: {
    sample_size: number;
    precision: number;
    recall: number;
    f1_score: number;
    overall_accuracy: number;
    confusion_matrix: { tn: number; fp: number; fn: number; tp: number };
    per_cause_precision: Record<CauseKey, { n: number; tp: number; fp: number; precision: number }>;
    baselines: {
      hansen_gfc_2025_v1_13: {
        hansen_loss_2019_2025_ha: number;
        annual_area_pearson_r: number;
        hansen_recall_buf30_pct: number;
        small_01_05ha_missed_by_hansen_patches: number;
        small_01_05ha_missed_by_hansen_ha: number;
      };
      esa_worldcover_2021: {
        iou_2018_mask_vs_wc: number;
        wc_trees_recall_pct: number;
      };
    };
  };
  tree_overlay: {
    bounds: [[number, number], [number, number]];
  };
}

export const CAUSE_META: Record<
  CauseKey,
  { label: string; short: string; color: string; hint: string }
> = {
  logging: {
    label: "Logging / Clearing",
    short: "Logging",
    color: "#f59e0b",
    hint: "Sudden tree canopy removal without fire or buildings",
  },
  fire: {
    label: "Wildfire",
    short: "Wildfire",
    color: "#ef4444",
    hint: "Sharp burn scar matched with satellite fire hotspots",
  },
  construction: {
    label: "Construction",
    short: "Construction",
    color: "#38bdf8",
    hint: "Trees cleared to bare soil or buildings near a road",
  },
  natural_degradation: {
    label: "Natural Decline",
    short: "Natural",
    color: "#a78bfa",
    hint: "Gradual canopy thinning or stress on mountain slopes",
  },
};

export const SUBZONE_VIEWS: Array<{
  id: string;
  label: string;
  center: [number, number];
  zoom: number;
}> = [
  { id: "all", label: "All Bostanlyk", center: [41.74, 70.18], zoom: 10 },
  { id: "chimgan_beldersay_charvak", label: "Chimgan & Charvak", center: [41.61, 70.05], zoom: 12 },
  { id: "pskem_valley", label: "Pskem Valley", center: [41.96, 70.48], zoom: 11 },
  { id: "koksu_valley", label: "Koksu Valley", center: [41.70, 70.42], zoom: 12 },
  { id: "chatkal_valley", label: "Chatkal Valley", center: [41.48, 70.42], zoom: 11 },
];

export function explainWhyFlagged(p: LossProperties): string[] {
  const bullets: string[] = [];
  const vegDrop = Math.round(Math.abs(p.delta_ndvi_norm) * 100);
  bullets.push(
    `Tree greenness dropped sharply (${vegDrop}% normalized vegetation loss) starting around ${p.year}.`
  );
  if (p.dw18_trees > 0 || p.dw25_trees > 0) {
    bullets.push(
      `AI tree-cover probability fell from ${Math.round(p.dw18_trees)}% (2018) to ${Math.round(p.dw25_trees)}% (2025).`
    );
  }
  if (p.presumed_cause === "construction") {
    bullets.push(
      `Building footprint rose +${Math.round(p.delta_dw_built)}% (${Math.round(p.dw25_built)}% built-up) just ${Math.round(p.road_dist_m)} m from the nearest road.`
    );
  } else if (p.presumed_cause === "fire") {
    if (p.firms_match) {
      bullets.push(
        `NASA satellite fire sensor detected active heat ${p.firms_min_dist_m ? `${Math.round(p.firms_min_dist_m)} m away` : "nearby"} (${p.firms_date || p.year}).`
      );
    } else {
      bullets.push(`Strong burn-scar signature (dNBR ${p.dnbr_norm.toFixed(2)}) typical of mountain wildfire.`);
    }
  } else {
    bullets.push(
      `Located ${Math.round(p.road_dist_m)} m from the nearest road/trail on a ${Math.round(p.slope_deg)}° slope at ${Math.round(p.elevation_m)} m elevation.`
    );
  }
  if (p.sar_confirmed) {
    bullets.push(`Confirmed by Sentinel-1 radar (detects physical canopy/ground structure change through clouds).`);
  }
  if (p.in_protected_area) {
    bullets.push(`Inside protected territory: ${p.protected_area_name || "Ugam-Chatkal Protected Area"}.`);
  }
  return bullets;
}
