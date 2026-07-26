# Stage 5.6 Demo Script

Short walkthrough for mentor review. Target time: ~10 minutes.

## Prep

Have open:

- MLflow UI (operator access path; port `5000` is not public)
- GitHub Actions runs: Official Experiment #11 and Controlled Candidate Promotion
- Docs: `docs/stage_5_6_final_verification_report.md`

Anchor IDs:

| Item | Value |
|---|---|
| Comparison group | `promotion_happy_path_controlled_fixture-4cc59bc8-20260726-121304-25b3d12d` |
| Baseline run | `1ad2ad1262c04cedbf21953e2ee1b2de` |
| Selected / `current_candidate` | `23821d21be4846f0bf593607e9422b49` |
| Eligible, not selected | `62e087ead4574d9399d85e6c8cbeabc8` |

## Script

### 1. Open MLflow

Show the remote tracking server used as the evidence store:

- EC2-hosted MLflow
- PostgreSQL backend metadata
- S3 artifact store via proxy

Say: “This is reviewable evidence, not a deploy target.”

### 2. Show Official Experiment runs

Open the official experiment namespace used by GitHub Actions.

Point to Official Experiment **#11** (`targeted` validation) and the comparison group above.

Say: “GitHub Actions wrote these runs through OIDC + temporary SSH ingress + tunnel. MLflow stayed private.”

### 3. Show comparison group

Filter / open runs sharing:

```text
comparison_group_id =
promotion_happy_path_controlled_fixture-4cc59bc8-20260726-121304-25b3d12d
```

Identify:

- baseline tagged run
- candidate runs
- metrics used by policy

### 4. Show rejected candidate path

Reference a prior promotion dry-run where policy returned `no_candidate_selected`.

Say: “Rejection is a valid preview outcome. Dry-run succeeds without mutating MLflow when no candidate is selected.”

### 5. Show happy-path selected candidate

Open run `23821d21be4846f0bf593607e9422b49` (`good_logistic_regression_1000`).

Show:

- selection / lifecycle tags
- `promotion_report.md` artifact if present
- actor / workflow / reason metadata tags

### 6. Show `current_candidate` tag

Confirm selected run is `current_candidate`.

Also open eligible-not-selected run `62e087ead4574d9399d85e6c8cbeabc8`.

Confirm weak baseline `1ad2ad1262c04cedbf21953e2ee1b2de` was not mutated into candidate lifecycle state incorrectly.

### 7. Show GitHub Actions summaries

Open:

1. Official Experiment job summary → `promotion_dispatch_payload.json` fields (`baseline_run_id`, `recommended_selected_run_id`, `apply: false`)
2. Controlled Candidate Promotion dry-run summary / artifacts
3. Controlled Candidate Promotion `apply=true` summary / artifacts

Say: “Payload is a template. Apply is a second explicit dispatch.”

### 8. Closing line — no deployment

State clearly:

```text
apply=true mutated MLflow candidate lifecycle tags only.
No FastAPI serve.
No Kubernetes rollout.
No runtime traffic change.
Selected candidate ≠ production deployment.
```

Then hand off mentor questions in `docs/mentor_review_questions_stage_5_6.md`.
