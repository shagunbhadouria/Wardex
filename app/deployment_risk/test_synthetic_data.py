"""Tests for the synthetic deployment generator (R-103 reproducibility)."""

from app.deployment_risk.synthetic_data import FEATURE_NAMES, generate_dataset


def test_dataset_size_and_reproducibility() -> None:
    a = generate_dataset(n=200, seed=11)
    assert len(a) == 200
    assert a == generate_dataset(n=200, seed=11)
    assert a != generate_dataset(n=200, seed=12)


def test_feature_row_matches_feature_names_order() -> None:
    d = generate_dataset(n=1, seed=1)[0]
    row = d.as_feature_row()
    assert len(row) == len(FEATURE_NAMES) == 6
    assert row[0] == float(d.lines_changed)
    assert row[5] == d.author_incident_rate


def test_values_in_valid_ranges_and_outcomes() -> None:
    for d in generate_dataset(n=500, seed=2):
        assert d.lines_changed >= 0
        assert d.files_changed >= 1
        assert 0 <= d.deploy_hour <= 23
        assert 0 <= d.day_of_week <= 6
        assert 0.0 <= d.author_incident_rate <= 1.0
        assert d.outcome in {"success", "incident"}


def test_both_outcomes_occur_with_incident_minority() -> None:
    data = generate_dataset(n=3000, seed=42)
    rate = sum(d.outcome == "incident" for d in data) / len(data)
    assert 0.05 < rate < 0.5
