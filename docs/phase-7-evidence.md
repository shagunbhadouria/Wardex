# Phase 7 evidence (raw output only)

## pytest (canonical container command)

Command:
docker build --target test -t wardex-test .
docker run --rm --network sentinelai-network -v "$PWD":/app -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai -e REDIS_URL=redis://redis:6379/0 wardex-test pytest app/ --no-cov

Result:
269 passed, 11 warnings in 10.52s

## flake8

Command: flake8 app
Exit code: 0 (no output)

## isort

Command: isort --check-only app
Exit code: 0 (no output)

## mypy

Command: mypy app
Result: Success: no issues found in 133 source files

## R-66 mutation check (Correlation Guard)

Mutation: check_claim() made to return None for every claim.
Result: 5 failed, 2 passed (test_guard.py).
Restored guard.py from backup; rerun: 7 passed.

## 10-run Guard rejection (test_guard.py)

app/incident_analysis/test_guard.py ....... 7 passed, 1 warning

## Timed mocked pipeline (test_graph.py)

slowest: test_timeout_path_returns_rule_based 1.01s; test_coordinator_to_guard_transitions 0.01s
All 5 graph tests passed; mocked pipeline well under 60s target.

## Real LLM smoke run

Not run by Freebuff: requires Shagun's local LLM_API_KEY.
Script: make smoke-incident (scripts/smoke_incident_analysis.py).
Secrets must be redacted in any pasted output.
"""