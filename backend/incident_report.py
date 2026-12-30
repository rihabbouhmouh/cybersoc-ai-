"""Read-only PDF snapshot of a completed or provisional investigation."""
import io
import json
import re
from datetime import timezone
from enum import Enum
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate
from sqlalchemy import select

from contracts.models import ActionDecision, ActionExecutionResult, ActionProposal, AlertEvent, ErrorCode, Evidence, Incident
from .api.models import InvestigationJob
from .db import models as m
from .errors import ApiError
from .store import SqlStore, _load

READY = {"completed", "needs_review"}
LIMIT = 40
EVENT_LIMIT = 100


def filename(incident_id: str) -> str:
    return "cybersoc-report-" + re.sub(r"[^a-zA-Z0-9_-]", "_", incident_id)[:90] + ".pdf"


def _snapshot(store: SqlStore, incident_id: str):
    with store.session() as s:
        # All records in a PostgreSQL export refer to one committed database snapshot.
        if store.engine.dialect.name == "postgresql":
            s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        row = s.get(m.IncidentRow, incident_id)
        if row is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
        incident = _load(Incident, row.payload)
        jobrow = s.get(m.JobRow, incident.current_investigation_id) if incident.current_investigation_id else None
        if jobrow is None or jobrow.incident_id != incident_id or jobrow.status not in READY:
            raise ApiError(409, ErrorCode.CONFLICT, "Finish an investigation before exporting its report")
        job = _load(InvestigationJob, jobrow.payload)
        if job.result is None or job.result.incident_id != incident_id or job.result.status.value not in READY:
            raise ApiError(409, ErrorCode.CONFLICT, "No completed investigation result is available")
        alerts = [_load(AlertEvent, r.payload) for r in s.scalars(
            select(m.AlertRow).where(m.AlertRow.incident_id == incident_id)
            .order_by(m.AlertRow.received_at, m.AlertRow.alert_id).limit(LIMIT + 1))]
        evidence_ids = list(dict.fromkeys(job.result.evidence_ids))
        action_ids = list(dict.fromkeys(job.result.action_proposal_ids))
        evidence = {r.evidence_id: _load(Evidence, r.payload) for r in s.scalars(
            select(m.EvidenceRow).where(m.EvidenceRow.incident_id == incident_id,
                                        m.EvidenceRow.evidence_id.in_(evidence_ids[:LIMIT])))}
        actions = {}
        for p, d, x in s.execute(select(m.ProposalRow, m.DecisionRow, m.ExecutionRow)
                .outerjoin(m.DecisionRow, m.DecisionRow.action_id == m.ProposalRow.action_id)
                .outerjoin(m.ExecutionRow, m.ExecutionRow.action_id == m.ProposalRow.action_id)
                .where(m.ProposalRow.incident_id == incident_id, m.ProposalRow.action_id.in_(action_ids[:LIMIT]))):
            actions[p.action_id] = (_load(ActionProposal, p.payload),
                                    _load(ActionDecision, d.stored_payload) if d else None,
                                    _load(ActionExecutionResult, x.payload) if x else None)
        events = list(s.scalars(select(m.EventRow).where(m.EventRow.incident_id == incident_id)
                              .order_by(m.EventRow.sequence.desc()).limit(EVENT_LIMIT + 1)))
        timeline = [(e.sequence, e.occurred_at, e.type) for e in reversed(events[:EVENT_LIMIT])]
        return incident, job, alerts, evidence_ids, evidence, action_ids, actions, timeline, len(events) > EVENT_LIMIT


def _plain(value, max_length=1600):
    if value is None:
        return "Not recorded"
    if isinstance(value, Enum):
        value = value.value
    value = str(value)
    if len(value) > max_length:
        value = value[:max_length] + " [excerpt truncated]"
    # ReportLab's built-in fonts cover Western characters. Preserve unsupported characters
    # visibly as escape sequences, never interpret user-controlled text as PDF markup.
    value = "".join(c if c.isprintable() else " " for c in value)
    return escape(value.encode("cp1252", "backslashreplace").decode("cp1252"))


