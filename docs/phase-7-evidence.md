# Phase 7 evidence (raw output only)

## pytest (canonical container command)

Command:
docker build --target test -t wardex-test .
docker run --rm --network sentinelai-network -v "$PWD":/app -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai -e REDIS_URL=redis://redis:6379/0 wardex-test pytest app/ --no-cov

Result (latest run, after the P7-1..P7-5 work):

    289 passed, 12 warnings in 44.42s

Same run, lint exit codes from inside the test image:

    flake8 app              exit 0
    isort --check-only app  exit 0
    mypy app                Success: no issues found in 133 source files, exit 0

## flake8

Command: flake8 app
Exit code: 0 (no output)

## isort

Command: isort --check-only app
Exit code: 0 (no output)

## mypy

Command: mypy app
Result: Success: no issues found in 133 source files

## P7-2 mutation checks (Correlation Guard rules)

Both mutations were applied to `app/incident_analysis/guard.py`, each ran
`test_guard.py`, then the file was restored from a backup and re-run.

### Mutation A — `supported = best >= threshold_pct` → `supported = True`

    1 failed, 21 passed, 2 warnings in 0.10s
    FAILED test_guard.py::test_deviation_below_threshold_is_rejected

Restored:

    22 passed, 2 warnings in 0.08s

### Mutation B — `>=` → `>` at the threshold (boundary)

    1 failed, 21 passed, 2 warnings in 0.10s
    FAILED test_guard.py::test_deviation_exactly_at_threshold_is_accepted

Restored:

    22 passed, 2 warnings in 0.09s

## R-66 mutation check (Correlation Guard)

Command (container, test image, sentinelai-network):
docker run --rm --network sentinelai-network -v "$PWD":/app -e DATABASE_URL=... -e REDIS_URL=... wardex-test pytest -o addopts="" -q --no-cov -p no:cacheprovider <file>

Baseline (test_guard.py + test_llm_client.py):

    10 passed, 1 warning in 0.20s

### Mutation 1 — Correlation Guard
Changed `check_claim()` to `return None` as its first statement
(accepts every claim). Raw:

    5 failed, 2 passed, 1 warning in 0.08s

Failed tests (from the same run, -q -ra):

    FAILED test_guard.py::test_guard_rejects_uncorroborated_claim
    FAILED test_guard.py::test_guard_rejects_claim_citing_nonexistent_evidence
    FAILED test_guard.py::test_guard_handles_empty_evidence
    FAILED test_guard.py::test_guard_check_claim_unknown_metric_returns_none_deviation
    FAILED test_guard.py::test_guard_ten_scripted_outputs_rejects_at_least_one

Restored with `git checkout -- app/incident_analysis/guard.py`; rerun:

    7 passed, 1 warning in 0.05s

### Mutation 2 — fallback order
Changed `LlmClient.providers()` to return the chain reversed
(Ollama first, primary second). Raw:

    FAILED test_llm_client.py::test_providers_order_primary_then_ollama
    1 failed, 2 passed, 1 warning in 0.19s

Restored with `git checkout -- app/incident_analysis/llm_client.py`; rerun:

    3 passed, 1 warning in 0.14s

`git status --short` after both restores: empty.

## Real coverage (CI run 49396071152, test files omitted)

    app/shared/logging.py     8   3   62%   11-19
    app/shared/middleware.py 49   9   82%   90-104, 148-163
    app/shared/seed.py        4   4    0%   19-30
    TOTAL                  2444 225   91%

## 10 scripted LLM outputs through the Guard (P7-3)

Ten different outputs (valid, no evidence, invented id, no metric,
invented deployment, past-incident mismatch, drop cited as increase,
partial support) run through `apply_guard`, with the count and reasons
measured. Command:

    pytest app/incident_analysis/test_guard.py::test_ten_scripted_outputs_report_rejection_rate -s

Output:

    rejections: 8 over 10 runs; reasons=['insufficient_deviation',
      'no_evidence_cited', 'no_matching_past_incident',
      'unknown_claim_target', 'unknown_evidence_id']
    1 passed, 1 warning in 0.09s

Measured rejection rate on this script: 8 of 10 runs produced at least one
rejection, with five distinct reasons. Blueprint §1.5 asks for a
measurement, not a target.

## Timed mocked pipeline (test_graph.py)

slowest: test_timeout_path_returns_rule_based 1.01s; test_coordinator_to_guard_transitions 0.01s
All 5 graph tests passed; mocked pipeline well under 60s target.

## GitHub Actions CI (push to `feature/phase-7-fix`)

Run: 49265443793, commit 719e710, workflow "SentinelAI CI/CD Pipeline",
conclusion: success, 1m54s.
Raw lines from Stage 1:

    Success: no issues found in 133 source files
    269 passed, 11 warnings in 14.90s

Stage 1 steps that ran and passed: flake8, isort --check-only, mypy,
alembic upgrade head, pytest with coverage, detect-secrets-hook.
Stages 2 and 3 did not run (`if: github.ref == 'refs/heads/main'`) —
no image build and no deploy were triggered by this branch.

Earlier commits on the same branch: 4 failed, then 2 successes after
the secrets-baseline and `.env` fixes.

