from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.build_promotion_dispatch_payload import (
    SCHEMA_VERSION,
    build_promotion_dispatch_payload,
    infer_baseline_run_id,
    is_explicit_baseline_run,
)
from scripts.parse_promotion_request_json import (
    enforce_apply_rules,
    parse_promotion_request_json,
    resolve_from_fallbacks,
)


def test_explicit_baseline_tag_is_required():
    run = {
        "run_id": "b1",
        "tags": {
            "variant_name": "manual_tfidf_logistic_regression",
            "model_family": "LogisticRegression",
            "experiment_name": "model_family_baseline",
            "baseline": "true",
            "variant_role": "baseline",
        },
    }
    assert is_explicit_baseline_run(run) is True


def test_experiment_name_containing_baseline_is_not_enough():
    runs = [
        {
            "run_id": "b1",
            "tags": {
                "variant_name": "manual_tfidf_logistic_regression",
                "model_family": "LogisticRegression",
                "experiment_name": "model_family_baseline",
            },
        },
        {
            "run_id": "c1",
            "tags": {
                "variant_name": "manual_tfidf_sgd_log_loss",
                "model_family": "SGDClassifier",
                "experiment_name": "model_family_baseline",
            },
        },
    ]
    baseline_id, warnings = infer_baseline_run_id(runs)
    assert baseline_id == ""
    assert warnings
    assert "no run tagged baseline=true" in warnings[0]


def test_infer_baseline_run_id_uses_explicit_baseline_tag():
    runs = [
        {
            "run_id": "b1",
            "tags": {
                "variant_name": "manual_tfidf_logistic_regression",
                "experiment_name": "model_family_baseline",
                "baseline": "true",
                "variant_role": "baseline",
            },
        },
        {
            "run_id": "c1",
            "tags": {
                "variant_name": "manual_tfidf_sgd_log_loss",
                "experiment_name": "model_family_baseline",
                "baseline": "false",
                "variant_role": "candidate",
            },
        },
    ]
    baseline_id, warnings = infer_baseline_run_id(runs)
    assert baseline_id == "b1"
    assert warnings == []


def test_infer_baseline_run_id_warns_when_multiple_explicit_baselines():
    runs = [
        {
            "run_id": "b1",
            "tags": {"baseline": "true", "variant_role": "baseline"},
        },
        {
            "run_id": "b2",
            "tags": {"baseline": "true", "variant_role": "baseline"},
        },
    ]
    baseline_id, warnings = infer_baseline_run_id(runs)
    assert baseline_id == ""
    assert warnings
    assert "ambiguous" in warnings[0]


def test_happy_path_fixture_baseline_is_weak_sgd_not_experiment_name_heuristic():
    runs = [
        {
            "run_id": "weak",
            "tags": {
                "variant_name": "weak_sgd_log_loss",
                "experiment_name": "promotion_happy_path_controlled_fixture",
                "model_family": "SGDClassifier",
                "baseline": "true",
                "variant_role": "baseline",
            },
        },
        {
            "run_id": "good-a",
            "tags": {
                "variant_name": "good_logistic_regression_1000",
                "experiment_name": "promotion_happy_path_controlled_fixture",
                "model_family": "LogisticRegression",
                "baseline": "false",
                "variant_role": "candidate",
            },
        },
        {
            "run_id": "good-b",
            "tags": {
                "variant_name": "good_logistic_regression_2000",
                "experiment_name": "promotion_happy_path_controlled_fixture",
                "model_family": "LogisticRegression",
                "baseline": "false",
                "variant_role": "candidate",
            },
        },
    ]
    baseline_id, warnings = infer_baseline_run_id(runs)
    assert baseline_id == "weak"
    assert warnings == []

    payload = build_promotion_dispatch_payload(
        experiment_name="aiops-triage/stage-5-6/official-experiments",
        comparison_group_id="promotion-happy-path-group",
        baseline_run_id=baseline_id,
        recommended_selected_run_id="good-a",
        promotion_request_reason="happy-path fixture dry-run",
        warnings=[],
        source_workflow="Official Experiment",
        source_workflow_run_id="123",
        source_git_sha="abc",
        created_by="operator",
    )
    assert payload["baseline_run_id"] == "weak"
    assert payload["recommended_selected_run_id"] == "good-a"
    assert payload["apply"] == "false"
    assert payload["warnings"] == []


def test_build_promotion_dispatch_payload_shape():
    payload = build_promotion_dispatch_payload(
        experiment_name="aiops-triage/stage-5-6/official-experiments",
        comparison_group_id="group-a",
        baseline_run_id="b1",
        recommended_selected_run_id="c1",
        promotion_request_reason="review dry-run",
        warnings=["note"],
        source_workflow="Official Experiment",
        source_workflow_run_id="99",
        source_git_sha="abc",
        created_by="operator",
    )

    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["apply"] == "false"
    assert payload["allow_non_current_baseline"] == "false"
    assert payload["recommended_selected_run_id"] == "c1"
    assert "not an approval" in payload["notes"][0]


def test_parse_promotion_request_json_valid():
    raw = json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "experiment_name": "aiops-triage/stage-5-6/official-experiments",
            "comparison_group_id": "group-a",
            "baseline_run_id": "b1",
            "recommended_selected_run_id": "c1",
            "apply": "false",
            "promotion_request_reason": "dry-run first",
            "allow_non_current_baseline": "false",
            "baseline_override_reason": "",
        }
    )
    resolved = parse_promotion_request_json(raw)
    assert resolved["source"] == "json"
    assert resolved["expected_selected_run_id"] == "c1"
    assert resolved["apply"] == "false"
    enforce_apply_rules(resolved)


def test_parse_promotion_request_json_rejects_bad_schema():
    with pytest.raises(SystemExit, match="unsupported schema_version"):
        parse_promotion_request_json(
            json.dumps(
                {
                    "schema_version": "nope",
                    "experiment_name": "exp",
                    "comparison_group_id": "g",
                    "promotion_request_reason": "r",
                    "apply": "false",
                }
            )
        )


def test_enforce_apply_true_requires_expected_selected_run_id():
    resolved = {
        "experiment_name": "exp",
        "comparison_group_id": "g",
        "baseline_run_id": "b1",
        "expected_selected_run_id": "",
        "apply": "true",
        "promotion_request_reason": "go",
        "allow_non_current_baseline": "false",
        "baseline_override_reason": "",
        "source": "json",
    }
    with pytest.raises(SystemExit, match="required when apply=true"):
        enforce_apply_rules(resolved)


def test_resolve_from_fallbacks_and_write_env(tmp_path: Path):
    class Args:
        fallback_experiment_name = "exp"
        fallback_comparison_group_id = "g"
        fallback_baseline_run_id = "b1"
        fallback_expected_selected_run_id = "c1"
        fallback_apply = "false"
        fallback_promotion_request_reason = "manual"
        fallback_allow_non_current_baseline = "false"
        fallback_baseline_override_reason = ""

    resolved = resolve_from_fallbacks(Args())
    enforce_apply_rules(resolved)
    assert resolved["source"] == "inputs"

    env_path = tmp_path / "github.env"
    from scripts.parse_promotion_request_json import write_github_env

    write_github_env(env_path, resolved)
    text = env_path.read_text(encoding="utf-8")
    assert "EXPERIMENT_NAME=exp" in text
    assert "EXPECTED_SELECTED_RUN_ID=c1" in text
