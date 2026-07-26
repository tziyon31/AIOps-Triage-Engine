from __future__ import annotations

import os
from typing import Mapping


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip()


def _env_truthy(name: str) -> bool:
    return _env(name).lower() in {"1", "true", "yes", "on"}


def is_official_run_requested() -> bool:
    """Return True only when official evidence mode is explicitly enabled."""
    return _env_truthy("LOG_TRIAGE_OFFICIAL_RUN")


def build_run_identity_tags(
    *,
    experiment_config_path: str | None = None,
    compare_variants: str | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """
    Build stable identity tags for MLflow evidence.

    This module must not import the MLflow SDK.
    Local runs are never official unless LOG_TRIAGE_OFFICIAL_RUN is explicitly set.
    """
    env = dict(os.environ)
    if extra_env:
        env.update({key: str(value) for key, value in extra_env.items()})

    def read(name: str, default: str = "") -> str:
        value = env.get(name)
        if value is None:
            return default
        return str(value).strip()

    official_requested = read("LOG_TRIAGE_OFFICIAL_RUN", "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

    resolved_experiment_config = (
        experiment_config_path
        or read("LOG_TRIAGE_EXPERIMENT_CONFIG")
        or "unknown"
    )
    resolved_compare_variants = (
        compare_variants
        if compare_variants is not None
        else read("LOG_TRIAGE_COMPARE_VARIANTS", "0")
    )

    if not official_requested:
        # Force local non-official identity even if other env vars look "CI-like".
        tags = {
            "official": "false",
            "source": "local",
            "run_source": "local",
            "experiment_config_path": resolved_experiment_config,
            "compare_variants": resolved_compare_variants,
        }

        run_reason = read("LOG_TRIAGE_RUN_REASON")
        if run_reason:
            tags["run_reason"] = run_reason

        run_owner = read("LOG_TRIAGE_RUN_OWNER")
        if run_owner:
            tags["run_owner"] = run_owner

        return tags

    git_sha = (
        read("LOG_TRIAGE_GIT_SHA")
        or read("GITHUB_SHA")
        or "unknown"
    )
    workflow_run_id = (
        read("LOG_TRIAGE_WORKFLOW_RUN_ID")
        or read("GITHUB_RUN_ID")
        or "unknown"
    )
    workflow_name = (
        read("LOG_TRIAGE_WORKFLOW_NAME")
        or read("GITHUB_WORKFLOW")
        or "unknown"
    )
    actor = (
        read("LOG_TRIAGE_ACTOR")
        or read("GITHUB_ACTOR")
        or "unknown"
    )
    repository = (
        read("LOG_TRIAGE_REPOSITORY")
        or read("GITHUB_REPOSITORY")
        or "unknown"
    )
    run_owner = read("LOG_TRIAGE_RUN_OWNER") or actor
    run_reason = read("LOG_TRIAGE_RUN_REASON") or "unspecified"
    run_source = read("LOG_TRIAGE_RUN_SOURCE") or "github_actions"

    return {
        "official": "true",
        "source": "github_actions",
        "run_source": run_source,
        "git_sha": git_sha,
        "workflow_run_id": workflow_run_id,
        "workflow_name": workflow_name,
        "actor": actor,
        "repository": repository,
        "run_owner": run_owner,
        "run_reason": run_reason,
        "experiment_config_path": resolved_experiment_config,
        "compare_variants": resolved_compare_variants,
    }
