from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import mlflow
from mlflow.tracking import MlflowClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.compare_runs import (
    build_comparison_contract,
    filter_complete_runs,
    normalize_run,
    validate_controlled_variables,
)
from src.log_triage.candidate_selection import (
    DEFAULT_CANDIDATE_SELECTION_POLICY_PATH,
    compare_to_baseline,
    evaluate_candidate_run,
    load_candidate_selection_policy,
    read_metric,
)
from src.log_triage.promotion_evidence import (
    DEFAULT_PROMOTION_EVIDENCE_CONTRACT_PATH,
    load_promotion_evidence_contract,
    validate_promotion_evidence,
)


DEFAULT_OUTPUT_DIR = "evidence/candidate_selection"

DEFAULT_CURRENT_CANDIDATE_STATE_PATH = (
    "evidence/candidate_selection/current_candidate.json"
)

DEFAULT_CANDIDATE_SELECTION_EVENTS_PATH = (
    "evidence/candidate_selection/candidate_selection_events.jsonl"
)

PROMOTION_METADATA_FIELDS = (
    "promotion_actor",
    "promotion_workflow_run_id",
    "promotion_workflow_name",
    "promotion_repository",
    "promotion_git_sha",
    "promotion_request_reason",
)

PROMOTION_METADATA_ENV = {
    "promotion_actor": ("PROMOTION_ACTOR",),
    "promotion_workflow_run_id": ("PROMOTION_WORKFLOW_RUN_ID",),
    "promotion_workflow_name": ("PROMOTION_WORKFLOW_NAME",),
    "promotion_repository": ("PROMOTION_REPOSITORY",),
    "promotion_git_sha": ("PROMOTION_GIT_SHA",),
    "promotion_request_reason": ("PROMOTION_REQUEST_REASON",),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Select a candidate run from a valid MLflow comparison group."
    )

    parser.add_argument(
        "--experiment-name",
        default="log-triage-decision-engine",
        help="MLflow experiment name.",
    )
    parser.add_argument(
        "--comparison-group-id",
        required=True,
        help="comparison_group_id to evaluate.",
    )
    parser.add_argument(
        "--baseline-run-id",
        required=True,
        help="Baseline MLflow run id. Required to avoid promoting without baseline.",
    )
    parser.add_argument(
        "--candidate-policy-path",
        default=DEFAULT_CANDIDATE_SELECTION_POLICY_PATH,
        help="Candidate selection policy YAML path.",
    )
    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for candidate selection report outputs.",
    )
    parser.add_argument(
        "--current-candidate-state-path",
        default=DEFAULT_CURRENT_CANDIDATE_STATE_PATH,
        help="Path to write the current candidate state file when --apply is used.",
    )
    parser.add_argument(
        "--candidate-selection-events-path",
        default=DEFAULT_CANDIDATE_SELECTION_EVENTS_PATH,
        help="Path to append candidate lifecycle events when --apply is used.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually tag the selected MLflow run. Default is dry-run.",
    )
    parser.add_argument(
        "--allow-non-current-baseline",
        action="store_true",
        help=(
            "Allow baseline-run-id that does not match the current candidate. "
            "Requires --baseline-override-reason."
        ),
    )
    parser.add_argument(
        "--baseline-override-reason",
        default=None,
        help="Required reason when using --allow-non-current-baseline.",
    )
    parser.add_argument(
        "--promotion-evidence-contract-path",
        default=DEFAULT_PROMOTION_EVIDENCE_CONTRACT_PATH,
        help="Promotion evidence contract YAML path.",
    )
    parser.add_argument(
        "--expected-selected-run-id",
        default=None,
        help=(
            "If set, fail unless the selected candidate run_id matches this value. "
            "Used by the controlled GitHub Actions promotion workflow."
        ),
    )
    parser.add_argument(
        "--promotion-actor",
        default=None,
        help="Actor who requested promotion. Falls back to PROMOTION_ACTOR.",
    )
    parser.add_argument(
        "--promotion-workflow-run-id",
        default=None,
        help=(
            "GitHub Actions workflow run id. "
            "Falls back to PROMOTION_WORKFLOW_RUN_ID."
        ),
    )
    parser.add_argument(
        "--promotion-workflow-name",
        default=None,
        help=(
            "GitHub Actions workflow name. "
            "Falls back to PROMOTION_WORKFLOW_NAME."
        ),
    )
    parser.add_argument(
        "--promotion-repository",
        default=None,
        help="Repository identity. Falls back to PROMOTION_REPOSITORY.",
    )
    parser.add_argument(
        "--promotion-git-sha",
        default=None,
        help="Git SHA for this promotion request. Falls back to PROMOTION_GIT_SHA.",
    )
    parser.add_argument(
        "--promotion-request-reason",
        default=None,
        help=(
            "Human reason for the promotion request. "
            "Falls back to PROMOTION_REQUEST_REASON. "
            "Does not overwrite policy-derived promotion_reason."
        ),
    )

    return parser.parse_args()


