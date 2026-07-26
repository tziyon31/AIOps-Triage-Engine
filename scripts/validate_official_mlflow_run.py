from __future__ import annotations

import os
import sys

from mlflow.tracking import MlflowClient


REQUIRED_TAGS = (
    "official",
    "source",
    "run_source",
    "git_sha",
    "workflow_run_id",
    "workflow_name",
    "actor",
    "repository",
    "run_reason",
    "experiment_config_path",
    "dataset_hash",
    "config_hash",
    "artifact_version",
)

REQUIRED_METRICS = (
    "combined_accuracy",
    "f1_macro",
    "offline_decision_latency_p50_ms",
    "offline_decision_latency_p95_ms",
    "policy_block_count",
    "llm_fallback_count",
)


def _env(*names: str) -> str:
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip():
            return value.strip()
    return ""


def _require_env(*names: str) -> str:
    value = _env(*names)
    if not value:
        joined = " / ".join(names)
        raise SystemExit(f"Missing required environment variable: {joined}")
    return value


def _artifact_paths(client: MlflowClient, run_id: str) -> set[str]:
    paths: set[str] = set()

    def walk(path: str = "") -> None:
        for item in client.list_artifacts(run_id, path):
            if item.is_dir:
                walk(item.path)
            else:
                paths.add(item.path)

    walk()
    return paths


def main() -> int:
    tracking_uri = _require_env("MLFLOW_TRACKING_URI")
    experiment_name = _require_env("MLFLOW_EXPERIMENT_NAME")
    workflow_run_id = _require_env(
        "LOG_TRIAGE_WORKFLOW_RUN_ID",
        "GITHUB_RUN_ID",
    )
    git_sha = _require_env("LOG_TRIAGE_GIT_SHA", "GITHUB_SHA")

    client = MlflowClient(tracking_uri=tracking_uri)
    experiment = client.get_experiment_by_name(experiment_name)

    if experiment is None:
        raise SystemExit(f"Experiment not found: {experiment_name}")

    filter_string = (
        "tags.official = 'true' "
        f"and tags.workflow_run_id = '{workflow_run_id}' "
        f"and tags.git_sha = '{git_sha}'"
    )

    runs = client.search_runs(
        experiment_ids=[experiment.experiment_id],
        filter_string=filter_string,
        order_by=["attributes.start_time DESC"],
        max_results=50,
    )

    if not runs:
        raise SystemExit(
            "No official MLflow run found matching "
            f"official=true, workflow_run_id={workflow_run_id}, git_sha={git_sha}"
        )

    failures: list[str] = []
    matching_run_ids: list[str] = []

    for run in runs:
        run_id = run.info.run_id
        matching_run_ids.append(run_id)
        tags = run.data.tags
        metrics = run.data.metrics

        for tag_name in REQUIRED_TAGS:
            if tag_name not in tags or not str(tags[tag_name]).strip():
                failures.append(f"{run_id}: missing tag '{tag_name}'")

        if tags.get("official") != "true":
            failures.append(f"{run_id}: official tag is not 'true'")
        if tags.get("source") != "github_actions":
            failures.append(f"{run_id}: source tag is not 'github_actions'")
        if tags.get("run_source") != "github_actions":
            failures.append(f"{run_id}: run_source tag is not 'github_actions'")
        if tags.get("workflow_run_id") != workflow_run_id:
            failures.append(f"{run_id}: workflow_run_id mismatch")
        if tags.get("git_sha") != git_sha:
            failures.append(f"{run_id}: git_sha mismatch")

        for metric_name in REQUIRED_METRICS:
            if metric_name not in metrics:
                failures.append(f"{run_id}: missing metric '{metric_name}'")

        artifact_paths = _artifact_paths(client, run_id)
        has_decision_artifact = any(
            path == "decision_artifact"
            or path.startswith("decision_artifact/")
            for path in artifact_paths
        )
        has_promotion_report = "promotion_report.md" in artifact_paths

        if not has_decision_artifact:
            failures.append(f"{run_id}: missing artifact path 'decision_artifact'")
        if not has_promotion_report:
            failures.append(f"{run_id}: missing artifact 'promotion_report.md'")

        # Passing official experiment is evidence only — never a promotion decision.
        if tags.get("candidate_status") not in {None, "", "not_evaluated"}:
            failures.append(
                f"{run_id}: candidate_status unexpectedly "
                f"'{tags.get('candidate_status')}' (must remain not_evaluated)"
            )

    print("Official MLflow evidence validation")
    print(f"experiment_name={experiment_name}")
    print(f"matching_run_count={len(matching_run_ids)}")
    print(f"matching_run_ids={','.join(matching_run_ids)}")
    print(f"workflow_run_id={workflow_run_id}")
    print(f"git_sha={git_sha}")

    if failures:
        print("VALIDATION FAILED")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("VALIDATION PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
