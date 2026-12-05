"""Authorized canonical SOC incident topology, separate from source/demo graphs.

Application-owned Python adapter only: no model tool, public route, arbitrary
Cypher, vulnerability inference or automatic ingestion hook is introduced.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from typing import Callable

from neo4j import Query, READ_ACCESS
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from contracts.models import AlertEvent, Incident
from knowledge_graph.incident_view import assemble, PROJECTION

NAMESPACE = "student3_soc_incidents_v1"
VERSION = "soc-incidents-v1"
NAMESPACE_PATTERN = r"student3_soc_[a-z0-9_]{1,65}"
LABELS = ("SOCGraphMeta", "SOCIncident", "SOCEvent", "Alert", "IP", "Host")
SCHEMA = tuple(f"CREATE CONSTRAINT soc_{label.lower()}_identity IF NOT EXISTS "
               f"FOR (n:{label}) REQUIRE (n.namespace, n.id) IS UNIQUE" for label in LABELS)
META = """MATCH (m:SOCGraphMeta {namespace:$namespace,id:'schema'})
RETURN m.version AS version, m.synthetic AS synthetic"""
INIT = """MERGE (m:SOCGraphMeta {namespace:$namespace,id:'schema'})
ON CREATE SET m.version=$version, m.synthetic=$synthetic
RETURN m.version AS version, m.synthetic AS synthetic"""
LOCK = """MATCH (m:SOCGraphMeta {namespace:$namespace,id:'schema'})
SET m.write_lock=randomUUID()
RETURN m.version AS version, m.synthetic AS synthetic"""
EXISTING_INCIDENT = """MATCH (i:SOCIncident {namespace:$namespace,id:$incident_id})
RETURN i.event_ids AS event_ids, i.source_updated_at AS updated_at,
       i.created_at AS created_at"""
OWNERS = """UNWIND $rows AS row
OPTIONAL MATCH (a:Alert {namespace:$namespace,id:row.alert_id})
OPTIONAL MATCH (e:SOCEvent {namespace:$namespace,id:row.event_id})
RETURN row.alert_id AS alert_id, row.event_id AS event_id,
 a.id AS existing_alert_id, e.id AS existing_event_id,
 a.incident_id AS alert_incident, a.event_id AS alert_event,
 e.incident_id AS event_incident, e.alert_id AS event_alert,
 e.payload_sha256 AS event_sha256"""
UPSERT = """MERGE (i:SOCIncident {namespace:$namespace,id:$incident_id})
ON CREATE SET i.created_at=$created_at
SET i.name=$title, i.synthetic=$synthetic, i.event_ids=$event_ids,
    i.source_updated_at=$updated_at
WITH i
UNWIND $rows AS row
MERGE (e:SOCEvent {namespace:$namespace,id:row.event_id})
SET e.incident_id=$incident_id, e.alert_id=row.alert_id,
    e.payload_sha256=row.event_sha256, e.source=row.source,
    e.external_id=row.external_id, e.occurred_at=row.occurred_at, e.synthetic=$synthetic
MERGE (a:Alert {namespace:$namespace,id:row.alert_id})
SET a.incident_id=$incident_id, a.event_id=row.event_id,
    a.name=row.title, a.synthetic=$synthetic
MERGE (i)-[:HAS_ALERT]->(a)
MERGE (a)-[:FROM_EVENT]->(e)
FOREACH (ip IN CASE WHEN row.source_ip IS NULL THEN [] ELSE [row.source_ip] END |
 MERGE (p:IP {namespace:$namespace,id:ip})
 SET p.name=ip, p.synthetic=$synthetic
 MERGE (p)-[:SOURCE_OF]->(a))
FOREACH (host IN CASE WHEN row.host_id IS NULL THEN [] ELSE [row.host_id] END |
 MERGE (h:Host {namespace:$namespace,id:host})
 SET h.name=host, h.synthetic=$synthetic
 MERGE (a)-[:TARGETS]->(h))"""
ROOTS = """MATCH (:SOCIncident {namespace:$namespace,id:$incident_id})-[:HAS_ALERT]->
(a:Alert {namespace:$namespace})
RETURN labels(a) AS labels, a PROJECTION AS properties ORDER BY a.id LIMIT $limit""".replace("PROJECTION", PROJECTION)
RELATIONSHIPS = """CALL () {
 MATCH (:SOCIncident {namespace:$namespace,id:$incident_id})-[:HAS_ALERT]->
 (a:Alert {namespace:$namespace})-[r:TARGETS]->(b:Host {namespace:$namespace})
 WHERE a.id IN $alert_ids
 RETURN a AS s,b AS t,type(r) AS relation
 UNION
 MATCH (:SOCIncident {namespace:$namespace,id:$incident_id})-[:HAS_ALERT]->
 (a:Alert {namespace:$namespace})<-[r:SOURCE_OF]-(b:IP {namespace:$namespace})
 WHERE a.id IN $alert_ids
 RETURN b AS s,a AS t,type(r) AS relation
}
RETURN labels(s) AS source_labels, s PROJECTION AS source_properties,
 labels(t) AS target_labels, t PROJECTION AS target_properties, relation
