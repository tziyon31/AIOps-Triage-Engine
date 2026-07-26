from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.promote import (
    assert_expected_selected_run_id,
    build_candidate_selection_report,
    build_markdown_report,
)
from scripts.validate_candidate_selection_report import (
    validate_candidate_selection_report,
)
from tests.test_promote import (
    make_policy,
    make_run,
    valid_contract,
    valid_controlled_variable_validation,
)


def _selected_report(**metadata):
    baseline = make_run(
        run_id="baseline",
        variant_name="baseline",
        f1_macro=0.80,
    )
    candidate = make_run(
        run_id="candidate-ready",
        variant_name="candidate-ready",
        f1_macro=0.90,
    )

    return build_candidate_selection_report(
        experiment_name="aiops-triage/stage-5-6/official-experiments",
        comparison_group_id="group-a",
        comparison_contract=valid_contract(),
        controlled_variable_validation=valid_controlled_variable_validation(),
        baseline_run=baseline,
        candidate_runs=[baseline, candidate],
        policy=make_policy(),
        apply=False,
        promotion_metadata=metadata or None,
    )


def test_report_includes_promotion_metadata_fields():
    report = _selected_report(
        promotion_actor="operator",
        promotion_workflow_run_id="123",
        promotion_workflow_name="Controlled Candidate Promotion",
        promotion_repository="tziyon31/AIOps-Triage-Engine",
        promotion_git_sha="abc123",
        promotion_request_reason="module-11 dry-run check",
    )

    assert report["promotion_actor"] == "operator"
    assert report["promotion_workflow_run_id"] == "123"
    assert report["promotion_workflow_name"] == "Controlled Candidate Promotion"
    assert report["promotion_repository"] == "tziyon31/AIOps-Triage-Engine"
    assert report["promotion_git_sha"] == "abc123"
    assert report["promotion_request_reason"] == "module-11 dry-run check"

    markdown = build_markdown_report(report)
    assert "Promotion Request Traceability" in markdown
    assert "module-11 dry-run check" in markdown
    assert "operator" in markdown


def test_assert_expected_selected_run_id_passes_on_match():
    assert_expected_selected_run_id(
        selected_candidate={"run_id": "candidate-ready"},
        expected_selected_run_id="candidate-ready",
    )


def test_assert_expected_selected_run_id_fails_on_mismatch():
    with pytest.raises(SystemExit, match="Selected candidate run_id mismatch"):
        assert_expected_selected_run_id(
            selected_candidate={"run_id": "candidate-ready"},
            expected_selected_run_id="other-run",
        )


def test_assert_expected_selected_run_id_fails_when_none_selected():
    with pytest.raises(SystemExit, match="no candidate was selected"):
        assert_expected_selected_run_id(
            selected_candidate=None,
            expected_selected_run_id="candidate-ready",
        )


def test_validate_candidate_selection_report_passes(tmp_path: Path):
    report = _selected_report(
        promotion_actor="operator",
        promotion_workflow_run_id="123",
        promotion_workflow_name="Controlled Candidate Promotion",
        promotion_repository="tziyon31/AIOps-Triage-Engine",
        promotion_git_sha="abc123",
        promotion_request_reason="module-11 dry-run check",
    )
    report["baseline_guard"] = {
        "status": "passed",
        "reason": "bootstrap_no_current_candidate",
    }

    report_path = tmp_path / "candidate_selection_report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    errors = validate_candidate_selection_report(
        report=report,
        expected_selected_run_id="candidate-ready",
        expected_mode="dry_run",
    )

    assert errors == []


def test_validate_candidate_selection_report_fails_on_run_mismatch():
    report = _selected_report(
        promotion_actor="operator",
        promotion_workflow_run_id="123",
        promotion_workflow_name="Controlled Candidate Promotion",
        promotion_repository="tziyon31/AIOps-Triage-Engine",
        promotion_git_sha="abc123",
        promotion_request_reason="module-11 dry-run check",
    )
    report["baseline_guard"] = {"status": "passed"}

    errors = validate_candidate_selection_report(
        report=report,
        expected_selected_run_id="other-run",
        expected_mode="dry_run",
    )

    assert any("selected_candidate.run_id mismatch" in error for error in errors)


