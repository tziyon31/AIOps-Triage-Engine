from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import mlflow

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.promote import (
    build_baseline_guard,
    build_candidate_selection_report,
    build_comparison_contract,
    filter_complete_runs,
    find_current_candidate_run_ids,
    get_experiment_id,
    load_baseline_run,
    load_comparison_group_runs,
    validate_controlled_variables,
)
from src.log_triage.candidate_selection import load_candidate_selection_policy
from src.log_triage.promotion_evidence import load_promotion_evidence_contract

SCHEMA_VERSION = "promotion_dispatch_payload.v1"
DEFAULT_OUTPUT_PATH = (
    "evidence/candidate_selection/promotion_dispatch_payload.json"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build a Controlled Candidate Promotion dispatch payload "
            "from an official comparison group."
        )
    )
    parser.add_argument(
        "--experiment-name",
        required=True,
        help="MLflow experiment name.",
    )
    parser.add_argument(
        "--comparison-group-id",
        default=None,
        help=(
            "comparison_group_id to evaluate. Optional when "
            "--discover-from-workflow-run-id is set."
        ),
    )
    parser.add_argument(
        "--baseline-run-id",
        default=None,
        help="Optional baseline run id. Inferred when omitted if safe.",
    )
    parser.add_argument(
        "--promotion-request-reason",
        required=True,
        help="Human reason copied into the promotion request template.",
    )
    parser.add_argument(
        "--output-path",
        default=DEFAULT_OUTPUT_PATH,
        help="Output JSON path.",
    )
    parser.add_argument(
        "--discover-from-workflow-run-id",
        default=None,
        help=(
            "Discover comparison_group_id from official runs tagged with "
            "this workflow_run_id."
        ),
    )
    parser.add_argument(
        "--git-sha",
        default=None,
        help="Optional git sha filter used with workflow discovery.",
    )
    return parser.parse_args()


