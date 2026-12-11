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
    _mamdani as v2_mamdani,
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
    *, params: dict | None = None,
) -> float:
    """Compute target total green time [10, 60] for the active phase.

    At phase start (``elapsed_green == 0``), inherits V2 directly (including
    ``ACTIVITY_QUEUE`` scaling). During an active green phase
    (``elapsed_green > 0``), vehicles accelerate through the intersection so
    halting count ``own_queue`` drops quickly even while a platoon is clearing;
    disabling ``activity_scaling`` for ``own_queue > 0`` prevents premature
    green cutoff while still returning ``MIN_GREEN`` when ``own_queue == 0``.
    """
    elapsed = float(elapsed_green)
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("elapsed_green must be a finite non-negative number.")

    own = validate_queue(own_queue, "own_queue")
    other = validate_queue(other_queue, "other_queue")

    if elapsed == 0.0:
        return float(v2_fuzzy_green_time(own, other, own_wait, other_wait, params=params))

    if own == 0:
        return MIN_GREEN

    own_input, other_input = normalize_queues(own, other)
    if params:
        from fuzzy.fuzzy_v2.fuzzy_controller import _mamdani
        import json
        key = json.dumps(params, sort_keys=True, separators=(",", ":"))
        raw_green = _mamdani(own_input, other_input, key)
    else:
        raw_green = v2_mamdani(own_input, other_input)
    return float(min(MAX_GREEN, max(MIN_GREEN, raw_green)))