ORDER BY relation,s.id,t.id LIMIT $limit""".replace("PROJECTION", PROJECTION)


class AlertBinding(BaseModel):
    """Explicit alias from the backend's alert_id to the persisted source event."""
    model_config = ConfigDict(extra="forbid", strict=True)
    alert_id: str = Field(min_length=1, max_length=200)
    event: AlertEvent

    @field_validator("alert_id")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("Canonical IDs cannot be blank")
        return value


class IncidentSnapshot(BaseModel):
    """Internal operator DTO, not a new public API contract or authority token."""
    model_config = ConfigDict(extra="forbid", strict=True)
    incident: Incident
    alerts: list[AlertBinding] = Field(min_length=1, max_length=100)
    synthetic: bool = False

    @model_validator(mode="after")
    def coherent_ids(self):
        event_ids = [binding.event.event_id for binding in self.alerts]
        alert_ids = [binding.alert_id for binding in self.alerts]
        expected = self.incident.alert_ids
        if (len(set(event_ids)) != len(event_ids) or len(set(alert_ids)) != len(alert_ids)
                or len(set(expected)) != len(expected) or set(event_ids) != set(expected)):
            raise ValueError("Bindings must cover exactly the incident's distinct source event IDs")
        ids = [self.incident.incident_id, *expected]
        ids += [binding.event.alert.target_host_id for binding in self.alerts
                if binding.event.alert.target_host_id is not None]
        if any(not value.strip() for value in ids):
            raise ValueError("Canonical IDs cannot be blank")
        return self