def _env(*names: str) -> str:
    for name in names:
        value = os.getenv(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def is_explicit_baseline_run(run: dict[str, Any]) -> bool:
    """True only when MLflow tags explicitly mark the run as baseline."""
    tags = run.get("tags") or {}
    baseline = str(tags.get("baseline", "")).strip().lower()
    variant_role = str(tags.get("variant_role", "")).strip().lower()
    return baseline == "true" or variant_role == "baseline"


def infer_baseline_run_id(runs: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """
    Resolve baseline_run_id from explicit MLflow tags only.

    experiment_name containing "baseline" or model_family == LogisticRegression
    is intentionally NOT treated as baseline evidence.
    """
    warnings: list[str] = []
    candidates = [run for run in runs if is_explicit_baseline_run(run)]

    if len(candidates) == 1:
        return candidates[0]["run_id"], warnings

    if not candidates:
        warnings.append(
            "baseline_run_id missing: no run tagged baseline=true / "
            "variant_role=baseline. Re-run Official Experiment with "
            "baseline_variant_name in the experiment config."
        )
    else:
        warnings.append(
            "baseline_run_id ambiguous: found "
            f"{len(candidates)} runs tagged as baseline. "
            "Fix experiment metadata so exactly one run has baseline=true."
        )
    return "", warnings


def discover_comparison_group_id(
    *,
    experiment_id: str,
    workflow_run_id: str,
    git_sha: str | None = None,
) -> tuple[str, list[str]]:
    warnings: list[str] = []
    filter_parts = [
        "tags.official = 'true'",
        f"tags.workflow_run_id = '{workflow_run_id}'",
    ]
    if git_sha:
        filter_parts.append(f"tags.git_sha = '{git_sha}'")

    runs_df = mlflow.search_runs(
        experiment_ids=[experiment_id],
        filter_string=" and ".join(filter_parts),
        output_format="pandas",
    )

    if runs_df.empty:
        raise SystemExit(
            "No official runs found for workflow discovery: "
            f"workflow_run_id={workflow_run_id}"
        )

    column = "tags.comparison_group_id"
    if column not in runs_df.columns:
        raise SystemExit(
            "Official runs are missing tags.comparison_group_id; "
            "cannot build promotion dispatch payload."
        )

    group_ids = sorted(
        {
            str(value).strip()
            for value in runs_df[column].tolist()
            if value is not None and str(value).strip() and str(value) != "nan"
        }
    )

    if len(group_ids) != 1:
        raise SystemExit(
            "Expected exactly one comparison_group_id for workflow "
            f"{workflow_run_id}, found: {group_ids}"
        )

    warnings.append(
        f"comparison_group_id discovered from official workflow_run_id={workflow_run_id}"
    )
    return group_ids[0], warnings


def build_promotion_dispatch_payload(
    *,
    experiment_name: str,
    comparison_group_id: str,
    baseline_run_id: str,
    recommended_selected_run_id: str,
    promotion_request_reason: str,
    warnings: list[str],
    source_workflow: str,
    source_workflow_run_id: str,
    source_git_sha: str,
    created_by: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "experiment_name": experiment_name,
        "comparison_group_id": comparison_group_id,
        "baseline_run_id": baseline_run_id,
        "recommended_selected_run_id": recommended_selected_run_id,
        "apply": "false",
        "promotion_request_reason": promotion_request_reason,
        "allow_non_current_baseline": "false",
        "baseline_override_reason": "",
        "source_workflow": source_workflow,
        "source_workflow_run_id": source_workflow_run_id,
        "source_git_sha": source_git_sha,
        "created_by": created_by,
        "warnings": warnings,
        "notes": [
            "This JSON is a promotion request template, not an approval.",
            "Copy into Controlled Candidate Promotion for dry-run first.",
            "apply=true remains an explicit human confirmation step.",
        ],
    }


def select_recommended_run_id(
    *,
    experiment_name: str,
    comparison_group_id: str,
    baseline_run_id: str,
    experiment_id: str,
) -> tuple[str, list[str]]:
    warnings: list[str] = []

    if not baseline_run_id:
        warnings.append(
            "skipped candidate selection dry-run because baseline_run_id is empty"
        )
        return "", warnings

    policy = load_candidate_selection_policy()
    promotion_evidence_contract = load_promotion_evidence_contract()

    raw_runs = load_comparison_group_runs(
        experiment_id=experiment_id,
        comparison_group_id=comparison_group_id,
    )
    if not raw_runs:
        warnings.append(
            f"no runs found for comparison_group_id={comparison_group_id}"
        )
        return "", warnings

    candidate_runs = filter_complete_runs(raw_runs)
    controlled_variable_validation = validate_controlled_variables(candidate_runs)
    comparison_contract = build_comparison_contract(
        runs=candidate_runs,
        controlled_variable_validation=controlled_variable_validation,
    )
    baseline_run = load_baseline_run(baseline_run_id)
    current_candidate_run_ids = find_current_candidate_run_ids(
        experiment_id=experiment_id
    )
    baseline_guard = build_baseline_guard(
        baseline_run_id=baseline_run_id,
        current_candidate_run_ids=current_candidate_run_ids,
    )

    report = build_candidate_selection_report(
        experiment_name=experiment_name,
        comparison_group_id=comparison_group_id,
        comparison_contract=comparison_contract,
        controlled_variable_validation=controlled_variable_validation,
        baseline_run=baseline_run,
        candidate_runs=candidate_runs,
        policy=policy,
        apply=False,
        current_candidate_run_ids=current_candidate_run_ids,
        baseline_guard=baseline_guard,
        promotion_evidence_contract=promotion_evidence_contract,
    )

    selected = report.get("selected_candidate")
    if not selected:
        warnings.append(
            "candidate selection dry-run did not select a candidate: "
            f"status={report.get('selection_status')}"
        )
        return "", warnings

    return str(selected["run_id"]), warnings


def main() -> int:
    args = parse_args()
    warnings: list[str] = []

    experiment_id = get_experiment_id(args.experiment_name)
    comparison_group_id = args.comparison_group_id

    if not comparison_group_id:
        if not args.discover_from_workflow_run_id:
            raise SystemExit(
                "Provide --comparison-group-id or "
                "--discover-from-workflow-run-id"
            )
        git_sha = args.git_sha or _env("LOG_TRIAGE_GIT_SHA", "GITHUB_SHA") or None
        comparison_group_id, discover_warnings = discover_comparison_group_id(
            experiment_id=experiment_id,
            workflow_run_id=args.discover_from_workflow_run_id,
            git_sha=git_sha,
        )
        warnings.extend(discover_warnings)

    raw_runs = load_comparison_group_runs(
        experiment_id=experiment_id,
        comparison_group_id=comparison_group_id,
    )
    if not raw_runs:
        raise SystemExit(
            f"No runs found for comparison_group_id={comparison_group_id}"
        )

    baseline_run_id = (args.baseline_run_id or "").strip()
    if baseline_run_id:
        warnings.append("baseline_run_id provided explicitly by operator/workflow")
    else:
        baseline_run_id, baseline_warnings = infer_baseline_run_id(raw_runs)
        warnings.extend(baseline_warnings)

    recommended_selected_run_id, selection_warnings = select_recommended_run_id(
        experiment_name=args.experiment_name,
        comparison_group_id=comparison_group_id,
        baseline_run_id=baseline_run_id,
        experiment_id=experiment_id,
    )
    warnings.extend(selection_warnings)

    payload = build_promotion_dispatch_payload(
        experiment_name=args.experiment_name,
        comparison_group_id=comparison_group_id,
        baseline_run_id=baseline_run_id,
        recommended_selected_run_id=recommended_selected_run_id,
        promotion_request_reason=args.promotion_request_reason,
        warnings=warnings,
        source_workflow=_env("LOG_TRIAGE_WORKFLOW_NAME", "GITHUB_WORKFLOW")
        or "Official Experiment",
        source_workflow_run_id=_env(
            "LOG_TRIAGE_WORKFLOW_RUN_ID",
            "GITHUB_RUN_ID",
        ),
        source_git_sha=_env("LOG_TRIAGE_GIT_SHA", "GITHUB_SHA"),
        created_by=_env("LOG_TRIAGE_ACTOR", "GITHUB_ACTOR", "USER") or "unknown",
    )

    output_path = Path(args.output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )

    compact = json.dumps(payload, separators=(",", ":"), sort_keys=False)
    print(f"Wrote promotion dispatch payload: {output_path}")
    print("COMPACT_PAYLOAD_JSON=" + compact)
    print(
        "NOTE: This JSON is a promotion request template, not an approval."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
