"""Configuration loading for the AEGIS satellite engine.

Everything except the Copernicus credentials is optional: the study area and
dates can be supplied per run on the command line (or by the backend API), or
left to optional defaults in ``satellite/.env``. No location or date is
hardcoded.
"""
import os
import time
from datetime import date, datetime

from dotenv import dotenv_values, load_dotenv

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# AEGIS_ENV_FILE lets the automated tests use a throw-away config file so they
# can never read or overwrite your real credentials in .env.
ENV_PATH = os.getenv("AEGIS_ENV_FILE") or os.path.join(PROJECT_DIR, ".env")

DATE_KEYS = ("BEFORE_FROM", "BEFORE_TO", "AFTER_FROM", "AFTER_TO")
MAX_WINDOW_SPAN_DAYS = 366


def parse_iso_date(name, value):
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        raise ValueError(f"{name}={value!r} is not a valid YYYY-MM-DD date.") from None


def validate_date_windows(dates, today=None, max_span_days=MAX_WINDOW_SPAN_DAYS):
    """Validate four YYYY-MM-DD windows and return parsed dates.

    Rules: each from <= to, the pre-event window ends strictly before the
    post-event window starts, after_to is not in the future, and each window
    spans at most ``max_span_days`` days.
    """
    missing = [key for key in DATE_KEYS if not dates.get(key)]
    if missing:
        raise ValueError(f"Missing date values: {', '.join(missing)}.")
    parsed = {key: parse_iso_date(key, dates[key]) for key in DATE_KEYS}
    if parsed["BEFORE_FROM"] > parsed["BEFORE_TO"]:
        raise ValueError(
            f"BEFORE_FROM ({parsed['BEFORE_FROM']}) must be on or before BEFORE_TO ({parsed['BEFORE_TO']})."
        )
    if parsed["AFTER_FROM"] > parsed["AFTER_TO"]:
        raise ValueError(
            f"AFTER_FROM ({parsed['AFTER_FROM']}) must be on or before AFTER_TO ({parsed['AFTER_TO']})."
        )
    if parsed["BEFORE_TO"] >= parsed["AFTER_FROM"]:
        raise ValueError(
            "The pre-event window must end before the post-event window starts "
            f"(BEFORE_TO={parsed['BEFORE_TO']}, AFTER_FROM={parsed['AFTER_FROM']})."
        )
    today = today or date.today()
    if parsed["AFTER_TO"] > today:
        raise ValueError(f"AFTER_TO ({parsed['AFTER_TO']}) is in the future (today is {today}).")
    before_span = (parsed["BEFORE_TO"] - parsed["BEFORE_FROM"]).days + 1
    after_span = (parsed["AFTER_TO"] - parsed["AFTER_FROM"]).days + 1
    if before_span > max_span_days:
        raise ValueError(
            f"Pre-event window spans {before_span} days; the maximum is {max_span_days} days."
        )
    if after_span > max_span_days:
        raise ValueError(
            f"Post-event window spans {after_span} days; the maximum is {max_span_days} days."
        )
    return parsed


def load_config(verbose=True):
    """Load satellite/.env if present and return optional date/AOI defaults.

    Returns ``{"dates": dict|None, "bbox": list|None, "file_values": dict}``.
    Dates are validated only when they are present; an incomplete set is an
    error, but none being set is fine because each analysis can supply its own.
    """
    for wrong in (".env.txt", ".env.example.txt", "env", ".env.env"):
        if (
            not os.getenv("AEGIS_ENV_FILE")
            and os.path.exists(os.path.join(PROJECT_DIR, wrong))
            and not os.path.exists(ENV_PATH)
        ):
            raise RuntimeError(
                f"Found '{wrong}' but no '.env'. Rename it to exactly '.env'."
            )

    file_values = {}
    if os.path.exists(ENV_PATH):
        file_values = dotenv_values(ENV_PATH)
        load_dotenv(dotenv_path=ENV_PATH, override=True)
    elif verbose:
        print(f"No .env at {ENV_PATH}; using process environment and per-run parameters.")

    def _value(key):
        value = file_values.get(key)
        if value in (None, ""):
            value = os.getenv(key)
        return value.strip() if isinstance(value, str) else value

    present = [key for key in DATE_KEYS if _value(key)]
    dates = None
    if present:
        raw_dates = {key: _value(key) for key in DATE_KEYS}
        parsed = validate_date_windows(raw_dates)
        dates = {key: parsed[key].isoformat() for key in DATE_KEYS}
        if verbose:
            unused = [key for key in DATE_KEYS if not raw_dates.get(key)]
            if unused:
                raise ValueError(f"Missing date values in {ENV_PATH}: {', '.join(unused)}.")
            print(f"Default pre-event  : {dates['BEFORE_FROM']} to {dates['BEFORE_TO']}")
            print(f"Default post-event : {dates['AFTER_FROM']} to {dates['AFTER_TO']}")

    bbox_text = _value("AOI_BBOX")
    bbox = None
    if bbox_text:
        from src.geospatial.vector_utils import parse_bbox_string

        bbox = parse_bbox_string(bbox_text)

    if verbose and os.path.exists(ENV_PATH):
        modified = time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(ENV_PATH))
        )
        print(f"Using .env : {ENV_PATH} (last saved {modified})")

    return {"dates": dates, "bbox": bbox, "file_values": file_values or {}}
