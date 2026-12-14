"""Performance metrics for Phase 11 (Blueprint 4.2, Rules R-79, R-87).

p95 latency is the target (Rule R-79), not average. This module
maintains a sliding window of per-endpoint latency samples and reports
the 95th percentile.
"""

import resource
from collections import deque
from statistics import quantiles
from typing import Dict, List

_window_size = 1000
_latency_windows: Dict[str, deque] = {}

# Baseline memory at import time (Rule R-87)
_baseline_rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def _get_window(endpoint: str) -> deque:
    if endpoint not in _latency_windows:
        _latency_windows[endpoint] = deque(maxlen=_window_size)
    return _latency_windows[endpoint]


def record_latency(endpoint: str, latency_seconds: float) -> None:
    window = _get_window(endpoint)
    window.append(latency_seconds)


def p95_latency(endpoint: str) -> float:
    window = _get_window(endpoint)
    if not window:
        return 0.0
    data: List[float] = list(window)
    # statistics.quantiles with n=20: the 19th value is p95
    q = quantiles(data, n=20)
    return q[18] if len(q) >= 19 else max(data)


def current_memory_kb() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def memory_baseline_kb() -> int:
    return _baseline_rss_kb


def reset_for_tests() -> None:
    _latency_windows.clear()
