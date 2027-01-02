"""Hand-scored examples protect against flattering but incorrect benchmark scores."""

import unittest
from dataclasses import replace

from optimus_grid.core import (
    AttentionRegion, AttentionSignal, Config, Decision, EventTruth,
    Observation, WorldFrame, validate_grid,
)
from optimus_grid.experiment import score_decisions


class MetricTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(width=3, height=2, frames=4, dt_ms=50, noise=0)
        self.grid = validate_grid([[0.1] * 3 for _ in range(2)])
        self.a = EventTruth("a", "First object", ((1, 0),))
        self.b = EventTruth("b", "Second object", ((2, 1),))

    def frame(self, index, events=()):
        return WorldFrame(Observation(index, index * self.config.dt_ms, self.grid), tuple(events))

    def decision(self, detections=(), escalated=False, sampled=(), processing_ms=0.1, modeled_cost_ms=0):
        return Decision(sampled=tuple(sampled), surprises=(), detections=tuple(detections),
                        predicted=self.grid, escalated=escalated, reasons=("test",) if escalated else (),
                        processing_ms=processing_ms, modeled_cost_ms=modeled_cost_ms,
                        max_sample_age_frames=0)

    def test_event_recall_is_separate_from_fresh_event_frame_recall(self):
        frames = [self.frame(0), self.frame(1, (self.a,)), self.frame(2, (self.a, self.b)),
                  self.frame(3, (self.a, self.b))]
        decisions = [self.decision(escalated=True), self.decision(),
                     self.decision(((1, 0), (0, 0)), escalated=True),
                     self.decision(((2, 1),), escalated=True)]
        summary, events = score_decisions(self.config, frames, decisions, "static")
        self.assertEqual(summary["event_count"], 2)
        self.assertEqual(summary["detected_events"], 2)
        self.assertEqual(summary["missed_events"], 0)
        self.assertEqual(summary["event_recall"], 1)
        self.assertEqual(summary["event_frame_count"], 5)
        self.assertEqual(summary["detected_event_frames"], 2)
        self.assertAlmostEqual(summary["event_frame_recall"], 2 / 5)
        self.assertEqual(summary["first_detection_median_ms"], 50)
        self.assertEqual(summary["first_detection_p95_ms"], 50)
        self.assertEqual(summary["unnecessary_escalations"], 1)
        self.assertEqual(summary["false_positive_frames"], 1)
        self.assertAlmostEqual(summary["pixel_precision"], 2 / 3)
        rows = {event["id"]: event for event in events}
        self.assertEqual(rows["a"]["first_detection_frame"], 2)
        self.assertEqual(rows["a"]["active_frames"], 3)
        self.assertEqual(rows["b"]["first_detection_frame"], 3)
        self.assertEqual(rows["b"]["active_frames"], 2)

    def test_escalation_is_not_itself_a_detection(self):
        frames = [self.frame(index, (self.a,) if index else ()) for index in range(4)]
        decisions = [self.decision(escalated=True) for _ in frames]
        summary, events = score_decisions(self.config, frames, decisions, "full")
        self.assertEqual(summary["escalations"], 4)
        self.assertEqual(summary["detected_events"], 0)
        self.assertEqual(summary["missed_events"], 1)
        self.assertEqual(summary["event_recall"], 0)
        self.assertIsNone(summary["first_detection_median_ms"])
        self.assertFalse(events[0]["detected"])
        self.assertIsNone(events[0]["first_detection_frame"])
        self.assertIsNone(events[0]["delay_ms"])

    def test_a_detection_after_the_event_disappears_does_not_get_credit(self):
        frames = [self.frame(0), self.frame(1, (self.a,)), self.frame(2), self.frame(3)]
        decisions = [self.decision(), self.decision(), self.decision(),
                     self.decision(((1, 0),), escalated=True)]
        summary, _ = score_decisions(self.config, frames, decisions, "static")
        self.assertEqual(summary["detected_events"], 0)
        self.assertEqual(summary["false_positive_frames"], 1)

    def test_stale_coordinates_do_not_detect_a_moving_event(self):
        moved = EventTruth("a", "First object", ((2, 0),))
        frames = [self.frame(0), self.frame(1, (self.a,)), self.frame(2, (moved,)), self.frame(3)]
        decisions = [self.decision(), self.decision(),
                     self.decision(((1, 0),), escalated=True), self.decision()]
        summary, _ = score_decisions(self.config, frames, decisions, "static")
        self.assertEqual(summary["detected_events"], 0)
        self.assertEqual(summary["false_positive_frames"], 1)

    def test_no_events_produces_null_recall_not_perfect_recall(self):
        frames = [self.frame(index) for index in range(4)]
        summary, events = score_decisions(self.config, frames, [self.decision()] * 4, "static")
        self.assertEqual(events, [])
        self.assertEqual(summary["event_count"], 0)
        self.assertIsNone(summary["event_recall"])
        self.assertIsNone(summary["event_frame_recall"])
        self.assertIsNone(summary["pixel_precision"])

    def test_zero_cost_baseline_has_no_fabricated_saving_percentage(self):
        frames = [self.frame(index) for index in range(4)]
        config = replace(self.config, heavy_cost_ms=0, comparison_cost_us=0)
        summary, _ = score_decisions(config, frames, [self.decision()] * 4, "static")
        self.assertIsNone(summary["modeled_saving_fraction"])

    def test_processing_percentiles_are_nearest_rank_measured_values(self):
        frames = [self.frame(index) for index in range(4)]
        decisions = [self.decision(processing_ms=value) for value in (0.1, 0.2, 0.3, 8.0)]
        summary, _ = score_decisions(self.config, frames, decisions, "static")
        self.assertEqual(summary["processing_p95_ms"], 8.0)
        self.assertEqual(summary["processing_p99_ms"], 8.0)

    def test_scoped_analysis_counts_actual_roi_cells_without_double_counting_the_gate(self):
        frames = [self.frame(index) for index in range(4)]
        all_cells = tuple((x, y) for y in range(2) for x in range(3))
        decisions = [
            replace(self.decision(escalated=True), analysis_cell_count=6, analysis_scope="full"),
            replace(self.decision(escalated=True, sampled=all_cells), analysis_cell_count=2, analysis_scope="regions"),
            replace(self.decision(sampled=all_cells), analysis_cell_count=0, analysis_scope="none"),
            replace(self.decision(escalated=True, sampled=all_cells), analysis_cell_count=1, analysis_scope="regions"),
        ]
        summary, _ = score_decisions(self.config, frames, decisions, "sentinel")
        self.assertAlmostEqual(summary["analysis_cell_fraction"], 9 / 24)
        self.assertAlmostEqual(summary["sample_fraction"], 18 / 24)
        self.assertEqual(summary["observed_cell_fraction"], 1)
        self.assertEqual(summary["escalation_rate"], 3 / 4)

    def test_attention_can_locate_an_event_without_claiming_the_analyzer_detected_it(self):
        frames = [self.frame(0), self.frame(1, (self.a,)), self.frame(2, (self.a,)), self.frame(3)]
        signal = AttentionSignal("urgent", True, (AttentionRegion(1, 0, 1, 1, 0.8, 1),), 0.01, "strong_change")
        decisions = [self.decision(escalated=True),
                     replace(self.decision(escalated=True), attention=signal,
                             analysis_cell_count=1, analysis_scope="regions"),
                     self.decision(), self.decision()]
        summary, events = score_decisions(self.config, frames, decisions, "sentinel")
        self.assertEqual(summary["attended_events"], 1)
        self.assertEqual(summary["attention_event_recall"], 1)
        self.assertEqual(summary["first_attention_median_ms"], 0)
        self.assertEqual(summary["event_recall"], 0)
        self.assertEqual(summary["detected_events"], 0)
        self.assertIsNone(summary["first_detection_median_ms"])
        self.assertTrue(events[0]["attended"])
        self.assertEqual(events[0]["first_attention_frame"], 1)
        self.assertEqual(events[0]["attended_frames"], 1)
        self.assertFalse(events[0]["detected"])


if __name__ == "__main__":
    unittest.main()