def _iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def plan(snapshot):
    """Validate before any DB call and retain exact IDs, never demo aliases."""
    if not isinstance(snapshot, IncidentSnapshot):
        raise TypeError("Use a validated IncidentSnapshot")
    # Revalidate even when a caller used model_copy(update=...) without validation.
    snapshot = IncidentSnapshot.model_validate_json(snapshot.model_dump_json())
    rows = []
    for binding in sorted(snapshot.alerts, key=lambda item: item.alert_id):
        event = binding.event
        payload = event.model_dump(mode="json", exclude_none=True)
        payload["occurred_at"] = _iso(event.occurred_at)
        encoded = json.dumps(payload,
                             ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        rows.append({"alert_id": binding.alert_id, "event_id": event.event_id,
            "event_sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
            "source": event.source.value, "external_id": event.alert.external_id,
            "occurred_at": _iso(event.occurred_at), "title": event.alert.title,
            "source_ip": str(event.alert.source_ip) if event.alert.source_ip is not None else None,
            "host_id": event.alert.target_host_id})
    incident = snapshot.incident
    return {"incident_id": incident.incident_id, "title": incident.title,
            "created_at": _iso(incident.created_at), "updated_at": _iso(incident.updated_at),
            "event_ids": sorted(incident.alert_ids), "synthetic": snapshot.synthetic, "rows": rows}


class IncidentGraphStore:
    def __init__(self, driver, *, database="neo4j", namespace=NAMESPACE, timeout=5,
                 authorize_write: Callable[[str, str], bool] | None = None,
                 authorize_read: Callable[[str], bool] | None = None):
        if not re.fullmatch(NAMESPACE_PATTERN, namespace):
            raise ValueError("Use the dedicated canonical SOC namespace")
        if type(timeout) not in (int, float) or not 1 <= timeout <= 60:
            raise ValueError("Graph timeout must be between 1 and 60 seconds")
        self.driver, self.database, self.namespace, self.timeout = driver, database, namespace, timeout
        self.authorize_write, self.authorize_read = authorize_write, authorize_read

    def _read(self, query, **params):
        with self.driver.session(database=self.database, default_access_mode=READ_ACCESS) as session:
            return session.run(Query(query, timeout=self.timeout), namespace=self.namespace, **params).data()

    def _authorize_write(self, operation, identity):
        if self.authorize_write is None or self.authorize_write(operation, identity) is not True:
            raise PermissionError("Canonical graph write not authorized")

    @staticmethod
    def _ready(rows, synthetic=None):
        if (len(rows) != 1 or rows[0].get("version") != VERSION
                or type(rows[0].get("synthetic")) is not bool
                or synthetic is not None and rows[0]["synthetic"] != synthetic):
            raise RuntimeError("Canonical graph schema is missing, incompatible or a different data scope")

    def initialize(self, *, synthetic=False):
        """Explicit privileged setup; never automatically run by ingestion/read."""
        if type(synthetic) is not bool:
            raise ValueError("Synthetic scope must be explicit")
        self._authorize_write("schema", self.namespace)
        with self.driver.session(database=self.database) as session:
            for statement in SCHEMA:
                session.run(Query(statement, timeout=self.timeout)).consume()
            rows = session.run(Query(INIT, timeout=self.timeout), namespace=self.namespace,
                               version=VERSION, synthetic=synthetic).data()
        self._ready(rows, synthetic)

    def ingest(self, snapshot):
        parameters = plan(snapshot)
        self._authorize_write("ingest", parameters["incident_id"])
        # Serialise this adapter's writes within its namespace. This is not DB RBAC;
        # deployment must enforce real read/write permissions on its credentials.
        with self.driver.session(database=self.database) as session:
            with session.begin_transaction(timeout=self.timeout) as tx:
                self._ready(tx.run(LOCK, namespace=self.namespace).data(),
                            parameters["synthetic"])
                previous = tx.run(EXISTING_INCIDENT, namespace=self.namespace,
                                  incident_id=parameters["incident_id"]).data()
                if previous:
                    before = previous[0]
                    if (before["created_at"] != parameters["created_at"]
                            or not set(before["event_ids"]) <= set(parameters["event_ids"])
                            or datetime.fromisoformat(before["updated_at"]) > datetime.fromisoformat(parameters["updated_at"])):
                        raise ValueError("Canonical incident identity, membership or update history changed")
                owners = tx.run(OWNERS, namespace=self.namespace,
                                rows=parameters["rows"]).data()
                supplied = {item["event_id"]: item for item in parameters["rows"]}
                for owner in owners:
                    current = supplied[owner["event_id"]]
                    expected = {"alert_incident": parameters["incident_id"], "event_incident": parameters["incident_id"],
                        "alert_event": current["event_id"], "event_alert": current["alert_id"],
                        "event_sha256": current["event_sha256"]}
                    keys = []
                    if owner.get("existing_alert_id") is not None:
                        keys += ["alert_incident", "alert_event"]
                    if owner.get("existing_event_id") is not None:
                        keys += ["event_incident", "event_alert", "event_sha256"]
                    if any(owner.get(key) != expected[key] for key in keys):
                        raise ValueError("An alert/event identity is already bound to different canonical data")
                tx.run(UPSERT, namespace=self.namespace, **parameters).consume()
                tx.commit()
        return {"namespace": self.namespace, "incident_id": parameters["incident_id"],
                "event_ids": parameters["event_ids"], "alerts_upserted": len(parameters["rows"]),
                "synthetic": parameters["synthetic"], "source_approval_granted": False}

    def read_incident_graph(self, incident_id, correlation_id, *, trace_id=None, max_nodes=100, max_edges=200):
        # Existing view model/limits are validated before any query or callback.
        assemble(incident_id, correlation_id, [], [], max_nodes, max_edges, trace_id)
        if not incident_id.strip() or len(incident_id) > 200:
            raise ValueError("Invalid canonical incident ID")
        if self.authorize_read is None or self.authorize_read(incident_id) is not True:
            raise PermissionError("Canonical incident read not authorized")
        self._ready(self._read(META))
        roots = self._read(ROOTS, incident_id=incident_id, limit=max_nodes + 1)
        relationships = self._read(RELATIONSHIPS, incident_id=incident_id,
            alert_ids=[item["properties"]["id"] for item in roots[:max_nodes]], limit=max_edges + 1) if roots else []
        return assemble(incident_id, correlation_id, roots, relationships, max_nodes, max_edges, trace_id)

    def close(self):
        self.driver.close()


def connect_canonical_graph(*, write=False, authorize_write=None, authorize_read=None):
    """Fresh connection; never mutate the cached RAG/demo graph store."""
    from dotenv import load_dotenv
    from knowledge_graph.store import connect, ROOT
    load_dotenv(ROOT / ".env")
    namespace = os.getenv("NEO4J_INCIDENT_NAMESPACE", NAMESPACE)
    if not re.fullmatch(NAMESPACE_PATTERN, namespace):
        raise ValueError("Invalid canonical SOC namespace")
    connection = connect(write=write)
    return IncidentGraphStore(connection.driver, database=connection.database,
        namespace=namespace, timeout=connection.timeout,
        authorize_write=authorize_write, authorize_read=authorize_read)
