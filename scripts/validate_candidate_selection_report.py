from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


REQUIRED_TRACEABILITY_FIELDS = (
    "promotion_actor",
    "promotion_workflow_run_id",
    "promotion_workflow_name",
    "promotion_repository",
    "promotion_git_sha",
    "promotion_request_reason",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a candidate selection report for the controlled "
            "promotion workflow."
        )
    )
    parser.add_argument(
        "--report-path",
        required=True,
        help="Path to candidate_selection_report.json",
    )
    parser.add_argument(
        "--expected-selected-run-id",
        required=False,
        default=None,
        help=(
            "Expected selected candidate run id. Optional for dry-run; "
            "required by the Controlled Candidate Promotion workflow when apply=true."
        ),
    )
    parser.add_argument(
        "--expected-mode",
        required=True,
        choices=("dry_run", "apply"),
        help="Expected report mode.",
    )
    return parser.parse_args()


def load_report(report_path: Path) -> dict[str, Any]:
    if not report_path.is_file():
        raise SystemExit(f"Report not found: {report_path}")

    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"Report is not valid JSON: {error}") from error

    if not isinstance(payload, dict):
        raise SystemExit("Report root must be a JSON object.")

    return payload


def validate_candidate_selection_report(
    *,
    report: dict[str, Any],
    expected_selected_run_id: str | None,
    expected_mode: str,
) -> list[str]:
    errors: list[str] = []

    mode = report.get("mode")
    if mode != expected_mode:
        errors.append(f"mode mismatch: expected={expected_mode} actual={mode}")

    comparison_contract = report.get("comparison_contract") or {}
    contract_status = comparison_contract.get("status")
    if contract_status != "valid":
        errors.append(
            f"comparison_contract.status must be valid, got: {contract_status}"
        )

    baseline_guard = report.get("baseline_guard") or {}
    baseline_status = baseline_guard.get("status")
    if baseline_status == "failed":
        errors.append(
            "baseline_guard.status is failed: "
            f"{baseline_guard.get('reason')}"
        )

    selected = report.get("selected_candidate")
    if not isinstance(selected, dict):
        errors.append("selected_candidate is missing")
    else:
        expected = (expected_selected_run_id or "").strip()
        if expected:
            actual_run_id = selected.get("run_id")
            if actual_run_id != expected:
                errors.append(
                    "selected_candidate.run_id mismatch: "
                    f"expected={expected} actual={actual_run_id}"
                )
        elif expected_mode == "apply":
            errors.append(
                "expected_selected_run_id is required when expected-mode=apply"
            )

    for field in REQUIRED_TRACEABILITY_FIELDS:
        value = report.get(field)
        if value is None or not str(value).strip():
            errors.append(f"missing required field: {field}")

    return errors


def print_summary(
    *,
    report: dict[str, Any],
    expected_selected_run_id: str | None,
    expected_mode: str,
) -> None:
    selected = report.get("selected_candidate") or {}
    print("Candidate selection report validation summary:")
    print(f"- expected_mode: {expected_mode}")
    print(f"- report_mode: {report.get('mode')}")
    print(f"- selection_status: {report.get('selection_status')}")
    print(f"- expected_selected_run_id: {expected_selected_run_id or ''}")
    print(f"- selected_run_id: {selected.get('run_id')}")
    print(f"- comparison_contract: {(report.get('comparison_contract') or {}).get('status')}")
    print(f"- baseline_guard: {(report.get('baseline_guard') or {}).get('status')}")
    print(f"- promotion_actor: {report.get('promotion_actor')}")
    print(f"- promotion_workflow_run_id: {report.get('promotion_workflow_run_id')}")
    print(f"- promotion_request_reason: {report.get('promotion_request_reason')}")


def main() -> int:
    args = parse_args()
    report_path = Path(args.report_path)
    report = load_report(report_path)

    print_summary(
        report=report,
        expected_selected_run_id=args.expected_selected_run_id,
        expected_mode=args.expected_mode,
    )

    errors = validate_candidate_selection_report(
        report=report,
        expected_selected_run_id=args.expected_selected_run_id,
        expected_mode=args.expected_mode,
    )

    if errors:
        print("Validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
