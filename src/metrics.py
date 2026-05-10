"""Compute weekly KPI metrics from the DuckDB transactions table."""

import json
import logging
from datetime import date, timedelta

import duckdb

logger = logging.getLogger(__name__)

_TOP_N = 5
_DAYS_IN_WEEK = 7


def _week_bounds(week_ending: date) -> tuple[date, date]:
    """Return (monday, sunday) for the week that ends on week_ending."""
    sunday = week_ending
    monday = sunday - timedelta(days=6)
    return monday, sunday


def _fetch_kpis(conn: duckdb.DuckDBPyConnection, start: date, end: date) -> dict:
    """Query KPIs for the half-open interval [start, end+1 day)."""
    sql = """
    SELECT
        COALESCE(SUM(revenue), 0)              AS revenue,
        COALESCE(COUNT(DISTINCT Invoice), 0)   AS orders,
        COALESCE(
            SUM(revenue) / NULLIF(COUNT(DISTINCT Invoice), 0), 0
        )                                      AS aov,
        COALESCE(COUNT(DISTINCT CustomerID), 0) AS unique_customers
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <  '{end}'::DATE
    """.format(
        start=start.isoformat(),
        end=(end + timedelta(days=1)).isoformat(),
    )
    row = conn.execute(sql).fetchone()
    return {
        "revenue": round(float(row[0]), 2),
        "orders": int(row[1]),
        "aov": round(float(row[2]), 2),
        "unique_customers": int(row[3]),
    }


def _pct_change(current: float, prior: float) -> float:
    """Return percentage change from prior to current, or 0 if prior is 0."""
    if prior == 0:
        return 0.0
    return round((current - prior) / prior * 100, 2)


def compute_weekly_metrics(
    conn: duckdb.DuckDBPyConnection,
    week_ending_date: str,
) -> dict:
    """Compute all weekly KPIs for the WBR.

    Args:
        conn: Active DuckDB connection with a `transactions` table.
        week_ending_date: ISO date string for the Sunday that ends the week
            (e.g. "2011-11-13").

    Returns:
        A dictionary with keys: week_ending, current_week, prior_week,
        year_ago_week, wow_change_pct, yoy_change_pct, top_products,
        top_countries, daily_revenue.
    """
    end_date = date.fromisoformat(week_ending_date)
    cur_mon, cur_sun = _week_bounds(end_date)

    prior_sun = cur_mon - timedelta(days=1)
    prior_mon, _ = _week_bounds(prior_sun)

    yoy_sun = end_date - timedelta(weeks=52)
    yoy_mon = yoy_sun - timedelta(days=6)

    logger.info("Fetching KPIs for current week %s – %s", cur_mon, cur_sun)
    current = _fetch_kpis(conn, cur_mon, cur_sun)

    logger.info("Fetching KPIs for prior week %s – %s", prior_mon, prior_sun)
    prior = _fetch_kpis(conn, prior_mon, prior_sun)

    logger.info("Fetching KPIs for year-ago week %s – %s", yoy_mon, yoy_sun)
    year_ago = _fetch_kpis(conn, yoy_mon, yoy_sun)

    wow = {
        k: _pct_change(current[k], prior[k]) for k in current
    }
    yoy = {
        k: _pct_change(current[k], year_ago[k]) for k in current
    }

    # Top 5 products by revenue in current week
    top_products_sql = """
    SELECT Description, ROUND(SUM(revenue), 2) AS rev
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <  '{end}'::DATE
      AND Description IS NOT NULL
    GROUP BY Description
    ORDER BY rev DESC
    LIMIT {n}
    """.format(
        start=cur_mon.isoformat(),
        end=(cur_sun + timedelta(days=1)).isoformat(),
        n=_TOP_N,
    )
    top_products = [
        {"description": r[0], "revenue": round(float(r[1]), 2)}
        for r in conn.execute(top_products_sql).fetchall()
    ]

    # Top 5 countries by revenue in current week
    top_countries_sql = """
    SELECT Country, ROUND(SUM(revenue), 2) AS rev
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <  '{end}'::DATE
    GROUP BY Country
    ORDER BY rev DESC
    LIMIT {n}
    """.format(
        start=cur_mon.isoformat(),
        end=(cur_sun + timedelta(days=1)).isoformat(),
        n=_TOP_N,
    )
    top_countries = [
        {"country": r[0], "revenue": round(float(r[1]), 2)}
        for r in conn.execute(top_countries_sql).fetchall()
    ]

    # Daily revenue for the current week
    daily_sql = """
    SELECT
        CAST(InvoiceDate AS DATE)   AS day,
        ROUND(SUM(revenue), 2)      AS rev
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <  '{end}'::DATE
    GROUP BY day
    ORDER BY day
    """.format(
        start=cur_mon.isoformat(),
        end=(cur_sun + timedelta(days=1)).isoformat(),
    )
    daily_revenue = [
        {"date": str(r[0]), "revenue": round(float(r[1]), 2)}
        for r in conn.execute(daily_sql).fetchall()
    ]

    metrics = {
        "week_ending": week_ending_date,
        "current_week": current,
        "prior_week": prior,
        "year_ago_week": year_ago,
        "wow_change_pct": wow,
        "yoy_change_pct": yoy,
        "top_products": top_products,
        "top_countries": top_countries,
        "daily_revenue": daily_revenue,
    }

    logger.info("Metrics computed: %s", json.dumps(current))
    return metrics
