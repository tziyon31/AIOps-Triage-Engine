# Mentor Review Questions — Stage 5.6

Use with: `docs/stage_5_6_final_verification_report.md` and `docs/stage_5_6_demo_script.md`.

## Boundary clarity

1. Is the boundary between **official experiment** (evidence writing) and **promotion decision** (candidate selection / tagging) clear?
2. Is it clear that a passing Official Experiment is evidence only and does not select or deploy a candidate?

## Evidence store vs deployment

3. Is MLflow being used as an **evidence store** rather than a deployment system?
4. Is it acceptable that `apply=true` mutates only MLflow candidate lifecycle tags (`current_candidate`, eligible/rejected-style tags, `promotion_report.md`) and performs **no** deployment?

## Apply controls

5. Is `apply=true` sufficiently guarded (dry-run default, explicit apply, expected selected run id match, report validation)?
6. Is treating dry-run `no_candidate_selected` as a successful preview the right UX, while failing hard when `apply=true` cannot select?

## Fixture honesty

7. Is the weak-baseline happy-path fixture (`config/experiments/promotion_happy_path.yaml`) acceptable as **workflow verification**, as long as it is not framed as production model quality?

## Production readiness gap

8. What would be expected before production deployment that Stage 5.6 intentionally does **not** provide?
9. What security upgrades should move to **Stage 16** (for example HTTPS, tighter network posture, stronger auth/RBAC, retention, connection hygiene, image-tag equality hardening)?

## Suggested mentor verdict options

- Approve Stage 5.6 learning closure as documented
- Approve with follow-ups deferred to Stage 16
- Request changes before calling Stage 5.6 complete
