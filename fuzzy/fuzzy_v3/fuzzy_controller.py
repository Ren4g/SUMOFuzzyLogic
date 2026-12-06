"""Fuzzy V3 controller: inherits V2's Mamdani core and supports 5s periodic updates.

V1/V2 evaluate queues once at the start of a green phase ("snapshot illusion").
V3 keeps V2's [0, 60] membership functions, pair normalization, and activity
scaling, and is designed to be re-evaluated periodically (every 5s) during the
active green phase so the target green duration adapts as queues drain/build.
"""

from __future__ import annotations

import math

from fuzzy.fuzzy_v2.fuzzy_controller import (
    ACTIVITY_QUEUE,
    MAX_GREEN,
    MIN_GREEN,
    QUEUE_MAX,
    fuzzy_green_time as v2_fuzzy_green_time,
    normalize_queues,
    validate_queue,
)

DECISION_INTERVAL_SECONDS = 5.0


def fuzzy_green_time(
    own_queue: float,
    other_queue: float,
    own_wait: float = 0.0,
    other_wait: float = 0.0,
    elapsed_green: float = 0.0,
) -> float:
    """Compute target total green time [10, 60] for the active phase.

    Inherits V2's Mamdani core, pair normalization, and activity scaling.
    ``elapsed_green`` is validated and accepted for periodic control / future
    V3 extensions without altering V2's untuned baseline mapping.
    """
    elapsed = float(elapsed_green)
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("elapsed_green must be a finite non-negative number.")

    own = validate_queue(own_queue, "own_queue")
    other = validate_queue(other_queue, "other_queue")
    return float(v2_fuzzy_green_time(own, other, own_wait, other_wait))
