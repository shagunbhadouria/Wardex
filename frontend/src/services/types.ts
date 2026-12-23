export interface Service {
  id: string;
  name: string;
  environment: string;
  baseline_cpu: number;
  baseline_memory: number;
  baseline_error_rate: number;
  created_at: string;
  updated_at: string;
}