def _env_first(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def resolve_promotion_metadata(args: argparse.Namespace) -> dict[str, str | None]:
    metadata: dict[str, str | None] = {}

    for field in PROMOTION_METADATA_FIELDS:
        cli_value = getattr(args, field, None)
        if cli_value is not None and str(cli_value).strip():
            metadata[field] = str(cli_value).strip()
            continue
        metadata[field] = _env_first(*PROMOTION_METADATA_ENV[field])

    return metadata


def assert_expected_selected_run_id(
    *,
    selected_candidate: dict[str, Any] | None,
    expected_selected_run_id: str | None,
) -> None:
    if expected_selected_run_id is None or not str(expected_selected_run_id).strip():
        return

    expected = str(expected_selected_run_id).strip()

    if selected_candidate is None:
        raise SystemExit(
            "Expected selected run_id "
            f"{expected}, but no candidate was selected."
        )

    actual = selected_candidate["run_id"]
    if actual != expected:
        raise SystemExit(
            "Selected candidate run_id mismatch: "
            f"expected={expected} actual={actual}"
        )


def get_experiment_id(experiment_name: str) -> str:
    experiment = mlflow.get_experiment_by_name(experiment_name)

    if experiment is None:
        raise SystemExit(f"Experiment not found: {experiment_name}")

    return experiment.experiment_id


def load_comparison_group_runs(
    *,
    experiment_id: str,
    comparison_group_id: str,
) -> list[dict[str, Any]]:
    runs_df = mlflow.search_runs(
        experiment_ids=[experiment_id],
        filter_string=f"tags.comparison_group_id = '{comparison_group_id}'",
        output_format="pandas",
    )

    if runs_df.empty:
        return []

    return [
        normalize_run(row)
        for _, row in runs_df.iterrows()
    ]


def normalize_mlflow_run_object(run: Any) -> dict[str, Any]:
    tags = dict(run.data.tags)
    metrics = dict(run.data.metrics)
    params = dict(run.data.params)

    def tag(name: str, default: str = "unknown") -> str:
        return str(tags.get(name, default))

    return {
        "run_id": run.info.run_id,
        "run_name": tag("mlflow.runName"),
        "status": run.info.status,
        "start_time": str(run.info.start_time),
        "tags": {
            "variant_name": tag("variant_name"),
            "variant_type": tag("variant_type"),
            "comparison_type": tag("comparison_type"),
            "changed_variable": tag("changed_variable"),
            "controlled_variables": tag("controlled_variables", ""),
            "comparison_group_id": tag("comparison_group_id"),
            "experiment_name": tag("experiment_name"),
            "experiment_config_path": tag("experiment_config_path"),
            "experiment_config_sha256": tag("experiment_config_sha256"),
            "split_sha256": tag("split_sha256"),
            "train_split_sha256": tag("train_split_sha256"),
            "test_split_sha256": tag("test_split_sha256"),
            "feature_pipeline_name": tag("feature_pipeline_name"),
            "feature_pipeline_sha256": tag("feature_pipeline_sha256"),
            "vectorizer_name": tag("vectorizer_name"),
            "model_family": tag("model_family"),
            "baseline": tag("baseline", ""),
            "variant_role": tag("variant_role", ""),
            "baseline_variant_name": tag("baseline_variant_name", ""),
            "policy_sha256": tag("policy_sha256"),
            "training_data_sha256": tag("training_data_sha256"),
            "evaluation_code_sha256": tag("evaluation_code_sha256"),
        },
        "params": params,
        "metrics": metrics,
    }


def load_baseline_run(baseline_run_id: str) -> dict[str, Any]:
    try:
        run = mlflow.get_run(baseline_run_id)
    except Exception as error:
        raise SystemExit(
            f"Baseline run not found: {baseline_run_id}. Error: {error}"
        ) from error

    return normalize_mlflow_run_object(run)


def result_passed(result: dict[str, Any], policy: dict[str, Any]) -> bool:
    return (
        result.get("decision") == policy["decisions"]["pass"]
        or result.get("status") == "passed"
    )


def list_mlflow_artifact_paths(
    *,
    run_id: str,
    path: str = "",
) -> list[str]:
    client = MlflowClient()
    artifacts = []

    for artifact in client.list_artifacts(run_id, path):
        if artifact.is_dir:
            artifacts.extend(
                list_mlflow_artifact_paths(
                    run_id=run_id,
                    path=artifact.path,
                )
            )
        else:
            artifacts.append(artifact.path)

    return artifacts


def load_full_run_for_evidence(run_id: str) -> dict[str, Any]:
    run = mlflow.get_run(run_id)

    return {
        "run_id": run.info.run_id,
        "params": dict(run.data.params),
        "metrics": dict(run.data.metrics),
        "tags": dict(run.data.tags),
    }


def build_promotion_evidence_result(
    *,
    run_id: str,
    contract: dict[str, Any],
) -> dict[str, Any]:
    full_run = load_full_run_for_evidence(run_id)
    artifact_paths = list_mlflow_artifact_paths(run_id=run_id)

    # Include basenames so nested MLflow paths such as
    # decision_artifact/<id>/manifest.json satisfy required_artifacts.
    artifact_paths_for_validation = list(
        {
            *artifact_paths,
            *[Path(path).name for path in artifact_paths],
        }
    )

    return validate_promotion_evidence(
        run=full_run,
        artifact_paths=artifact_paths_for_validation,
        contract=contract,
    )


def summarize_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": run["run_id"],
        "run_name": run.get("run_name", "unknown"),
        "variant_name": run["tags"].get("variant_name", "unknown"),
        "model_family": run["tags"].get("model_family", "unknown"),
        "metrics": {
            "f1_macro": read_metric(run, "f1_macro"),
            "combined_weakest_class_recall": read_metric(
                run,
                "combined_weakest_class_recall",
            ),
            "low_confidence_rate": read_metric(run, "low_confidence_rate"),
            "approval_required_rate": read_metric(
                run,
                "approval_required_rate",
            ),
            "offline_decision_latency_p95_ms": read_metric(
                run,
                "offline_decision_latency_p95_ms",
            ),
        },
    }


