# Controlled Candidate Promotion

## Meaning of promotion in Stage 5.6 Module #11

In this module, **promotion** means a controlled MLflow candidate-status mutation:

1. select an official candidate from a valid comparison group
2. write candidate / lifecycle tags in MLflow
3. mark `current_candidate`
4. store `promotion_report.md` on the selected run
5. record actor / workflow / reason / git identity

Promotion here is **not**:

- production deployment
- FastAPI serving
- Kubernetes rollout
- runtime traffic
- MLflow Model Registry stage transitions

```text
passing quality gate
  ≠ selected candidate

selected candidate
  ≠ production deployment
```

## Ownership

```text
Experiment Manager owns intent.
GitHub Actions owns official apply execution.
promote.py owns selection + tagging logic.
MLflow stores candidate evidence and tags.
```

Official `--apply` for Stage 5.6 is intended to run through:

```text
.github/workflows/promote-candidate.yml
```

Local dry-run remains useful for exploration.
Local `--apply` is not the official promotion path.

## Recommended operator flow (Promotion Dispatch Payload)

1. Dispatch **Official Experiment** with a comparison config, for example:
   - `experiment_config`: `config/experiments/model_family.yaml`
   - `compare_variants`: `1`
2. The experiment config must declare an explicit baseline, for example:

```yaml
baseline_variant_name: manual_tfidf_logistic_regression
```

3. Training tags the matching run with `baseline=true` / `variant_role=baseline`
   and other variants with `baseline=false` / `variant_role=candidate`.
4. After validation, the workflow builds `promotion_dispatch_payload.json`
   and fills `baseline_run_id` from those tags (no manual baseline lookup).
5. Copy that JSON from the job summary or downloaded artifact.
6. Dispatch **Controlled Candidate Promotion** and paste the JSON into `promotion_request_json`.
7. Keep `apply=false` for the first dry-run preview.
8. Review the candidate selection report.
9. Only then dispatch again with `apply=true` (update the JSON `apply` field, or use individual inputs carefully).

Important:

```text
promotion_dispatch_payload.json
  = promotion request template
  ≠ approval
  ≠ automatic apply
```

Payload warnings mean broken/missing experiment metadata
(for example no run tagged `baseline=true`), not a normal happy-path step.

## Controlled happy-path fixture

Use this experiment config only to verify Module #11 workflow mechanics:

```text
config/experiments/promotion_happy_path.yaml
```

What it does:

- Declares an intentionally weak baseline: `weak_sgd_log_loss`
- Provides two stronger LogisticRegression candidates
- Lets Official Experiment + promotion dispatch produce:
  - `baseline_run_id`
  - `recommended_selected_run_id`
  - `apply=false` template payload

What it does **not** mean:

- It does **not** claim the selected candidate is production-ready
- It does **not** claim real-world superiority beyond this controlled fixture
- `apply=true` only mutates MLflow candidate tags (`current_candidate`, lifecycle tags, `promotion_report.md`)
- It does **not** deploy, serve, or change runtime traffic

Recommended dispatch:

```text
Official Experiment
  experiment_config: config/experiments/promotion_happy_path.yaml
  compare_variants: 1
  validation_profile: targeted
```

Then paste the resulting `promotion_dispatch_payload.json` into Controlled Candidate Promotion for dry-run, and only later set `apply=true` if the selected run matches intent.

### Live happy-path verification

Module #11 happy-path was live-verified:

- Official Experiment #11 succeeded with `validation_profile=targeted`
- promotion dispatch payload included `baseline_run_id` and `recommended_selected_run_id`
- Controlled Candidate Promotion dry-run selected `good_logistic_regression_1000`
- `apply=true` wrote MLflow candidate lifecycle tags
- selected run became `current_candidate`
- non-selected good candidate became `eligible`
- weak baseline was not mutated
- no deployment occurred

## Workflow

Workflow name: **Controlled Candidate Promotion**

Trigger: `workflow_dispatch` only

