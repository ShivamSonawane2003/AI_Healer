"""Thread-safe metrics collection for monitoring."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class MetricPoint:
    value: float
    timestamp: float
    tags: dict = field(default_factory=dict)


class MetricsCollector:
    """Thread-safe metrics collector for counters, histograms, and gauges."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, float] = defaultdict(float)
        self._histograms: dict[str, list[float]] = defaultdict(list)
        self._gauges: dict[str, float] = {}
        self._history: list[MetricPoint] = []

    def record(self, name: str, value: float, tags: dict | None = None) -> None:
        """Record a metric value (histogram)."""
        with self._lock:
            self._histograms[name].append(value)
            self._history.append(MetricPoint(value=value, timestamp=time.time(), tags=tags or {}))

    def increment(self, name: str, amount: float = 1.0, tags: dict | None = None) -> None:
        """Increment a counter."""
        with self._lock:
            self._counters[name] += amount

    def set_gauge(self, name: str, value: float) -> None:
        """Set a gauge value."""
        with self._lock:
            self._gauges[name] = value

    def get_metrics(self) -> dict:
        """Get all metrics as a dictionary."""
        with self._lock:
            result = {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "histograms": {},
            }
            for name, values in self._histograms.items():
                if values:
                    sorted_v = sorted(values)
                    result["histograms"][name] = {
                        "count": len(values),
                        "min": sorted_v[0],
                        "max": sorted_v[-1],
                        "mean": sum(values) / len(values),
                        "p50": sorted_v[len(values) // 2],
                        "p95": sorted_v[int(len(values) * 0.95)] if len(values) > 1 else sorted_v[0],
                        "p99": sorted_v[int(len(values) * 0.99)] if len(values) > 1 else sorted_v[0],
                    }
            return result

    def reset(self) -> None:
        """Clear all metrics."""
        with self._lock:
            self._counters.clear()
            self._histograms.clear()
            self._gauges.clear()
            self._history.clear()


_collector: MetricsCollector | None = None


def get_metrics_collector() -> MetricsCollector:
    """Get singleton MetricsCollector."""
    global _collector
    if _collector is None:
        _collector = MetricsCollector()
    return _collector
