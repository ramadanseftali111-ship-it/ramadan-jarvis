export interface ReportSection {
  slug: string;
  number: number;
  title: string;
  eyebrow: string;
  score: number;
  feasibility: string;
  summary: string;
  direct: string;
  integration: string;
  external: string;
  custom: string;
  limits: string;
  bullets: string[];
  recommendation: string;
  cost: string;
}

export interface ArchitectureNode {
  id: string;
  title: string;
  subtitle: string;
  kind: string;
}

export interface ArchitectureEdge {
  from_id: string;
  to_id: string;
  label: string;
}

export interface RiskItem {
  id: string;
  title: string;
  level: string;
  impact: string;
  mitigation: string;
}

export interface RoadmapPhase {
  id: string;
  title: string;
  subtitle: string;
  status: string;
  items: string[];
}

export interface MockService {
  name: string;
  status: string;
  detail: string;
  kind: string;
}

export interface ReportEnvelope {
  title: string;
  subtitle: string;
  generated_at: string;
  overall_score: number;
  readiness: string;
  sections: ReportSection[];
  architecture_nodes: ArchitectureNode[];
  architecture_edges: ArchitectureEdge[];
  risks: RiskItem[];
  roadmap: RoadmapPhase[];
  services: MockService[];
}