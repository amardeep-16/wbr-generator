"""Generate matplotlib charts for the WBR PDF."""

import logging
from datetime import date, timedelta
from pathlib import Path

import duckdb
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

matplotlib.use("Agg")  # non-interactive backend

logger = logging.getLogger(__name__)

_FIG_SIZE = (8, 4)
_DPI = 150
_FONT_FAMILY = "sans-serif"
_GRID_COLOR = "#e5e5e5"
_LINE_COLOR = "#1f77b4"
_BAR_COLOR = "#1f77b4"
_BAR_COLOR_SECONDARY = "#6baed6"
_ANOMALY_COLOR = "#d62728"


def _apply_base_style(ax: plt.Axes) -> None:
    """Apply consistent minimal style to an Axes object."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(_GRID_COLOR)
    ax.spines["bottom"].set_color(_GRID_COLOR)
    ax.yaxis.grid(True, color=_GRID_COLOR, linewidth=0.8)
    ax.xaxis.grid(False)
    ax.tick_params(axis="both", labelsize=8)
    for label in ax.get_xticklabels() + ax.get_yticklabels():
        label.set_fontfamily(_FONT_FAMILY)


def chart_weekly_revenue_trend(
    conn: duckdb.DuckDBPyConnection,
    week_ending_date: str,
    out_path: str | Path,
) -> Path:
    """Plot a 12-week rolling weekly revenue line chart.

    Args:
        conn: Active DuckDB connection.
        week_ending_date: ISO date string for the Sunday ending the current week.
        out_path: File path where the PNG will be saved.

    Returns:
        Resolved Path of the saved PNG.
    """
    end_date = date.fromisoformat(week_ending_date)
    start_date = end_date - timedelta(weeks=12) + timedelta(days=1)

    # Cast to DATE to avoid timestamp labels on the x-axis
    sql = """
    SELECT
        CAST(DATE_TRUNC('week', InvoiceDate) AS DATE) AS week_start,
        ROUND(SUM(revenue), 2)                        AS rev
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <= '{end}'::DATE
    GROUP BY week_start
    ORDER BY week_start
    """.format(
        start=start_date.isoformat(),
        end=end_date.isoformat(),
    )
    rows = conn.execute(sql).fetchall()

    # Keep as pure date strings — no timestamp suffix
    weeks = [str(r[0]) for r in rows]
    revenues = [float(r[1]) for r in rows]

    fig, ax = plt.subplots(figsize=_FIG_SIZE, dpi=_DPI)
    ax.plot(range(len(weeks)), revenues, marker="o", markersize=4,
            color=_LINE_COLOR, linewidth=1.8)
    ax.set_xticks(range(len(weeks)))
    ax.set_xticklabels(weeks, rotation=35, ha="right")
    ax.set_title("Weekly Revenue — Last 12 Weeks", fontsize=10,
                 fontfamily=_FONT_FAMILY, pad=10)
    ax.set_xlabel("Week Starting", fontsize=8, fontfamily=_FONT_FAMILY)
    ax.set_ylabel("Revenue (£)", fontsize=8, fontfamily=_FONT_FAMILY)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"£{x:,.0f}"))
    _apply_base_style(ax)
    fig.tight_layout()

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    logger.info("Saved weekly revenue trend chart: %s", out_path)
    return out_path


def chart_country_breakdown(
    metrics_dict: dict,
    out_path: str | Path,
) -> Path:
    """Plot a horizontal bar chart of top-5 countries by revenue.

    The top country is shown in the primary colour; others in a lighter shade
    so the relative scale remains honest while secondary markets stay legible.

    Args:
        metrics_dict: The dict returned by compute_weekly_metrics().
        out_path: File path where the PNG will be saved.

    Returns:
        Resolved Path of the saved PNG.
    """
    top_countries = metrics_dict.get("top_countries", [])
    countries = [c["country"] for c in top_countries]
    revenues = [c["revenue"] for c in top_countries]

    # Colour the dominant bar differently so secondary bars stay readable
    max_rev = max(revenues) if revenues else 1
    bar_colors = [
        _BAR_COLOR if r == max_rev else _BAR_COLOR_SECONDARY
        for r in revenues[::-1]
    ]

    fig, ax = plt.subplots(figsize=_FIG_SIZE, dpi=_DPI)
    bars = ax.barh(countries[::-1], revenues[::-1], color=bar_colors, height=0.55)
    ax.set_title("Top 5 Countries by Revenue (This Week)", fontsize=10,
                 fontfamily=_FONT_FAMILY, pad=10)
    ax.set_xlabel("Revenue (£)", fontsize=8, fontfamily=_FONT_FAMILY)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"£{x:,.0f}"))

    for bar, val in zip(bars, revenues[::-1]):
        ax.text(
            bar.get_width() + max_rev * 0.01,
            bar.get_y() + bar.get_height() / 2,
            f"£{val:,.0f}",
            va="center",
            fontsize=7,
            fontfamily=_FONT_FAMILY,
        )

    # Add a secondary inset showing non-UK countries only when UK dominates >80%
    non_top = [r for r in revenues if r < max_rev]
    if non_top and max_rev > 0 and (sum(non_top) / max_rev) < 0.2:
        axins = ax.inset_axes([0.45, 0.08, 0.52, 0.52])
        inset_countries = countries[1:][::-1]
        inset_revenues = revenues[1:][::-1]
        inset_colors = [_BAR_COLOR_SECONDARY] * len(inset_countries)
        axins.barh(inset_countries, inset_revenues, color=inset_colors, height=0.55)
        axins.xaxis.set_major_formatter(
            mticker.FuncFormatter(lambda x, _: f"£{x:,.0f}")
        )
        axins.tick_params(axis="both", labelsize=6.5)
        axins.set_title("ex. UK", fontsize=7, pad=4)
        axins.spines["top"].set_visible(False)
        axins.spines["right"].set_visible(False)
        axins.yaxis.grid(False)
        axins.xaxis.grid(True, color=_GRID_COLOR, linewidth=0.6)

    _apply_base_style(ax)
    fig.tight_layout()

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    logger.info("Saved country breakdown chart: %s", out_path)
    return out_path


def chart_daily_with_anomalies(
    metrics_dict: dict,
    anomalies: list[dict],
    out_path: str | Path,
) -> Path:
    """Plot daily revenue for the current week, marking anomaly days in red.

    Days with zero revenue (e.g. Saturday) are plotted as explicit zero points
    so the full Mon-Sun span is always shown with no visual gaps.

    Args:
        metrics_dict: The dict returned by compute_weekly_metrics().
        anomalies: The list returned by detect_anomalies().
        out_path: File path where the PNG will be saved.

    Returns:
        Resolved Path of the saved PNG.
    """
    week_ending = metrics_dict["week_ending"]
    end_date = date.fromisoformat(week_ending)
    monday = end_date - timedelta(days=6)

    # Build a full Mon-Sun scaffold so no day is missing
    all_days = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    day_labels = [(monday + timedelta(days=i)).strftime("%a\n%d %b") for i in range(7)]

    daily_lookup = {d["date"]: d["revenue"] for d in metrics_dict.get("daily_revenue", [])}
    revenues = [daily_lookup.get(d, 0.0) for d in all_days]
    anomaly_dates = {a["date"] for a in anomalies}

    fig, ax = plt.subplots(figsize=_FIG_SIZE, dpi=_DPI)
    x = range(len(all_days))
    ax.plot(x, revenues, marker="o", markersize=5, color=_LINE_COLOR,
            linewidth=1.8, label="Daily Revenue")

    # Mark zero-revenue days (no trading) with a subtle grey dot
    for i, (d, r) in enumerate(zip(all_days, revenues)):
        if r == 0:
            ax.plot(i, r, marker="o", markersize=6, color="#cccccc", zorder=4)
            ax.annotate("no trading", xy=(i, r), xytext=(0, 10),
                        textcoords="offset points", ha="center",
                        fontsize=6, color="#999999", fontfamily=_FONT_FAMILY)
        elif d in anomaly_dates:
            ax.plot(i, r, marker="o", markersize=9, color=_ANOMALY_COLOR, zorder=5)
            ax.annotate("anomaly", xy=(i, r), xytext=(0, 12),
                        textcoords="offset points", ha="center",
                        fontsize=6.5, color=_ANOMALY_COLOR, fontfamily=_FONT_FAMILY)

    ax.set_xticks(list(x))
    ax.set_xticklabels(day_labels, fontsize=7.5)
    ax.set_title("Daily Revenue — Current Week", fontsize=10,
                 fontfamily=_FONT_FAMILY, pad=10)
    ax.set_xlabel("Day", fontsize=8, fontfamily=_FONT_FAMILY)
    ax.set_ylabel("Revenue (£)", fontsize=8, fontfamily=_FONT_FAMILY)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"£{x:,.0f}"))

    if anomaly_dates:
        from matplotlib.lines import Line2D
        handles = [
            Line2D([0], [0], marker="o", color=_LINE_COLOR,
                   label="Revenue", markersize=5),
            Line2D([0], [0], marker="o", color=_ANOMALY_COLOR,
                   label="Anomaly", markersize=7, linestyle="None"),
        ]
        ax.legend(handles=handles, fontsize=7, frameon=False)

    _apply_base_style(ax)
    fig.tight_layout()

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    logger.info("Saved daily revenue with anomalies chart: %s", out_path)
    return out_path
