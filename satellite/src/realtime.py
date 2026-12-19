"""Near-real-time (NRT) rolling date windows, scene state tracking, and watch mode."""
import json
import os
import time
from datetime import date, timedelta


def compute_rolling_windows(
    reference_date: date | None = None,
    baseline_days: int = 21,
    gap_days: int = 2,
    recent_days: int = 7,
) -> dict:
    """
    Compute non-overlapping pre-event (baseline) and post-event (recent) date windows
    ending at reference_date (default: today).

    Example with reference_date=2026-12-17, baseline_days=21, gap_days=2, recent_days=7:
      after_to   = 2026-12-17
      after_from = 2026-12-10  (7-day window inclusive)
      before_to  = 2026-12-07  (after_from - gap_days - 1)
      before_from= 2026-11-16  (21-day window inclusive)
    """
    if baseline_days < 1 or recent_days < 1 or gap_days < 0:
        raise ValueError("baseline_days and recent_days must be >= 1, and gap_days >= 0.")

    end_day = reference_date or date.today()
    after_to = end_day
    after_from = after_to - timedelta(days=recent_days - 1)
    before_to = after_from - timedelta(days=gap_days + 1)
    before_from = before_to - timedelta(days=baseline_days - 1)

    if before_from > before_to or after_from > after_to or before_to >= after_from:
        raise ValueError("Computed rolling windows are invalid or overlapping.")

    return {
        "BEFORE_FROM": before_from.isoformat(),
        "BEFORE_TO": before_to.isoformat(),
        "AFTER_FROM": after_from.isoformat(),
        "AFTER_TO": after_to.isoformat(),
    }


def load_seen_scenes(state_path: str) -> dict:
    """Load persisted scene state so repeated watch polls skip already-processed pairs."""
    if not os.path.isfile(state_path):
        return {"processed_pairs": [], "last_poll_at": None}
    with open(state_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return {"processed_pairs": [], "last_poll_at": None}
    data.setdefault("processed_pairs", [])
    return data


def record_processed_pair(state_path: str, pair_key: str, summary: dict | None = None) -> dict:
    """Persist a newly processed scene/window signature to state_path."""
    state = load_seen_scenes(state_path)
    if pair_key not in state["processed_pairs"]:
        state["processed_pairs"].append(pair_key)
    state["last_pair_key"] = pair_key
    if summary is not None:
        state["last_summary"] = summary
    os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    return state


def run_watch_loop(
    step_fn,
    interval_seconds: int = 900,
    max_cycles: int | None = None,
    sleep_fn=time.sleep,
) -> list:
    """
    Repeatedly execute step_fn(cycle_index) on an interval for near-real-time monitoring.
    Stops cleanly after max_cycles when specified (useful for tests and bounded jobs).
    """
    if interval_seconds < 0:
        raise ValueError("interval_seconds must be non-negative.")
    results = []
    cycle = 0
    while True:
        cycle += 1
        outcome = step_fn(cycle)
        results.append(outcome)
        if max_cycles is not None and cycle >= max_cycles:
            break
        if interval_seconds > 0:
            sleep_fn(interval_seconds)
    return results