## P7-1 — evidence id mismatch (2026-12-15, branch `feature/phase-7-fix-2`)

Found while reading the code for the Phase 8 review item P8-7. Real
citable ids were built as `metric: 1` (space after the colon), but the
analysis prompt's sample answer tells the model to cite `metric:1`, and
the graph/guard test fixtures already used `metric:1`. Any model that
copied the sample had every claim rejected as `UNKNOWN_EVIDENCE_ID`, so
confidence fell to 0.0 and Gate 1 could never pass.

Fix: ids are now `kind:value` with no space, for metrics, deployments,
past incidents and the `baseline:<metric>` pseudo-ids.

Container check, same command as above:

    flake8 app            exit 0
    isort --check-only app exit 0
    mypy app              Success: no issues found in 133 source files
    pytest app/           273 passed, 11 warnings in 56.19s

New tests: `test_prompt_sample_evidence_id_resolves_against_real_bundle`
and `test_evidence_ids_use_kind_colon_value`.

## LLM-001 / LLM-002 fixes (2026-12-15)

Same container command, full suite plus lint:

    flake8 app            exit 0
    isort --check-only app exit 0
    mypy app              Success: no issues found in 133 source files
    pytest app/           271 passed, 11 warnings in 70.49s

Two new tests cover the fixes:
`test_max_tokens_comes_from_settings` (LLM-001) and
`test_baseline_available_when_service_has_few_snapshots` (LLM-002).

One fragile test was corrected in the same run:
`test_list_incidents_returns_empty_list_stub` asserted the whole table was
empty, so it failed on any machine where a real run had stored an incident
(it passed in CI only because CI starts on a fresh database). It now checks
the envelope and `total == len(incidents)`.

## Real LLM smoke run

Run by Shagun on 2026-12-15 (his local LLM_API_KEY, NVIDIA endpoint).
Model ids verified against `GET {LLM_BASE_URL}/models` by the script itself.
Raw output, token and key values removed:

    Probing https://integrate.api.nvidia.com/v1/models ...
      33 models available
      fast=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
      smart=minimaxai/minimax-m3.1-flash OK
    service created: smoke-13a5521a (e394653e-...)
    posted 20 metric snapshots (15 baseline + 5 anomalous)

    incident reached a terminal status in 18.5s
    (detected -> diagnosed; includes ~3.2s of deliberate metric spacing)

    === INCIDENT ===
      status: diagnosed
      severity: critical
      anomaly_type: mixed
      root_cause: Unidentified resource exhaustion and service degradation:
        CPU, memory, error rate, and API latency all spiked sharply in the
        final two snapshots, with no deployment or matching past incident
        supplied to establish a trigger.
      confidence_score: 0.98
      remediation_action: container_restart

    === CLAIMS ===
      rejected_claims: 0

    === LLM CALLS (2) ===
      stage=coordinator model=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
        latency=4372ms ok=True
      stage=analyzing   model=minimaxai/minimax-m3.1-flash
        latency=5338ms ok=True
      total LLM latency: 9710ms
      slowest call: 5338ms

18.5s detected-to-diagnosed, under the 60s target. Two real LLM calls, no
fallback, zero rejected claims on this run (the Guard accepted claims that
cleared the 25% deviation threshold against a real baseline).

Second run after the LLM-001/LLM-002 fixes (same command):

    service created: smoke-cccb13cc
    posted 20 metric snapshots (15 baseline + 5 anomalous)
    incident reached a terminal status in 27.2s
      status: diagnosed, severity: critical, anomaly_type: mixed
      confidence_score: 0.98, remediation_action: container_restart
      root_cause: "A sudden resource and service degradation spike affected
        smoke-cccb13cc: CPU rose to 93-95%, memory to 88-90%, error rate to
        6.5-7.2%, and API latency to 1400-1650 ms in the final two
        snapshots. No deployment or similar past incident is present in the
        evidence, so the underlying trigger is undetermined."
      rejected_claims: 0
      LLM calls: 2, both ok (13903ms coordinator, 4475ms analyzing)

The root cause quotes the real values from the evidence bundle, which is
the behaviour the Guard exists to enforce. Two consecutive runs pass.

### Three script bugs found by the real run (fixed on this branch)

1. `create_service` read `data["service"]["id"]`; `POST /services` returns
   `ApiResponse[ServiceResponse]`, so the id is `data["id"]`.
2. The dashboard WebSocket URL kept the `http://` scheme; `websockets`
   rejects it and needs `ws://`. Added `to_ws_url()`.
3. The metric post sent 3 normal readings before 5 anomalous ones. The
   evidence builder keeps the last 10 snapshots as "recent" and builds the
   baseline from the rest, so a new service had an empty baseline: every
   deviation computed to +0.00% and the Guard rejected all 4 claims with
   `insufficient_deviation`. Now the script posts 15 normal + 5 anomalous.

Earlier failed runs (kept for honesty): guard-model ids gave HTTP 500 CUDA
errors; a reasoning model spent the whole 900-token budget on hidden
reasoning and truncated the JSON. Both were wrong model choices in the
local `.env`, not code faults.