def test_validate_candidate_selection_report_fails_on_mode_mismatch():
    report = _selected_report(
        promotion_actor="operator",
        promotion_workflow_run_id="123",
        promotion_workflow_name="Controlled Candidate Promotion",
        promotion_repository="tziyon31/AIOps-Triage-Engine",
        promotion_git_sha="abc123",
        promotion_request_reason="module-11 dry-run check",
    )
    report["baseline_guard"] = {"status": "passed"}

    errors = validate_candidate_selection_report(
        report=report,
        expected_selected_run_id="candidate-ready",
        expected_mode="apply",
    )

    assert any("mode mismatch" in error for error in errors)


def test_validate_candidate_selection_report_fails_when_baseline_guard_failed():
    report = _selected_report(
        promotion_actor="operator",
        promotion_workflow_run_id="123",
        promotion_workflow_name="Controlled Candidate Promotion",
        promotion_repository="tziyon31/AIOps-Triage-Engine",
        promotion_git_sha="abc123",
        promotion_request_reason="module-11 dry-run check",
    )
    report["baseline_guard"] = {
        "status": "failed",
        "reason": "baseline_run_id_does_not_match_current_candidate",
    }
    report["selected_candidate"] = {
        "run_id": "candidate-ready",
        "variant_name": "candidate-ready",
    }

    errors = validate_candidate_selection_report(
        report=report,
        expected_selected_run_id="candidate-ready",
        expected_mode="dry_run",
    )

    assert any("baseline_guard.status is failed" in error for error in errors)


def test_validate_candidate_selection_report_requires_traceability():
    report = _selected_report()
    report["baseline_guard"] = {"status": "passed"}

    errors = validate_candidate_selection_report(
        report=report,
        expected_selected_run_id="candidate-ready",
        expected_mode="dry_run",
    )

    assert any("missing required field: promotion_actor" in error for error in errors)
    assert any(
        "missing required field: promotion_request_reason" in error for error in errors
    )


def test_dry_run_does_not_call_mlflow_tag_mutation(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(
        "scripts.promote.apply_mlflow_candidate_tags",
        lambda **kwargs: calls.append("apply_mlflow_candidate_tags"),
    )
    monkeypatch.setattr(
        "scripts.promote.apply_candidate_status_transition_tags",
        lambda **kwargs: calls.append("apply_candidate_status_transition_tags"),
    )
    monkeypatch.setattr(
        "scripts.promote.load_candidate_selection_policy",
        lambda path: make_policy(),
    )
    monkeypatch.setattr(
        "scripts.promote.load_promotion_evidence_contract",
        lambda path: {
            "contract_name": "promotion_evidence",
            "contract_version": "v1",
            "contract_path": path,
            "status": "active",
            "required_artifacts": [],
            "required_metrics": [],
            "required_tags": [],
        },
    )
    monkeypatch.setattr("scripts.promote.get_experiment_id", lambda name: "1")
    monkeypatch.setattr(
        "scripts.promote.load_comparison_group_runs",
        lambda **kwargs: [
            make_run(run_id="baseline", variant_name="baseline", f1_macro=0.80),
            make_run(
                run_id="candidate-ready",
                variant_name="candidate-ready",
                f1_macro=0.90,
            ),
        ],
    )
    monkeypatch.setattr(
        "scripts.promote.filter_complete_runs",
        lambda runs: runs,
    )
    monkeypatch.setattr(
        "scripts.promote.validate_controlled_variables",
        lambda runs: valid_controlled_variable_validation(),
    )
    monkeypatch.setattr(
        "scripts.promote.build_comparison_contract",
        lambda **kwargs: valid_contract(),
    )
    monkeypatch.setattr(
        "scripts.promote.load_baseline_run",
        lambda run_id: make_run(
            run_id=run_id,
            variant_name="baseline",
            f1_macro=0.80,
        ),
    )
    monkeypatch.setattr(
        "scripts.promote.build_promotion_evidence_result",
        lambda **kwargs: {
            "status": "passed",
            "missing_artifacts": [],
            "missing_metrics": [],
            "missing_tags": [],
        },
    )
    monkeypatch.setattr(
        "scripts.promote.find_current_candidate_run_ids",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        "scripts.promote.write_report",
        lambda **kwargs: (
            Path("evidence/candidate_selection/candidate_selection_report.json"),
            Path("evidence/candidate_selection/candidate_selection_report.md"),
        ),
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "promote.py",
            "--experiment-name",
            "aiops-triage/stage-5-6/official-experiments",
            "--comparison-group-id",
            "group-a",
            "--baseline-run-id",
            "baseline",
            "--expected-selected-run-id",
            "candidate-ready",
            "--promotion-request-reason",
            "dry-run only",
            "--promotion-actor",
            "operator",
        ],
    )

    from scripts.promote import main

    main()
    assert calls == []
