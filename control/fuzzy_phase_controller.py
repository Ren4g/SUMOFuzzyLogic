"""xài cho luật mờ 2 đầu vào, 2 pha xanh"""
from __future__ import annotations

import heapq
import math
from typing import Callable, NamedTuple, Sequence

import traci


GREEN_STATES = {"g", "G"}
MIN_GREEN_SECONDS = 10.0
MAX_GREEN_SECONDS = 60.0
DEFAULT_SENSOR_LENGTH_METERS = 80.0
HALTING_SPEED_THRESHOLD_MPS = 0.1
# SUMO may split an incoming road into a short lane fragment immediately
# before the junction. Follow those fragments upstream so queue sensing covers
# the usable approach instead of only the last few metres.
SHORT_APPROACH_FRAGMENT_METERS = 50.0


class ApproachLaneSegment(NamedTuple):
    """Geometry of one lane segment relative to the signal stop line."""

    lane_id: str
    length_meters: float
    downstream_offset_meters: float


def count_halting_vehicles(
    lane_segments: Sequence[ApproachLaneSegment],
    zone_length_meters: float | None = None,
    *,
    halting_speed_mps: float = HALTING_SPEED_THRESHOLD_MPS,
    lane_halting_fn: Callable[[str], int] | None = None,
    lane_vehicles_fn: Callable[[str], Sequence[str]] | None = None,
    vehicle_speed_fn: Callable[[str], float] | None = None,
    vehicle_lane_pos_fn: Callable[[str], float] | None = None,
) -> int:
    """Count stopped cars in an approach group, full-length or within L metres of stop line.

    Every vehicle counts as 1 (no PCU weighting). Pass ``zone_length_meters=L``
    for controller sensor reads (default 80 m) or ``None`` for full-approach
    evaluation (``max_direction_queue``).
    """
    if zone_length_meters is not None:
        zone_length_meters = float(zone_length_meters)
        if not math.isfinite(zone_length_meters) or zone_length_meters <= 0:
            raise ValueError("zone_length_meters must be a positive finite number or None.")

    halting_fn = lane_halting_fn or traci.lane.getLastStepHaltingNumber
    vehicles_fn = lane_vehicles_fn or traci.lane.getLastStepVehicleIDs
    speed_fn = vehicle_speed_fn or traci.vehicle.getSpeed
    pos_fn = vehicle_lane_pos_fn or traci.vehicle.getLanePosition

    total = 0
    for segment in lane_segments:
        if zone_length_meters is not None and segment.downstream_offset_meters >= zone_length_meters:
            continue
        if (
            zone_length_meters is None
            or segment.downstream_offset_meters + segment.length_meters <= zone_length_meters
        ):
            total += int(halting_fn(segment.lane_id))
            continue

        # Boundary lane intersects the distance threshold L from the stop line.
        min_lane_pos = segment.length_meters - (
            zone_length_meters - segment.downstream_offset_meters
        )
        for veh_id in vehicles_fn(segment.lane_id):
            if speed_fn(veh_id) < halting_speed_mps and pos_fn(veh_id) >= min_lane_pos:
                total += 1
    return total


