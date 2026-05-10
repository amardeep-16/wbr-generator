"""Generate an executive narrative — via OpenAI when available, template otherwise."""

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

_MODEL = "gpt-4o-mini"
_TEMPERATURE = 0.3
_MAX_TOKENS = 500
_PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "narrative_prompt.txt"


def _load_system_prompt() -> str:
    """Read the system prompt from prompts/narrative_prompt.txt."""
    if not _PROMPT_PATH.exists():
        raise FileNotFoundError(f"Narrative prompt not found at {_PROMPT_PATH}")
    return _PROMPT_PATH.read_text(encoding="utf-8").strip()


def _template_narrative(metrics: dict, anomalies: list[dict]) -> str:
    """Build a data-grounded narrative without any API call.

    Args:
        metrics: Dict returned by compute_weekly_metrics().
        anomalies: List returned by detect_anomalies().

    Returns:
        A ~250-word analyst-style narrative string.
    """
    cur = metrics["current_week"]
    wow = metrics["wow_change_pct"]
    yoy = metrics["yoy_change_pct"]
    week = metrics["week_ending"]
    top_products = metrics.get("top_products", [])
    top_countries = metrics.get("top_countries", [])

    def _pct(val: float) -> str:
        sign = "+" if val >= 0 else ""
        return f"{sign}{val:.1f}%"

    def _dir(val: float) -> str:
        return "up" if val >= 0 else "down"

    # Opening: headline revenue
    para1 = (
        f"Revenue for the week ending {week} reached £{cur['revenue']:,.2f}, "
        f"{_dir(wow['revenue'])} {abs(wow['revenue']):.1f}% week-over-week "
        f"and {_dir(yoy['revenue'])} {abs(yoy['revenue']):.1f}% versus the same week last year. "
        f"The business processed {cur['orders']:,} orders at an average order value of "
        f"£{cur['aov']:,.2f}, serving {cur['unique_customers']:,} unique customers."
    )

    # Drivers: top product and country
    driver_parts = []
    if top_products:
        p = top_products[0]
        driver_parts.append(
            f"The top revenue-generating product was '{p['description']}' "
            f"contributing £{p['revenue']:,.2f} to this week's total"
        )
    if len(top_products) > 1:
        p2 = top_products[1]
        driver_parts.append(
            f"followed by '{p2['description']}' at £{p2['revenue']:,.2f}"
        )
    if top_countries:
        c = top_countries[0]
        driver_parts.append(
            f"{c['country']} remained the dominant market with £{c['revenue']:,.2f} in revenue"
        )
        if len(top_countries) > 1:
            c2 = top_countries[1]
            driver_parts.append(
                f"while {c2['country']} contributed £{c2['revenue']:,.2f}"
            )

    para2 = ". ".join(driver_parts) + "." if driver_parts else ""

    # Anomalies
    if anomalies:
        anomaly_lines = []
        for a in anomalies:
            direction = a["direction"]
            anomaly_lines.append(
                f"On {a['date']}, daily revenue {direction}d to £{a['actual']:,.2f} "
                f"against an expected range of £{a['expected_range'][0]:,.0f}–"
                f"£{a['expected_range'][1]:,.0f} (z-score: {a['z_score']:.1f}). "
                f"A plausible hypothesis is that this {'spike reflects a bulk order or promotional event' if direction == 'spike' else 'dip reflects a public holiday or fulfilment gap'}, "
                f"though this remains unconfirmed."
            )
        para3 = " ".join(anomaly_lines)
    else:
        para3 = "No statistically significant anomalies were detected in daily revenue this week, suggesting stable trading patterns throughout the period."

    # Recommendation
    if anomalies:
        rec_date = anomalies[0]["date"]
        rec = (
            f"The team should investigate the order-level detail for {rec_date} "
            f"to confirm whether the revenue {anomalies[0]['direction']} was driven by a single "
            f"large account or a broader demand shift — this will determine whether it should be "
            f"treated as a one-off or factored into next week's forecast."
        )
    elif wow["revenue"] < -5:
        rec = (
            f"Given the {abs(wow['revenue']):.1f}% week-over-week revenue decline, "
            f"the team should examine whether the drop is concentrated in specific SKUs or "
            f"geographies, particularly reviewing order cancellation and return rates for the period."
        )
    else:
        top_c = top_countries[1]["country"] if len(top_countries) > 1 else "secondary markets"
        rec = (
            f"With revenue tracking positively, the team should assess whether the performance in "
            f"{top_c} (£{top_countries[1]['revenue']:,.2f}) can be accelerated through targeted "
            f"outreach or inventory positioning ahead of the coming weeks."
            if len(top_countries) > 1 else
            "The team should review inventory depth for the top-performing products to ensure "
            "supply can sustain current demand momentum into the following week."
        )

    parts = [p for p in [para1, para2, para3, rec] if p]
    return "\n\n".join(parts)


def generate_narrative(metrics: dict, anomalies: list[dict]) -> str:
    """Produce an executive summary — OpenAI if key is set, template otherwise.

    Args:
        metrics: Dict returned by compute_weekly_metrics().
        anomalies: List returned by detect_anomalies().

    Returns:
        The generated narrative string (≈250 words).
    """
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        logger.info("No OPENAI_API_KEY set — using template narrative.")
        return _template_narrative(metrics, anomalies)

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        system_prompt = _load_system_prompt()
        payload = {"metrics": metrics, "anomalies": anomalies}
        user_message = json.dumps(payload, indent=2, default=str)

        logger.info("Calling OpenAI (%s) for narrative generation…", _MODEL)
        response = client.chat.completions.create(
            model=_MODEL,
            temperature=_TEMPERATURE,
            max_tokens=_MAX_TOKENS,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        narrative = response.choices[0].message.content or ""
        logger.info("Narrative received (%d chars).", len(narrative))
        return narrative.strip()
    except Exception as exc:
        logger.warning("OpenAI call failed (%s) — falling back to template.", exc)
        return _template_narrative(metrics, anomalies)


def regenerate_narrative_with_correction(
    metrics: dict,
    anomalies: list[dict],
    previous_narrative: str,
    unverified_numbers: list[str],
) -> str:
    """Re-call OpenAI with a corrective message, or re-run the template.

    Args:
        metrics: Same metrics dict as the first call.
        anomalies: Same anomalies list as the first call.
        previous_narrative: The narrative that failed validation.
        unverified_numbers: Numbers found in the narrative not in the data.

    Returns:
        A corrected narrative string.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        logger.info("No API key — regenerating via template.")
        return _template_narrative(metrics, anomalies)

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        system_prompt = _load_system_prompt()
        payload = {"metrics": metrics, "anomalies": anomalies}
        data_block = json.dumps(payload, indent=2, default=str)
        correction = (
            f"Your previous narrative contained numbers that could not be verified "
            f"against the source data: {unverified_numbers}. "
            f"Please rewrite using ONLY numbers that appear in the JSON below.\n\n{data_block}"
        )
        logger.info("Regenerating narrative with correction for: %s", unverified_numbers)
        response = client.chat.completions.create(
            model=_MODEL,
            temperature=_TEMPERATURE,
            max_tokens=_MAX_TOKENS,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": data_block},
                {"role": "assistant", "content": previous_narrative},
                {"role": "user", "content": correction},
            ],
        )
        narrative = response.choices[0].message.content or ""
        logger.info("Corrected narrative received (%d chars).", len(narrative))
        return narrative.strip()
    except Exception as exc:
        logger.warning("OpenAI correction call failed (%s) — using template.", exc)
        return _template_narrative(metrics, anomalies)
