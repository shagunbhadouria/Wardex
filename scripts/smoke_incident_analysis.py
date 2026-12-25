"""End-to-end smoke test against a REAL LLM provider (Phase 7, 5.9).

This script exists because the build agent cannot make a real LLM call: CI
uses a fake client everywhere (R-102), so the only honest way to verify real
provider behaviour — model ids that still exist, JSON that actually parses,
how often the Guard rejects a claim — is for a human to run this with a real
key.

What it does, against a running API + worker (`make dev`):

1. Verifies LLM_API_KEY is real (not the mock sentinel) and that both
   configured model ids are listed by `GET {LLM_BASE_URL}/models`. Fails
   loudly if not — model ids are never trusted to still exist (5.5).
2. Opens the dashboard WebSocket (so `incident_diagnosed` is captured — the
   supported/rejected claims are only carried on that event; the schema has
   no column for them).
3. Creates a service, posts a sustained CPU/error spike through the real
   metrics endpoint, waits for the confirmation rule to open an incident.
4. Prints the incident, its claims and rejected_claims, the measured
   latency, and every llm_call_log row for that incident.

Run: `make smoke-incident` (or `python scripts/smoke_incident_analysis.py`).

NOTE: imports `websockets` (the sync client) — it is already installed as
part of the pinned `uvicorn[standard]` extra, so this adds no dependency.
"""

import argparse
import json
import sys
import threading
import time
from typing import Any, Optional
from uuid import uuid4

import requests
from websockets.sync.client import connect

from app.auth import jwt_service
from app.config import settings
from app.shared.llm_probe import (
    LlmProbeError,
    is_llm_configured,
    list_models,
    missing_configured_models,
)

TERMINAL_STATUSES = {"diagnosed", "failed", "resolved"}


def _fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def verify_models() -> None:
    """Refuses to continue when a configured model id no longer exists."""
    if not is_llm_configured():
        _fail(
            "LLM_API_KEY is unset or still the mock sentinel "
            "(app.shared.constants.LLM_MOCK_API_KEY). Set a real key in .env — "
            "this script exists to exercise a real provider, so it will not "
            "run against a fake."
        )
    print(f"Probing {settings.LLM_BASE_URL}/models ...")
    try:
        model_ids = list_models()
    except LlmProbeError as exc:
        _fail(f"could not list models: {exc}")
    print(f"  {len(model_ids)} models available")
    missing = missing_configured_models(model_ids)
    if missing:
        _fail(
            "configured model id(s) not offered by this provider: "
            + ", ".join(missing)
            + "\n  Pick current ids from the list above and update .env "
            "(LLM_MODEL_FAST / LLM_MODEL_SMART)."
        )
    print(f"  fast={settings.LLM_MODEL_FAST} smart={settings.LLM_MODEL_SMART} OK")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_service(api: str, token: str) -> str:
    name = f"smoke-{uuid4().hex[:8]}"
    response = requests.post(
        f"{api}/services",
        json={"name": name, "environment": "staging"},
        headers=_headers(token),
        timeout=10,
    )
    if response.status_code != 201:
        _fail(f"create service failed: {response.status_code} {response.text}")
    # POST /services returns ApiResponse[ServiceResponse], so the service
    # fields are directly under "data" (no extra "service" wrapper).
    service_id = response.json()["data"]["id"]
    print(f"service created: {name} ({service_id})")
    return service_id


def post_spike(api: str, service_id: str) -> None:
    """Eight readings: normal first, then a sustained CPU + error spike.

    Sustained on purpose: INCIDENT_CONFIRMATION_COUNT defaults to 2 inside a
    120-second window, so a single blip is correctly NOT enough to open an
    incident.
    """
    # 15 normal readings before the spike, not 3: the evidence builder keeps
    # the last EVIDENCE_RECENT_SNAPSHOT_LIMIT (10) snapshots as "recent" and
    # computes the baseline from the rest. With fewer than ~13 total readings
    # a fresh service has an empty baseline, every deviation computes to
    # 0.00%, and the Guard rejects every claim for the wrong reason.
    normal = [
        (20, 30, 0.01, 90),
        (22, 31, 0.01, 95),
        (21, 32, 0.02, 88),
        (23, 30, 0.01, 92),
        (20, 31, 0.02, 96),
        (22, 32, 0.01, 89),
        (21, 30, 0.02, 94),
        (23, 31, 0.01, 91),
        (20, 32, 0.02, 93),
        (22, 30, 0.01, 97),
        (21, 31, 0.02, 90),
        (23, 32, 0.01, 95),
        (20, 30, 0.02, 92),
        (22, 31, 0.01, 88),
        (21, 32, 0.02, 96),
    ]
    spike = [
        (93, 88, 6.5, 1400),
        (95, 90, 7.2, 1650),
        (94, 91, 8.1, 1800),
        (96, 92, 6.9, 1500),
        (97, 93, 7.5, 1750),
    ]
    readings = normal + spike
    for cpu, memory, errors, latency in readings:
        response = requests.post(
            f"{api}/services/{service_id}/metrics",
            json={
                "cpu_percent": cpu,
                "memory_percent": memory,
                "error_rate": errors,
                "api_latency_ms": latency,
                "request_count": 120,
            },
            headers={"X-API-Key": settings.METRICS_API_KEY},
            timeout=10,
        )
        if response.status_code != 201:
            _fail(f"metric post failed: {response.status_code} {response.text}")
        time.sleep(0.4)
    print(
        f"posted {len(readings)} metric snapshots "
        f"({len(normal)} baseline + {len(spike)} anomalous)"
    )


