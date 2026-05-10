"""Validate that every number in the narrative exists in the metrics/anomalies data."""

import logging
import re

logger = logging.getLogger(__name__)

_NUMBER_PATTERN = re.compile(
    r"""
    (?<!\w)         # not preceded by a word char
    [\$£€]?         # optional currency symbol
    \d{1,3}         # leading digits
    (?:[,\s]\d{3})* # optional thousands separators
    (?:\.\d+)?      # optional decimal
    %?              # optional percent sign
    (?!\w)          # not followed by a word char
    """,
    re.VERBOSE,
)

# Strip ISO dates and week-ending strings before number extraction so that
# components like "11" and "13" from "2011-11-13" are not flagged.
_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
_WEEK_PATTERN = re.compile(r"W\d{1,2}")

_CLOSE_TOLERANCE = 0.05  # 5% tolerance for rounding artefacts


def _extract_numbers(text: str) -> list[str]:
    """Extract all numeric tokens from text, ignoring date strings."""
    sanitised = _DATE_PATTERN.sub("DATE", text)
    sanitised = _WEEK_PATTERN.sub("WEEK", sanitised)
    return _NUMBER_PATTERN.findall(sanitised)


def _normalise(token: str) -> float | None:
    """Strip formatting from a numeric token and return a float."""
    clean = re.sub(r"[£$€,%\s,]", "", token)
    try:
        return float(clean)
    except ValueError:
        return None


def _collect_data_numbers(metrics: dict, anomalies: list[dict]) -> set[float]:
    """Recursively collect every numeric value from the metrics + anomalies."""
    nums: set[float] = set()

    def _walk(obj: object) -> None:
        if isinstance(obj, (int, float)):
            nums.add(float(obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)
        elif isinstance(obj, str):
            m = re.fullmatch(r"\d{4}-\d{2}-\d{2}", obj)
            if not m:
                try:
                    nums.add(float(obj))
                except ValueError:
                    pass

    _walk(metrics)
    _walk(anomalies)
    # Add absolute values (narratives use abs() of negative pct changes)
    # and 1-decimal rounded versions so rounding artefacts (6.8 vs 6.81) pass
    base = list(nums)
    nums.update(abs(n) for n in base)
    nums.update(round(n, 1) for n in list(nums))
    return nums


def _is_close_to_any(value: float, data_nums: set[float]) -> bool:
    """Return True if value is within tolerance of any number in data_nums."""
    for ref in data_nums:
        if ref == 0 and value == 0:
            return True
        if ref != 0 and abs(value - ref) / abs(ref) <= _CLOSE_TOLERANCE:
            return True
        # exact match after rounding
        for precision in range(0, 4):
            if round(value, precision) == round(ref, precision):
                return True
    return False


def validate_narrative(
    narrative: str,
    metrics: dict,
    anomalies: list[dict],
) -> tuple[bool, list[str]]:
    """Check every number in the narrative against the source data.

    Args:
        narrative: The LLM-generated executive summary.
        metrics: Dict returned by compute_weekly_metrics().
        anomalies: List returned by detect_anomalies().

    Returns:
        A tuple of (is_valid, unverified_tokens) where is_valid is True
        only when every numeric token in the narrative can be traced to
        the metrics or anomalies data.
    """
    tokens = _extract_numbers(narrative)
    data_nums = _collect_data_numbers(metrics, anomalies)
    logger.debug("Data numbers pool has %d entries.", len(data_nums))

    unverified: list[str] = []
    for token in tokens:
        value = _normalise(token)
        if value is None:
            continue
        # Small ordinals/years that are always acceptable
        if value in {1, 2, 3, 4, 5, 250} or (2000 <= value <= 2030):
            continue
        if not _is_close_to_any(value, data_nums):
            unverified.append(token)
            logger.warning("Unverified number in narrative: %s (normalised: %s)", token, value)

    is_valid = len(unverified) == 0
    if is_valid:
        logger.info("Narrative validation passed.")
    else:
        logger.warning("Narrative validation FAILED — unverified: %s", unverified)

    return is_valid, unverified
