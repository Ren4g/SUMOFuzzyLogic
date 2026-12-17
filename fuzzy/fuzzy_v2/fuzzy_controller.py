import math
import sys
from functools import lru_cache

import numpy as np
import skfuzzy as fuzz
from skfuzzy import control as ctrl

QUEUE_MAX = 60.0

RULES = [
    ("Low",    "Low",    "Medium"),
    ("Low",    "Medium", "Short"),
    ("Low",    "High",   "Short"),

    ("Medium", "Low",    "Long"),
    ("Medium", "Medium", "Medium"),
    ("Medium", "High",   "Short"),

    ("High",   "Low",    "Long"),
    ("High",   "Medium", "Long"),
    ("High",   "High",   "Medium"),
]


DEFAULT_MEMBERSHIP_PARAMS = {
    "input_low": [0.0, 0.0, 12.0],
    "input_medium": [0.0, 12.0, 28.0],
    "input_high": [12.0, 28.0, 60.0, 60.0],
    "output_short": [10.0, 10.0, 35.0],
    "output_medium": [10.0, 35.0, 60.0],
    "output_long": [35.0, 60.0, 60.0],
    "activity_queue": 12.0,
}


def build_controller(params=None):
    """Xây dựng bộ điều khiển Mamdani trên thang hàng chờ [0, 60]."""

    params = {**DEFAULT_MEMBERSHIP_PARAMS, **(params or {})}
    # Miền giá trị của biến.
    queue_universe = np.linspace(0, QUEUE_MAX, 601)
    time_universe = np.linspace(10, 60, 501)

    # Hai biến đầu vào.
    ns_queue = ctrl.Antecedent(queue_universe, "ns_queue")
    ew_queue = ctrl.Antecedent(queue_universe, "ew_queue")

    # Một biến đầu ra.
    green_time = ctrl.Consequent(time_universe, "green_time")
    green_time.defuzzify_method = "centroid"

    # Hai đầu vào dùng cùng thiết kế hàm thuộc (Phương án 1 theo phân bố TRAIN, L=80 m).
    for variable in (ns_queue, ew_queue):
        variable["Low"] = fuzz.trimf(variable.universe, params["input_low"])
        variable["Medium"] = fuzz.trimf(variable.universe, params["input_medium"])
        variable["High"] = fuzz.trapmf(variable.universe, params["input_high"])

    # Hàm thuộc đầu ra.
    green_time["Short"] = fuzz.trimf(green_time.universe, params["output_short"])
    green_time["Medium"] = fuzz.trimf(green_time.universe, params["output_medium"])
    green_time["Long"] = fuzz.trimf(green_time.universe, params["output_long"])

    # Tái sử dụng đúng 9 luật.
    rules = []

    for index, (ns_label, ew_label, output_label) in enumerate(
        RULES, start=1
    ):
        rule = ctrl.Rule(
            antecedent=(
                ns_queue[ns_label] & ew_queue[ew_label]
            ),
            consequent=green_time[output_label],
            label=f"rule_{index}",
            and_func=np.fmin,
        )

        rules.append(rule)

    return ctrl.ControlSystem(rules)


# Chỉ xây cấu trúc bộ điều khiển một lần khi import file.
CONTROLLER = build_controller()


MIN_GREEN = 10.0
MAX_GREEN = 60.0
ACTIVITY_QUEUE = 12.0
WAIT_REFERENCE = 60.0
MAX_WAIT_ADJUSTMENT = 10.0


def validate_queue(value: float, name: str) -> float:
    """Kiểm tra đầu vào, KHÔNG cắt riêng từng hướng tại 60 xe."""
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} phải là số hữu hạn, không âm.")
    return value


def normalize_queues(ns_queue, ew_queue):
    """Đưa cả hai hướng vào [0, 60] và giữ tỷ lệ giữa chúng."""
    ns = validate_queue(ns_queue, "ns_queue")
    ew = validate_queue(ew_queue, "ew_queue")
    scale = QUEUE_MAX / max(QUEUE_MAX, ns, ew)
    return ns * scale, ew * scale


@lru_cache(maxsize=32)
def _controller_for_params(params_json: str):
    return build_controller(json.loads(params_json))


import json


@lru_cache(maxsize=4096)
def _mamdani(normalized_ns: float, normalized_ew: float, params_json: str = "") -> float:
    """Lõi 9 luật Mamdani trên thang [0, 60]; nhớ tối đa 4096 cặp để giảm tính lặp."""
    simulation = ctrl.ControlSystemSimulation(
        CONTROLLER if not params_json else _controller_for_params(params_json), cache=False
    )
    simulation.input["ns_queue"] = normalized_ns
    simulation.input["ew_queue"] = normalized_ew
    simulation.compute()
    return float(simulation.output["green_time"])


def fuzzy_green_time(
    ns_queue: float,
    ew_queue: float,
    own_wait: float = 0.0,
    other_wait: float = 0.0,
    *, params: dict | None = None,
) -> float:
    """Trả về số giây xanh cho hướng của tham số THỨ NHẤT.

    Giữ nguyên cách gọi cũ: fuzzy_green_time(ns_queue, ew_queue).
    Hai đầu vào là tổng xe ĐANG CHỜ trong vùng cảm biến, không phải mọi xe trên đường.
    own_wait/other_wait tùy chọn: số giây chờ lâu nhất mỗi nhóm.
    Không tự đọc SUMO, không đổi pha, không lưu trạng thái giao thông.
    Chỉ gọi để chọn thời lượng khi BẮT ĐẦU pha xanh chính.
    """
    ns = validate_queue(ns_queue, "ns_queue")
    ew = validate_queue(ew_queue, "ew_queue")
    own_wait = validate_queue(own_wait, "own_wait")
    other_wait = validate_queue(other_wait, "other_wait")

    if ns == 0:
        return MIN_GREEN

    normalized_ns, normalized_ew = normalize_queues(ns, ew)
    params = params or {}
    params_json = json.dumps(params, sort_keys=True, separators=(",", ":")) if params else ""
    raw_green = _mamdani(normalized_ns, normalized_ew, params_json)

    # Giảm xanh khi ít xe; vẫn giữ tác động của lõi fuzzy.
    activity = min(ns / float(params.get("activity_queue", ACTIVITY_QUEUE)), 1.0)
    green = MIN_GREEN + activity * (raw_green - MIN_GREEN)

    # Chỉ có tác dụng nếu chương trình tích hợp truyền thời gian chờ.
    own_urgency = min(own_wait / WAIT_REFERENCE, 1.0)
    other_urgency = min(other_wait / WAIT_REFERENCE, 1.0) if ew > 0 else 0.0
    green += MAX_WAIT_ADJUSTMENT * (own_urgency - other_urgency)

    return float(max(MIN_GREEN, min(MAX_GREEN, green)))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(f"{'Own':>6} {'Other':>6} {'Xanh V2 (s)':>14}")
    for own, other in [(0, 0), (0, 20), (1, 1), (5, 5), (12, 12),
                       (28, 5), (5, 28), (120, 60), (60, 120)]:
        print(f"{own:>6} {other:>6} {fuzzy_green_time(own, other):>14.2f}")
