"""Read-only dashboard metrics for the incident-creation cohort (UTC calendar periods)."""
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Iterable

from sqlalchemy import and_, case, func, select

from contracts.models import ActionStatus, DecisionType, Incident, IncidentStatus, InvestigationStatus, Severity

from .api.models import AnalyticsOverview, AnalyticsPeriod, CountItem, ClassificationCount, DurationMetric
from .db import models as m
from .store import SqlStore, _load


def _month_start(now: datetime, offset: int) -> datetime:
    month = now.year * 12 + now.month - 1 + offset
    return datetime(month // 12, month % 12 + 1, 1, tzinfo=timezone.utc)


def _buckets(now: datetime, period: AnalyticsPeriod) -> list[datetime]:
    if period == "12mo":
        return [_month_start(now, offset) for offset in range(-11, 1)]
    days = 7 if period == "7d" else 30
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return [midnight - timedelta(days=offset) for offset in range(days - 1, -1, -1)]


def _counts(keys: Iterable[str], counts: Counter) -> list[CountItem]:
    return [CountItem(key=key, count=counts[key]) for key in keys]


def _duration(start: datetime, end: datetime | str | None, now: datetime) -> float | None:
    if isinstance(end, str):
        try:
            end = datetime.fromisoformat(end.replace("Z", "+00:00"))
        except ValueError:
            return None
    if end is None or end.tzinfo is None or not start <= end <= now:
        return None
    return (end - start).total_seconds()


def read_overview(store: SqlStore, period: AnalyticsPeriod, cid: str) -> AnalyticsOverview:
    """Compute a full cohort, not an incident-list page; no writes or model calls.

    Use projected columns, a per-incident resolution subquery, and grouped action counts.
    Scope is incident creation date, with the currently recorded workflow state.
    """
    now = store.now().astimezone(timezone.utc)
    buckets = _buckets(now, period)
    start = buckets[0]
    cohort = (m.IncidentRow.created_at >= start, m.IncidentRow.created_at <= now)
    trend = [0] * len(buckets)
    severities: Counter = Counter()
    statuses: Counter = Counter()
    classifications: Counter = Counter()
    provisional: Counter = Counter()
    actions: Counter = Counter()
    decisions: Counter = Counter()
    executions: Counter = Counter()
    review_pending = investigation_samples = resolution_samples = 0
    investigation_seconds = resolution_seconds = 0.0

    # Only recorded resolution transitions for this cohort, never updated_at as a proxy.
    resolution = (
        select(m.EventRow.incident_id.label("incident_id"), func.max(m.EventRow.occurred_at).label("resolved_at"))
        .join(m.IncidentRow, m.IncidentRow.incident_id == m.EventRow.incident_id)
        .where(*cohort, m.EventRow.type == "incident.status_changed",
               m.EventRow.payload["status"].as_string() == "resolved", m.EventRow.occurred_at <= now)
        .group_by(m.EventRow.incident_id)
        .subquery()
    )
    with store.session() as session:
        # One row per incident, regardless of how many investigations or actions exist.
        # The only classification used is the current investigation's finding.
        stmt = select(
            m.IncidentRow.created_at, m.IncidentRow.status, m.IncidentRow.severity,
            m.JobRow.status.label("job_status"), m.JobRow.reviewed_at, m.JobRow.created_at.label("job_created"),
            m.JobRow.payload["result"]["classification"].as_string().label("classification"),
            m.JobRow.payload["result"]["completed_at"].as_string().label("completed_at"),
            resolution.c.resolved_at,
        ).outerjoin(m.JobRow, and_(m.JobRow.job_id == m.IncidentRow.current_investigation_id,
                                   m.JobRow.incident_id == m.IncidentRow.incident_id)
        ).outerjoin(resolution, resolution.c.incident_id == m.IncidentRow.incident_id).where(*cohort)
        rows = session.execute(stmt.execution_options(yield_per=1000))
        for row in rows:
            trend[bisect_right(buckets, row.created_at) - 1] += 1
            statuses[row.status] += 1
            severities[row.severity] += 1
            finished = row.job_status in (InvestigationStatus.completed.value, InvestigationStatus.needs_review.value)
            classification = row.classification if finished and row.classification else None
            classifications[classification] += 1
            if row.job_status == InvestigationStatus.needs_review.value:
                if classification is not None:
                    provisional[classification] += 1
                if row.reviewed_at is None:
                    review_pending += 1
            if finished and row.job_created:
                seconds = _duration(row.job_created, row.completed_at, now)
                if seconds is not None:
                    investigation_seconds += seconds
                    investigation_samples += 1
            if row.status in (IncidentStatus.resolved.value, IncidentStatus.closed.value):
                seconds = _duration(row.created_at, row.resolved_at, now)
                if seconds is not None:
                    resolution_seconds += seconds
                    resolution_samples += 1

        # Unique decision and execution foreign keys prevent duplicate action rows.
        # Expired-but-not-yet-updated pending approvals are shown as expired, read-only.
        effective_status = case(
            (and_(m.ProposalRow.status == ActionStatus.pending_approval.value, m.ProposalRow.expires_at <= now),
             ActionStatus.expired.value), else_=m.ProposalRow.status
        ).label("effective_status")
        action_rows = session.execute(
            select(effective_status, m.DecisionRow.decision, m.ExecutionRow.status.label("execution_status"), func.count())
            .select_from(m.ProposalRow)
            .join(m.IncidentRow, m.IncidentRow.incident_id == m.ProposalRow.incident_id)
            .outerjoin(m.DecisionRow, m.DecisionRow.action_id == m.ProposalRow.action_id)
            .outerjoin(m.ExecutionRow, m.ExecutionRow.action_id == m.ProposalRow.action_id)
            .where(*cohort)
            .group_by("effective_status", m.DecisionRow.decision, m.ExecutionRow.status)
        )
        for action_status, decision, execution, count in action_rows:
            actions[action_status] += count
            if decision is not None:
                decisions[decision] += count
            if execution is not None:
                executions[execution] += count
        recent = [_load(Incident, row.payload) for row in session.scalars(
            select(m.IncidentRow).where(*cohort)
            .order_by(m.IncidentRow.created_at.desc(), m.IncidentRow.incident_id.desc()).limit(5)
        )]

    total = sum(trend)
    resolved = statuses[IncidentStatus.resolved.value] + statuses[IncidentStatus.closed.value]
    return AnalyticsOverview(
        correlation_id=cid, period=period, from_at=start, as_of=now,
        total_incidents=total, active_incidents=total - resolved,
        high_critical=severities[Severity.high.value] + severities[Severity.critical.value],
        resolved_or_closed=resolved, awaiting_approval=statuses[IncidentStatus.awaiting_approval.value],
        review_pending=review_pending,
        trend=[CountItem(key=bucket.strftime("%Y-%m" if period == "12mo" else "%Y-%m-%d"), count=count)
               for bucket, count in zip(buckets, trend)],
        by_severity=_counts((x.value for x in Severity), severities),
        by_status=_counts((x.value for x in IncidentStatus), statuses),
        by_classification=[ClassificationCount(classification=key, count=count, provisional_count=provisional[key])
                           for key, count in sorted(classifications.items(), key=lambda pair: (-pair[1], pair[0] or ""))],
        actions_by_status=_counts((x.value for x in ActionStatus), actions),
        decisions=_counts((x.value for x in DecisionType), decisions),
        sandbox_executions=_counts(("executing", "succeeded", "failed"), executions),
        investigation_duration=DurationMetric(samples=investigation_samples,
            average_seconds=round(investigation_seconds / investigation_samples, 1) if investigation_samples else None),
        resolution_duration=DurationMetric(samples=resolution_samples,
            average_seconds=round(resolution_seconds / resolution_samples, 1) if resolution_samples else None),
        recent_incidents=recent,
    )
