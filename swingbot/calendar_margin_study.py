"""In-memory adapter for privately joining price events and annual filings.

Call only with a verified common market calendar and provenance-checked,
split-adjusted bars. No networking, logging, export, or order code.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import date
from math import isfinite

from .equity_screen import DailyBar
from .incremental_margin_research import SignalOutcome, compare_margin_overlay
from .literature_event_study import (
    COOLDOWN, HORIZONS, LOOKBACK, PATTERNS, net_open_to_open_return, pattern_flags,
)


@dataclass(frozen=True)
class CalendarEvent:
    security_id: str
    pattern: str
    horizon: int
    signal_day: date
    entry_day: date
    exit_day: date
    status: str
    net_return_pct: float | None = None


def candidate_events(
    security_id: str, bars, sessions, *, as_of: date,
    first_unlisted_day: date | None = None,
) -> tuple[CalendarEvent, ...]:
    """Record all mature candidates, even when either intended fill is unknown.

    Sessions must describe one market, not one stock's available prices.
    Trim both inputs to the desired common coverage before calling.
    Only completed sessions strictly before as_of are considered.
    first_unlisted_day is an independently verified listing boundary, not
    the last date in an incomplete price series. No terminal price is assumed.
    """
    cal = tuple(s for s in sessions if s < as_of)
    if not security_id or not cal or any(a >= b for a, b in zip(cal, cal[1:])):
        raise ValueError("An ordered common calendar and security ID are required")
    session_ix = {d: i for i, d in enumerate(cal)}
    rows = tuple(b for b in bars if b.day < as_of)
    date_to_open = {}
    last_index = -1
    run_length = 0
    valid_signals = []
    for i, row in enumerate(rows):
        if not isinstance(row, DailyBar) or row.day not in session_ix:
            raise ValueError("Bar is not on the common calendar")
        j = session_ix[row.day]
        values = (row.open, row.high, row.low, row.close, row.volume)
        if (j <= last_index or (first_unlisted_day and row.day >= first_unlisted_day)
                or not all(isfinite(x) and x > 0 for x in values)):
            raise ValueError("Invalid date, listing boundary or historical OHLCV")
        run_length = run_length + 1 if j == last_index + 1 else 1
        last_index = j
        date_to_open[row.day] = row.open
        if run_length > LOOKBACK:
            valid_signals.append((i, j))

    results = []
    last = {key: -COOLDOWN for key in PATTERNS}
    for i, j in valid_signals:
        mature = [h for h in HORIZONS if j + 1 + h < len(cal)]
        if not mature:
            break
        for pattern, applies in pattern_flags(rows, i).items():
            if not applies or j - last[pattern] < COOLDOWN:
                continue
            last[pattern] = j
            entry_day = cal[j + 1]
            for horizon in mature:
                exit_day = cal[j + 1 + horizon]
                value = None
                if first_unlisted_day and first_unlisted_day <= entry_day:
                    status = "UNLISTED_BEFORE_ENTRY"
                elif entry_day not in date_to_open:
                    status = "MISSING_ENTRY"
                elif first_unlisted_day and first_unlisted_day <= exit_day:
                    status = "TERMINAL_OUTCOME_NOT_VALUED"
                elif exit_day not in date_to_open:
                    status = "MISSING_EXIT"
                else:
                    status = "OBSERVED"
                    value = net_open_to_open_return(
                        date_to_open[entry_day], date_to_open[exit_day]
                    )
                results.append(CalendarEvent(
                    security_id, pattern, horizon, cal[j], entry_day,
                    exit_day, status, value
                ))
    return tuple(results)


def compare_calendar_events(events, filings_by_security, *, pattern: str, horizon: int):
    """Select one pattern and horizon and return aggregates, never event rows."""
    if pattern not in PATTERNS or horizon not in HORIZONS:
        raise ValueError("Expected one predeclared pattern and holding horizon")
    selected = tuple(e for e in events if e.pattern == pattern and e.horizon == horizon)
    return {
        "cohorts": compare_margin_overlay(
            (SignalOutcome(e.security_id, e.signal_day, e.net_return_pct) for e in selected),
            filings_by_security,
        ),
        "outcome_status_counts": dict(sorted(Counter(e.status for e in selected).items())),
    }
