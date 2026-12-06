"""Generate the 10-slide Uzspace Hackathon 2026 pitch deck (PPTX) for Team Xolis."""

from __future__ import annotations

from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
OUT_PPTX = ROOT / "docs" / "Xolis_Forest_Watch_Pitch.pptx"

FIG1 = ROOT / "docs" / "figures" / "fig1_annual_loss_comparison.png"
FIG2 = ROOT / "docs" / "figures" / "fig2_subzone_causes.png"
FIG3 = ROOT / "docs" / "figures" / "fig3_validation_confusion.png"
CHIP_TP1 = ROOT / "validation" / "chips" / "pt_01.png"
CHIP_TP2 = ROOT / "validation" / "chips" / "pt_09.png"
APP_SHOT = Path(
    r"C:\Users\User\.gemini\antigravity\brain\4242d63b-c098-4133-a26e-a056043b699f\browser_evidence\8e59a4ff-e99b-4718-a1e3-da4f115368de\final_step_40.png"
)

# Uzspace Dark Space Palette
BG = RGBColor(8, 11, 20)          # #080B14
CARD = RGBColor(15, 22, 38)       # #0F1626
CARD_ALT = RGBColor(20, 29, 48)   # #141D30
BORDER = RGBColor(38, 52, 80)     # #263450
TEXT = RGBColor(241, 245, 249)    # #F1F5F9
MUTED = RGBColor(148, 163, 184)   # #94A3B8
BLUE = RGBColor(59, 130, 246)     # #3B82F6
CYAN = RGBColor(6, 182, 212)      # #06B6D4
GREEN = RGBColor(16, 185, 129)    # #10B981
AMBER = RGBColor(245, 158, 11)    # #F59E0B
RED = RGBColor(239, 68, 68)       # #EF4444

FONT = "Calibri"


def set_bg(slide) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = BG


def add_header(slide, title: str, slide_num: int) -> None:
    # Top thin accent bar
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.06))
    bar.fill.solid()
    bar.fill.fore_color.rgb = CYAN
    bar.line.fill.background()

    # Breadcrumb
    tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.2), Inches(9.5), Inches(0.3))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "UZSPACE HACKATHON 2026  ·  CHALLENGE 4: DEFORESTATION DETECTION  ·  TEAM XOLIS"
    p.font.name = FONT
    p.font.size = Pt(10)
    p.font.bold = True
    p.font.color.rgb = MUTED

    # Slide number
    nb = slide.shapes.add_textbox(Inches(11.5), Inches(0.2), Inches(1.23), Inches(0.3))
    np = nb.text_frame.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = f"{slide_num:02d} / 10"
    np.font.name = FONT
    np.font.size = Pt(11)
    np.font.bold = True
    np.font.color.rgb = CYAN

    # Divider line
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(0.55), Inches(12.133), Inches(0.015))
    line.fill.solid()
    line.fill.fore_color.rgb = BORDER
    line.line.fill.background()

    # Main Title
    tt = slide.shapes.add_textbox(Inches(0.6), Inches(0.68), Inches(12.133), Inches(0.55))
    tp = tt.text_frame.paragraphs[0]
    tp.text = title
    tp.font.name = FONT
    tp.font.size = Pt(28)
    tp.font.bold = True
    tp.font.color.rgb = TEXT


def add_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    accent: RGBColor = BLUE,
    accent_side: str = "top",
    bg_color: RGBColor = CARD,
):
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    box.fill.solid()
    box.fill.fore_color.rgb = bg_color
    box.line.color.rgb = BORDER
    box.line.width = Pt(1)

    if accent_side == "top":
        acc = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(0.06))
    else:
        acc = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(0.07), Inches(height))
    acc.fill.solid()
    acc.fill.fore_color.rgb = accent
    acc.line.fill.background()
    return box


