export interface TopFeature {
  feature: string;
  importance: number;
  value: number;
}

export interface Deployment {
  id: string;
  service_id: string;
  commit_sha: string;
  author_github: string;
  risk_score: number | null;
  outcome: string | null;
  deployed_at: string;
  risk_explanation?: { top_features?: TopFeature[] } | null;
}