class FuzzyPhaseController:
    """Ánh xạ hai pha tín hiệu chính sang các nhóm hàng đợi + thiết lập thời gian đèn xanh."""

    def __init__(
        self,
        tls_id: str,
        *,
        sensor_length_meters: float | None = DEFAULT_SENSOR_LENGTH_METERS,
        verbose: bool = True,
    ):
        try:
            from fuzzy.v1.fuzzy_controller import fuzzy_green_time
        except ImportError as error:
            raise RuntimeError(
                "Fuzzy mode requires scikit-fuzzy. Install dependencies with "
                "`python -m pip install -r requirements.txt`."
            ) from error

        if sensor_length_meters is not None:
            sensor_length_meters = float(sensor_length_meters)
            if not math.isfinite(sensor_length_meters) or sensor_length_meters <= 0:
                raise ValueError("sensor_length_meters must be positive or None.")

        self.tls_id = tls_id
        self.sensor_length_meters = sensor_length_meters
        self.verbose = verbose
        self.fuzzy_green_time = fuzzy_green_time
        logics = traci.trafficlight.getAllProgramLogics(tls_id)
        if not logics:
            raise RuntimeError(f"Traffic light {tls_id!r} has no signal program.")
        self.logic = logics[0]
        self.controlled_links = traci.trafficlight.getControlledLinks(tls_id)
        self.group_segments = self._discover_main_group_segments()
        self.groups = [
            (phase_index, {seg.lane_id for seg in segments})
            for phase_index, segments in self.group_segments
        ]
        self.last_phase = None
        self.active_group_index: int | None = None
        self.phase_start_time: float | None = None
        self.phase_durations: list[float] = []

        if self.verbose:
            sensor_desc = (
                f"cảm biến L={self.sensor_length_meters:.0f} m"
                if self.sensor_length_meters is not None
                else "toàn đoạn dẫn"
            )
            print(
                "Fuzzy điều khiển hai nhóm pha chính: "
                f"pha {self.groups[0][0]} ({len(self.groups[0][1])} làn) và "
                f"pha {self.groups[1][0]} ({len(self.groups[1][1])} làn, {sensor_desc}); "
                "các pha rẽ riêng giữ nguyên thời lượng SUMO."
            )

    def _discover_main_group_segments(self) -> list[tuple[int, tuple[ApproachLaneSegment, ...]]]:
        candidates: list[tuple[int, int, set[str]]] = []
        for phase_index, phase in enumerate(self.logic.phases):
            active_links = [
                index
                for index, state in enumerate(phase.state)
                if state in GREEN_STATES
            ]
            if not active_links:
                continue

            lanes: set[str] = set()
            for link_index in active_links:
                if link_index >= len(self.controlled_links):
                    continue
                for link in self.controlled_links[link_index]:
                    if link:
                        lanes.add(link[0])
            if lanes:
                candidates.append((len(active_links), phase_index, lanes))

        if len(candidates) < 2:
            raise RuntimeError(
                f"Traffic light {self.tls_id!r} needs at least two green phases."
            )

        candidates.sort(key=lambda item: (-item[0], item[1]))
        top_score = candidates[0][0]
        main = [candidate for candidate in candidates if candidate[0] == top_score]
        if len(main) != 2:
            raise RuntimeError(
                f"Cannot identify exactly two dominant green phases for "
                f"{self.tls_id!r}; found {len(main)} candidates."
            )

        predecessors, lane_lengths = self._lane_upstream_graph()
        return [
            (
                phase_index,
                self._build_approach_segments(stopline_lanes, predecessors, lane_lengths),
            )
            for _, phase_index, stopline_lanes in main
        ]

    @staticmethod
    def _lane_upstream_graph() -> tuple[dict[str, set[str]], dict[str, float]]:
        all_lanes = set(traci.lane.getIDList())
        lane_lengths = {lane: float(traci.lane.getLength(lane)) for lane in all_lanes}
        predecessors: dict[str, set[str]] = {lane: set() for lane in all_lanes}
        for lane in all_lanes:
            for link in traci.lane.getLinks(lane, extended=True):
                if not link:
                    continue
                to_lane = link[0]
                via_lane = link[4] if len(link) > 4 else ""
                if via_lane and via_lane in predecessors:
                    if to_lane in predecessors:
                        predecessors[to_lane].add(via_lane)
                    predecessors[via_lane].add(lane)
                elif to_lane in predecessors:
                    predecessors[to_lane].add(lane)
        return predecessors, lane_lengths

    @staticmethod
    def _build_approach_segments(
        stopline_lanes: set[str],
        predecessors: dict[str, set[str]],
        lane_lengths: dict[str, float],
    ) -> tuple[ApproachLaneSegment, ...]:
        """Collect stop-line and upstream lanes with exact downstream offset from stop line."""
        offsets: dict[str, float] = {lane: 0.0 for lane in stopline_lanes}
        heap: list[tuple[float, str]] = [(0.0, lane) for lane in sorted(stopline_lanes)]

        while heap:
            cur_offset, cur_lane = heapq.heappop(heap)
            if cur_offset > offsets.get(cur_lane, math.inf):
                continue
            cur_len = lane_lengths.get(cur_lane, 0.0)
            if cur_len >= SHORT_APPROACH_FRAGMENT_METERS:
                continue
            next_offset = cur_offset + cur_len
            for upstream_lane in predecessors.get(cur_lane, ()):
                if next_offset < offsets.get(upstream_lane, math.inf):
                    offsets[upstream_lane] = next_offset
                    heapq.heappush(heap, (next_offset, upstream_lane))

        segments = [
            ApproachLaneSegment(
                lane_id=lane,
                length_meters=lane_lengths[lane],
                downstream_offset_meters=offset,
            )
            for lane, offset in offsets.items()
        ]
        segments.sort(key=lambda seg: (seg.downstream_offset_meters, seg.lane_id))
        return tuple(segments)

    def queue_for_group(
        self,
        group_index: int,
        *,
        zone_length_meters: float | None = None,
    ) -> int:
        """Count stopped vehicles for group_index using the shared zone counter."""
        _, segments = self.group_segments[group_index]
        return count_halting_vehicles(segments, zone_length_meters=zone_length_meters)

    def finalize_phase_durations(self, end_time: float | None = None) -> list[float]:
        """Record any active main green phase at simulation end."""
        if self.active_group_index is not None and self.phase_start_time is not None:
            now = float(traci.simulation.getTime()) if end_time is None else float(end_time)
            self.phase_durations.append(max(0.0, now - self.phase_start_time))
            self.active_group_index = None
            self.phase_start_time = None
        return self.phase_durations

    def mean_green_duration(self) -> float | None:
        if not self.phase_durations:
            return None
        return sum(self.phase_durations) / len(self.phase_durations)

    def apply_current_phase(self) -> None:
        phase_index = traci.trafficlight.getPhase(self.tls_id)
        if phase_index == self.last_phase:
            return
        now = float(traci.simulation.getTime())
        if self.active_group_index is not None and self.phase_start_time is not None:
            self.phase_durations.append(max(0.0, now - self.phase_start_time))

        self.last_phase = phase_index

        group_index = next(
            (index for index, (main_phase, _) in enumerate(self.groups)
             if main_phase == phase_index),
            None,
        )
        if group_index is None:
            self.active_group_index = None
            self.phase_start_time = None
            return

        self.active_group_index = group_index
        self.phase_start_time = now

        queues = [
            self.queue_for_group(idx, zone_length_meters=self.sensor_length_meters)
            for idx in range(len(self.group_segments))
        ]
        own_queue = queues[group_index]
        other_queue = queues[1 - group_index]
        green_seconds = self.fuzzy_green_time(own_queue, other_queue)
        green_seconds = min(MAX_GREEN_SECONDS, max(MIN_GREEN_SECONDS, green_seconds))
        if not math.isfinite(green_seconds):
            raise RuntimeError("Fuzzy controller returned a non-finite green time.")

        traci.trafficlight.setPhaseDuration(self.tls_id, green_seconds)
        if self.verbose:
            print(
                f"Fuzzy pha {phase_index}: hàng chờ cảm biến nhóm này={own_queue}, "
                f"nhóm kia={other_queue}, xanh={green_seconds:.2f}s"
            )


