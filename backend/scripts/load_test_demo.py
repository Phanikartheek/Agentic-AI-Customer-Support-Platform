"""10-user simulated concurrency load test for SupportIQ."""

import argparse
import asyncio
import json
import time

import httpx


async def _simulate_user(
    client: httpx.AsyncClient, path: str, iterations: int
) -> list[tuple[int, float]]:
    samples: list[tuple[int, float]] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        try:
            resp = await client.get(path, timeout=5.0)
            status = resp.status_code
        except httpx.HTTPError:
            status = 0
        samples.append((status, round((time.perf_counter() - t0) * 1000, 2)))
    return samples


async def run_load_test(base_url: str, concurrency: int = 10, iterations: int = 5) -> dict:
    """Measure throughput, P50, P95, and error rate across simulated concurrent users."""
    t0 = time.perf_counter()
    async with httpx.AsyncClient(base_url=base_url, trust_env=False) as client:
        batches = await asyncio.gather(
            *(_simulate_user(client, "/health", iterations) for _ in range(concurrency))
        )
    wall_s = max(0.001, time.perf_counter() - t0)
    flat = [item for batch in batches for item in batch]
    latencies = sorted(lat for _, lat in flat)
    errors = sum(1 for status, _ in flat if status == 0 or status >= 500)
    p50_idx = int(0.50 * (len(latencies) - 1))
    p95_idx = int(0.95 * (len(latencies) - 1))
    return {
        "concurrency": concurrency,
        "total_requests": len(flat),
        "error_count": errors,
        "error_rate": round(errors / len(flat), 4) if flat else 0.0,
        "throughput_rps": round(len(flat) / wall_s, 2),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "p50_latency_ms": latencies[p50_idx] if latencies else None,
        "p95_latency_ms": latencies[p95_idx] if latencies else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--iterations", type=int, default=5)
    args = parser.parse_args()
    print(
        json.dumps(
            asyncio.run(run_load_test(args.base_url, args.concurrency, args.iterations)), indent=2
        )
    )
