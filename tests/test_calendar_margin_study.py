from datetime import date, timedelta
import unittest

from swingbot.calendar_margin_study import candidate_events, compare_calendar_events
from swingbot.incremental_margin_research import AnnualComparison, incremental_margin_pct
from swingbot.literature_event_study import net_open_to_open_return
from test_literature_event_study import bars_with_one_earnings_style_gap

GAP = "GAP_VOLUME_PROXY"


class CalendarMarginTests(unittest.TestCase):
    def setUp(self):
        self.bars = bars_with_one_earnings_style_gap()
        self.days = tuple(b.day for b in self.bars)

    def candidates(self, bars, as_of=None, terminal=None):
        return [r for r in candidate_events(
            "WBA-like", bars, self.days, as_of=as_of or self.days[-1],
            first_unlisted_day=terminal,
        ) if r.pattern == GAP]

    def test_exact_fills_for_both_mature_horizons(self):
        result = self.candidates(self.bars)
        self.assertEqual([x.horizon for x in result], [5, 20])
        for r in result:
            self.assertEqual(r.entry_day, self.days[301])
            self.assertEqual(r.exit_day, self.days[301 + r.horizon])
            self.assertEqual(r.status, "OBSERVED")
            self.assertEqual(r.net_return_pct, net_open_to_open_return(
                self.bars[301].open, self.bars[301 + r.horizon].open))

    def test_missing_exit_does_not_skip_to_later_bar(self):
        a, b = self.candidates(self.bars[:306] + self.bars[307:])
        self.assertEqual((a.status, a.net_return_pct), ("MISSING_EXIT", None))
        self.assertEqual(a.exit_day, self.days[306])
        self.assertEqual(b.status, "OBSERVED")

    def test_missing_entry_is_not_delayed(self):
        result = self.candidates(self.bars[:301] + self.bars[302:])
        self.assertEqual([r.status for r in result], ["MISSING_ENTRY"] * 2)

    def test_terminal_series_does_not_drop_the_candidate(self):
        a, b = self.candidates(self.bars[:310], terminal=self.days[310])
        self.assertEqual(a.status, "OBSERVED")
        self.assertEqual((b.status, b.net_return_pct), ("TERMINAL_OUTCOME_NOT_VALUED", None))
        study = compare_calendar_events([a, b], {}, pattern=GAP, horizon=20)
        self.assertEqual(study["cohorts"]["all_price_signals"]["events"], 1)
        self.assertEqual(study["outcome_status_counts"], {"TERMINAL_OUTCOME_NOT_VALUED": 1})
        self.assertIsNone(study["cohorts"]["all_price_signals"]["mean_net_event_return_pct"])

    def test_delisted_immediately_after_signal(self):
        r = self.candidates(self.bars[:301], terminal=self.days[301])
        self.assertEqual([e.status for e in r], ["UNLISTED_BEFORE_ENTRY"] * 2)

    def test_five_session_candidate_not_censored_by_twenty_session_horizon(self):
        r = self.candidates(self.bars, as_of=self.days[307])
        self.assertEqual([x.horizon for x in r], [5])

    def test_historical_gap_in_warmup_is_not_stitched_together(self):
        self.assertEqual(self.candidates(self.bars[:250] + self.bars[251:]), [])

    def test_walgreens_original_report_negative_margin(self):
        # SEC accession 0001618921-24-000084. USD millions; not market returns.
        filing = AnnualComparison(date(2024, 10, 15), date(2024, 8, 31),
                                  date(2023, 8, 31), 147658, 139081, -14076, -6882)
        self.assertIsNone(incremental_margin_pct([filing], date(2024, 10, 15)))
        self.assertAlmostEqual(incremental_margin_pct([filing], date(2024, 10, 16)),
                               -83.8754809374)
