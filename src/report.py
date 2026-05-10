"""Build the one-page A4 WBR PDF using reportlab."""

import logging
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

logger = logging.getLogger(__name__)

_PAGE_WIDTH, _PAGE_HEIGHT = A4
_MARGIN = 1.8 * cm
_HEADER_COLOR = colors.HexColor("#1a3a5c")
_ACCENT_COLOR = colors.HexColor("#1f77b4")
_ROW_ALT_COLOR = colors.HexColor("#f0f4f8")
_POSITIVE_COLOR = colors.HexColor("#2e7d32")
_NEGATIVE_COLOR = colors.HexColor("#c62828")


def _pct_str(pct: float) -> str:
    """Format a percentage with sign and one decimal place."""
    sign = "+" if pct >= 0 else ""
    return f"{sign}{pct:.1f}%"


def _kpi_color(pct: float) -> colors.Color:
    return _POSITIVE_COLOR if pct >= 0 else _NEGATIVE_COLOR


def build_pdf(
    metrics: dict,
    anomalies: list[dict],
    narrative: str,
    chart_paths: dict[str, Path],
    out_path: str | Path,
) -> Path:
    """Render the one-page WBR PDF.

    Args:
        metrics: Dict returned by compute_weekly_metrics().
        anomalies: List returned by detect_anomalies().
        narrative: The validated executive narrative string.
        chart_paths: Dict with keys 'trend', 'countries', 'daily' mapping
            to the saved PNG Paths.
        out_path: File path for the output PDF.

    Returns:
        Resolved Path of the saved PDF.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "WBRBody",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=13,
        fontName="Helvetica",
    )
    header_style = ParagraphStyle(
        "WBRHeader",
        parent=styles["Normal"],
        fontSize=14,
        leading=18,
        fontName="Helvetica-Bold",
        textColor=_HEADER_COLOR,
    )
    sub_header_style = ParagraphStyle(
        "WBRSubHeader",
        parent=styles["Normal"],
        fontSize=9,
        fontName="Helvetica-Bold",
        textColor=_HEADER_COLOR,
        spaceAfter=4,
    )

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=_MARGIN,
        bottomMargin=_MARGIN,
    )

    content = []
    usable_width = _PAGE_WIDTH - 2 * _MARGIN

    # ── Header ──────────────────────────────────────────────────────────────
    week_ending = metrics["week_ending"]
    content.append(Paragraph(f"Weekly Business Review — Week Ending {week_ending}", header_style))
    content.append(Spacer(1, 0.3 * cm))

    # ── KPI Table ────────────────────────────────────────────────────────────
    content.append(Paragraph("Key Performance Indicators", sub_header_style))

    cur = metrics["current_week"]
    wow = metrics["wow_change_pct"]
    yoy = metrics["yoy_change_pct"]

    kpi_header = ["Metric", "This Week", "vs Last Week", "vs Last Year"]
    kpi_rows = [
        ["Revenue", f"£{cur['revenue']:,.2f}", _pct_str(wow["revenue"]), _pct_str(yoy["revenue"])],
        ["Orders", f"{cur['orders']:,}", _pct_str(wow["orders"]), _pct_str(yoy["orders"])],
        ["Avg Order Value", f"£{cur['aov']:,.2f}", _pct_str(wow["aov"]), _pct_str(yoy["aov"])],
        ["Unique Customers", f"{cur['unique_customers']:,}", _pct_str(wow["unique_customers"]), _pct_str(yoy["unique_customers"])],
    ]

    col_widths = [usable_width * w for w in [0.30, 0.22, 0.24, 0.24]]
    table = Table([kpi_header] + kpi_rows, colWidths=col_widths)

    table_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), _HEADER_COLOR),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ROW_ALT_COLOR]),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d0d0")),
    ]

    # Colour positive/negative pct cells
    for row_idx, row_kpi in enumerate(["revenue", "orders", "aov", "unique_customers"]):
        for col_idx, pct_dict in enumerate([wow, yoy], start=2):
            pct_val = pct_dict[row_kpi]
            cell_color = _POSITIVE_COLOR if pct_val >= 0 else _NEGATIVE_COLOR
            table_style_cmds.append(
                ("TEXTCOLOR", (col_idx, row_idx + 1), (col_idx, row_idx + 1), cell_color)
            )
            table_style_cmds.append(
                ("FONTNAME", (col_idx, row_idx + 1), (col_idx, row_idx + 1), "Helvetica-Bold")
            )

    table.setStyle(TableStyle(table_style_cmds))
    content.append(table)
    content.append(Spacer(1, 0.35 * cm))

    # ── Anomaly Summary (if any) ──────────────────────────────────────────────
    if anomalies:
        content.append(Paragraph("Detected Anomalies", sub_header_style))
        for a in anomalies:
            line = (
                f"<b>{a['date']}</b>: {a['direction'].capitalize()} — "
                f"actual £{a['actual']:,.0f}, expected range "
                f"£{a['expected_range'][0]:,.0f}–£{a['expected_range'][1]:,.0f} "
                f"(z = {a['z_score']:.1f})"
            )
            content.append(Paragraph(line, body_style))
        content.append(Spacer(1, 0.3 * cm))

    # ── Narrative ─────────────────────────────────────────────────────────────
    content.append(Paragraph("Executive Summary", sub_header_style))
    for para in narrative.split("\n\n"):
        if para.strip():
            content.append(Paragraph(para.strip(), body_style))
            content.append(Spacer(1, 0.15 * cm))
    content.append(Spacer(1, 0.25 * cm))

    # ── Charts ────────────────────────────────────────────────────────────────
    content.append(Paragraph("Charts", sub_header_style))

    # Full-width trend chart
    trend_path = chart_paths.get("trend")
    if trend_path and Path(trend_path).exists():
        img = Image(str(trend_path), width=usable_width, height=usable_width * 0.5)
        content.append(img)
        content.append(Spacer(1, 0.2 * cm))

    # Side-by-side: country + daily
    half_w = (usable_width - 0.3 * cm) / 2
    country_path = chart_paths.get("countries")
    daily_path = chart_paths.get("daily")

    if country_path and daily_path:
        side_data = [[
            Image(str(country_path), width=half_w, height=half_w * 0.5)
            if Path(country_path).exists() else Paragraph("", body_style),
            Image(str(daily_path), width=half_w, height=half_w * 0.5)
            if Path(daily_path).exists() else Paragraph("", body_style),
        ]]
        side_table = Table(side_data, colWidths=[half_w, half_w])
        side_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        content.append(side_table)

    # ── Footer ────────────────────────────────────────────────────────────────
    footer_style = ParagraphStyle(
        "WBRFooter",
        parent=styles["Normal"],
        fontSize=7,
        textColor=colors.HexColor("#888888"),
        fontName="Helvetica",
    )
    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    content.append(Spacer(1, 0.3 * cm))
    content.append(
        Paragraph(
            f"Generated {timestamp} • Numbers validated against source data",
            footer_style,
        )
    )

    doc.build(content)
    logger.info("PDF written to %s", out_path)
    return out_path.resolve()
