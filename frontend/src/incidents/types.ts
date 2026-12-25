export interface Incident {
  id: string;
  service_id: string;
  status: string;
  severity: string;
  detected_at: string;
  resolved_at: string | null;
  root_cause: string | null;
  confidence_score: number | null;
  anomaly_type: string | null;
  remediation_action: string | null;
  supported_claims: Record<string, unknown>[] | null;
  rejected_claims: Record<string, unknown>[] | null;
  postmortem: string | null;
}

export interface IncidentDetailResponse {
  incident: Incident | null;
  remediations: Record<string, unknown>[];
  llm_calls: Record<string, unknown>[];
  similar_past: Record<string, unknown>[];
}