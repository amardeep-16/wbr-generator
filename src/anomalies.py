"""Detect statistical anomalies in daily revenue using rolling z-scores."""

import logging
from datetime import date, timedelta

import duckdb
import numpy as np

logger = logging.getLogger(__name__)

ANOMALY_Z_THRESHOLD = 2.0
ROLLING_WEEKS = 8


def detect_anomalies(
    conn: duckdb.DuckDBPyConnection,
    week_ending_date: str,
) -> list[dict]:
    """Detect days in the current week whose revenue is a statistical outlier.

    For each day in the current week, computes a rolling mean and standard
    deviation over the 8 weeks *prior* to the current week (same weekday
    across 8 historical weeks). Flags days where the z-score exceeds
    ANOMALY_Z_THRESHOLD.

    Args:
        conn: Active DuckDB connection with a `transactions` table.
        week_ending_date: ISO date string for the Sunday ending the week.

    Returns:
        A list of anomaly dicts, each with keys: date, metric, actual,
        expected_range, direction, z_score.
    """
    end_date = date.fromisoformat(week_ending_date)
    monday = end_date - timedelta(days=6)

    # Fetch daily revenue for the 8 weeks before the current week
    history_end = monday - timedelta(days=1)
    history_start = history_end - timedelta(weeks=ROLLING_WEEKS) + timedelta(days=1)

    history_sql = """
    SELECT
        CAST(InvoiceDate AS DATE) AS day,
        ROUND(SUM(revenue), 2)    AS rev
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <  '{end}'::DATE
    GROUP BY day
    ORDER BY day
    """.format(
        start=history_start.isoformat(),
        end=(history_end + timedelta(days=1)).isoformat(),
    )
    history_rows = conn.execute(history_sql).fetchall()
    history = {str(r[0]): float(r[1]) for r in history_rows}

    # Fetch daily revenue for the current week
    current_sql = """
    SELECT
        CAST(InvoiceDate AS DATE) AS day,
        ROUND(SUM(revenue), 2)    AS rev
    FROM transactions
    WHERE InvoiceDate >= '{start}'::DATE
      AND InvoiceDate <  '{end}'::DATE
    GROUP BY day
    ORDER BY day
    """.format(
        start=monday.isoformat(),
        end=(end_date + timedelta(days=1)).isoformat(),
    )
    current_rows = conn.execute(current_sql).fetchall()

    if not history:
        logger.warning("No historical data found for anomaly detection window.")
        return []

    anomalies: list[dict] = []

    for row in current_rows:
        day_str = str(row[0])
        actual = float(row[1])

        # Gather same weekday revenues from the 8 prior weeks
        day_obj = date.fromisoformat(day_str)
        weekday = day_obj.weekday()  # 0=Mon … 6=Sun
        comparable_revenues: list[float] = []
        for w in range(1, ROLLING_WEEKS + 1):
            ref_day = day_obj - timedelta(weeks=w)
            if ref_day.weekday() == weekday:
                ref_str = ref_day.isoformat()
                if ref_str in history:
                    comparable_revenues.append(history[ref_str])

        if len(comparable_revenues) < 2:
            logger.debug("Skipping %s — insufficient history (%d pts).", day_str, len(comparable_revenues))
            continue

        arr = np.array(comparable_revenues)
        mean = float(np.mean(arr))
        std = float(np.std(arr, ddof=1))

        if std == 0:
            continue

        z_score = (actual - mean) / std

        if abs(z_score) > ANOMALY_Z_THRESHOLD:
            lower = round(mean - ANOMALY_Z_THRESHOLD * std, 2)
            upper = round(mean + ANOMALY_Z_THRESHOLD * std, 2)
            direction = "spike" if z_score > 0 else "dip"
            anomalies.append(
                {
                    "date": day_str,
                    "metric": "daily_revenue",
                    "actual": round(actual, 2),
                    "expected_range": [lower, upper],
                    "direction": direction,
                    "z_score": round(z_score, 2),
                }
            )
            logger.info(
                "Anomaly detected on %s: %s (z=%.2f, actual=%.2f, range=[%.2f, %.2f])",
                day_str, direction, z_score, actual, lower, upper,
            )

    return anomalies
