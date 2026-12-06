"""Fuzzy V3 traffic signal controller (periodic re-evaluation every 5s)."""

from .fuzzy_controller import (
    ACTIVITY_QUEUE,
    DECISION_INTERVAL_SECONDS,
    MAX_GREEN,
    MIN_GREEN,
    QUEUE_MAX,
    fuzzy_green_time,
    normalize_queues,
)

__all__ = [
    "ACTIVITY_QUEUE",
    "DECISION_INTERVAL_SECONDS",
    "MAX_GREEN",
    "MIN_GREEN",
    "QUEUE_MAX",
    "fuzzy_green_time",
    "normalize_queues",
]