def _date(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC") if value else "Not recorded"


def generate_report(store: SqlStore, incident_id: str, exported_by: str) -> bytes:
    incident, job, alerts, evidence_ids, evidence, action_ids, actions, timeline, shortened = _snapshot(store, incident_id)
    result = job.result
    navy = colors.HexColor("#11263A")
    teal = colors.HexColor("#087E85")
    muted = colors.HexColor("#536579")
    styles = {
        "title": ParagraphStyle("ReportTitle", fontName="Helvetica-Bold", fontSize=26, leading=31, textColor=navy, spaceAfter=10),
        "heading": ParagraphStyle("ReportSection", fontName="Helvetica-Bold", fontSize=14, leading=19, textColor=teal, spaceBefore=15, spaceAfter=7, keepWithNext=True),
        "sub": ParagraphStyle("ReportItem", fontName="Helvetica-Bold", fontSize=11, leading=15, textColor=navy, spaceBefore=8, spaceAfter=4, keepWithNext=True),
        "body": ParagraphStyle("ReportBody", fontName="Helvetica", fontSize=10, leading=15, textColor=navy, spaceAfter=4, splitLongWords=1),
        "meta": ParagraphStyle("ReportMeta", fontName="Helvetica", fontSize=9, leading=13, textColor=muted, spaceAfter=5, splitLongWords=1),
        "notice": ParagraphStyle("ReportNotice", fontName="Helvetica-Bold", fontSize=10, leading=15, textColor=navy, backColor=colors.HexColor("#E9F3F3"), borderPadding=8, spaceBefore=6, spaceAfter=12),
    }
    story = []

    def add(value, style="body"):
        story.append(Paragraph(_plain(value), styles[style]))

    def field(label, value):
        story.append(Paragraph("<b>" + escape(label) + ":</b> " + _plain(value), styles["body"]))

    add("Incident investigation report", "title")
    add(incident.title, "sub")
    add(f"{incident.incident_id}  |  Exported {_date(store.now())}  |  By {exported_by}", "meta")
    add("Severity: " + incident.severity.value.upper() + "  |  Workflow status: " + incident.status.value.replace("_", " ").upper(), "notice")
    field("Created", _date(incident.created_at))
    field("Updated", _date(incident.updated_at))
    add("Investigation findings", "heading")
    field("Investigation", job.job_id)
    field("Status", job.status.value.replace("_", " "))
    field("Model", result.model_id)
    field("Completed", _date(result.completed_at))
    field("Classification", result.classification.replace("_", " "))
    field("Investigation severity", result.severity)
    field("Confidence", "Unknown (provisional; no calibrated score)" if result.confidence is None else f"{result.confidence:.1%} (stored score)")
    if job.status.value == "needs_review":
        add("Provisional classification. Human review does not calibrate confidence.", "notice")
        field("Human review", f"Reviewed by {job.reviewed_by} at {_date(job.reviewed_at)}" if job.reviewed_at else "Pending review; approval is blocked")
    field("Summary", result.summary)
    add("Associated alerts", "heading")
    for a in alerts[:LIMIT]:
        add(a.alert.title, "sub")
        field("Event / source", f"{a.event_id} / {a.source.value}")
        field("Detected", _date(a.occurred_at))
        field("Rule / severity", f"{a.alert.rule_id} / {a.alert.severity.value}")
        field("Source IP / target host", f"{a.alert.source_ip or 'Unknown'} / {a.alert.target_host_id or 'Unknown'}")
        field("Alert summary", a.alert.summary)
    if len(alerts) > LIMIT:
        add(f"Only the first {LIMIT} associated alerts are included.", "meta")
    if not alerts:
        add("No associated alert records found.")
    add("Retrieved evidence - current investigation", "heading")
    add("Retrieval relevance is not classification confidence.", "meta")
    if not evidence_ids:
        add("No evidence cited by this investigation.")
    for identity in evidence_ids[:LIMIT]:
        e = evidence.get(identity)
        if e is None:
            add(f"Missing evidence record: {identity}")
            continue
        add(f"{e.source_type.upper()} / {e.source_ref}  |  Relevance {e.score:.1%}", "sub")
        add(e.text_excerpt)
        field("Evidence ID", e.evidence_id)
        field("Retrieved", _date(e.retrieved_at))
        if e.provenance:
            field("Source", e.provenance.source_url)
            field("Corpus / source review", f"{e.provenance.corpus_version} / {e.provenance.review_status}")
            field("Content SHA-256", e.provenance.content_sha256)
        else:
            add("Source provenance not recorded.", "meta")
    if len(evidence_ids) > LIMIT:
        add(f"Only {LIMIT} of {len(evidence_ids)} evidence references included.", "meta")
    add("Response decisions and sandbox outcomes", "heading")
    add("Only actions proposed by the current investigation are listed.", "meta")
    if not action_ids:
        add("No action proposed.")
    for identity in action_ids[:LIMIT]:
        if identity not in actions:
            add(f"Missing action record: {identity}")
            continue
        proposal, decision, execution = actions[identity]
        add(proposal.action_type.value.replace("_", " ").title(), "sub")
        field("Action ID / status", f"{proposal.action_id} / {proposal.status.value}")
        field("Risk / approval required", f"{proposal.risk_level.value} / {'Yes' if proposal.approval_required else 'No'}")
        field("Proposed parameters", json.dumps(proposal.parameters.model_dump(mode="json", exclude={"schema_version"}), ensure_ascii=False))
        field("Reason", proposal.reason)
        field("Approval deadline", _date(proposal.expires_at))
        field("Proposal hash", proposal.proposal_hash)
        field("Cited evidence", ", ".join(proposal.evidence_ids))
        if decision:
            field("Human decision", f"{decision.decision.value} by {decision.approved_by} at {_date(decision.decided_at)}")
            field("Decision ID", decision.decision_id)
            field("Decision comment", decision.comment)
        else:
            field("Human decision", "No decision recorded")
        if execution:
            field("Simulation outcome", f"{execution.status.value} in {execution.environment}")
            field("Execution started / finished", f"{_date(execution.started_at)} / {_date(execution.finished_at)}")
            field("Recorded result", execution.detail)
            field("Audit reference", execution.audit_event_id)
        else:
            field("Simulation outcome", "No execution recorded")
    if len(action_ids) > LIMIT:
        add(f"Only {LIMIT} of {len(action_ids)} action references included.", "meta")
    add("Incident activity history", "heading")
    add("Incident-wide event history; includes earlier investigations. Listed in recorded sequence.", "meta")
    if shortened:
        add(f"Only the latest {EVENT_LIMIT} events are included.", "meta")
    if not timeline:
        add("No events recorded.")
    for sequence, when, event_type in timeline:
        add(f"{sequence:03d}  |  {_date(when)}  |  {event_type}", "meta")
    add("Scope and limitations", "heading")
    add("This is a snapshot of stored records, not a new AI analysis. Sandbox success or a resolved incident means workflow completion, not independently verified threat remediation.")
    add("Evidence relevance does not measure attack probability. Missing information is not inferred. This report is not a complete forensic or audit-log export.")

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=66, bottomMargin=48,
                            title="CyberSOC AI - Incident investigation report", author="CyberSOC AI")

    def decorate(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(navy)
        canvas.rect(0, h - 43, w, 43, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(42, h - 26, "CyberSOC AI / Case report")
        canvas.setStrokeColor(colors.HexColor("#D4DFE5"))
        canvas.line(42, 36, w - 42, 36)
        canvas.setFillColor(muted)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(42, 23, "Internal SOC record | Snapshot")
        canvas.drawRightString(w - 42, 23, f"Page {doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return out.getvalue()
