from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "promotion_dispatch_payload.v1"

RESOLVED_KEYS = (
    "experiment_name",
    "comparison_group_id",
    "baseline_run_id",
    "expected_selected_run_id",
    "apply",
    "promotion_request_reason",
    "allow_non_current_baseline",
    "baseline_override_reason",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Parse a promotion_dispatch_payload.v1 JSON request for "
            "Controlled Candidate Promotion."
        )
    )
    parser.add_argument(
        "--json-text",
        default="",
        help="Raw promotion request JSON. When non-empty, JSON wins.",
    )
    parser.add_argument(
        "--json-path",
        default=None,
        help="Optional path to promotion request JSON file.",
    )
    parser.add_argument("--fallback-experiment-name", default="")
    parser.add_argument("--fallback-comparison-group-id", default="")
    parser.add_argument("--fallback-baseline-run-id", default="")
    parser.add_argument("--fallback-expected-selected-run-id", default="")
    parser.add_argument("--fallback-apply", default="false")
    parser.add_argument("--fallback-promotion-request-reason", default="")
    parser.add_argument("--fallback-allow-non-current-baseline", default="false")
    parser.add_argument("--fallback-baseline-override-reason", default="")
    parser.add_argument(
        "--github-env-path",
        default=None,
        help="Optional path to append KEY=value lines for GITHUB_ENV.",
    )
    parser.add_argument(
        "--print-json",
        action="store_true",
        help="Print the resolved payload JSON to stdout.",
    )
    return parser.parse_args()


def _normalize_bool_string(value: Any, *, field_name: str) -> str:
    text = str(value).strip().lower()
    if text in {"true", "false"}:
        return text
    raise SystemExit(f"{field_name} must be 'true' or 'false', got: {value!r}")


def _require_non_empty(value: str, field_name: str) -> str:
    if not value or not str(value).strip():
        raise SystemExit(f"Missing required field: {field_name}")
    return str(value).strip()


def load_json_text(*, json_text: str, json_path: str | None) -> str:
    text = (json_text or "").strip()
    if text:
        return text
    if json_path:
        path = Path(json_path)
        if not path.is_file():
            raise SystemExit(f"JSON path not found: {path}")
        return path.read_text(encoding="utf-8").strip()
    return ""


def parse_promotion_request_json(raw: str) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise SystemExit(f"promotion_request_json is not valid JSON: {error}") from error

    if not isinstance(payload, dict):
        raise SystemExit("promotion_request_json must be a JSON object")

    schema_version = str(payload.get("schema_version", "")).strip()
    if schema_version != SCHEMA_VERSION:
        raise SystemExit(
            "unsupported schema_version: "
            f"{schema_version!r} (expected {SCHEMA_VERSION})"
        )

    experiment_name = _require_non_empty(
        str(payload.get("experiment_name", "")),
        "experiment_name",
    )
    comparison_group_id = _require_non_empty(
        str(payload.get("comparison_group_id", "")),
        "comparison_group_id",
    )
    promotion_request_reason = _require_non_empty(
        str(payload.get("promotion_request_reason", "")),
        "promotion_request_reason",
    )
    apply = _normalize_bool_string(payload.get("apply", "false"), field_name="apply")
    allow_non_current_baseline = _normalize_bool_string(
        payload.get("allow_non_current_baseline", "false"),
        field_name="allow_non_current_baseline",
    )

    recommended = str(
        payload.get("recommended_selected_run_id")
        or payload.get("expected_selected_run_id")
        or ""
    ).strip()

    resolved = {
        "experiment_name": experiment_name,
        "comparison_group_id": comparison_group_id,
        "baseline_run_id": str(payload.get("baseline_run_id", "")).strip(),
        "expected_selected_run_id": recommended,
        "apply": apply,
        "promotion_request_reason": promotion_request_reason,
        "allow_non_current_baseline": allow_non_current_baseline,
        "baseline_override_reason": str(
            payload.get("baseline_override_reason", "")
        ).strip(),
        "source": "json",
    }
    return resolved


def resolve_from_fallbacks(args: argparse.Namespace) -> dict[str, str]:
    apply = _normalize_bool_string(args.fallback_apply, field_name="apply")
    allow_non_current_baseline = _normalize_bool_string(
        args.fallback_allow_non_current_baseline,
        field_name="allow_non_current_baseline",
    )
    return {
        "experiment_name": _require_non_empty(
            args.fallback_experiment_name,
            "experiment_name",
        ),
        "comparison_group_id": _require_non_empty(
            args.fallback_comparison_group_id,
            "comparison_group_id",
        ),
        "baseline_run_id": str(args.fallback_baseline_run_id or "").strip(),
        "expected_selected_run_id": str(
            args.fallback_expected_selected_run_id or ""
        ).strip(),
        "apply": apply,
        "promotion_request_reason": _require_non_empty(
            args.fallback_promotion_request_reason,
            "promotion_request_reason",
        ),
        "allow_non_current_baseline": allow_non_current_baseline,
        "baseline_override_reason": str(
            args.fallback_baseline_override_reason or ""
        ).strip(),
        "source": "inputs",
    }


def enforce_apply_rules(resolved: dict[str, str]) -> None:
    if resolved["allow_non_current_baseline"] == "true" and not resolved[
        "baseline_override_reason"
    ]:
        raise SystemExit(
            "baseline_override_reason is required when "
            "allow_non_current_baseline=true"
        )

    if not resolved["baseline_run_id"]:
        raise SystemExit("baseline_run_id is required")

    if resolved["apply"] == "true" and not resolved["expected_selected_run_id"]:
        raise SystemExit(
            "expected_selected_run_id / recommended_selected_run_id is "
            "required when apply=true"
        )


def write_github_env(path: Path, resolved: dict[str, str]) -> None:
    lines = [f"{key.upper()}={resolved[key]}" for key in RESOLVED_KEYS]
    lines.append(f"PROMOTION_REQUEST_SOURCE={resolved['source']}")
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main() -> int:
    args = parse_args()
    raw = load_json_text(json_text=args.json_text, json_path=args.json_path)

    if raw:
        # Consistent behavior: when JSON is provided, JSON wins.
        # Individual workflow inputs are ignored as fallbacks.
        print(
            "promotion_request_json provided; using JSON as source of truth "
            "(individual inputs ignored)."
        )
        resolved = parse_promotion_request_json(raw)
    else:
        print("No promotion_request_json provided; using individual inputs.")
        resolved = resolve_from_fallbacks(args)

    enforce_apply_rules(resolved)

    if args.github_env_path:
        write_github_env(Path(args.github_env_path), resolved)

    print("Resolved promotion request:")
    for key in RESOLVED_KEYS:
        print(f"- {key}={resolved[key]}")
    print(f"- source={resolved['source']}")

    if args.print_json:
        print(json.dumps(resolved, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
