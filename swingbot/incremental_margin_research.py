"""Offline-only single-pattern, single-horizon incremental-margin research.

Input rows must be comparable annual facts from one original public report.
This module does not fetch prices, emit signals, select securities or trade.
"""
from dataclasses import dataclass
from datetime import date
from math import isfinite
from statistics import mean

MIN_REVENUE_GROWTH = .01
MAX_REPORT_AGE_DAYS = 610


@dataclass(frozen=True)
class AnnualComparison:
    public_on: date
    period_end: date
    prior_period_end: date
    revenue: float
    prior_revenue: float
    operating_income: float
    prior_operating_income: float

    def __post_init__(self):
        if not (self.public_on >= self.period_end and
                350 <= (self.period_end - self.prior_period_end).days <= 380):
            raise ValueError("Expected comparable annual reporting periods")
        if not all(isfinite(x) for x in (self.revenue, self.prior_revenue,
                                       self.operating_income, self.prior_operating_income)):
            raise ValueError("Nonfinite annual fact")


def incremental_margin_pct(filings, signal_day: date) -> float | None:
    # Date-only release data is never assumed to be available on the release
    # day. Of the eligible reports pick the earliest version of the latest FY.
    eligible = [r for r in filings if r.public_on < signal_day]
    if not eligible:
        return None
    r = min(eligible, key=lambda x: (-x.period_end.toordinal(), x.public_on))
    if (signal_day - r.period_end).days > MAX_REPORT_AGE_DAYS:
        return None
    delta = r.revenue - r.prior_revenue
    if r.prior_revenue <= 0 or delta / r.prior_revenue < MIN_REVENUE_GROWTH:
        return None
    return 100 * (r.operating_income - r.prior_operating_income) / delta


@dataclass(frozen=True)
class SignalOutcome:
    symbol: str
    signal_day: date
    net_return_pct: float | None


def compare_margin_overlay(events, filings_by_symbol) -> dict:
    """Compare exact baseline events and record missing facts/exits separately."""
    cohorts = {k: [] for k in (
        "all_price_signals", "coverage_matched_baseline",
        "positive_margin", "nonpositive_margin", "unclassified")}
    seen = set()
    for e in events:
        key = (e.symbol, e.signal_day)
        if key in seen:
            raise ValueError("Duplicate event in the same pattern and horizon")
        seen.add(key)
        if e.net_return_pct is not None and not isfinite(e.net_return_pct):
            raise ValueError("Nonfinite return")
        margin = incremental_margin_pct(filings_by_symbol.get(e.symbol, ()), e.signal_day)
        cohorts["all_price_signals"].append(e.net_return_pct)
        if margin is None:
            cohorts["unclassified"].append(e.net_return_pct)
        else:
            cohorts["coverage_matched_baseline"].append(e.net_return_pct)
            key = "positive_margin" if margin > 0 else "nonpositive_margin"
            cohorts[key].append(e.net_return_pct)

    def summary(values):
        known = [r for r in values if r is not None]
        return {
            "events": len(values),
            "missing_exits": len(values) - len(known),
            "mean_net_event_return_pct": mean(known) if known else None,
        }
    return {name: summary(values) for name, values in cohorts.items()}
