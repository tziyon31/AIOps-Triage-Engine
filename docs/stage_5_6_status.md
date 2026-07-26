# Stage 5.6 Status

## Stage intent

Stage 5.6 = **Foundation Lock + Remote MLflow Evidence Store**

Goals:

- keep Application/Core boundaries stable
- move evidence storage off the laptop
- make remote MLflow metadata + artifacts reviewable
- run official GitHub Actions experiments
- perform controlled candidate promotion as MLflow lifecycle tagging only

Non-goals for this stage (do not implement here):

- FastAPI serving
- Kubernetes
- agents
- runtime context providers
- production traffic

## Current verdict

**Stage 5.6 is complete for learning goals and ready for mentor review.**

Evidence package: `docs/stage_5_6_final_verification_report.md`

| Capability | Status |
|---|---|
| Remote MLflow evidence store | verified |
| Official Experiment workflow (Module #10) | verified |
| Promotion dispatch payload | verified |
| Controlled promotion rejection path | verified |
| Controlled promotion happy path (Module #11) | verified |
| `apply=true` mutates MLflow candidate tags only | verified |
| Deployment / runtime traffic | **none** |
| Known limitations | explicit (see below) |

Module #11 promotion means MLflow candidate-status mutation only.
It is **not** production deployment.

Module #12 final verification / mentor review package is **complete**.
Deferred hardening items remain listed as known limitations (Stage 16 candidates), not as unspoken gaps.

---

## One-line ownership reminder

```text
Experiment Manager owns intent.
GitHub Actions owns official execution.
MLflow stores evidence.
Postgres stores metadata.
S3 stores artifacts.
```

---

## Module status board (#1–#12)

| Module | Scope | Status | Notes |
|---|---|---|---|
| #1 | Architecture plan + `smoke_official_run.yaml` | **done** | `docs/remote_mlflow_evidence_store.md` |
| #2 | MLflow Tracking Server Docker image | **done** | `infra/mlflow/` |
| #3 | Deployment readiness + Basic Auth + runbook | **done** | `docs/remote_mlflow_deployment_runbook.md` |
| #4 | EC2 host + Elastic IP + Security Group baseline | **done** | operator-IP restricted SG; HTTP only |
| #5 | AI-assisted PR quality gate | **done** | `.github/pull_request_template.md` + `docs/ai_assisted_change_policy.md`; relies on existing CI gates |
| #6 | Aiven PostgreSQL `mlflow_db` backend | **done** | dedicated DB, separate from `app_db` |
| #7 | S3 artifact destination under `mlflow/` | **done** | server-side destination |
| #8 | Artifact proxy (`mlflow-artifacts:/` + `--serve-artifacts`) | **done** | verified by smoke |
| #9 | IAM Role S3 access (no AWS keys in env file) | **done** | keys must not live in `mlflow.env` |
| #10 | GitHub Actions official experiment writer | **done** | live-verified; OIDC SSH tunnel + official validator |
| #11 | Controlled candidate promotion workflow | **done** | live-verified end-to-end; MLflow candidate mutation only, not deployment |
| #12 | Final verification + mentor review package | **done** | ready for mentor review; deferred hardening listed as known limitations |

Status legend:

- `done` — implemented and verified enough for current stage learning goals
- `partial` — exists but incomplete or known gaps remain
- `not_started` — intentionally not built yet
- `blocked` — cannot proceed due to external dependency
- `needs_audit` — exists operationally but should be reviewed/documented further

---

## Verified remote evidence-store lock

| Item | State |
|---|---|
| EC2 `t4g.small` + Elastic IP | verified |
| Dockerized MLflow | verified |
| GitOps-lite deploy path | verified |
| Aiven `mlflow_db` | verified |
| S3 `mlflow/` destination | verified |
| Artifact proxy | verified |
| Basic Auth + persistent auth DB | verified |
| Non-official smoke run | verified |
| Official CI evidence writer | **verified** (Module #10) |
| Controlled promotion workflow | **verified** (Module #11) |
| Final verification / mentor package | **verified** (Module #12) |
| Stage learning goals complete | **yes** (mentor review pending) |

### Anchor smoke run (non-official)

| Field | Value |
|---|---|
| Experiment | `stage56_remote_mlflow_smoke_proxy2` |
| Experiment ID | `3` |
| Run ID | `1a2b942896ed41f986b5c410404ea3cf` |
| Status | `FINISHED` |
| `official` | `false` |
| Artifact | `verification/remote_mlflow_smoke.txt` |

Details: `docs/remote_mlflow_verification_report.md`

### Anchor official happy-path (Module #11)

| Field | Value |
|---|---|
| Official Experiment | #11 (`targeted`) |
| `comparison_group_id` | `promotion_happy_path_controlled_fixture-4cc59bc8-20260726-121304-25b3d12d` |
| `baseline_run_id` | `1ad2ad1262c04cedbf21953e2ee1b2de` |
| Selected / `current_candidate` | `23821d21be4846f0bf593607e9422b49` |
| Eligible, not selected | `62e087ead4574d9399d85e6c8cbeabc8` |

---

## Local exploratory vs official evidence

| Class | Current state |
|---|---|
| Local exploratory smoke | Exists and verified |
| Official GitHub Actions experiment | Live-verified (Module #10) |
| Official controlled promotion apply | Live-verified (Module #11); MLflow candidate mutation only |

Do not treat laptop smoke runs as promotion source of truth.
A passing official experiment is **evidence only**, not promotion.
A selected candidate is **not** production deployment.

---

## Module #10 / #11 security decision

Self-hosted GitHub runners were **rejected** for this public repository because a compromised workflow could expose a long-lived machine with privileged access.

Selected design:

```text
GitHub-hosted ubuntu-latest
  -> AWS OIDC temporary credentials
  -> temporary SG ingress for runner IP /32 on SSH port 22
  -> SSH tunnel to EC2 localhost:5000
  -> MLflow Basic Auth over the tunnel
  -> always revoke SG rule
```

Constraints:

- MLflow port 5000 remains private on EC2 (not publicly exposed)
- No AWS access keys committed
- No MLflow passwords committed
- Official runs must use committed YAML under `config/experiments/`
- Official promotion apply defaults to dry-run and requires explicit `apply=true`
- Official promotion apply requires `expected_selected_run_id` match

---

## Module #11 notes

**Status: Complete**

Promotion in Module #11 means:

```text
candidate selection
  -> MLflow tags
  -> current_candidate
  -> promotion_report.md
  -> actor / workflow / reason metadata
```

Not FastAPI. Not Kubernetes. Not runtime traffic. Not deployment.

Key controls:

- `.github/workflows/promote-candidate.yml`
- dry-run always runs first
- `apply=true` is explicit
- `expected_selected_run_id` must match selected run
- `scripts/validate_candidate_selection_report.py` gates dry-run and apply reports
- human `promotion_request_reason` does not overwrite policy `promotion_reason`

### Live verification evidence

| Check | Result |
|---|---|
| Official Experiment #11 (`targeted` validation) | succeeded |
| Promotion dispatch payload includes `baseline_run_id` + `recommended_selected_run_id` | verified |
| Controlled Candidate Promotion dry-run selected `good_logistic_regression_1000` | verified |
| `apply=true` wrote MLflow candidate lifecycle tags | verified |
| Selected run became `current_candidate` | verified |
| Non-selected good candidate became `eligible` | verified |
| Weak baseline was not mutated | verified |
| Deployment / runtime traffic | **none** |

Also previously verified:

- rejection path (`no_candidate_selected` when challenger is weaker than baseline)
- dry-run preview can succeed without MLflow mutation
- controlled happy-path fixture: `config/experiments/promotion_happy_path.yaml`

Docs: `docs/controlled_candidate_promotion.md`

---

## Module #12 notes

**Status: Complete / Ready for mentor review**

Deliverables:

- `docs/stage_5_6_final_verification_report.md`
- `docs/mentor_review_questions_stage_5_6.md`
- `docs/stage_5_6_demo_script.md`

Module #12 closes Stage 5.6 by packaging verified evidence and explicit limitations.
It does **not** implement production HTTPS, enterprise RBAC, or deployment.

---

## Known limitations

1. Transport is HTTP on the EC2 host; HTTPS/reverse proxy deferred (Stage 16 candidate).
2. Aiven plan connection limit is low; connection exhaustion was observed during overlapping containers.
3. GitOps-lite may skip rebuild when git SHA matches even if running image tag is stale (Stage 16 candidate).
4. Experiments created before proxy mode keep `s3://` artifact roots forever.
5. No enterprise RBAC yet; Basic Auth only.
6. AI-assisted PR quality gate is a human review contract; it does not automatically detect AI-generated code.
7. Happy-path fixture proves workflow mechanics, not real-world model superiority.
8. Module #10/#11 workflows require repository secrets/OIDC role wiring for live dispatch.
9. Selected `current_candidate` is not production deployment.

---

## CI expectations for Module #5

Existing CI remains the meaningful merge gate:

- `quality` job: dependency install, train-for-tests, `compileall`, deterministic `pytest` (includes architecture-boundary tests, schema/policy tests when present)
- on `main`: pipeline/quality-gate evidence and selected integration jobs

Module #5 does **not** add fake AI detection jobs.
A failed meaningful gate still blocks merge.

---

## Next after Stage 5.6

Recommended mentor-approved follow-ons (not required to call Stage 5.6 learning-complete):

1. Stage 16 security upgrades — HTTPS, retention, connection hygiene, image-tag equality hardening, stronger auth/RBAC
2. Later stages — serving / deployment only after explicit promotion-to-runtime design

---

## Related documents

- `docs/stage_5_6_final_verification_report.md`
- `docs/mentor_review_questions_stage_5_6.md`
- `docs/stage_5_6_demo_script.md`
- `docs/remote_mlflow_evidence_store.md`
- `docs/remote_mlflow_deployment_runbook.md`
- `docs/remote_mlflow_live_verification.md`
- `docs/remote_mlflow_verification_report.md`
- `docs/controlled_candidate_promotion.md`
- `docs/architecture_boundaries.md`
- `docs/ai_assisted_change_policy.md`
- `.github/pull_request_template.md`
- `.github/workflows/run-experiment.yml`
- `.github/workflows/promote-candidate.yml`