def candidate_sort_key(candidate: dict[str, Any]) -> tuple:
    run = candidate["run"]

    f1_macro = read_metric(run, "f1_macro")
    latency_p95 = read_metric(run, "offline_decision_latency_p95_ms")
    low_confidence_rate = read_metric(run, "low_confidence_rate")
    approval_required_rate = read_metric(run, "approval_required_rate")

    return (
        -(f1_macro if f1_macro is not None else float("-inf")),
        latency_p95 if latency_p95 is not None else float("inf"),
        low_confidence_rate if low_confidence_rate is not None else float("inf"),
        approval_required_rate if approval_required_rate is not None else float("inf"),
        str(run.get("start_time", "")),
        run["run_id"],
    )


def evaluate_candidates(
    *,
    candidate_runs: list[dict[str, Any]],
    baseline_run: dict[str, Any],
    policy: dict[str, Any],
    promotion_evidence_contract: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    evaluations = []

    for run in candidate_runs:
        if run["run_id"] == baseline_run["run_id"]:
            evaluations.append(
                {
                    "run": run,
                    "run_summary": summarize_run(run),
                    "eligible": False,
                    "decision": "candidate_rejected",
                    "reason": "candidate_is_baseline_run",
                    "policy_result": None,
                    "baseline_result": None,
                    "promotion_evidence_result": None,
                }
            )
            continue

        policy_result = evaluate_candidate_run(run=run, policy=policy)
        baseline_result = compare_to_baseline(
            candidate_run=run,
            baseline_run=baseline_run,
            policy=policy,
        )

        evidence_result = None
        evidence_passed = True

        if promotion_evidence_contract is not None:
            evidence_result = build_promotion_evidence_result(
                run_id=run["run_id"],
                contract=promotion_evidence_contract,
            )
            evidence_passed = evidence_result["status"] == "passed"

        policy_passed = result_passed(policy_result, policy)
        baseline_passed = result_passed(baseline_result, policy)

        eligible = policy_passed and baseline_passed and evidence_passed

        reasons = []
        if not policy_passed:
            reasons.append(policy_result.get("reason", "policy_failed"))
        if not baseline_passed:
            reasons.append(baseline_result.get("reason", "baseline_failed"))
        if not evidence_passed:
            reasons.append("promotion_evidence_contract_failed")

        evaluations.append(
            {
                "run": run,
                "run_summary": summarize_run(run),
                "eligible": eligible,
                "decision": (
                    "candidate_ready"
                    if eligible
                    else "candidate_rejected"
                ),
                "reason": (
                    "candidate_policy_and_baseline_passed"
                    if eligible
                    else "; ".join(reasons)
                ),
                "policy_result": policy_result,
                "baseline_result": baseline_result,
                "promotion_evidence_result": evidence_result,
            }
        )

    return evaluations


def select_candidate(
    candidate_evaluations: list[dict[str, Any]],
) -> dict[str, Any] | None:
    eligible_candidates = [
        candidate
        for candidate in candidate_evaluations
        if candidate["eligible"]
    ]

    if not eligible_candidates:
        return None

    return sorted(eligible_candidates, key=candidate_sort_key)[0]


def find_current_candidate_run_ids(*, experiment_id: str) -> list[str]:
    runs_df = mlflow.search_runs(
        experiment_ids=[experiment_id],
        filter_string="tags.current_candidate = 'true'",
        output_format="pandas",
    )

    if runs_df.empty or "run_id" not in runs_df.columns:
        return []

    return [
        str(run_id)
        for run_id in runs_df["run_id"].tolist()
    ]


def build_baseline_guard(
    *,
    baseline_run_id: str,
    current_candidate_run_ids: list[str],
    allow_non_current_baseline: bool = False,
    baseline_override_reason: str | None = None,
) -> dict[str, Any]:
    if not current_candidate_run_ids:
        return {
            "status": "passed",
            "mode": "bootstrap_no_current_candidate",
            "reason": "no_current_candidate_exists",
            "baseline_run_id": baseline_run_id,
            "current_candidate_run_ids": [],
            "allow_non_current_baseline": allow_non_current_baseline,
            "baseline_override_reason": baseline_override_reason,
        }

    if len(current_candidate_run_ids) > 1:
        return {
            "status": "failed",
            "mode": "ambiguous_current_candidate",
            "reason": "multiple_current_candidates_found",
            "baseline_run_id": baseline_run_id,
            "current_candidate_run_ids": current_candidate_run_ids,
            "allow_non_current_baseline": allow_non_current_baseline,
            "baseline_override_reason": baseline_override_reason,
        }

    current_candidate_run_id = current_candidate_run_ids[0]

    if baseline_run_id == current_candidate_run_id:
        return {
            "status": "passed",
            "mode": "baseline_matches_current_candidate",
            "reason": "baseline_run_id_matches_current_candidate",
            "baseline_run_id": baseline_run_id,
            "current_candidate_run_ids": current_candidate_run_ids,
            "allow_non_current_baseline": allow_non_current_baseline,
            "baseline_override_reason": baseline_override_reason,
        }

    if allow_non_current_baseline and baseline_override_reason:
        return {
            "status": "passed_with_override",
            "mode": "non_current_baseline_override",
            "reason": "non_current_baseline_allowed_with_explicit_reason",
            "baseline_run_id": baseline_run_id,
            "current_candidate_run_ids": current_candidate_run_ids,
            "allow_non_current_baseline": allow_non_current_baseline,
            "baseline_override_reason": baseline_override_reason,
        }

    return {
        "status": "failed",
        "mode": "baseline_mismatch",
        "reason": "baseline_run_id_does_not_match_current_candidate",
        "baseline_run_id": baseline_run_id,
        "current_candidate_run_ids": current_candidate_run_ids,
        "allow_non_current_baseline": allow_non_current_baseline,
        "baseline_override_reason": baseline_override_reason,
    }


def build_candidate_lifecycle_plan(
    *,
    selected_run_id: str | None,
    current_candidate_run_ids: list[str],
) -> dict[str, Any]:
    if selected_run_id is None:
        return {
            "new_current_candidate_run_id": None,
            "previous_current_candidate_run_ids": current_candidate_run_ids,
            "superseded_run_ids": [],
            "already_current": False,
        }

    superseded_run_ids = [
        run_id
        for run_id in current_candidate_run_ids
        if run_id != selected_run_id
    ]

    return {
        "new_current_candidate_run_id": selected_run_id,
        "previous_current_candidate_run_ids": current_candidate_run_ids,
        "superseded_run_ids": superseded_run_ids,
        "already_current": (
            selected_run_id in current_candidate_run_ids
            and not superseded_run_ids
        ),
    }


def build_candidate_status_transition(
    *,
    evaluation: dict[str, Any],
    selected_run_id: str | None,
    baseline_run_id: str,
) -> dict[str, Any]:
    run_summary = evaluation["run_summary"]
    run_id = run_summary["run_id"]

    if run_id == baseline_run_id and run_id != selected_run_id:
        return {
            "run_id": run_id,
            "variant_name": run_summary.get("variant_name", "unknown"),
            "action": "skip",
            "new_candidate_status": None,
            "promotion_reason": "baseline_run_status_not_changed",
            "candidate": None,
            "current_candidate": None,
        }

    if selected_run_id is not None and run_id == selected_run_id:
        return {
            "run_id": run_id,
            "variant_name": run_summary.get("variant_name", "unknown"),
            "action": "update",
            "new_candidate_status": "selected",
            "promotion_reason": evaluation.get(
                "reason",
                "candidate_policy_and_baseline_passed",
            ),
            "candidate": "true",
            "current_candidate": "true",
        }

    if evaluation.get("eligible") is True:
        return {
            "run_id": run_id,
            "variant_name": run_summary.get("variant_name", "unknown"),
            "action": "update",
            "new_candidate_status": "eligible",
            "promotion_reason": "eligible_but_not_selected_better_candidate_exists",
            "candidate": "false",
            "current_candidate": "false",
        }

    return {
        "run_id": run_id,
        "variant_name": run_summary.get("variant_name", "unknown"),
        "action": "update",
        "new_candidate_status": "rejected",
        "promotion_reason": evaluation.get("reason", "candidate_rejected"),
        "candidate": "false",
        "current_candidate": "false",
    }


def build_candidate_status_transitions(
    *,
    candidate_evaluations: list[dict[str, Any]],
    selected_candidate: dict[str, Any] | None,
    baseline_run_id: str,
) -> list[dict[str, Any]]:
    selected_run_id = (
        None if selected_candidate is None else selected_candidate["run_id"]
    )

    return [
        build_candidate_status_transition(
            evaluation=evaluation,
            selected_run_id=selected_run_id,
            baseline_run_id=baseline_run_id,
        )
        for evaluation in candidate_evaluations
    ]


def build_current_candidate_state(
    *,
    report: dict[str, Any],
    lifecycle_plan: dict[str, Any],
) -> dict[str, Any]:
    selected = report["selected_candidate"]

    return {
        "updated_at": report["generated_at"],
        "current_candidate_run_id": None if selected is None else selected["run_id"],
        "current_candidate_variant_name": None
        if selected is None
        else selected["variant_name"],
        "previous_current_candidate_run_ids": lifecycle_plan[
            "previous_current_candidate_run_ids"
        ],
        "superseded_run_ids": lifecycle_plan["superseded_run_ids"],
        "baseline_run_id": report["baseline_run"]["run_id"],
        "comparison_group_id": report["comparison_group_id"],
        "experiment_name": report["experiment_name"],
        "candidate_policy_name": report["candidate_selection_policy"]["policy_name"],
        "candidate_policy_version": report["candidate_selection_policy"][
            "policy_version"
        ],
        "selection_status": report["selection_status"],
        "selection_mode": report["mode"],
        "selection_report_path": (
            "evidence/candidate_selection/candidate_selection_report.json"
        ),
    }


def write_current_candidate_state(
    *,
    state: dict[str, Any],
    state_path: str,
) -> Path:
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(
        json.dumps(state, indent=2, default=str),
        encoding="utf-8",
    )

    return path


def append_candidate_selection_event(
    *,
    event: dict[str, Any],
    events_path: str,
) -> Path:
    path = Path(events_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(event, default=str) + "\n")

    return path


def build_candidate_selection_report(
    *,
    experiment_name: str,
    comparison_group_id: str,
    comparison_contract: dict[str, Any],
    controlled_variable_validation: dict[str, Any],
    baseline_run: dict[str, Any],
    candidate_runs: list[dict[str, Any]],
    policy: dict[str, Any],
    apply: bool,
    current_candidate_run_ids: list[str] | None = None,
    baseline_guard: dict[str, Any] | None = None,
    promotion_evidence_contract: dict[str, Any] | None = None,
    promotion_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    candidate_evaluations = evaluate_candidates(
        candidate_runs=candidate_runs,
        baseline_run=baseline_run,
        policy=policy,
        promotion_evidence_contract=promotion_evidence_contract,
    )

    baseline_guard_status = (
        "passed"
        if baseline_guard is None
        else baseline_guard["status"]
    )

    baseline_guard_passed = baseline_guard_status in {
        "passed",
        "passed_with_override",
    }

    selected = None
    if comparison_contract["status"] == "valid" and baseline_guard_passed:
        selected = select_candidate(candidate_evaluations)

    if not baseline_guard_passed:
        selection_status = "blocked_by_baseline_guard"
    elif selected is not None:
        selection_status = "selected"
    else:
        selection_status = "no_candidate_selected"

    lifecycle_plan = build_candidate_lifecycle_plan(
        selected_run_id=None if selected is None else selected["run"]["run_id"],
        current_candidate_run_ids=current_candidate_run_ids or [],
    )

    selected_candidate_summary = None
    if selected is not None:
        selected_candidate_summary = {
            "run_id": selected["run"]["run_id"],
            "variant_name": selected["run"]["tags"].get(
                "variant_name",
                "unknown",
            ),
            "reason": selected["reason"],
            "metrics": summarize_run(selected["run"])["metrics"],
        }

    candidate_status_transitions = build_candidate_status_transitions(
        candidate_evaluations=candidate_evaluations,
        selected_candidate=selected_candidate_summary,
        baseline_run_id=baseline_run["run_id"],
    )

    metadata = {
        field: None if promotion_metadata is None else promotion_metadata.get(field)
        for field in PROMOTION_METADATA_FIELDS
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "apply" if apply else "dry_run",
        "experiment_name": experiment_name,
        "comparison_group_id": comparison_group_id,
        "selection_status": selection_status,
        "comparison_contract": comparison_contract,
        "controlled_variable_validation": controlled_variable_validation,
        "candidate_selection_policy": {
            "policy_name": policy["policy_name"],
            "policy_version": policy["policy_version"],
            "policy_path": policy.get("policy_path", "unknown"),
            "status": policy.get("status", "unknown"),
            "baseline": policy.get("baseline", {}),
            "thresholds": policy.get("thresholds", {}),
            "tie_breakers": policy.get("tie_breakers", []),
        },
        "promotion_evidence_contract": None
        if promotion_evidence_contract is None
        else {
            "contract_name": promotion_evidence_contract["contract_name"],
            "contract_version": promotion_evidence_contract["contract_version"],
            "contract_path": promotion_evidence_contract["contract_path"],
            "status": promotion_evidence_contract.get("status", "unknown"),
        },
        "baseline_run": summarize_run(baseline_run),
        "baseline_guard": baseline_guard,
        "selected_candidate": selected_candidate_summary,
        "candidate_evaluations": [
            {
                key: value
                for key, value in candidate.items()
                if key != "run"
            }
            for candidate in candidate_evaluations
        ],
        "candidate_status_transitions": candidate_status_transitions,
        "candidate_lifecycle": lifecycle_plan,
        **metadata,
    }


def build_markdown_report(report: dict[str, Any]) -> str:
    selected = report["selected_candidate"]

    lines = [
        "# Candidate Selection Report",
        "",
        f"- Mode: `{report['mode']}`",
        f"- Experiment: `{report['experiment_name']}`",
        f"- Comparison group: `{report['comparison_group_id']}`",
        f"- Selection status: `{report['selection_status']}`",
        "",
        "## Promotion Request Traceability",
        "",
        f"- Actor: `{report.get('promotion_actor')}`",
        f"- Workflow: `{report.get('promotion_workflow_name')}`",
        f"- Workflow run id: `{report.get('promotion_workflow_run_id')}`",
        f"- Repository: `{report.get('promotion_repository')}`",
        f"- Git SHA: `{report.get('promotion_git_sha')}`",
        f"- Request reason: `{report.get('promotion_request_reason')}`",
        "",
        "## Policy",
        "",
        f"- Name: `{report['candidate_selection_policy']['policy_name']}`",
        f"- Version: `{report['candidate_selection_policy']['policy_version']}`",
        f"- Status: `{report['candidate_selection_policy']['status']}`",
        f"- Path: `{report['candidate_selection_policy']['policy_path']}`",
        "",
        "## Baseline",
        "",
        f"- Run ID: `{report['baseline_run']['run_id']}`",
        f"- Variant: `{report['baseline_run']['variant_name']}`",
        f"- f1_macro: `{report['baseline_run']['metrics']['f1_macro']}`",
        "",
    ]

    baseline_guard = report.get("baseline_guard") or {}

    lines.extend(
        [
            "## Baseline Guard",
            "",
            f"- Status: `{baseline_guard.get('status')}`",
            f"- Mode: `{baseline_guard.get('mode')}`",
            f"- Reason: `{baseline_guard.get('reason')}`",
            f"- Baseline run ID: `{baseline_guard.get('baseline_run_id')}`",
            f"- Current candidate run IDs: `{baseline_guard.get('current_candidate_run_ids')}`",
            f"- Override allowed: `{baseline_guard.get('allow_non_current_baseline')}`",
            f"- Override reason: `{baseline_guard.get('baseline_override_reason')}`",
            "",
            "## Selected Candidate",
            "",
        ]
    )

    if selected is None:
        lines.append("No candidate selected.")
    else:
        lines.extend(
            [
                f"- Run ID: `{selected['run_id']}`",
                f"- Variant: `{selected['variant_name']}`",
                f"- Reason: `{selected['reason']}`",
                f"- f1_macro: `{selected['metrics']['f1_macro']}`",
                f"- p95 latency: `{selected['metrics']['offline_decision_latency_p95_ms']}`",
            ]
        )

    evidence_contract = report.get("promotion_evidence_contract")

    if evidence_contract:
        lines.extend(
            [
                "",
                "## Promotion Evidence Contract",
                "",
                f"- Name: `{evidence_contract['contract_name']}`",
                f"- Version: `{evidence_contract['contract_version']}`",
                f"- Path: `{evidence_contract['contract_path']}`",
            ]
        )

    lifecycle = report.get("candidate_lifecycle", {})

    lines.extend(
        [
            "",
            "## Candidate Lifecycle",
            "",
            f"- New current candidate: `{lifecycle.get('new_current_candidate_run_id')}`",
            f"- Previous current candidates: `{lifecycle.get('previous_current_candidate_run_ids', [])}`",
            f"- Superseded candidates on apply: `{lifecycle.get('superseded_run_ids', [])}`",
            f"- Already current: `{lifecycle.get('already_current')}`",
        ]
    )

    lines.extend(
        [
            "",
            "## Candidate Evaluations",
            "",
            "| Variant | Run ID | Eligible | Decision | Reason | f1_macro | p95 latency |",
            "|---|---|---|---|---|---|---|",
        ]
    )

    for item in report["candidate_evaluations"]:
        summary = item["run_summary"]
        metrics = summary["metrics"]

        lines.append(
            "| {variant} | {run_id} | {eligible} | {decision} | {reason} | {f1} | {latency} |".format(
                variant=summary["variant_name"],
                run_id=summary["run_id"],
                eligible=str(item["eligible"]).lower(),
                decision=item["decision"],
                reason=item["reason"],
                f1=metrics["f1_macro"],
                latency=metrics["offline_decision_latency_p95_ms"],
            )
        )

    lines.extend(
        [
            "",
            "## Candidate Status Transitions",
            "",
            "| Variant | Run ID | Action | New status | Reason |",
            "|---|---|---|---|---|",
        ]
    )

    for transition in report.get("candidate_status_transitions", []):
        lines.append(
            "| {variant} | {run_id} | {action} | {status} | {reason} |".format(
                variant=transition.get("variant_name", "unknown"),
                run_id=transition["run_id"],
                action=transition["action"],
                status=transition.get("new_candidate_status"),
                reason=transition.get("promotion_reason"),
            )
        )

    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "This report selects a candidate only according to the offline candidate-selection policy.",
            "It does not deploy the model and does not claim production readiness.",
            "MLflow tags are written only when the script runs with `--apply`.",
            "Policy-derived `promotion_reason` is separate from human `promotion_request_reason`.",
            "",
        ]
    )

    return "\n".join(lines)


