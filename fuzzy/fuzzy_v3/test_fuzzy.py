"""Unit tests for Fuzzy V3 controller. Run: python -m fuzzy.fuzzy_v3.test_fuzzy"""

from __future__ import annotations

import math
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

if "traci" not in sys.modules:
    try:
        import traci  # noqa: F401
    except ImportError:
        sys.modules["traci"] = types.ModuleType("traci")

from control.fuzzy_phase_controller import (
    ApproachLaneSegment,
    PeriodicFuzzyPhaseController,
)
from fuzzy.fuzzy_v2.fuzzy_controller import _mamdani as v2_mamdani, fuzzy_green_time as v2_green_time
from fuzzy.fuzzy_v3.fuzzy_controller import (
    DECISION_INTERVAL_SECONDS,
    MAX_GREEN,
    MIN_GREEN,
    fuzzy_green_time,
)


class TestFuzzyV3(unittest.TestCase):
    def test_inherits_v2_mapping_at_phase_start(self):
        self.assertEqual(DECISION_INTERVAL_SECONDS, 5.0)
        for own in (0, 5, 12, 28, 60, 120):
            for other in (0, 5, 12, 28, 60, 120):
                val = fuzzy_green_time(own, other, elapsed_green=0.0)
                self.assertAlmostEqual(val, v2_green_time(own, other), places=9)
                self.assertGreaterEqual(val, MIN_GREEN)
                self.assertLessEqual(val, MAX_GREEN)

    def test_active_green_skips_activity_scaling_cutoff(self):
        # During active green (elapsed_green > 0), small halting counts (e.g. 3 cars)
        # should not be compressed by ACTIVITY_QUEUE=12 while a platoon is moving.
        at_start = fuzzy_green_time(3, 5, elapsed_green=0.0)
        during_green = fuzzy_green_time(3, 5, elapsed_green=5.0)
        self.assertGreater(during_green, at_start)
        self.assertAlmostEqual(during_green, v2_mamdani(3, 5), places=6)

    def test_empty_own_queue_returns_min_green(self):
        self.assertEqual(fuzzy_green_time(0, 0, elapsed_green=10.0), MIN_GREEN)
        self.assertEqual(fuzzy_green_time(0, 50, elapsed_green=15.0), MIN_GREEN)

    def test_invalid_elapsed_green_raises(self):
        for bad in (-1.0, math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError):
                fuzzy_green_time(10, 10, elapsed_green=bad)


class TestPeriodicFuzzyPhaseController(unittest.TestCase):
    def _make_controller(self, mock_traci: MagicMock) -> PeriodicFuzzyPhaseController:
        mock_traci.trafficlight.getAllProgramLogics.return_value = [
            SimpleNamespace(
                phases=[
                    SimpleNamespace(state="GGrr"),
                    SimpleNamespace(state="yyrr"),
                    SimpleNamespace(state="rrGG"),
                    SimpleNamespace(state="rryy"),
                ]
            )
        ]
        mock_traci.trafficlight.getControlledLinks.return_value = [
            [("ns_0",)], [("ns_1",)], [("ew_0",)], [("ew_1",)]
        ]
        mock_traci.lane.getIDList.return_value = ["ns_0", "ns_1", "ew_0", "ew_1"]
        mock_traci.lane.getLength.return_value = 100.0
        mock_traci.lane.getLinks.return_value = []

        with patch.object(
            PeriodicFuzzyPhaseController,
            "_discover_main_group_segments",
            return_value=[
                (0, (ApproachLaneSegment("ns_0", 80.0, 0.0),)),
                (2, (ApproachLaneSegment("ew_0", 80.0, 0.0),)),
            ],
        ):
            return PeriodicFuzzyPhaseController(
                "A0", sensor_length_meters=80.0, decision_interval_seconds=5.0, verbose=False
            )

    def test_periodic_shrinking_and_min_green_cut(self):
        with patch("control.fuzzy_phase_controller.traci") as mock_traci:
            ctrl = self._make_controller(mock_traci)
            # Queue sequence at t = 0, 5, 10, 15: own drains to 0, other builds
            states = {
                0.0: (0, 30, 5),
                5.0: (0, 12, 18),
                10.0: (0, 0, 25),
                15.0: (1, 0, 25),
            }

            def get_phase(_tls):
                return states[mock_traci.simulation.getTime.return_value][0]

            def get_halting(lane_id):
                _, own_q, other_q = states[mock_traci.simulation.getTime.return_value]
                return own_q if lane_id == "ns_0" else other_q

            mock_traci.trafficlight.getPhase.side_effect = get_phase
            mock_traci.lane.getLastStepHaltingNumber.side_effect = get_halting

            # t = 0s: enter phase 0 -> initial target green > 10s
            mock_traci.simulation.getTime.return_value = 0.0
            ctrl.apply_current_phase()
            t0_dur = mock_traci.trafficlight.setPhaseDuration.call_args[0][1]
            self.assertGreater(t0_dur, 40.0)

            # t = 5s: re-evaluate -> remaining = max(0, target_green - 5)
            mock_traci.simulation.getTime.return_value = 5.0
            ctrl.apply_current_phase()
            t5_rem = mock_traci.trafficlight.setPhaseDuration.call_args[0][1]
            expected_t5 = max(0.0, fuzzy_green_time(12, 18, elapsed_green=5.0) - 5.0)
            self.assertAlmostEqual(t5_rem, expected_t5, places=6)

            # t = 10s: own_queue == 0 -> target_green == 10.0 -> remaining == 0.0 (end phase)
            mock_traci.simulation.getTime.return_value = 10.0
            ctrl.apply_current_phase()
            t10_rem = mock_traci.trafficlight.setPhaseDuration.call_args[0][1]
            self.assertEqual(t10_rem, 0.0)

            # t = 15s: transitioned to yellow (phase 1) -> records duration 15.0s
            mock_traci.simulation.getTime.return_value = 15.0
            ctrl.apply_current_phase()
            self.assertEqual(ctrl.phase_durations, [15.0])
            self.assertEqual(ctrl.mean_green_duration(), 15.0)

    def test_finalize_phase_durations_records_active_phase(self):
        with patch("control.fuzzy_phase_controller.traci") as mock_traci:
            ctrl = self._make_controller(mock_traci)
            mock_traci.trafficlight.getPhase.return_value = 0
            mock_traci.lane.getLastStepHaltingNumber.return_value = 20
            mock_traci.simulation.getTime.return_value = 100.0
            ctrl.apply_current_phase()

            ctrl.finalize_phase_durations(end_time=122.5)
            self.assertEqual(ctrl.phase_durations, [22.5])
            self.assertEqual(ctrl.mean_green_duration(), 22.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
