# Phase 7 review findings — branch `feature/phase-7-fix` (commit 719e710)

Reviewer: Claude + Shagun. Governing docs: `Wardex-Blueprint-v2.md`, `industrial-vibe-coding-rules-v4.md`, `FIX-PLAN-FREEBUFF.md`.
**Fix these on `feature/phase-7-fix` (new commits, no history rewrite). Do not start any other work. Push only, never merge. Stop after this and report with raw evidence.**

## Verified by Shagun on his machine (do not redo)

- `pytest app/ --no-cov` in the test image: **269 passed** (matches `docs/phase-7-evidence.md`).
- The F1–F7 work exists as commits and is acceptable in structure. The Correlation Guard (`guard.py`) design is good: deterministic, structural checks before semantic, fail-closed on unknown claim types, confidence can only go down.

## Findings to fix

### P7-1 (bug, highest priority) — evidence ID format mismatch
- `app/incident_analysis/evidence.py` builds IDs **with a space**: `"metric: 1"`, `"deployment: 99"`, `"incident: 7"`, `"baseline: cpu_percent"`.
- `app/incident_analysis/prompts.py` (the example the LLM copies) and `app/incident_analysis/test_support.py` (`VALID_ANALYSIS_JSON`, `HALLUCINATING_ANALYSIS_JSON`) use **no space**: `"metric:1"`, `"baseline:cpu_percent"`, `"deployment:99999999"`.
- `guard.py` compares by exact string. Verified by running it: `["metric: 1", "baseline: cpu_percent"]` → supported; `["metric:1", "baseline:cpu_percent"]` → rejected `unknown_evidence_id`.
- Consequence: a model that follows the prompt example has every valid claim rejected (fails closed, but useless). `test_coordinator_to_guard_transitions` feeds `VALID_ANALYSIS_JSON` and never asserts a claim survives, so the suite did not notice.
- **Fix:** one canonical format, defined once as a constant (R-34). Recommended: no space (`metric:1`), matching the prompt. Update `evidence.py`, `prompts.py`, `test_support.py`, `test_guard.py`, and any other place that builds or parses IDs. Do not add silent normalization that hides a real format error from the Guard's rejection reasons.
- **Acceptance:** add a test that takes the exact example string from the prompt, runs it through the Guard against a bundle built by `evidence_builder`, and asserts the claim is **supported**. Add `test_graph` assertions that `VALID_ANALYSIS_JSON` yields `len(result.claims) == 1` and `HALLUCINATING_ANALYSIS_JSON` yields at least one rejected claim.

### P7-2 (test gap) — the Guard's central rule is untested (R-44, R-45, R-66)
Shagun's mutation: replacing `supported = best >= threshold_pct` with `supported = True` in `_metric_claim_rejection` → **all 7 `test_guard.py` tests still pass**. Add tests (each must fail under the matching mutation):
- `INSUFFICIENT_DEVIATION`: cited metric below threshold in the claimed direction is rejected, with the documented reason/detail.
- Direction: `metric_drop` / `direction=decrease` accepted only when deviation ≤ −threshold; an increase cited for a drop claim is rejected.
- `UNKNOWN_CLAIM_TARGET`: metric claim with no `metric`, and with no `metric:` evidence cited.
- Deployment claim: accepted for a real deployment inside the lookback; rejected for an unknown id, an id outside the window, and `deployment_id=None`.
- Past-incident claim: accepted for a resolved incident in `similar_past`; rejected otherwise.
- `UNSUPPORTED_CLAIM_TYPE` fails closed (use a stand-in claim type).
- `final_confidence`: `0.9 × 1/2 = 0.45`, total 0 → 0.0, out-of-range LLM confidence is clamped.
- All claims rejected → `ALL_REJECTED_ROOT_CAUSE`, `confidence == 0.0`, `recommended_action == ALERT_ESCALATION`, `claims == []`.
- Partial support keeps supported claims and lists rejected ones.
- **Acceptance:** re-run Shagun's mutation (`supported = True`) and a second one (`>=` → `>` at the threshold boundary with a deviation exactly equal to the threshold). Paste both failing outputs.

### P7-3 (tests that cannot fail — R-45, R-47)
- `test_guard.py::test_guard_handles_empty_claims`: `assert "no causal claims" in result.root_cause.lower() or result.root_cause` is always true. Assert `result.root_cause == NO_CLAIMS_ROOT_CAUSE`.
- `test_guard.py::test_guard_check_claim_unknown_metric_returns_none_deviation`: name describes something else and duplicates the empty-evidence test. Rename to what it asserts or delete.
- `test_graph.py::test_failure_path_falls_back_to_rule_based`: `assert result.source.value == "rule_based" or timed_out is True` — assert the specific expected outcome.
- `test_guard.py::test_guard_ten_scripted_outputs_rejects_at_least_one`: five of the ten inputs are identical; it only proves determinism. Make the ten outputs genuinely varied (different rejection reasons) and assert the **count and reasons** of rejections. Report the measured rejection rate honestly in the evidence file (Blueprint §1.5: a measurement, not a target).

### P7-4 (design risk — needs Shagun's decision, do not implement until answered)
`apply_guard` returns the LLM's free-text `root_cause` and `recommended_action` unchanged whenever at least one claim survives. The Guard validates structured claims, not the narrative or the action. One weak supported claim can carry an unvalidated narrative and an action such as `container_restart` through. Blueprint §2.5 A04 says the Guard prevents LLM output from directly triggering actions; the Phase 8 three gates reduce but do not remove this. Options for Shagun: (a) log it as tech debt with a clear README statement; (b) force `recommended_action` to escalation when any claim is rejected or confidence is below the gate; (c) derive `root_cause` text from supported claims only. Write the question to `docs/decisions-pending.md` as D5 and wait.

### P7-5 (evidence file honesty)
`docs/phase-7-evidence.md` and `docs/decisions-pending.md` each end with a stray `"""`. The "10-run Guard rejection" section shows `7 passed`, which is the whole test file, not a 10-run result. Regenerate after P7-1–P7-3 with raw output only, including the real pytest summary line and the two mutation outputs.

## Out of scope for this pass
Do not touch Phases 8–12 branches. Shagun will review each later against the same standard (behavioral tests, mutation checks, raw evidence).
