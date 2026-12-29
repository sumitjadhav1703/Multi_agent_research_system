export interface ResearchRun {
  run_id: string;
  status: string;
  topic: string;
  approval_status: string | null;
  stop_reason: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  attempts: number;
  cancel_requested: boolean;
  provider_work_started: boolean;
  error_code: string | null;
  budgets: Record<string, number>;
  /** Ledger usage; present on GET /research-runs/{id}, absent on create. */
  usage?: UsageFigures;
  reused?: boolean;
}

export interface RunEvent {
  sequence_id: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface UsageSnapshot {
  identity_scope: string;
  one_use_consumed: boolean;
  one_use_refunded: boolean;
  run_ids: string[];
  global_max_active_runs: number;
  global_active_runs: number;
  global_daily_cap: number;
  global_daily_starts: number;
  limits: Record<string, number>;
  /** Owner-scoped UsageLedger totals. Null means not measured (not zero). */
  llm_calls?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  total_tokens?: number | null;
  search_calls?: number | null;
  estimated_cost_usd: number | string | null;
  note: string;
}

export interface UsageFigures {
  llm_calls: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  search_calls: number | null;
  estimated_cost_usd: number | string | null;
}

export const EMPTY_USAGE: UsageFigures = {
  llm_calls: null,
  prompt_tokens: null,
  completion_tokens: null,
  total_tokens: null,
  search_calls: null,
  estimated_cost_usd: null,
};

export interface SnapshotSource {
  source_id: string;
  url: string;
  canonical_url: string;
  domain: string;
  title: string;
  excerpt: string | null;
  extraction_method: string;
  retrieved_at: string | null;
  content_hash: string;
}

export interface SnapshotPassage {
  evidence_id: string;
  source_id: string;
  subquestion_id: string | null;
  quote: string;
}

export interface SnapshotClaim {
  claim_id: string;
  text: string;
  status: string;
  verification_reason: string | null;
  evidence_ids: string[];
}

export interface StoredReport {
  version: number;
  markdown: string;
  approval_state: string;
  created_at: string;
}

export interface ArtifactSnapshot {
  warnings?: string[];
  run_id: string;
  wording: string;
  report: StoredReport | null;
  sources: SnapshotSource[];
  passages: SnapshotPassage[];
  claims: SnapshotClaim[];
  usage: UsageFigures;
}

export interface HealthReady {
  status: string;
  app_env?: string;
  allow_paid_models?: boolean;
  use_mock_provider?: boolean;
  roles?: string[];
  allowlist_size?: number;
  database?: string;
}

export type ConnectionState = "idle" | "live" | "reconnecting" | "closed";

export interface EventsPage {
  run_id: string;
  events: RunEvent[];
}

export interface EvaluationSummary {
  published: boolean;
  visibility?: string;
  measured: boolean;
  dataset?: string;
  dataset_cases?: number;
  systems_compared?: string[];
  frozen_source_snapshot?: boolean;
  run_date?: string;
  judge?: {
    measured: boolean;
    deepeval_version?: string;
    model?: string;
    temperature?: number;
    scores?: Record<string, number> | null;
    cases_judged?: number;
    numeric_scores?: number;
    status_counts?: Record<string, number>;
    error_count?: number;
    note?: string;
    metrics?: { name: string; result: string }[];
    chart?: { label: string; count: number }[];
  };
  deterministic?: {
    kind?: string;
    system?: string;
    dataset?: number;
    runs: number;
    fixture_mismatches: number;
    unlabeled_issues?: number;
    passed?: boolean;
    chart?: { label: string; count: number }[];
    rows?: {
      run_id: string;
      case_id: string;
      system?: string;
      issue_codes: string[];
      expect_issue_codes?: string[] | null;
      matched_expectation: boolean | null;
    }[];
    note?: string;
  };
  citation_checks?: {
    note?: string;
    fixture_self_check_passed?: boolean;
  };
}
