"""Load test for Wardex (Rule R-80, Blueprint 4.2 Phase 11).

Uses only httpx, which is already a dependency, so no new package is
required (R-11). Measures p50/p95/p99/max latency per endpoint and
prints raw numbers suitable for docs/phase-11-evidence.md.

Usage:
    python scripts/load_test.py --base-url http://localhost:8000 \\
        --requests 200 --concurrency 10
    python scripts/load_test.py --base-url http://localhost:8000 \\
        --endpoint /api/v1/services --token <jwt> --requests 200
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx


def _one(client: httpx.Client, url: str, headers: dict) -> float:
    start = time.perf_counter()
    response = client.get(url, headers=headers)
    elapsed = time.perf_counter() - start
    if response.status_code >= 500:
        raise RuntimeError(
            f"server error {response.status_code} from {url}"
        )
    return elapsed


def run(endpoint: str, base_url: str, headers: dict, n: int, concurrency: int) -> dict:
    url = base_url.rstrip("/") + endpoint
    latencies: list[float] = []
    with httpx.Client(timeout=30.0) as client:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [pool.submit(_one, client, url, headers) for _ in range(n)]
            for future in as_completed(futures):
                latencies.append(future.result())
    latencies.sort()

    def pct(p: float) -> float:
        if not latencies:
            return 0.0
        k = max(
            0,
            min(
                len(latencies) - 1,
                int(round((p / 100.0) * (len(latencies) - 1))),
            ),
        )
        return latencies[k] * 1000.0
    return {
        "endpoint": endpoint,
        "requests": len(latencies),
        "p50_ms": pct(50),
        "p95_ms": pct(95),
        "p99_ms": pct(99),
        "max_ms": (max(latencies) * 1000.0) if latencies else 0.0,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--endpoint", action="append", default=[])
    parser.add_argument("--token", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=10)
    args = parser.parse_args()

    endpoints = args.endpoint or ["/health", "/metrics"]
    headers: dict[str, str] = {}
    if args.token:
        headers["Authorization"] = f"Bearer {args.token}"
    if args.api_key:
        headers["X-API-Key"] = args.api_key

    print(
        f"base_url={args.base_url} "
        f"requests={args.requests} "
        f"concurrency={args.concurrency}"
    )
    for endpoint in endpoints:
        result = run(
            endpoint, args.base_url, headers, args.requests, args.concurrency
        )
        print(
            f"{result['endpoint']}: n={result['requests']} "
            f"p50={result['p50_ms']:.2f}ms "
            f"p95={result['p95_ms']:.2f}ms "
            f"p99={result['p99_ms']:.2f}ms "
            f"max={result['max_ms']:.2f}ms"
        )


if __name__ == "__main__":
    main()
