# Phase 8 evidence (raw output only)

Branch `feature/phase-8-prep`. Container command from FIX-PLAN §1:

    docker run --rm --network sentinelai-network -v "$PWD":/app \
      -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai \
      -e REDIS_URL=redis://redis:6379/0 wardex-test \
      sh -c "flake8 app; echo flake8=$?; isort --check-only app; echo isort=$?;
             mypy app; echo mypy=$?; pytest app/ --no-cov -o addopts='' -q"

Result:

    flake8=0
    isort=0
    Success: no issues found in 142 source files
    mypy=0
    324 passed, 12 warnings in 53.60s

## P8-6 mutation checks (three gates)

Both mutations applied to `app/healing/gates.py`, `test_gates.py` run, file
restored from a backup on the host, re-run.

### Mutation A — Gate 1 `>` becomes `>=` (confidence exactly at 0.82)

    FAILED app/healing/test_gates.py::test_gate1_is_strict_at_the_configured_threshold
    1 failed, 10 passed, 1 warning in 0.16s

Restored: `11 passed, 1 warning in 0.13s`

### Mutation B — Gate 3 `>=` becomes `>` (exactly MIN_HEALING_SUCCESSES)

    FAILED app/healing/test_gates.py::test_all_gates_pass_with_confidence_and_history
    FAILED app/healing/test_gates.py::test_gate3_passes_at_exactly_the_minimum_count
    FAILED app/healing/test_gates.py::test_seed_history_is_the_documented_way_out_of_the_cold_start
    3 failed, 8 passed, 1 warning in 0.19s

Restored: `11 passed, 1 warning in 0.16s`

## What each review item maps to

| Item | Where |
|---|---|
| P8-1 | `success` stays NULL after execution; `app/healing/tasks.py` verifies recovery after `HEALING_RECOVERY_CHECK_SECONDS` (900) and records success + `recovery_time_seconds`. Tests: `app/healing/test_recovery.py` (recovered, still anomalous, never ran, idempotent, not executed, broker failure). |
| P8-2 / D6 | Shadow rows are written for every evaluation; the cold-start path is `app/shared/seed.py` (labelled `[SYNTHETIC DEMO DATA]`) or three verified recoveries. Test: `test_seed_history_is_the_documented_way_out_of_the_cold_start`. |
| P8-3 / D7 | `executor.py` selects a container only by the labels `wardex.restartable=true` + `wardex.service=<name>`; no name is derived from user input. Compose labels the api container restartable and the worker not. Tests: `app/healing/test_executor.py`, including `postgres`/`redis`/`api`/`worker`. |
| P8-4 | Healing runs inside a SAVEPOINT after the diagnosis commit. Test: `test_healing_failure_does_not_discard_the_stored_diagnosis`. |
| P8-5 | `link_incident_to_outcome` writes only for a deployment named by a Guard-supported `recent_deployment` claim. Tests: both branches in `app/deployment_risk/test_repository.py`. |
| P8-6 | Boundary tests in `test_gates.py`; executor tests in `test_executor.py`; mutation output above. |
| P8-7 | `app/healing/test_end_to_end.py`: real evidence → Guard accepts the prompt-shaped claim → confidence above 0.82 → Gate 3 still blocks without history → passes with history. |
| P8-8 | This file. |
