# Remote MLflow Verification Report

## Summary

Stage 5.6 remote MLflow evidence-store verification now includes:

1. **Local exploratory smoke** (operator laptop) — infrastructure connectivity
2. **Official GitHub Actions experiment** (Module #10) — workflow-owned evidence

This report records both.

It does **not** mark Stage 5.6 complete.
It does **not** authorize promotion.
A passing official experiment is **evidence only**, not a promotion decision.

---

## Evidence Classification

### A) Local exploratory smoke

| Field | Value |
|---|---|
| Evidence class | Local exploratory smoke |
| Official? | **No** (`official=false`) |
| Producer | Operator laptop |
| Script | `scripts/verify_remote_mlflow.py` |
| GitHub Actions involved? | No |
| Promotion apply performed? | No |

### B) Official GitHub Actions experiment

| Field | Value |
|---|---|
| Evidence class | Official experiment evidence |
| Official? | **Yes** (`official=true`) |
| Producer | GitHub Actions workflow `Official Experiment` |
| Workflow run | Official Experiment #2 |
| Result | succeeded |
| Runner | GitHub-hosted `ubuntu-latest` |
| Promotion apply performed? | **No** |

Official promotion workflow belongs to **Module #11** and remains not started.

---

## Verified Infrastructure Snapshot

Placeholders only. No secrets.

| Component | Verified configuration |
|---|---|
| Compute | EC2 `t4g.small` |
| Network identity | Elastic IP (`<elastic-ip>`) |
| Runtime | Docker container `aiops-mlflow-current` |
| Deploy model | GitOps-lite systemd timer + deploy script |
| Deploy flow | pull `main` → build image → candidate `:5001` → health check → production `:5000` |
| Metadata store | Aiven PostgreSQL dedicated `mlflow_db` (`<mlflow_db_uri>`) |
| Artifact destination | `s3://<s3_bucket>/mlflow/` |
| Artifact access mode | Server proxy (`--serve-artifacts`, `mlflow-artifacts:/...`) |
| Client S3 credentials | Not required |
| EC2 S3 access | IAM Role |
| AWS keys in env file | Must not be present |
| Auth | MLflow Basic Auth enabled |
| Auth DB | SQLite on EC2 persistent storage, mounted into container |
| Network control | Security Group restricted to operator IP |
| Transport | HTTP for now; HTTPS deferred |

---

## Verified Local Exploratory Smoke

| Field | Value |
|---|---|
| Date (UTC context) | 2026-07-22 |
| Experiment name | `stage56_remote_mlflow_smoke_proxy2` |
| Experiment ID | `3` |
| Experiment artifact location | `mlflow-artifacts:/3` |
| Run ID | `1a2b942896ed41f986b5c410404ea3cf` |
| Run name | `stage56_remote_mlflow_smoke` |
| Run status | `FINISHED` |
| Tracking URI shape | `http://<elastic-ip>:5000` |
| Param | `verification_type=remote_mlflow_smoke` |
| Metric | `smoke_success=1.0` |
| Tags | `stage=5.6`, `run_source=manual_remote_smoke`, `official=false`, `verification_target=remote_mlflow_postgres_s3` |
| Artifact | `verification/remote_mlflow_smoke.txt` |

---

## Verified Official Experiment (Module #10)

| Field | Value |
|---|---|
| Date (UTC context) | 2026-07-26 |
| Workflow | `Official Experiment` (`.github/workflows/run-experiment.yml`) |
| Workflow run | Official Experiment #2 |
| Result | succeeded |
| Runner | GitHub-hosted `ubuntu-latest` |
| MLflow experiment | `aiops-triage/stage-5-6/official-experiments` |
| MLflow run name | `smoke_logistic_regression` |
| Evidence class | Official experiment evidence |
| Promotion? | **No** — evidence only |

### Security model used by the official run

Self-hosted runners were **rejected** because this repository is public.

Selected path:

```text
GitHub-hosted ubuntu-latest
  -> AWS OIDC temporary credentials
  -> temporary SG ingress for runner IP /32 on SSH port 22
  -> SSH tunnel to EC2 localhost:5000
  -> MLflow Basic Auth over the tunnel
  -> always revoke SG rule
```

Verified constraints for this run:

- MLflow port `5000` was **not** exposed publicly
- Access used SSH tunnel to `http://127.0.0.1:5000`
- Temporary SSH ingress was opened only for the GitHub runner IP
- Temporary SSH ingress was revoked at the end of the workflow

### What official evidence means

- Official experiment = workflow-owned, reviewable evidence in remote MLflow
- Official experiment ≠ promotion
- Candidate selection / `--apply` remains Module #11

---

## What This Proves

PASS conditions demonstrated:

1. Remote MLflow accepts authenticated client traffic
2. Metadata is stored in Aiven `mlflow_db`
3. Artifact proxy (`mlflow-artifacts:/...`) works for new experiments
4. Local exploratory smoke can verify infra without AWS keys on the laptop
5. Official GitHub Actions experiment can write remote evidence through OIDC + SSH tunnel
6. Temporary SG ingress can be granted and revoked per workflow run
7. Official evidence can be produced without exposing MLflow port 5000 publicly

## What This Does Not Prove

Not proven / not claimed:

1. Official promotion apply audit trail (Module #11)
2. HTTPS / reverse-proxy hardening
3. Retention lifecycle enforcement for durable promotion evidence
4. Multi-operator RBAC
5. Production runtime DecisionService traffic
6. Stage 5.6 completion

---

## Replay Notes (placeholders)

### Local exploratory smoke

```bash
export MLFLOW_TRACKING_URI="http://<elastic-ip>:5000"
export MLFLOW_TRACKING_USERNAME="<admin-or-operator-user>"
export MLFLOW_TRACKING_PASSWORD="<password>"
export MLFLOW_EXPERIMENT_NAME="stage56_remote_mlflow_smoke_proxy2"

.venv/bin/python scripts/verify_remote_mlflow.py
```

### Official experiment

Use GitHub Actions → **Official Experiment** → `workflow_dispatch` with a committed YAML under `config/experiments/` (for example `config/experiments/smoke_official_run.yaml`) and an explicit `run_reason`.

Do not paste secrets into documentation or commit logs.

---

## Related Documents

- `docs/remote_mlflow_live_verification.md` — checklist and topology
- `docs/remote_mlflow_evidence_store.md` — architecture
- `docs/stage_5_6_status.md` — module status board
- `.github/workflows/run-experiment.yml` — official experiment workflow
