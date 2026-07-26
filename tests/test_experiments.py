from src.log_triage.experiments import (
    build_feature_pipeline_identity,
    build_model_family_variants,
    build_variant_baseline_tags,
    load_experiment_config,
    stable_json_sha256,
    validate_baseline_variant_name,
)


def test_stable_json_sha256_is_order_independent():
    first = {"b": 2, "a": 1}
    second = {"a": 1, "b": 2}

    assert stable_json_sha256(first) == stable_json_sha256(second)


def test_model_family_variants_define_experiment_contract():
    variants = build_model_family_variants(
        model_max_iter=1000,
        random_state=42,
    )

    assert [variant.variant_name for variant in variants] == [
        "manual_tfidf_logistic_regression",
        "manual_tfidf_sgd_log_loss",
    ]

    for variant in variants:
        assert variant.variant_type == "model_family"
        assert variant.comparison_type == "model_family"
        assert variant.changed_variable == "model_family"
        assert "feature_pipeline" in variant.controlled_variables
        assert "evaluation_code" in variant.controlled_variables
        assert variant.model_family in {"LogisticRegression", "SGDClassifier"}


def test_feature_pipeline_identity_changes_when_vectorizer_params_change():
    first = build_feature_pipeline_identity(
        feature_pipeline_name="manual_features_plus_tfidf",
        vectorizer_name="TfidfVectorizer",
        vectorizer_params={"max_features": 1000},
        manual_feature_names=["error_count", "warning_count"],
    )

    second = build_feature_pipeline_identity(
        feature_pipeline_name="manual_features_plus_tfidf",
        vectorizer_name="TfidfVectorizer",
        vectorizer_params={"max_features": 2000},
        manual_feature_names=["error_count", "warning_count"],
    )

    assert first.feature_pipeline_sha256 != second.feature_pipeline_sha256


def test_model_family_yaml_declares_explicit_baseline_variant():
    config = load_experiment_config("config/experiments/model_family.yaml")
    assert config.baseline_variant_name == "manual_tfidf_logistic_regression"


def test_baseline_variant_name_validation_passes_for_exact_match():
    variants = build_model_family_variants(model_max_iter=1000, random_state=42)
    errors = validate_baseline_variant_name(
        baseline_variant_name="manual_tfidf_logistic_regression",
        variants=variants,
    )
    assert errors == []


def test_baseline_variant_name_validation_fails_when_missing_from_variants():
    variants = build_model_family_variants(model_max_iter=1000, random_state=42)
    errors = validate_baseline_variant_name(
        baseline_variant_name="does_not_exist",
        variants=variants,
    )
    assert errors
    assert "must match exactly one variant_name" in errors[0]


def test_baseline_variant_name_required_when_multiple_variants():
    variants = build_model_family_variants(model_max_iter=1000, random_state=42)
    errors = validate_baseline_variant_name(
        baseline_variant_name=None,
        variants=variants,
    )
    assert errors
    assert "required when the experiment defines more than one variant" in errors[0]


def test_build_variant_baseline_tags_for_baseline_and_candidate():
    baseline_tags = build_variant_baseline_tags(
        variant_name="manual_tfidf_logistic_regression",
        baseline_variant_name="manual_tfidf_logistic_regression",
    )
    candidate_tags = build_variant_baseline_tags(
        variant_name="manual_tfidf_sgd_log_loss",
        baseline_variant_name="manual_tfidf_logistic_regression",
    )

    assert baseline_tags == {
        "baseline": "true",
        "variant_role": "baseline",
        "baseline_variant_name": "manual_tfidf_logistic_regression",
    }
    assert candidate_tags == {
        "baseline": "false",
        "variant_role": "candidate",
        "baseline_variant_name": "manual_tfidf_logistic_regression",
    }


def test_build_variant_baseline_tags_none_without_config():
    assert (
        build_variant_baseline_tags(
            variant_name="manual_tfidf_logistic_regression",
            baseline_variant_name=None,
        )
        is None
    )


def test_promotion_happy_path_yaml_loads_and_validates():
    config = load_experiment_config(
        "config/experiments/promotion_happy_path.yaml"
    )
    assert config.experiment_name == "promotion_happy_path_controlled_fixture"
    assert config.baseline_variant_name == "weak_sgd_log_loss"
    assert [variant.variant_name for variant in config.variants] == [
        "weak_sgd_log_loss",
        "good_logistic_regression_1000",
        "good_logistic_regression_2000",
    ]

    from src.log_triage.config import load_training_config
    from src.log_triage.experiments import validate_experiment_config

    errors = validate_experiment_config(
        experiment_config=config,
        training_config=load_training_config(),
    )
    assert errors == []


def test_promotion_happy_path_baseline_and_candidate_tags():
    config = load_experiment_config(
        "config/experiments/promotion_happy_path.yaml"
    )

    baseline_tags = build_variant_baseline_tags(
        variant_name="weak_sgd_log_loss",
        baseline_variant_name=config.baseline_variant_name,
    )
    candidate_tags = build_variant_baseline_tags(
        variant_name="good_logistic_regression_1000",
        baseline_variant_name=config.baseline_variant_name,
    )

    assert baseline_tags == {
        "baseline": "true",
        "variant_role": "baseline",
        "baseline_variant_name": "weak_sgd_log_loss",
    }
    assert candidate_tags == {
        "baseline": "false",
        "variant_role": "candidate",
        "baseline_variant_name": "weak_sgd_log_loss",
    }
