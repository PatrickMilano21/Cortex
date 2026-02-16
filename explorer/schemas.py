"""Explorer schemas — Pydantic models for diagram generation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class DiagramNode(BaseModel):
    id: str
    label: str = Field(..., max_length=60)
    description: str = Field(..., max_length=200)
    node_type: Literal["step", "decision", "input", "output", "store"] = "step"
    details: str = ""
    related_files: list[str] = []
    tags: list[str] = []


class DiagramEdge(BaseModel):
    source: str
    target: str
    label: str = ""


class DiagramResponse(BaseModel):
    title: str
    description: str
    nodes: list[DiagramNode]
    edges: list[DiagramEdge]

    @model_validator(mode="after")
    def validate_graph_integrity(self):
        # No duplicate node IDs (React Flow silently drops duplicates)
        ids = [n.id for n in self.nodes]
        if len(ids) != len(set(ids)):
            dupes = [x for x in ids if ids.count(x) > 1]
            raise ValueError(f"Duplicate node IDs: {set(dupes)}")
        # All edge endpoints reference existing nodes
        id_set = set(ids)
        for edge in self.edges:
            if edge.source not in id_set:
                raise ValueError(f"Edge source '{edge.source}' not in nodes")
            if edge.target not in id_set:
                raise ValueError(f"Edge target '{edge.target}' not in nodes")
        return self