def wait_for_incident(api: str, token: str, service_id: str, timeout: int) -> dict:
    deadline = time.monotonic() + timeout
    seen: Optional[dict] = None
    while time.monotonic() < deadline:
        response = requests.get(
            f"{api}/incidents",
            params={"limit": 20},
            headers=_headers(token),
            timeout=10,
        )
        if response.status_code == 200:
            for incident in response.json()["data"]["incidents"]:
                if incident["service_id"] == service_id:
                    seen = incident
                    break
        if seen and seen["status"] in TERMINAL_STATUSES:
            return seen
        time.sleep(2)
    if seen is None:
        _fail(
            "no incident was created — is a Celery worker running, and is a "
            "trained Isolation Forest artifact present (`make train-models`)?"
        )
    _fail(f"incident stayed in status={seen['status']} past the timeout")
    raise AssertionError("unreachable")


def to_ws_url(base: str) -> str:
    """Turns http(s):// into ws(s):// — websockets rejects the http scheme."""
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):]
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):]
    return base


def collect_events(
    ws_url: str, token: str, stop: threading.Event, log: list[dict[str, Any]]
) -> threading.Thread:
    """Reads dashboard events on a background thread until `stop` is set."""

    def _run() -> None:
        url = f"{to_ws_url(ws_url)}/ws/dashboard"
        try:
            with connect(
                url,
                subprotocols=["wardex", f"wardex.token.{token}"],
                open_timeout=10,
            ) as ws:
                while not stop.is_set():
                    try:
                        raw = ws.recv(timeout=1.0)
                    except TimeoutError:
                        continue
                    log.append(json.loads(raw))
        except Exception as exc:  # noqa: BLE001 — reported, never fatal here
            # Never echo the token: the exception text carries the full URL.
            message = str(exc).replace(token, "<redacted>")
            print(f"  (websocket capture ended: {message})")

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    return thread


def print_results(api: str, token: str, incident: dict, events: list[dict]) -> None:
    detail = requests.get(
        f"{api}/incidents/{incident['id']}", headers=_headers(token), timeout=10
    ).json()["data"]
    record = detail["incident"]
    print("\n=== INCIDENT ===")
    for key in (
        "id",
        "service_id",
        "status",
        "severity",
        "anomaly_type",
        "root_cause",
        "confidence_score",
        "remediation_action",
        "detected_at",
    ):
        print(f"  {key}: {record.get(key)}")

    diagnosed = [e for e in events if e.get("event") == "incident_diagnosed"]
    if diagnosed:
        data = diagnosed[-1]["data"]
        print("\n=== CLAIMS (from incident_diagnosed) ===")
        supported = [
            claim
            for claim in record.get("claims", [])
        ] or data.get("supported_claims")
        print(f"  supported claims: {supported if supported else '(see root_cause)'}")
        print(f"  rejected_claims: {len(data.get('rejected_claims', []))}")
        for rejection in data.get("rejected_claims", []):
            print(
                f"    - {rejection['reason']}: {rejection['detail']}"
                f"\n      claim: {rejection['claim'].get('statement')}"
            )
    else:
        print(
            "\n(no incident_diagnosed event captured — was the socket connected "
            "before the metrics were posted?)"
        )

    calls = detail["llm_calls"]
    print(f"\n=== LLM CALLS ({len(calls)}) ===")
    for call in calls:
        print(
            f"  stage={call['stage']:<12} model={call['model']:<32} "
            f"latency={call['latency_ms']:>5}ms ok={call['success']} "
            f"tokens={call['prompt_tokens']}/{call['completion_tokens']}"
            + (f" error={call['error_message']}" if call["error_message"] else "")
        )
    if calls:
        print(f"\n  total LLM latency: {sum(c['latency_ms'] for c in calls)}ms")
        print(f"  slowest call: {max(c['latency_ms'] for c in calls)}ms")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000/api/v1")
    parser.add_argument("--ws", default="http://localhost:8000")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    verify_models()
    if not settings.METRICS_API_KEY:
        _fail("METRICS_API_KEY is empty — the metrics endpoint will reject the posts.")
    token = jwt_service.create_access_token(user_id=uuid4(), role="admin")
    events: list[dict[str, Any]] = []
    stop = threading.Event()
    ws_thread = collect_events(args.ws, token, stop, events)

    started = time.monotonic()
    service_id = create_service(args.api, token)
    worker_result: dict[str, Any] = {}

    def _drive() -> None:
        post_spike(args.api, service_id)
        worker_result["incident"] = wait_for_incident(
            args.api, token, service_id, args.timeout
        )

    driver = threading.Thread(target=_drive)
    driver.start()
    driver.join()  # raises nothing; the driver's own _fail exits the process
    stop.set()
    ws_thread.join(timeout=5)

    elapsed = time.monotonic() - started
    channel = str(settings.REDIS_URL)
    print(
        f"\nincident reached a terminal status in {elapsed:.1f}s "
        f"(detected -> diagnosed; includes ~3.2s of deliberate metric spacing)"
    )
    print(f"redis pub/sub channel: {channel.split('@')[-1]}")
    print_results(args.api, token, worker_result["incident"], events)


if __name__ == "__main__":
    main()
