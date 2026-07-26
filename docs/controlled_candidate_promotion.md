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
| `experiment_name` | yes | `aiops-triage/stage-5-6/official-experiments` | MLflow experiment |
| `comparison_group_id` | yes | — | comparison group to evaluate |
| `baseline_run_id` | yes | — | baseline for guard + delta checks |
| `expected_selected_run_id` | yes | — | workflow fails if promote selects another run |
| `apply` | yes | `false` | explicit apply switch |
| `promotion_request_reason` | yes | — | human request reason |
| `allow_non_current_baseline` | yes | `false` | baseline override switch |
| `baseline_override_reason` | no | — | required when override is true |

## Dry-run is default

`apply` defaults to `"false"`.

Every workflow run:

1. always executes promotion **dry-run**
2. validates the dry-run report
3. only if `apply == "true"`, runs `--apply`
4. validates the apply report

This keeps accidental mutation hard.

## Expected selected run id

The workflow always receives `expected_selected_run_id`.

If `promote.py` selects a different run, the job fails.

This prevents “silent surprise selection” during official apply.

`scripts/promote.py` also accepts:

```bash
--expected-selected-run-id <run_id>
```

and exits non-zero on mismatch.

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
- `selected_candidate.run_id == expected_selected_run_id`
- promotion request reason + actor/workflow metadata exist

## Operator sequence

1. Identify a valid comparison group and intended candidate run id.
2. Dispatch **Controlled Candidate Promotion** with `apply=false`.
3. Review dry-run report artifact under `evidence/candidate_selection/`.
4. If the selected run matches intent, dispatch again with `apply=true` and the same ids/reason.
5. Confirm MLflow tags and uploaded report artifacts.

## Related documents

- `docs/promotion.md` — candidate selection policy behavior
- `docs/stage_5_6_status.md` — Stage 5.6 module board
- `docs/remote_mlflow_evidence_store.md` — remote evidence ownership
- `.github/workflows/promote-candidate.yml` — official apply workflow
- `.github/workflows/run-experiment.yml` — official experiment writer (Module #10)
