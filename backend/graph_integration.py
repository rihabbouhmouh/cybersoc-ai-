"""Bridge between persisted SOC incidents and the canonical graph."""

from sqlalchemy import select

from backend.store import SqlStore, _load
from backend.db import models as m
from backend.errors import ApiError
from contracts.models import Incident, AlertEvent, ErrorCode

from knowledge_graph.canonical_incidents import (
    AlertBinding,
    IncidentSnapshot,
)


def load_incident_snapshot(
    store: SqlStore,
    incident_id: str,
    *,
    synthetic: bool,
) -> IncidentSnapshot:
    """Build a validated snapshot from persisted backend records."""

    with store.session() as session:
        row = session.get(m.IncidentRow, incident_id)

        if row is None:
            raise ApiError(
                404,
                ErrorCode.NOT_FOUND,
                "Incident not found",
            )

        incident = _load(Incident, row.payload)

        rows = list(
            session.scalars(
                select(m.AlertRow).where(
                    m.AlertRow.incident_id == incident_id
                )
            )
        )

        bindings = [
            AlertBinding(
                alert_id=row.alert_id,
                event=_load(AlertEvent, row.payload),
            )
            for row in rows
        ]

        return IncidentSnapshot(
            incident=incident,
            alerts=bindings,
            synthetic=synthetic,
        )


def read_backend_incident_graph(
    store: SqlStore,
    incident_id: str,
    correlation_id: str,
):
    """Read the canonical graph for a backend-authorized incident."""
    import os

    from knowledge_graph.canonical_incidents import (
        connect_canonical_graph,
    )
    from knowledge_graph.incident_view import get_incident_graph

    incident = store.get_incident(incident_id)

    if os.getenv("NEO4J_INCIDENT_NAMESPACE") != (
        "student3_soc_rihab_demo_v1"
    ):
        return get_incident_graph(
            incident_id, correlation_id
        )

    snapshot = load_incident_snapshot(
        store, incident_id, synthetic=True
    )

    if not snapshot.alerts or not all(
        binding.event.source.value == "simulator"
        and binding.event.event_id.startswith("evt-sim-")
        for binding in snapshot.alerts
    ):
        return get_incident_graph(
            incident_id, correlation_id
        )

    graph = connect_canonical_graph(
        write=False,
        authorize_read=lambda identity: (
            identity == incident.incident_id
        ),
    )

    try:
        result = graph.read_incident_graph(
            incident_id,
            correlation_id,
            trace_id=incident.trace_id,
        )

        if result.result.nodes:
            return result

    finally:
        graph.close()

    return get_incident_graph(
        incident_id, correlation_id
    )


def sync_simulated_incident(
    incident_id: str,
    alert_id: str,
    event_id: str,
):
    """Synchronize a locally generated synthetic incident."""
    import os

    from dotenv import load_dotenv
    from backend.settings import Settings
    from backend.db.engine import make_engine
    from knowledge_graph.canonical_incidents import (
        connect_canonical_graph,
    )

    load_dotenv(".env")

    namespace = "student3_soc_rihab_demo_v1"

    if os.getenv("NEO4J_INCIDENT_NAMESPACE") != namespace:
        raise ValueError("Demo graph namespace required")

    engine = make_engine(Settings().database_url)

    try:
        if engine.url.database != "cybersoc_integration":
            raise ValueError("Integration database required")

        if engine.url.host not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Local integration database required")

        snapshot = load_incident_snapshot(
            SqlStore(engine),
            incident_id,
            synthetic=True,
        )

        if not all(
            b.event.source.value == "simulator"
            and b.event.event_id.startswith("evt-sim-")
            for b in snapshot.alerts
        ):
            raise ValueError("Only simulated events are allowed")

        if not any(
            b.alert_id == alert_id
            and b.event.event_id == event_id
            for b in snapshot.alerts
        ):
            raise ValueError("Simulator event identity mismatch")

        graph = connect_canonical_graph(
            write=True,
            authorize_write=lambda operation, identity: (
                operation == "ingest"
                and identity == incident_id
            ),
        )

        try:
            if graph.namespace != namespace:
                raise ValueError("Unexpected graph namespace")

            return graph.ingest(snapshot)

        finally:
            graph.close()

    finally:
        engine.dispose()
