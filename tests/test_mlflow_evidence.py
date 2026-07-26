from __future__ import annotations

import os

from src.log_triage.mlflow_evidence import (
    build_run_identity_tags,
    is_official_run_requested,
)


def test_local_default_evidence_tags_are_not_official(monkeypatch):
    monkeypatch.delenv("LOG_TRIAGE_OFFICIAL_RUN", raising=False)
    monkeypatch.delenv("LOG_TRIAGE_RUN_SOURCE", raising=False)
    monkeypatch.delenv("LOG_TRIAGE_COMPARE_VARIANTS", raising=False)
    monkeypatch.delenv("LOG_TRIAGE_EXPERIMENT_CONFIG", raising=False)
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    monkeypatch.setenv(
        "LOG_TRIAGE_EXPERIMENT_CONFIG",
        "config/experiments/smoke_official_run.yaml",
    )

    tags = build_run_identity_tags()

    assert tags["official"] == "false"
    assert tags["source"] == "local"
    assert tags["run_source"] == "local"
    assert tags["experiment_config_path"] == (
        "config/experiments/smoke_official_run.yaml"
    )
    assert tags["compare_variants"] == "0"
    assert is_official_run_requested() is False


def test_local_run_cannot_accidentally_become_official(monkeypatch):
    # CI-looking env vars alone must not flip official=true.
    monkeypatch.delenv("LOG_TRIAGE_OFFICIAL_RUN", raising=False)
    monkeypatch.setenv("LOG_TRIAGE_RUN_SOURCE", "github_actions")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("GITHUB_RUN_ID", "999")
    monkeypatch.setenv("GITHUB_ACTOR", "someone")
    monkeypatch.setenv("GITHUB_REPOSITORY", "tziyon31/AIOps-Triage-Engine")

    tags = build_run_identity_tags()

    assert tags["official"] == "false"
    assert tags["source"] == "local"
    assert tags["run_source"] == "local"
    assert "workflow_run_id" not in tags
    assert is_official_run_requested() is False


def test_official_github_actions_evidence_tags(monkeypatch):
    monkeypatch.setenv("LOG_TRIAGE_OFFICIAL_RUN", "true")
    monkeypatch.setenv("LOG_TRIAGE_RUN_SOURCE", "github_actions")
    monkeypatch.setenv("LOG_TRIAGE_RUN_REASON", "module10-smoke-official")
    monkeypatch.setenv("LOG_TRIAGE_RUN_OWNER", "tziyon31")
    monkeypatch.setenv("LOG_TRIAGE_GIT_SHA", "deadbeef")
    monkeypatch.setenv("LOG_TRIAGE_WORKFLOW_RUN_ID", "12345")
    monkeypatch.setenv("LOG_TRIAGE_WORKFLOW_NAME", "Official Experiment")
    monkeypatch.setenv("LOG_TRIAGE_ACTOR", "tziyon31")
    monkeypatch.setenv("LOG_TRIAGE_REPOSITORY", "tziyon31/AIOps-Triage-Engine")
    monkeypatch.setenv(
        "LOG_TRIAGE_EXPERIMENT_CONFIG",
        "config/experiments/smoke_official_run.yaml",
    )
    monkeypatch.setenv("LOG_TRIAGE_COMPARE_VARIANTS", "0")

    tags = build_run_identity_tags()

    assert tags["official"] == "true"
    assert tags["source"] == "github_actions"
    assert tags["run_source"] == "github_actions"
    assert tags["git_sha"] == "deadbeef"
    assert tags["workflow_run_id"] == "12345"
    assert tags["workflow_name"] == "Official Experiment"
    assert tags["actor"] == "tziyon31"
    assert tags["repository"] == "tziyon31/AIOps-Triage-Engine"
    assert tags["run_owner"] == "tziyon31"
    assert tags["run_reason"] == "module10-smoke-official"
    assert tags["experiment_config_path"] == (
        "config/experiments/smoke_official_run.yaml"
    )
    assert tags["compare_variants"] == "0"
    assert is_official_run_requested() is True


def test_official_false_string_stays_local(monkeypatch):
    monkeypatch.setenv("LOG_TRIAGE_OFFICIAL_RUN", "false")
    monkeypatch.setenv("LOG_TRIAGE_RUN_SOURCE", "github_actions")

    tags = build_run_identity_tags(extra_env={"LOG_TRIAGE_OFFICIAL_RUN": "false"})

    assert tags["official"] == "false"
    assert tags["source"] == "local"
    assert tags["run_source"] == "local"
