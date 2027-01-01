"""The four DORA measures, calculated from the recorded deployments."""

from datetime import datetime, timedelta
from statistics import median

WINDOW_DAYS = 30


def delivery_metrics(deployments: list, now: datetime) -> dict:
    """Measure the last 30 days. Times are medians, in minutes."""
    start = now - timedelta(days=WINDOW_DAYS)
    recent = sorted((d for d in deployments if d.deployed_at >= start), key=lambda d: d.deployed_at)
    successes = [d for d in recent if d.status == "succeeded"]
    lead_times = [_minutes(d.committed_at, d.deployed_at) for d in successes]
    recovery_times = _recovery_times(recent)

    return {
        "window_days": WINDOW_DAYS,
        "total_deployments": len(recent),
        "deployments_per_week": round(len(successes) / (WINDOW_DAYS / 7), 1),
        "lead_time_minutes": round(median(lead_times), 1) if lead_times else None,
        "change_failure_rate": (
            round(100 * (len(recent) - len(successes)) / len(recent), 1) if recent else None
        ),
        "recovery_time_minutes": round(median(recovery_times), 1) if recovery_times else None,
    }


def _recovery_times(deployments: list) -> list[float]:
    """Time from the first failure in an environment to its next success."""
    failed_since: dict[str, datetime] = {}
    times = []
    for d in deployments:
        if d.status == "failed":
            failed_since.setdefault(d.environment, d.deployed_at)
        elif d.environment in failed_since:
            times.append(_minutes(failed_since.pop(d.environment), d.deployed_at))
    return times


def _minutes(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60