def apply_mlflow_candidate_tags(
    *,
    selected_candidate: dict[str, Any],
    report: dict[str, Any],
) -> None:
    client = MlflowClient()
    selected_run_id = selected_candidate["run_id"]
    policy = report["candidate_selection_policy"]
    lifecycle = report["candidate_lifecycle"]
    generated_at = report["generated_at"]

    for old_run_id in lifecycle["superseded_run_ids"]:
        client.set_tag(old_run_id, "current_candidate", "false")
        client.set_tag(old_run_id, "candidate_status", "superseded")
        client.set_tag(old_run_id, "superseded_by_run_id", selected_run_id)
        client.set_tag(old_run_id, "superseded_at", generated_at)

    client.set_tag(selected_run_id, "candidate", "true")
    client.set_tag(selected_run_id, "current_candidate", "true")
    client.set_tag(selected_run_id, "candidate_status", "selected")
    client.set_tag(selected_run_id, "promotion_reason", selected_candidate["reason"])
    client.set_tag(selected_run_id, "candidate_policy_name", policy["policy_name"])
    client.set_tag(selected_run_id, "candidate_policy_version", policy["policy_version"])
    client.set_tag(selected_run_id, "candidate_policy_status", policy["status"])
    client.set_tag(selected_run_id, "baseline_run_id", report["baseline_run"]["run_id"])
    client.set_tag(selected_run_id, "comparison_group_id", report["comparison_group_id"])
    client.set_tag(selected_run_id, "candidate_selected_at", generated_at)
    client.set_tag(
        selected_run_id,
        "previous_current_candidate_run_ids",
        ",".join(lifecycle["previous_current_candidate_run_ids"]),
    )

    for field in PROMOTION_METADATA_FIELDS:
        value = report.get(field)
        if value is not None and str(value).strip():
            client.set_tag(selected_run_id, field, str(value).strip())

    client.set_tag(selected_run_id, "promotion_apply_mode", "workflow")

    evidence_contract = report.get("promotion_evidence_contract") or {}

    client.set_tag(selected_run_id, "promotion_evidence_status", "passed")
    client.set_tag(
        selected_run_id,
        "promotion_evidence_contract_name",
        evidence_contract.get("contract_name", "unknown"),
    )
    client.set_tag(
        selected_run_id,
        "promotion_evidence_contract_version",
        evidence_contract.get("contract_version", "unknown"),
    )

    with mlflow.start_run(run_id=selected_run_id):
        mlflow.log_text(
            build_markdown_report(report),
            artifact_file="promotion_report.md",
        )


