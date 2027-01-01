"""Thread-safe Prometheus text-format metrics collector for SupportIQ."""

import threading
from collections import defaultdict


class MetricsRegistry:
    """In-process Prometheus exposition metrics for HTTP, LLM, and RAG telemetry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = defaultdict(int)

    def observe_http(self, method: str, path: str, status_code: int, duration_s: float) -> None:
        with self._lock:
            self._http_requests[(method, path, status_code)] += 1
            self._http_duration_sum[(method, path)] += max(0.0, duration_s)
            self._http_duration_count[(method, path)] += 1

    def render_prometheus(self) -> str:
        lines = [
            "# HELP supportiq_http_requests_total Total HTTP requests processed.",
            "# TYPE supportiq_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, status), count in sorted(self._http_requests.items()):
                lbl = f'method="{method}",path="{path}",status="{status}"'
                lines.append(f"supportiq_http_requests_total{{{lbl}}} {count}")
            lines.extend(
                [
                    "# HELP supportiq_http_request_duration_seconds_sum Cumulative HTTP latency.",
                    "# TYPE supportiq_http_request_duration_seconds_sum counter",
                ]
            )
            for (method, path), total in sorted(self._http_duration_sum.items()):
                lbl = f'method="{method}",path="{path}"'
                lines.append(f"supportiq_http_request_duration_seconds_sum{{{lbl}}} {total:.6f}")
            lines.extend(
                [
                    "# HELP supportiq_http_request_duration_seconds_count Request latency count.",
                    "# TYPE supportiq_http_request_duration_seconds_count counter",
                ]
            )
            for (method, path), cnt in sorted(self._http_duration_count.items()):
                lbl = f'method="{method}",path="{path}"'
                lines.append(f"supportiq_http_request_duration_seconds_count{{{lbl}}} {cnt}")
        return "\n".join(lines) + "\n"


metrics_registry = MetricsRegistry()