Runner / security model (same as Module #10):

```text
GitHub-hosted ubuntu-latest
  -> AWS OIDC temporary credentials
  -> temporary SG ingress for runner IP /32 on SSH port 22
  -> SSH tunnel to EC2 localhost:5000
  -> MLflow Basic Auth over the tunnel
  -> always revoke SG rule
```

Constraints:

- no self-hosted runners
- MLflow port `5000` is not exposed publicly
- secrets stay in GitHub Secrets / OIDC role assumptions

## Inputs

| Input | Required | Default | Notes |
|---|---|---|---|
| `promotion_request_json` | no | empty | `promotion_dispatch_payload.v1` JSON; **wins** when provided |
| `experiment_name` | fallback | `aiops-triage/stage-5-6/official-experiments` | used only when JSON is empty |
| `comparison_group_id` | fallback | — | used only when JSON is empty |
| `baseline_run_id` | fallback | — | used only when JSON is empty |
| `expected_selected_run_id` | fallback | — | optional for dry-run; required for `apply=true` |
| `apply` | fallback | `false` | ignored when JSON is provided (JSON wins) |
| `promotion_request_reason` | fallback | — | used only when JSON is empty |
| `allow_non_current_baseline` | fallback | `false` | used only when JSON is empty |
| `baseline_override_reason` | fallback | — | required when override is true |

Consistent conflict behavior:

- If `promotion_request_json` is non-empty → JSON is the source of truth.
- Individual fields are ignored as fallbacks.
- If JSON is empty → individual fields are required as before.

## Dry-run is default

`apply` defaults to `"false"` in both the payload template and the workflow.

Every workflow run:

1. always executes promotion **dry-run**
2. validates the dry-run report when a candidate was selected
3. only if resolved `apply == "true"`, runs `--apply`
4. validates the apply report

Preview semantics:

- `apply=false` + `no_candidate_selected` (promote exit code `2`) → workflow **success**
  with summary: dry-run completed, no candidate selected, no MLflow mutation
- `apply=false` + unexpected non-zero exit → workflow **failure**
- `apply=true` + any non-zero exit / no candidate → workflow **failure**

This keeps accidental mutation hard while treating “no candidate” as a valid preview answer.

## Expected selected run id

- `apply=false`: `recommended_selected_run_id` / `expected_selected_run_id` may be omitted.
- `apply=true`: selected run id is required and must match `selected_candidate.run_id`.

`scripts/promote.py` accepts:

```bash
--expected-selected-run-id <run_id>
```

and exits non-zero on mismatch when provided.

## Promotion dispatch payload schema

Built by `scripts/build_promotion_dispatch_payload.py` after Official Experiment comparison runs.

Baseline resolution:

- Uses explicit MLflow tags (`baseline=true` / `variant_role=baseline`)
- Does **not** infer baseline from `experiment_name` containing `"baseline"`
- Does **not** infer baseline only because `model_family == LogisticRegression`
- Empty `baseline_run_id` + warnings means missing/broken experiment metadata

```json
{
  "schema_version": "promotion_dispatch_payload.v1",
  "experiment_name": "...",
  "comparison_group_id": "...",
  "baseline_run_id": "...",
  "recommended_selected_run_id": "...",
  "apply": "false",
  "promotion_request_reason": "...",
  "allow_non_current_baseline": "false",
  "baseline_override_reason": "",
  "source_workflow": "Official Experiment",
  "source_workflow_run_id": "...",
  "source_git_sha": "...",
  "created_by": "...",
  "warnings": []
}
```

Parsing / validation: `scripts/parse_promotion_request_json.py`

## Traceability metadata

The workflow exports:

- `PROMOTION_ACTOR`
- `PROMOTION_WORKFLOW_RUN_ID`
- `PROMOTION_WORKFLOW_NAME`
- `PROMOTION_REPOSITORY`
- `PROMOTION_GIT_SHA`
- `PROMOTION_REQUEST_REASON`

These values are written into:

- `candidate_selection_report.json`
- `candidate_selection_report.md`

On `--apply`, the selected run also receives tags:

- `promotion_actor`
- `promotion_workflow_run_id`
- `promotion_workflow_name`
- `promotion_repository`
- `promotion_git_sha`
- `promotion_request_reason`
- `promotion_apply_mode=workflow`

Important:

- policy-derived `promotion_reason` remains the selection/policy reason
- human request text is stored separately as `promotion_request_reason`

## Validation

`scripts/validate_candidate_selection_report.py` checks:

- report exists
- `mode` matches expected (`dry_run` or `apply`)
- `comparison_contract.status == valid`
- `baseline_guard.status` is not `failed`
- `selected_candidate` exists
- if expected run id is provided (required for apply): `selected_candidate.run_id` matches
- promotion request reason + actor/workflow metadata exist

## Operator sequence

1. Run Official Experiment with `compare_variants=1`.
2. Copy `promotion_dispatch_payload.json` into Controlled Candidate Promotion.
3. Dry-run (`apply=false`) and review the report artifact.
4. If the selected run matches intent, re-dispatch with `apply=true` and the same ids/reason.
5. Confirm MLflow tags and uploaded report artifacts.

## Related documents

- `docs/promotion.md` — candidate selection policy behavior
- `docs/stage_5_6_status.md` — Stage 5.6 module board
- `docs/stage_5_6_final_verification_report.md` — Stage 5.6 closeout evidence
- `docs/stage_5_6_demo_script.md` — mentor demo walkthrough
- `docs/mentor_review_questions_stage_5_6.md` — mentor review prompts
- `docs/remote_mlflow_evidence_store.md` — remote evidence ownership
- `.github/workflows/promote-candidate.yml` — official apply workflow
- `.github/workflows/run-experiment.yml` — official experiment writer (Module #10)
