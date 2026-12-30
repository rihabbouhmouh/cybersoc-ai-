"""Proposed incident graph view contract for Student 4; no HTTP route here."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator, model_serializer

from rag.contracts import Contract


class GraphData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    entity_id: str | None = Field(default=None, max_length=200)
    synthetic: bool | None = None
    source_ref: str | None = Field(default=None, max_length=200)
    source_url: str | None = Field(default=None, max_length=2048)
    note: str | None = Field(default=None, max_length=500)

    @model_serializer(mode="wrap")
    def omit_empty(self, handler):
        return {key: value for key, value in handler(self).items() if value is not None}


class GraphNode(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=1000)
    type: Literal["IP", "Host", "User", "Alert", "Technique", "CVE", "CWE", "Malware"]
    label: str = Field(min_length=1, max_length=200)
    data: GraphData = Field(default_factory=GraphData)


class GraphEdge(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=1000)
    target: str = Field(min_length=1, max_length=1000)
    type: Literal["SOURCE_OF", "TARGETS", "INVOLVES", "INDICATES", "HAS_VULNERABILITY", "USES", "HAS_WEAKNESS", "CHILD_OF"]
    data: GraphData = Field(default_factory=GraphData)


class IncidentGraphBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    nodes: list[GraphNode] = Field(default_factory=list, max_length=500)
    edges: list[GraphEdge] = Field(default_factory=list, max_length=1000)
    truncated: bool = False

    @model_validator(mode="after")
    def valid_topology(self):
        ids = [node.id for node in self.nodes]
        edge_ids = [edge.id for edge in self.edges]
        if len(ids) != len(set(ids)) or len(edge_ids) != len(set(edge_ids)):
            raise ValueError("Duplicate graph view identities")
        if any(edge.source not in ids or edge.target not in ids for edge in self.edges):
            raise ValueError("Graph edge references a missing node")
        return self


class IncidentGraphResult(Contract):
    incident_id: str = Field(min_length=1, max_length=200)
    result: IncidentGraphBody
