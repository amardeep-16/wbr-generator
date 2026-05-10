"""Entry point: generate a Weekly Business Review PDF from the command line."""

import argparse
import datetime
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Resolve paths relative to this file so the script works from any CWD
_PROJECT_ROOT = Path(__file__).parent
_DATA_PATH = _PROJECT_ROOT / "data" / "online_retail_II.csv"
_OUTPUT_DIR = _PROJECT_ROOT / "output"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stderr)],
)
logger = logging.getLogger("generate_wbr")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a Weekly Business Review PDF for an e-commerce dataset.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example: python generate_wbr.py --week-ending 2011-11-13",
    )
    parser.add_argument(
        "--week-ending",
        required=True,
        metavar="YYYY-MM-DD",
        help="The Sunday that ends the reporting week (e.g. 2011-11-13).",
    )
    return parser.parse_args()


def _validate_week_ending(week_ending: str) -> datetime.date:
    try:
        d = datetime.date.fromisoformat(week_ending)
    except ValueError:
        print(f"ERROR: Invalid date '{week_ending}'. Use YYYY-MM-DD format.", file=sys.stderr)
        sys.exit(1)
    if d.weekday() != 6:  # 6 = Sunday
        print(
            f"WARNING: {week_ending} is a {d.strftime('%A')}, not a Sunday. "
            "WBR weeks are Mon–Sun; adjust if needed.",
            file=sys.stderr,
        )
    return d


def main() -> None:
    args = _parse_args()
    week_ending = args.week_ending
    end_date = _validate_week_ending(week_ending)
    iso_week = end_date.isocalendar()[1]
    output_filename = f"wbr_{end_date.strftime('%Y')}-W{iso_week:02d}.pdf"
    output_pdf = _OUTPUT_DIR / output_filename
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # ── Step 1: Load data ─────────────────────────────────────────────────────
    print(f"\n[1/7] Loading data from {_DATA_PATH} …")
    from src.load_data import load_to_duckdb
    try:
        conn = load_to_duckdb(_DATA_PATH)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    print("      Data loaded and cleaned.")

    # ── Step 2: Compute metrics ───────────────────────────────────────────────
    print(f"[2/7] Computing weekly metrics for week ending {week_ending} …")
    from src.metrics import compute_weekly_metrics
    metrics = compute_weekly_metrics(conn, week_ending)
    cur = metrics["current_week"]
    print(
        f"      Revenue: £{cur['revenue']:,.2f} | "
        f"Orders: {cur['orders']:,} | "
        f"Customers: {cur['unique_customers']:,}"
    )

    # ── Step 3: Detect anomalies ──────────────────────────────────────────────
    print("[3/7] Detecting anomalies …")
    from src.anomalies import detect_anomalies
    anomalies = detect_anomalies(conn, week_ending)
    if anomalies:
        print(f"      Found {len(anomalies)} anomaly/anomalies:")
        for a in anomalies:
            print(f"        • {a['date']}: {a['direction']} (z={a['z_score']:.2f})")
    else:
        print("      No anomalies detected.")

    # ── Step 4: Generate charts ───────────────────────────────────────────────
    print("[4/7] Generating charts …")
    from src.charts import (
        chart_country_breakdown,
        chart_daily_with_anomalies,
        chart_weekly_revenue_trend,
    )
    trend_path = chart_weekly_revenue_trend(conn, week_ending, _OUTPUT_DIR / f"chart_trend_{week_ending}.png")
    country_path = chart_country_breakdown(metrics, _OUTPUT_DIR / f"chart_countries_{week_ending}.png")
    daily_path = chart_daily_with_anomalies(metrics, anomalies, _OUTPUT_DIR / f"chart_daily_{week_ending}.png")
    chart_paths = {"trend": trend_path, "countries": country_path, "daily": daily_path}
    print("      Charts saved to output/")

    # ── Step 5: Generate narrative ────────────────────────────────────────────
    print("[5/7] Generating AI narrative …")
    from src.narrative import generate_narrative, regenerate_narrative_with_correction
    try:
        narrative = generate_narrative(metrics, anomalies)
        print("      Narrative generated.")
    except Exception as exc:  # noqa: BLE001
        print(f"WARNING: Narrative generation failed ({exc}). Using placeholder.", file=sys.stderr)
        narrative = (
            f"Revenue for the week ending {week_ending} was "
            f"£{cur['revenue']:,.2f} across {cur['orders']:,} orders. "
            "AI narrative generation was unavailable; please review the KPI table above."
        )

    # ── Step 6: Validate narrative ────────────────────────────────────────────
    print("[6/7] Validating narrative against source data …")
    from src.validator import validate_narrative
    is_valid, unverified = validate_narrative(narrative, metrics, anomalies)

    if not is_valid:
        print(f"      Validation failed for: {unverified}. Regenerating once …")
        try:
            narrative = regenerate_narrative_with_correction(
                metrics, anomalies, narrative, unverified
            )
            is_valid2, unverified2 = validate_narrative(narrative, metrics, anomalies)
            if is_valid2:
                print("      Regenerated narrative passed validation.")
            else:
                print(
                    f"WARNING: Regenerated narrative still has unverified numbers: {unverified2}. "
                    "Proceeding with caution.",
                    file=sys.stderr,
                )
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: Regeneration failed ({exc}). Using original narrative.", file=sys.stderr)
    else:
        print("      Narrative validated — all numbers traceable to source data.")

    # ── Step 7: Build PDF ─────────────────────────────────────────────────────
    print(f"[7/7] Building PDF -> {output_pdf} ...")
    from src.report import build_pdf
    final_path = build_pdf(metrics, anomalies, narrative, chart_paths, output_pdf)
    print(f"\nDone! WBR saved to: {final_path}\n")


if __name__ == "__main__":
    main()