def add_text(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    size: int = 14,
    bold: bool = False,
    color: RGBColor = TEXT,
    align=PP_ALIGN.LEFT,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(4)
    tf.margin_right = Pt(4)
    tf.margin_top = Pt(2)
    tf.margin_bottom = Pt(2)
    for idx, line_txt in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = line_txt
        p.alignment = align
        p.font.name = FONT
        p.font.size = Pt(size)
        p.font.bold = bold
        p.font.color.rgb = color
        p.space_after = Pt(4)
    return tb


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # ------------------------------------------------------------------
    # SLIDE 1: Title & One-Liner
    # ------------------------------------------------------------------
    s1 = prs.slides.add_slide(blank)
    set_bg(s1)
    add_header(s1, "Xolis Forest Watch: Bostanlyk District", 1)

    add_text(s1, 0.65, 1.5, 7.2, 0.35, "TEAM XOLIS  ·  CHALLENGE 4: DEFORESTATION DETECTION", size=13, bold=True, color=CYAN)
    add_text(s1, 0.65, 1.9, 7.5, 0.9, "XOLIS FOREST WATCH", size=42, bold=True, color=TEXT)
    add_text(s1, 0.65, 2.75, 7.5, 0.5, "10 m Mountain Forest Loss & Herder Relocation Platform", size=20, bold=True, color=BLUE)

    add_card(s1, 0.65, 3.55, 7.5, 2.55, accent=BLUE, accent_side="left")
    add_text(s1, 0.9, 3.75, 7.0, 0.3, "CORE PITCH", size=12, bold=True, color=CYAN)
    add_text(
        s1,
        0.9,
        4.15,
        7.0,
        1.7,
        "\"Xolis Forest Watch helps Bostanlyk forestry inspectors and herders detect small-scale forest loss (0.1–0.5 ha) and redirect overgrazing using 10 m Sentinel-2, Dynamic World, SAR, and DEM fusion — verified at 86.7% accuracy across 60 validation points.\"",
        size=16,
        color=TEXT,
    )

    # 3 KPI cards on right
    for i, (val, sub, col) in enumerate([
        ("4,915.7 km²", "Bostanlyk AOI · 5 Mountain Valleys", BLUE),
        ("10 m S2 + SAR", "Mid-Summer 2018 → 2025 Fusion", CYAN),
        ("60 Points", "85.7% F1-Score · 92.3% Recall", GREEN),
    ]):
        y = 1.65 + i * 1.65
        add_card(s1, 8.65, y, 4.05, 1.4, accent=col, accent_side="top")
        add_text(s1, 8.85, y + 0.22, 3.65, 0.6, val, size=30, bold=True, color=col)
        add_text(s1, 8.85, y + 0.85, 3.65, 0.4, sub, size=14, color=MUTED)

    add_text(s1, 0.65, 6.65, 12.0, 0.4, "Bekmurod Ergashev (Lead) · Gulruxsor Jamoliddinova · Mehribon Hakimjonova · Sardorbek Khakimjanov · Dilnoza Ergasheva", size=13, color=MUTED)

    # ------------------------------------------------------------------
    # SLIDE 2: Problem & End User
    # ------------------------------------------------------------------
    s2 = prs.slides.add_slide(blank)
    set_bg(s2)
    add_header(s2, "4,915 km² Losing Small Clearings Faster Than Patrols", 2)

    for i, (tag, body, col) in enumerate([
        ("END USER", "Bostanlyk forestry inspectors & Ugam-Chatkal park rangers protecting Tashkent's Charvak water basin.", BLUE),
        ("PAIN", "Illegal logging, cottage builds, wildfires & livestock overgrazing fragment juniper forests before patrols arrive.", RED),
        ("DATA GAP", "Standard 30 m Hansen GFC sees only 31.41 ha (2018–2025) — missing 1,495 of 1,499 small 0.1–0.5 ha patches.", CYAN),
    ]):
        y = 1.5 + i * 1.75
        add_card(s2, 0.65, y, 4.3, 1.52, accent=col, accent_side="left")
        add_text(s2, 0.85, y + 0.16, 3.9, 0.3, tag, size=12, bold=True, color=col)
        add_text(s2, 0.85, y + 0.48, 3.9, 0.9, body, size=14, color=TEXT)

    # Right side: Real validation chips
    add_card(s2, 5.25, 1.5, 7.45, 5.25, accent=CYAN, accent_side="top")
    add_text(s2, 5.45, 1.68, 7.0, 0.35, "REAL 10 m EVIDENCE IN BOSTANLYK (2018 vs 2025 SENTINEL-2 RGB)", size=12, bold=True, color=CYAN)
    if CHIP_TP1.exists():
        s2.shapes.add_picture(str(CHIP_TP1), Inches(5.45), Inches(2.12), width=Inches(7.05))
    if CHIP_TP2.exists():
        s2.shapes.add_picture(str(CHIP_TP2), Inches(5.45), Inches(4.35), width=Inches(7.05))
    add_text(s2, 5.45, 6.32, 7.05, 0.35, "Top: Patch #975 (0.31 ha fire/clearing, Chimgan) · Bottom: Patch #477 (0.10 ha construction, Pskem)", size=12, color=MUTED, align=PP_ALIGN.CENTER)

    # ------------------------------------------------------------------
    # SLIDE 3: Data Sources & Provenance
    # ------------------------------------------------------------------
    s3 = prs.slides.add_slide(blank)
    set_bg(s3)
    add_header(s3, "Data Sources & Provenance (Challenge 4 Open Data Only)", 3)

    cols = [
        ("OPTICAL & TREE PROBABILITY", "10 m / 20 m", CYAN,
         "• Sentinel-2 L2A (GEE S2_SR_HARMONIZED)\n• 10 m (2018, 2025) & 20 m (2019–2024)\n• Strictly July–August (SCL + QA60 mask)\n• Dynamic World V1 (10 m) tree prob.\n• 99.94%–100.00% valid forest coverage"),
        ("SAR, TERRAIN & CONTEXT GIS", "11,691 roads", BLUE,
         "• Sentinel-1 GRD SAR (20 m VV/VH)\n• Copernicus DEM GLO-30 (566–4,384 m)\n• OSM Uzbekistan: 11,691 road segments\n• 20 Ugam-Chatkal protected park polygons\n• NASA FIRMS: 412 active fire hotspots"),
        ("REFERENCE & BASELINE", "37,244 ha", GREEN,
         "• ESA WorldCover 2021 (10 m, class 10)\n  37,244.31 ha baseline tree mask\n• Hansen GFC-2025-v1.13 (30 m, 31.41 ha)\n• 60 stratified manual validation points\n• CRS: EPSG:32642 (UTM Zone 42N)"),
    ]
    for i, (head, big, col, bullets) in enumerate(cols):
        x = 0.65 + i * 4.1
        add_card(s3, x, 1.55, 3.85, 4.45, accent=col, accent_side="top")
        add_text(s3, x + 0.2, 1.75, 3.45, 0.3, head, size=12, bold=True, color=col)
        add_text(s3, x + 0.2, 2.15, 3.45, 0.65, big, size=32, bold=True, color=col)
        add_text(s3, x + 0.2, 3.05, 3.45, 2.75, bullets, size=14, color=TEXT)

    add_card(s3, 0.65, 6.22, 12.05, 0.65, accent=BLUE, accent_side="left")
    add_text(s3, 0.9, 6.35, 11.6, 0.4, "Aligned 12,228 × 14,037 grid (10 m, EPSG:32642) · 5 non-overlapping sub-zones (0.000000 ha overlap) · SHA-256 manifest", size=14, bold=True, color=TEXT)

    # ------------------------------------------------------------------
    # SLIDE 4: Method & Pipeline
    # ------------------------------------------------------------------
    s4 = prs.slides.add_slide(blank)
    set_bg(s4)
    add_header(s4, "4-Step Auditable Pipeline + Herder Action Engine", 4)

    steps = [
        ("01", "SUMMER COMPOSITE", BLUE, "• July–August median S2\n• SCL + QA60 cloud mask\n• Avoids snow & phenology"),
        ("02", "LOSS & SHADOW FILTER", CYAN, "• ΔNDVI + ΔNBR drop\n• DEM solar shadow mask\n• S1 SAR rejects 93 shadows"),
        ("03", "DATE & ATTRIBUTE", AMBER, "• 2019–2025 peak drop year\n• FIRMS → Wildfire (131)\n• NDBI+roads → Construction"),
        ("04", "HERDER RELOCATION", GREEN, "• Scan non-forest grassland\n• NDVI ≥ 0.35 · Slope ≤ 15°\n• Telegram move alert"),
    ]
    for i, (num, title, col, desc) in enumerate(steps):
        x = 0.65 + i * 3.08
        add_card(s4, x, 1.65, 2.85, 4.1, accent=col, accent_side="top")
        add_text(s4, x + 0.2, 1.9, 2.45, 0.6, num, size=34, bold=True, color=col)
        add_text(s4, x + 0.2, 2.65, 2.45, 0.4, title, size=14, bold=True, color=TEXT)
        add_text(s4, x + 0.2, 3.2, 2.45, 2.3, desc, size=14, color=MUTED)

    add_card(s4, 0.65, 6.05, 12.05, 0.8, accent=CYAN, accent_side="left")
    add_text(s4, 0.9, 6.22, 11.6, 0.45, "WHY MULTI-SENSOR FUSION?  64.3% SAR-confirmed · Rejects 15.48 ha of mountain shadow artifacts · Every polygon auditable", size=15, bold=True, color=TEXT)

    # ------------------------------------------------------------------
    # SLIDE 5: Working Prototype (Live App Screenshot)
    # ------------------------------------------------------------------
    s5 = prs.slides.add_slide(blank)
    set_bg(s5)
    add_header(s5, "Working Prototype: Xolis Forest Watch Web Platform", 5)

    add_card(s5, 0.65, 1.38, 12.05, 5.15, accent=CYAN, accent_side="top")
    if APP_SHOT.exists():
        s5.shapes.add_picture(str(APP_SHOT), Inches(2.2), Inches(1.48), height=Inches(4.92))
    add_text(s5, 0.65, 6.65, 12.05, 0.4, "1. Filter Year & Area  →  2. Inspect 2018 vs 2025 Trend & Cause  →  3. Locate Safe Pasture  →  4. Dispatch Telegram Alert / Export", size=14, bold=True, color=CYAN, align=PP_ALIGN.CENTER)

    # ------------------------------------------------------------------
    # SLIDE 6: Results & Key Metrics
    # ------------------------------------------------------------------
    s6 = prs.slides.add_slide(blank)
    set_bg(s6)
    add_header(s6, "Bostanlyk Results: 14.8x More Loss Detected Than 30 m Baseline", 6)

    # Left: 2 charts stacked
    add_card(s6, 0.65, 1.45, 6.45, 5.45, accent=BLUE, accent_side="top")
    if FIG1.exists():
        s6.shapes.add_picture(str(FIG1), Inches(0.8), Inches(1.55), width=Inches(6.15))
    if FIG2.exists():
        s6.shapes.add_picture(str(FIG2), Inches(0.8), Inches(4.25), width=Inches(6.15))

    # Right: KPI boxes + summary table
    add_card(s6, 7.35, 1.45, 2.55, 1.45, accent=BLUE, accent_side="top")
    add_text(s6, 7.5, 1.65, 2.25, 0.55, "1,658", size=34, bold=True, color=BLUE)
    add_text(s6, 7.5, 2.25, 2.25, 0.45, "Verified Loss Patches", size=14, color=MUTED)

    add_card(s6, 10.15, 1.45, 2.55, 1.45, accent=CYAN, accent_side="top")
    add_text(s6, 10.3, 1.65, 2.25, 0.55, "464.68 ha", size=32, bold=True, color=CYAN)
    add_text(s6, 10.3, 2.25, 2.25, 0.45, "Total Forest Lost", size=14, color=MUTED)

    add_card(s6, 7.35, 3.1, 5.35, 3.8, accent=GREEN, accent_side="top")
    add_text(s6, 7.55, 3.28, 4.95, 0.35, "KEY QUANTITATIVE FINDINGS (2018–2025)", size=12, bold=True, color=GREEN)
    findings = (
        "• 2018 Forest: 38,074.58 ha  →  2025: 37,594.42 ha\n"
        "• Small clearings (0.1–0.5 ha): 1,499 patches (90.4%)\n"
        "• Missed by 30 m Hansen GFC: 1,495 / 1,499 patches\n"
        "• Annual correlation vs Hansen: r = 0.985\n"
        "• SAR backscatter confirmed: 64.3% of patches\n"
        "• NASA FIRMS fire-matched: 131 patches\n"
        "• Shadow artifacts rejected: 93 patches (15.48 ha)"
    )
    add_text(s6, 7.55, 3.7, 4.95, 3.05, findings, size=14, color=TEXT)

    # ------------------------------------------------------------------
    # SLIDE 7: Quantitative Validation (n = 60 Points)
    # ------------------------------------------------------------------
    s7 = prs.slides.add_slide(blank)
    set_bg(s7)
    add_header(s7, "Quantitative Validation (n = 60 Stratified Points)", 7)

    add_card(s7, 0.65, 1.45, 5.65, 3.9, accent=GREEN, accent_side="top")
    add_text(s7, 0.85, 1.65, 5.25, 0.35, "INDEPENDENT VISUAL ACCURACY METRICS", size=12, bold=True, color=GREEN)
    metrics_txt = (
        "Overall Accuracy:        86.7%   (52 / 60 correct)\n"
        "Precision (User's):      80.0%   (24 TP / 30 flagged)\n"
        "Recall (Producer's):     92.3%   (24 TP / 26 true loss)\n"
        "F1-Score:                85.7%\n"
        "Cohen's Kappa:           0.733\n"
        "Confusion Counts:        TP=24  FP=6  TN=28  FN=2"
    )
    add_text(s7, 0.85, 2.15, 5.25, 3.0, metrics_txt, size=15, bold=True, color=TEXT)

    add_card(s7, 0.65, 5.55, 5.65, 1.3, accent=AMBER, accent_side="left")
    add_text(s7, 0.85, 5.7, 5.25, 0.3, "VALIDATION GUARDRAIL", size=12, bold=True, color=AMBER)
    add_text(s7, 0.85, 6.02, 5.25, 0.7, "Metrics reflect our 60-point stratified sample across 6 strata; they do not claim 100% area-wide census precision.", size=13, color=TEXT)

    add_card(s7, 6.55, 1.45, 6.15, 5.4, accent=CYAN, accent_side="top")
    if FIG3.exists():
        s7.shapes.add_picture(str(FIG3), Inches(6.7), Inches(1.65), width=Inches(5.85))
    add_text(s7, 6.7, 6.25, 5.85, 0.45, "Stratified across fire, logging, construction, natural, stable forest & steep shadow strata", size=13, color=MUTED, align=PP_ALIGN.CENTER)

    # ------------------------------------------------------------------
    # SLIDE 8: Honest Limitations & Next Fix
    # ------------------------------------------------------------------
    s8 = prs.slides.add_slide(blank)
    set_bg(s8)
    add_header(s8, "Honest Limitations & Engineering Fixes", 8)

    limits = [
        ("RESIDUAL MOUNTAIN SHADOWS", AMBER, "93 steep shadow artifacts rejected, yet sparse high-slope ridges still caused most of our 6 false positives.\nFix: Add terrain-flattened gamma0 SAR."),
        ("INFERRED CAUSE ATTRIBUTION", CYAN, "Cause labels (logging vs natural decline vs overgrazing) use spectral/road/FIRMS rules, not ground permits.\nFix: Inspector feedback loop in Telegram."),
        ("10 m MMU CEILING (0.1 ha)", RED, "Selective single-tree cutting < 0.1 ha or under closed canopy is missed (2 false negatives in validation).\nFix: PlanetScope / drone tasking on alerts."),
        ("MID-SUMMER WINDOW TRADEOFF", BLUE, "July–August composites remove snow/phenology noise, but autumn clearings appear in the next year's map.\nFix: Add bi-monthly snow-free alerts."),
    ]
    for i, (head, col, desc) in enumerate(limits):
        x = 0.65 + (i % 2) * 6.15
        y = 1.55 + (i // 2) * 2.65
        add_card(s8, x, y, 5.85, 2.35, accent=col, accent_side="left")
        add_text(s8, x + 0.25, y + 0.2, 5.4, 0.35, head, size=14, bold=True, color=col)
        add_text(s8, x + 0.25, y + 0.65, 5.4, 1.5, desc, size=14, color=TEXT)

    # ------------------------------------------------------------------
    # SLIDE 9: Reproducibility & AI Disclosure
    # ------------------------------------------------------------------
    s9 = prs.slides.add_slide(blank)
    set_bg(s9)
    add_header(s9, "Reproducibility & Explicit AI Disclosure", 9)

    add_card(s9, 0.65, 1.5, 5.9, 5.3, accent=GREEN, accent_side="top")
    add_text(s9, 0.85, 1.7, 5.5, 0.35, "PUBLIC GITHUB · TWO CLEARLY SEPARATED TRACKS", size=12, bold=True, color=GREEN)
    add_text(s9, 0.85, 2.15, 5.5, 0.6, "github.com/MehribonAdhamovna/Bostanlyk-Deforestation_XOLIS", size=13, bold=True, color=CYAN)
    cmd_box = (
        "• manual-version/        Original manually coded prototype\n"
        "• ai-assisted-platform/  Full 10 m pipeline + web app\n\n"
        "$ python run_pipeline.py --manifest-only\n"
        "$ uvicorn backend.main:app --port 8000\n\n"
        "✓ 16 / 16 deliverables indexed in outputs/manifest.json\n"
        "✓ 7 / 7 required README.md sections complete"
    )
    add_text(s9, 0.85, 2.85, 5.5, 3.6, cmd_box, size=14, color=TEXT)

    add_card(s9, 6.8, 1.5, 5.9, 2.5, accent=BLUE, accent_side="left")
    add_text(s9, 7.05, 1.7, 5.4, 0.35, "AI-ASSISTED COMPONENTS (DISCLOSED)", size=12, bold=True, color=BLUE)
    add_text(s9, 7.05, 2.1, 5.4, 1.65, "AI coding tools assisted with Python geospatial/FastAPI boilerplate, React/Leaflet UI components, and documentation drafting.", size=14, color=TEXT)

    add_card(s9, 6.8, 4.25, 5.9, 2.55, accent=CYAN, accent_side="left")
    add_text(s9, 7.05, 4.45, 5.4, 0.35, "TEAM-ENGINEERED & VALIDATED", size=12, bold=True, color=CYAN)
    add_text(s9, 7.05, 4.85, 5.4, 1.7, "Bostanlyk 5-subzone design, multi-sensor thresholds, 60-point manual RGB validation, error analysis, and Herder Pasture Relocation logic were engineered & verified by Team Xolis.", size=14, color=TEXT)

    # ------------------------------------------------------------------
    # SLIDE 10: Team & Next Steps
    # ------------------------------------------------------------------
    s10 = prs.slides.add_slide(blank)
    set_bg(s10)
    add_header(s10, "Team Xolis & 3-Month Bostanlyk Pilot Plan", 10)

    add_card(s10, 0.65, 1.5, 5.9, 5.3, accent=BLUE, accent_side="top")
    add_text(s10, 0.85, 1.7, 5.5, 0.35, "WHO BUILT WHAT (TEAM XOLIS)", size=12, bold=True, color=BLUE)
    team_txt = (
        "Bekmurod Ergashev (Captain)  ·  Product, PM & Data Analysis\n\n"
        "Gulruxsor Jamoliddinova     ·  AI & Python Geospatial Backend\n\n"
        "Mehribon Hakimjonova        ·  Quantitative GIS & Validation\n\n"
        "Sardorbek Khakimjanov       ·  Product Design & Map UX\n\n"
        "Dilnoza Ergasheva           ·  Data Integrity & Security"
    )
    add_text(s10, 0.85, 2.25, 5.5, 4.2, team_txt, size=14, color=TEXT)

    for i, (m, desc, col) in enumerate([
        ("M1", "Connect live Telegram Bot webhook to Bostanlyk forestry inspectors & pasture rangers.", BLUE),
        ("M2", "Field-verify Top-50 priority patches & test Herder Pasture Relocation directives on-site.", CYAN),
        ("M3", "Automate annual July–August GEE pipeline & scale to neighboring mountain districts.", GREEN),
    ]):
        y = 1.5 + i * 1.8
        add_card(s10, 6.8, y, 5.9, 1.58, accent=col, accent_side="left")
        add_text(s10, 7.05, y + 0.25, 0.9, 0.6, m, size=26, bold=True, color=col)
        add_text(s10, 8.0, y + 0.28, 4.45, 1.1, desc, size=15, color=TEXT)

    prs.save(str(OUT_PPTX))
    print(f"Saved presentation: {OUT_PPTX} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()
