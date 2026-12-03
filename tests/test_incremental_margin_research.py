from dataclasses import replace
from datetime import date
import unittest

from swingbot.incremental_margin_research import (
    AnnualComparison, SignalOutcome, compare_margin_overlay,
    incremental_margin_pct,
)
from swingbot.literature_event_study import net_open_to_open_return

# USD millions, FY2024 as originally reported in the companies' 10-Ks.
APPLE = AnnualComparison(date(2024, 11, 1), date(2024, 9, 28), date(2023, 9, 30),
                         391035, 383285, 123216, 114301)
MICROSOFT = AnnualComparison(date(2024, 7, 30), date(2024, 6, 30), date(2023, 6, 30),
                             245122, 211915, 109433, 88523)


class IncrementalMarginTests(unittest.TestCase):
    def test_published_accounts(self):
        day = date(2024, 11, 4)
        self.assertAlmostEqual(incremental_margin_pct([APPLE], day), 115.0322580645)
        self.assertAlmostEqual(incremental_margin_pct([MICROSOFT], day), 62.9686511895)

    def test_filing_day_lookahead_and_restated_value(self):
        self.assertIsNone(incremental_margin_pct([APPLE], APPLE.public_on))
        revised = replace(APPLE, public_on=date(2024, 11, 5), revenue=500000)
        self.assertEqual(incremental_margin_pct([revised, APPLE], date(2024, 12, 1)),
                         incremental_margin_pct([APPLE], date(2024, 12, 1)))

    def test_thin_growth_stale_report_and_decline_are_unclassified(self):
        day = date(2024, 11, 4)
        for revenue in (APPLE.prior_revenue, APPLE.prior_revenue + 1, 200000):
            self.assertIsNone(incremental_margin_pct([replace(APPLE, revenue=revenue)], day))
        self.assertIsNone(incremental_margin_pct([APPLE], date(2026, 12, 1)))

    def test_matched_comparison_and_missing_exits(self):
        day = date(2024, 11, 4)
        bad = replace(APPLE, operating_income=APPLE.prior_operating_income - 10)
        fact = {"POS": [APPLE], "NEG": [bad], "NO_EXIT": [APPLE]}
        a = net_open_to_open_return(100, 103)
        b = net_open_to_open_return(100, 99)
        r = compare_margin_overlay([
            SignalOutcome("POS", day, a), SignalOutcome("NEG", day, b),
            SignalOutcome("NO_EXIT", day, None), SignalOutcome("NO_FACT", day, 9),
        ], fact)
        self.assertEqual(r["all_price_signals"]["events"], 4)
        self.assertEqual(r["coverage_matched_baseline"]["events"], 3)
        self.assertEqual(r["coverage_matched_baseline"]["mean_net_event_return_pct"], (a+b)/2)
        self.assertEqual(r["positive_margin"]["mean_net_event_return_pct"], a)
        self.assertEqual(r["nonpositive_margin"]["mean_net_event_return_pct"], b)
        self.assertEqual(r["positive_margin"]["missing_exits"], 1)
        self.assertEqual(r["unclassified"]["events"], 1)

    def test_duplicate_signal_rejected(self):
        event = SignalOutcome("A", date(2024, 11, 4), 1)
        with self.assertRaises(ValueError):
            compare_margin_overlay([event, event], {})
