from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.metrics import delivery_metrics

NOW = datetime(2026, 6, 30, 12, tzinfo=UTC)


def deployment(minutes_ago, status="succeeded", lead=10, environment="production"):
    deployed = NOW - timedelta(minutes=minutes_ago)
    return SimpleNamespace(
        environment=environment,
        status=status,
        deployed_at=deployed,
        committed_at=deployed - timedelta(minutes=lead),
    )


def test_no_deployments():
    result = delivery_metrics([], NOW)
    assert result["deployments_per_week"] == 0
    assert result["change_failure_rate"] is None


def test_all_four_measures():
    history = [
        deployment(100, lead=10),
        deployment(80, "failed"),
        deployment(70, "failed"),
        deployment(50, lead=20),
    ]
    result = delivery_metrics(history, NOW)
    assert result["deployments_per_week"] == 0.5
    assert result["lead_time_minutes"] == 15
    assert result["change_failure_rate"] == 50
    assert result["recovery_time_minutes"] == 30


def test_another_environment_does_not_count_as_recovery():
    history = [deployment(80, "failed"), deployment(50, environment="test")]
    assert delivery_metrics(history, NOW)["recovery_time_minutes"] is None


def test_old_deployments_are_left_out():
    assert delivery_metrics([deployment(60 * 24 * 31)], NOW)["total_deployments"] == 0
