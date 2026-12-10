from pydantic import BaseModel


class ReportSection(BaseModel):
    slug: str
    number: int
    title: str
    eyebrow: str
    score: int
    feasibility: str
    summary: str
    direct: str
    integration: str
    external: str
    custom: str
    limits: str
    bullets: list[str]
    recommendation: str
    cost: str


class ArchitectureNode(BaseModel):
    id: str
    title: str
    subtitle: str
    kind: str


class ArchitectureEdge(BaseModel):
    from_id: str
    to_id: str
    label: str


class RiskItem(BaseModel):
    id: str
    title: str
    level: str
    impact: str
    mitigation: str


class RoadmapPhase(BaseModel):
    id: str
    title: str
    subtitle: str
    status: str
    items: list[str]


class MockService(BaseModel):
    name: str
    status: str
    detail: str
    kind: str


class ReportEnvelope(BaseModel):
    title: str
    subtitle: str
    generated_at: str
    overall_score: int
    readiness: str
    sections: list[ReportSection]
    architecture_nodes: list[ArchitectureNode]
    architecture_edges: list[ArchitectureEdge]
    risks: list[RiskItem]
    roadmap: list[RoadmapPhase]
    services: list[MockService]