class PeriodicFuzzyPhaseController(FuzzyPhaseController):
    """Bộ điều khiển pha mờ cập nhật định kỳ mỗi N giây trong pha xanh chính (V3)."""

    def __init__(
        self,
        tls_id: str,
        *,
        sensor_length_meters: float | None = DEFAULT_SENSOR_LENGTH_METERS,
        decision_interval_seconds: float = 5.0,
        policy_fn: Callable[..., float] | None = None,
        verbose: bool = True,
    ):
        interval = float(decision_interval_seconds)
        if not math.isfinite(interval) or interval <= 0:
            raise ValueError("decision_interval_seconds must be a positive finite number.")

        super().__init__(
            tls_id,
            sensor_length_meters=sensor_length_meters,
            verbose=verbose,
        )
        if policy_fn is None:
            from fuzzy.fuzzy_v3.fuzzy_controller import fuzzy_green_time as v3_green_time

            self.policy_fn: Callable[..., float] = v3_green_time
        else:
            self.policy_fn = policy_fn

        self.decision_interval_seconds = interval
        self.next_decision_elapsed: float | None = None

    def _compute_target_green(
        self, own_queue: int, other_queue: int, elapsed_green: float
    ) -> float:
        try:
            green_seconds = self.policy_fn(
                own_queue, other_queue, elapsed_green=elapsed_green
            )
        except TypeError:
            green_seconds = self.policy_fn(own_queue, other_queue)

        green_seconds = float(green_seconds)
        if not math.isfinite(green_seconds):
            raise RuntimeError("Fuzzy V3 controller returned a non-finite green time.")
        return min(MAX_GREEN_SECONDS, max(MIN_GREEN_SECONDS, green_seconds))

    def apply_current_phase(self) -> None:
        now = float(traci.simulation.getTime())
        phase_index = traci.trafficlight.getPhase(self.tls_id)

        if phase_index != self.last_phase:
            if self.active_group_index is not None and self.phase_start_time is not None:
                self.phase_durations.append(now - self.phase_start_time)

            self.last_phase = phase_index
            group_index = next(
                (
                    index
                    for index, (main_phase, _) in enumerate(self.groups)
                    if main_phase == phase_index
                ),
                None,
            )
            if group_index is None:
                self.active_group_index = None
                self.phase_start_time = None
                self.next_decision_elapsed = None
                return

            self.active_group_index = group_index
            self.phase_start_time = now
            self.next_decision_elapsed = self.decision_interval_seconds
            elapsed = 0.0
        else:
            if (
                self.active_group_index is None
                or self.phase_start_time is None
                or self.next_decision_elapsed is None
            ):
                return
            elapsed = now - self.phase_start_time
            if elapsed + 1e-9 < self.next_decision_elapsed:
                return
            while self.next_decision_elapsed <= elapsed + 1e-9:
                self.next_decision_elapsed += self.decision_interval_seconds

        queues = [
            self.queue_for_group(idx, zone_length_meters=self.sensor_length_meters)
            for idx in range(len(self.group_segments))
        ]
        own_queue = queues[self.active_group_index]
        other_queue = queues[1 - self.active_group_index]
        target_green = self._compute_target_green(own_queue, other_queue, elapsed)
        remaining = max(0.0, target_green - elapsed)

        traci.trafficlight.setPhaseDuration(self.tls_id, remaining)
        if self.verbose:
            print(
                f"Fuzzy V3 pha {phase_index} (t+={elapsed:.1f}s): "
                f"nhóm này={own_queue}, nhóm kia={other_queue}, "
                f"mục tiêu={target_green:.2f}s, còn={remaining:.2f}s"
            )