def apply_candidate_status_transition_tags(
    *,
    report: dict[str, Any],
) -> None:
    client = MlflowClient()
    generated_at = report["generated_at"]
    policy = report["candidate_selection_policy"]
    evidence_contract = report.get("promotion_evidence_contract") or {}

    for transition in report.get("candidate_status_transitions", []):
        if transition["action"] == "skip":
            continue

        run_id = transition["run_id"]
        status = transition["new_candidate_status"]
        reason = transition["promotion_reason"]

        client.set_tag(run_id, "candidate_status", status)
        client.set_tag(run_id, "promotion_reason", reason)
        client.set_tag(run_id, "promotion_evaluated_at", generated_at)
        client.set_tag(run_id, "promotion_evaluation_mode", report["mode"])
        client.set_tag(run_id, "candidate", transition["candidate"])
        client.set_tag(run_id, "current_candidate", transition["current_candidate"])
        client.set_tag(run_id, "candidate_policy_name", policy["policy_name"])
        client.set_tag(run_id, "candidate_policy_version", policy["policy_version"])
        client.set_tag(
            run_id,
            "promotion_evidence_contract_version",
            evidence_contract.get("contract_version", "unknown"),
        )

        if status == "rejected":
            client.set_tag(run_id, "promotion_rejection_reason", reason)

        if status == "eligible":
            client.set_tag(run_id, "promotion_eligible_reason", reason)


