"""Unit tests for near-real-time rolling date windows, state tracking, and watch loop."""
import os
import sys
import tempfile
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.realtime import (
    compute_rolling_windows,
    load_seen_scenes,
    record_processed_pair,
    run_watch_loop,
)


def main():
    wins = compute_rolling_windows(
        reference_date=date(2026, 12, 17),
        baseline_days=14,
        gap_days=2,
        recent_days=5,
    )
    assert wins["AFTER_TO"] == "2026-12-17"
    assert wins["AFTER_FROM"] == "2026-12-13"
    assert wins["BEFORE_TO"] == "2026-12-10"
    assert wins["BEFORE_FROM"] == "2026-11-27"
    assert wins["BEFORE_TO"] < wins["AFTER_FROM"]

    with tempfile.TemporaryDirectory() as tmp:
        state_file = os.path.join(tmp, "watch_state.json")
        s0 = load_seen_scenes(state_file)
        assert s0["processed_pairs"] == []
        record_processed_pair(state_file, "flood:region-a:2026-11-27:2026-12-13", {"ok": True})
        s1 = load_seen_scenes(state_file)
        assert "flood:region-a:2026-11-27:2026-12-13" in s1["processed_pairs"]

        cycles = run_watch_loop(lambda idx: f"cycle-{idx}", interval_seconds=0, max_cycles=3)
        assert cycles == ["cycle-1", "cycle-2", "cycle-3"]

    print("REALTIME MODULE TESTS PASSED")


if __name__ == "__main__":
    main()
