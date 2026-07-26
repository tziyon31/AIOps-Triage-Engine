# Stage 5.6 Final Verification Report

## Final status

**Stage 5.6 is complete for its learning goals and ready for mentor review.**

This package proves the remote evidence store, official experiment writer, promotion dispatch payload, and controlled candidate promotion (rejection + happy path) work end-to-end.

It does **not** claim production deployment readiness.
It does **not** claim HTTPS, enterprise RBAC, or Model Registry promotion.
`apply=true` mutates **MLflow candidate lifecycle tags only**.

---

## Stage 5.6 purpose

Stage 5.6 = **Foundation Lock + Remote MLflow Evidence Store**

Goals verified here:

- keep Application/Core boundaries stable
- store experiment evidence remotely (not on a laptop filesystem)
- run official experiments from GitHub Actions
- select / tag candidates through a controlled promotion workflow
- keep deployment out of scope

Non-goals (still out of scope):

- FastAPI serving
- Kubernetes rollout
- runtime traffic
- agents / production context providers
- public MLflow exposure

Ownership reminder:

```text
Experiment Manager owns intent.
GitHub Actions owns official execution.
MLflow stores evidence.
Postgres stores metadata.
S3 stores artifacts.
```

---

## Architecture decisions

| Decision | Choice | Why |
|---|---|---|
| Evidence store | Remote MLflow on EC2 | Reviewable params/metrics/tags/artifacts without laptop state |
| Metadata | Aiven PostgreSQL `mlflow_db` | Dedicated backend, separate from app DB |
| Artifacts | S3 under `mlflow/` via server proxy | Clients do not need S3 credentials |
| Official execution | GitHub-hosted `ubuntu-latest` | Avoid long-lived self-hosted runner blast radius |
| Access path | AWS OIDC + temporary SG `/32` SSH + tunnel to `127.0.0.1:5000` | MLflow stays private; credentials are short-lived |
| Promotion meaning | MLflow candidate lifecycle tags | Selection ≠ deployment |
| Apply safety | Dry-run default; explicit `apply=true` + expected run id | Accidental mutation is hard |

```text
Official Experiment (Module #10)
  -> comparison group + promotion_dispatch_payload.json
  -> Controlled Candidate Promotion dry-run (Module #11)
  -> optional explicit apply=true
  -> MLflow tags / current_candidate / promotion_report.md
  -> STOP (no deployment)
```

---

## Remote evidence store

Verified topology:

```text
EC2 t4g.small + Elastic IP
  Dockerized MLflow Tracking Server
        |
        +--> Aiven PostgreSQL / mlflow_db  (metadata)
        +--> S3 artifact store under mlflow/ (via --serve-artifacts)
```

Also verified earlier (non-official smoke):

| Field | Value |
|---|---|
| Experiment | `stage56_remote_mlflow_smoke_proxy2` |
| Run ID | `1a2b942896ed41f986b5c410404ea3cf` |
| `official` | `false` |

Details: `docs/remote_mlflow_verification_report.md`

---

## Official experiment evidence

Module #10 writer: `.github/workflows/run-experiment.yml`

Verified:

- committed experiment YAML under `config/experiments/`
- GitHub Actions OIDC → temporary AWS credentials
- temporary SSH ingress for runner IP `/32`
- MLflow reached through SSH tunnel from the GitHub runner (port `5000` not public)
- Official Experiment **#11** succeeded with `validation_profile=targeted`
- fixture config: `config/experiments/promotion_happy_path.yaml`

Anchor comparison group from Official Experiment #11:

| Field | Value |
|---|---|
| `comparison_group_id` | `promotion_happy_path_controlled_fixture-4cc59bc8-20260726-121304-25b3d12d` |
| `baseline_run_id` | `1ad2ad1262c04cedbf21953e2ee1b2de` |

A passing official experiment is **evidence only**, not promotion.

---

## Controlled promotion evidence

Module #11 workflow: `.github/workflows/promote-candidate.yml`

Promotion dispatch payload (built after Official Experiment):

- includes `baseline_run_id`
- includes `recommended_selected_run_id`
- defaults `apply` to `"false"`
- is a request template, not approval and not automatic apply

Guards:

- dry-run always runs first
- `apply=true` is explicit
- `apply=true` requires matching `expected_selected_run_id`
- `scripts/validate_candidate_selection_report.py` gates reports
- human `promotion_request_reason` does not overwrite policy `promotion_reason`

---

## Rejection path evidence

Previously verified:

- challenger weaker than baseline → `no_candidate_selected`
- dry-run preview can succeed with **no** MLflow mutation
- `apply=false` + promote exit `2` is treated as successful preview

This proves promotion policy can refuse selection without writing lifecycle tags.

---

## Happy-path fixture evidence

Controlled fixture (workflow verification only, not production quality claim):

```text
config/experiments/promotion_happy_path.yaml
```

Live result:

| Role | Variant / outcome | Run ID |
|---|---|---|
| Weak baseline | not mutated | `1ad2ad1262c04cedbf21953e2ee1b2de` |
| Selected / `current_candidate` | `good_logistic_regression_1000` | `23821d21be4846f0bf593607e9422b49` |
| Eligible, not selected | other good LR candidate | `62e087ead4574d9399d85e6c8cbeabc8` |

Also verified:

- dry-run selected `good_logistic_regression_1000`
- `apply=true` wrote MLflow candidate lifecycle tags
- selected run became `current_candidate`
- non-selected good candidate became `eligible`
- weak baseline was not mutated
- **no deployment occurred**

---

## Security / access model

```text
GitHub-hosted ubuntu-latest
  -> AWS OIDC temporary credentials
  -> temporary SG ingress for runner IP /32 on SSH port 22
  -> SSH tunnel to EC2 localhost:5000
  -> MLflow Basic Auth over the tunnel
  -> always revoke SG rule
```

Constraints held:

- no self-hosted runners for this public repo path
- MLflow port `5000` remains private
- no AWS keys or MLflow passwords committed
- official configs must be committed YAML
- `apply=true` is explicit and guarded

---

## Cost / performance notes

- EC2 `t4g.small` is sufficient for evidence-store learning traffic
- Aiven plan connection limit is low; overlapping containers can exhaust connections
- Official Experiment default validation profile is `targeted` to keep CI cost/time bounded
- MLflow workers default to `1` on the host start path to reduce connection pressure

---

## Known limitations

These remain explicit and do **not** disappear because Stage 5.6 learning goals are met:

1. Transport on EC2 is still HTTP; HTTPS / reverse proxy deferred (Stage 16 candidate).
2. Aiven connection limit remains an operational constraint.
3. GitOps-lite can skip rebuild when git SHA matches even if image tag is stale.
4. Experiments created before proxy mode keep `s3://` artifact roots forever.
5. Auth is Basic Auth only; no enterprise RBAC.
6. Happy-path fixture proves workflow mechanics, not real-world model superiority.
7. Selected `current_candidate` is not production deployment.
8. No Model Registry stage transitions, FastAPI serving, or Kubernetes rollout in this stage.

---

## Mentor review questions

See `docs/mentor_review_questions_stage_5_6.md`.

Demo walkthrough: `docs/stage_5_6_demo_script.md`.

---

## Related documents

- `docs/stage_5_6_status.md`
- `docs/controlled_candidate_promotion.md`
- `docs/remote_mlflow_evidence_store.md`
- `docs/remote_mlflow_verification_report.md`
- `docs/remote_mlflow_live_verification.md`
- `.github/workflows/run-experiment.yml`
- `.github/workflows/promote-candidate.yml`