def write_report(
    *,
    report: dict[str, Any],
    output_dir: str,
) -> tuple[Path, Path]:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    json_path = output_path / "candidate_selection_report.json"
    md_path = output_path / "candidate_selection_report.md"

    json_path.write_text(
        json.dumps(report, indent=2, default=str),
        encoding="utf-8",
    )

    md_path.write_text(
        build_markdown_report(report),
        encoding="utf-8",
    )

    return json_path, md_path


def main() -> None:
    args = parse_args()

    policy = load_candidate_selection_policy(args.candidate_policy_path)
    promotion_evidence_contract = load_promotion_evidence_contract(
        args.promotion_evidence_contract_path
    )
    promotion_metadata = resolve_promotion_metadata(args)
    experiment_id = get_experiment_id(args.experiment_name)

    raw_runs = load_comparison_group_runs(
        experiment_id=experiment_id,
        comparison_group_id=args.comparison_group_id,
    )

    if not raw_runs:
        raise SystemExit(
            f"No runs found for comparison_group_id={args.comparison_group_id}"
        )

    candidate_runs = filter_complete_runs(raw_runs)

    controlled_variable_validation = validate_controlled_variables(candidate_runs)
    comparison_contract = build_comparison_contract(
        runs=candidate_runs,
        controlled_variable_validation=controlled_variable_validation,
    )

    baseline_run = load_baseline_run(args.baseline_run_id)

    current_candidate_run_ids = find_current_candidate_run_ids(
        experiment_id=experiment_id
    )

    baseline_guard = build_baseline_guard(
        baseline_run_id=args.baseline_run_id,
        current_candidate_run_ids=current_candidate_run_ids,
        allow_non_current_baseline=args.allow_non_current_baseline,
        baseline_override_reason=args.baseline_override_reason,
    )

    report = build_candidate_selection_report(
        experiment_name=args.experiment_name,
        comparison_group_id=args.comparison_group_id,
        comparison_contract=comparison_contract,
        controlled_variable_validation=controlled_variable_validation,
        baseline_run=baseline_run,
        candidate_runs=candidate_runs,
        policy=policy,
        apply=args.apply,
        current_candidate_run_ids=current_candidate_run_ids,
        baseline_guard=baseline_guard,
        promotion_evidence_contract=promotion_evidence_contract,
        promotion_metadata=promotion_metadata,
    )

    json_path, md_path = write_report(
        report=report,
        output_dir=args.output_dir,
    )

    print(f"Candidate selection JSON written to: {json_path}")
    print(f"Candidate selection Markdown written to: {md_path}")
    print(f"Selection status: {report['selection_status']}")

    if report["comparison_contract"]["status"] != "valid":
        print("Candidate selection blocked: comparison contract is invalid.")
        raise SystemExit(2)

    if report["baseline_guard"] and report["baseline_guard"]["status"] == "failed":
        print(
            "Candidate selection blocked by baseline guard: "
            f"{report['baseline_guard']['reason']}"
        )
        raise SystemExit(2)

    if report["selected_candidate"] is None:
        print("No candidate selected.")
        raise SystemExit(2)

    assert_expected_selected_run_id(
        selected_candidate=report["selected_candidate"],
        expected_selected_run_id=args.expected_selected_run_id,
    )

    if args.apply:
        apply_mlflow_candidate_tags(
            selected_candidate=report["selected_candidate"],
            report=report,
        )
        apply_candidate_status_transition_tags(report=report)
        print(
            "MLflow tags applied to selected candidate: "
            f"{report['selected_candidate']['run_id']}"
        )

        state = build_current_candidate_state(
            report=report,
            lifecycle_plan=report["candidate_lifecycle"],
        )

        state_path = write_current_candidate_state(
            state=state,
            state_path=args.current_candidate_state_path,
        )

        event_path = append_candidate_selection_event(
            event={
                "event_type": "candidate_selected",
                "generated_at": report["generated_at"],
                "selected_candidate": report["selected_candidate"],
                "candidate_lifecycle": report["candidate_lifecycle"],
                "baseline_run_id": report["baseline_run"]["run_id"],
                "comparison_group_id": report["comparison_group_id"],
                "policy_name": report["candidate_selection_policy"]["policy_name"],
                "policy_version": report["candidate_selection_policy"][
                    "policy_version"
                ],
                "promotion_actor": report.get("promotion_actor"),
                "promotion_workflow_run_id": report.get(
                    "promotion_workflow_run_id"
                ),
                "promotion_workflow_name": report.get("promotion_workflow_name"),
                "promotion_repository": report.get("promotion_repository"),
                "promotion_git_sha": report.get("promotion_git_sha"),
                "promotion_request_reason": report.get(
                    "promotion_request_reason"
                ),
            },
            events_path=args.candidate_selection_events_path,
        )

        print(f"Current candidate state written to: {state_path}")
        print(f"Candidate selection event appended to: {event_path}")
    else:
        print("Dry-run only. Re-run with --apply to tag MLflow.")


if __name__ == "__main__":
    main()
