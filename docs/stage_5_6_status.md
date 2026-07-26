# Stage 5.6 Status

## Stage intent

Stage 5.6 = **Foundation Lock + Remote MLflow Evidence Store**

Goals:

- keep Application/Core boundaries stable
- move evidence storage off the laptop
- make remote MLflow metadata + artifacts reviewable
- prepare for official GitHub Actions execution later

Non-goals for this stage (do not implement here):

- FastAPI serving
- Kubernetes
- agents
- runtime context providers
- production traffic

## Current verdict

**Stage 5.6 is not complete.**

Remote MLflow infrastructure smoke is verified as non-official exploratory evidence.

Module #10 official experiment workflow is **done and live-verified**:
Official Experiment #2 succeeded on GitHub-hosted `ubuntu-latest` using OIDC + temporary SSH ingress + SSH tunnel.

Official promotion workflow (Module #11) remains **not_started**.

A passing official experiment is **evidence only**, not promotion.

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
| #10 | GitHub Actions official experiment writer | **done** | live-verified: Official Experiment #2 succeeded |
| #11 | Official promotion workflow (apply only via Actions) | **not_started** | no official `--apply` automation yet |
| #12 | Hardening: HTTPS, retention, connection limits, GitOps image-tag check | **partial** | HTTP deferred; Aiven connection limit known; GitOps-lite works but stale-image skip needs hardening |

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
| Official CI evidence | **verified** (Official Experiment #2) |
| Stage complete | **no** |

### Anchor local smoke run (non-official)

| Field | Value |
|---|---|
| Experiment | `stage56_remote_mlflow_smoke_proxy2` |
| Experiment ID | `3` |
| Run ID | `1a2b942896ed41f986b5c410404ea3cf` |
| Status | `FINISHED` |
| `official` | `false` |
| Artifact | `verification/remote_mlflow_smoke.txt` |

### Anchor official experiment run (Module #10)

| Field | Value |
|---|---|
| Workflow | `Official Experiment` |
| Workflow run | Official Experiment #2 |
| Result | succeeded |
| Runner | GitHub-hosted `ubuntu-latest` |
| MLflow experiment | `aiops-triage/stage-5-6/official-experiments` |
| MLflow run name | `smoke_logistic_regression` |
| Evidence class | official experiment evidence |
| Promotion? | **No** |

Details: `docs/remote_mlflow_verification_report.md`

---

## Local exploratory vs official evidence

| Class | Current state |
|---|---|
| Local exploratory smoke | Exists and verified |
| Official GitHub Actions experiment | Exists and live-verified (Module #10) |
| Official promotion apply | Not implemented (Module #11) |

Do not treat laptop smoke runs as promotion source of truth.
A passing official experiment is **evidence only**, not promotion.

---

## Module #10 security decision

Self-hosted GitHub runners were **rejected** for this public repository because a compromised workflow could expose a long-lived machine with privileged access.

Selected design (live-verified by Official Experiment #2):

```text
GitHub-hosted ubuntu-latest
  -> AWS OIDC temporary credentials
  -> temporary SG ingress for runner IP /32 on SSH port 22
  -> SSH tunnel to EC2 localhost:5000
  -> MLflow Basic Auth over the tunnel
  -> always revoke SG rule
```

Constraints verified for the successful run:

- MLflow port 5000 remained private on EC2 (not publicly exposed)
- Access used SSH tunnel to `http://127.0.0.1:5000`
- Temporary SSH ingress opened only for the GitHub runner IP
- Temporary SSH ingress revoked at workflow end
- No AWS access keys committed
- No MLflow passwords committed
- Official runs use committed YAML under `config/experiments/`

---

## Known limitations

1. Transport is HTTP on the EC2 host; HTTPS/reverse proxy deferred (Module #12).
2. Aiven plan connection limit is low; connection exhaustion was observed during overlapping containers.
3. GitOps-lite may skip rebuild when git SHA matches even if running image tag is stale (Module #12).
4. Experiments created before proxy mode keep `s3://` artifact roots forever.
5. No enterprise RBAC yet; Basic Auth only.
6. Official promotion automation is not implemented yet (Module #11).
7. AI-assisted PR quality gate is a human review contract; it does not automatically detect AI-generated code.

---

## CI expectations for Module #5

Existing CI remains the meaningful merge gate:

- `quality` job: dependency install, train-for-tests, `compileall`, deterministic `pytest` (includes architecture-boundary tests, schema/policy tests when present)
- on `main`: pipeline/quality-gate evidence and selected integration jobs

Module #5 does **not** add fake AI detection jobs.
A failed meaningful gate still blocks merge.

---

## Next modules

Recommended order:

1. **Module #11** — official promotion workflow
2. **Module #12** remaining hardening — HTTPS, retention policy enforcement, GitOps image-tag equality check, Postgres connection hygiene

---

## Related documents

- `docs/remote_mlflow_evidence_store.md`
- `docs/remote_mlflow_deployment_runbook.md`
- `docs/remote_mlflow_live_verification.md`
- `docs/remote_mlflow_verification_report.md`
- `docs/architecture_boundaries.md`
- `docs/ai_assisted_change_policy.md`
- `.github/pull_request_template.md`
- `.github/workflows/run-experiment.yml`
