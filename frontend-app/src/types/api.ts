export interface StatsResponse {
  total_requests: number;
  total_actual_cost: number;
  total_estimated_cost: number;
  total_baseline_cost: number;
  money_saved: number;
  savings_percentage: number;
  average_latency_ms: number;
  average_quality_score: number | null;
  escalation_rate: number;
  simple_requests: number;
  moderate_requests: number;
  complex_requests: number;
  ollama_requests: number;
  gemini_requests: number;
  claude_requests: number;
  average_bleu_score: number | null;
  average_perplexity_score: number | null;
  average_hallucination_rate: number | null;
  average_rouge_score: number | null;
  // Cloudflare / unknown-cost tracking (added for GLM-4.7-Flash)
  cloudflare_requests?: number;
  unknown_cost_requests?: number;
  has_unknown_costs?: boolean;
}

export interface CostAnalyticsEntry {
  provider: string;
  requests: number;
  actual_cost: number | null;
  estimated_cost: number;
  baseline_cost: number;
  money_saved: number | null;
  savings_percentage: number | null;
  cost_unknown?: boolean;
}

export interface RoutingAnalyticsEntry {
  complexity: string;
  provider: string;
  requests: number;
}

export interface QualityAnalyticsEntry {
  verification_status: string;
  verification_method: string;
  requests: number;
  average_quality: number | null;
}

export interface EscalationAnalytics {
  total_requests: number;
  escalated_requests: number;
  non_escalated_requests: number;
  escalation_rate: number;
}

export interface ModelRecord {
  provider: string;
  model_id: string;
  quality_tier: number;
  input_cost_per_1k_tokens: number;
  output_cost_per_1k_tokens: number;
  average_latency_ms: number;
  enabled: boolean;
  cost_unknown?: boolean;
}

export interface RoutingConfig {
  simple_min_tier: number;
  moderate_min_tier: number;
  complex_min_tier: number;
  quality_threshold: number;
  enable_escalation: boolean;
}

export interface ClassifierStatus {
  model_type: string;
  training_samples: number;
  test_samples: number;
  accuracy: number;
  classes: string[];
  classification_report?: ClassificationReport | null;
}

export interface ClassifierRetrainResponse
  extends Omit<ClassifierStatus, "classification_report"> {
  status: "retrained";
}

export interface ClassificationMetrics {
  precision: number;
  recall: number;
  "f1-score": number;
  support: number;
}

export type ClassificationReport = Record<
  string,
  ClassificationMetrics | number
>;

export interface QualityDimensions {
  correctness: number;
  relevance: number;
  completeness: number;
  instruction_following: number;
}

export interface QualityVerification {
  quality_score: number;
  verification_status: string;
  verification_method: string;
  dimensions: QualityDimensions;
  reason: string;
}

export interface AttemptedModel {
  provider: string;
  model: string;
  quality_tier: number;
  status: string;
  error_type: string | null;
}

export interface CompletionRouting {
  primary_provider: string;
  primary_model: string;
  final_provider: string;
  final_model: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  quality_escalated: boolean;
  initial_model: string;
  initial_quality_score: number;
  final_quality_score: number;
  escalation_reason: string | null;
  attempted_models: AttemptedModel[];
}

export interface GenerationSettings {
  mode: "automatic" | "manual" | string;
  temperature: number;
  max_tokens: number;
}

export interface CompletionRequest {
  prompt: string;
  conversation_id?: string;
  operating_mode?: "auto" | "offline" | "demo";
  generation_mode?: "automatic" | "manual";
  temperature?: number;
  max_tokens?: number;
  enable_evaluation?: boolean;
  reference_answer?: string | null;
}

export interface ReferenceMetrics {
  bleu?: number | null;
  rouge_1?: number | null;
  rouge_2?: number | null;
  rouge_l?: number | null;
  meteor?: number | null;
  bert_score?: number | null;
}

export interface JudgeMetrics {
  factuality: number;
  relevance: number;
  coherence: number;
  fluency: number;
  completeness: number;
  overall: number;
  judge_model: string;
  scoring_method: string;
  reasoning: string;
}

export interface NlpEvaluationDetail {
  has_reference: boolean;
  reference_metrics?: ReferenceMetrics | null;
  judge_metrics: JudgeMetrics;
  evaluation_time_ms: number;
}

export interface CompletionResponse {
  request_id: string;
  conversation_id?: string | null;
  output: string;
  complexity: string;
  confidence: number;
  required_tier: number;
  model: string;
  provider: string;
  quality_tier: number;
  routing_reason: string;
  estimated_cost: number;
  baseline_cost: number;
  actual_cost: number | null;
  cost_status?: string;
  latency_ms: number;
  quality_score: number | null;
  verification_status: string;
  verification_method: string;
  quality: QualityVerification | null;
  routing: CompletionRouting;
  escalated: boolean;
  generation_settings: GenerationSettings;
  inference_time_ms: number;
  bleu_score: number | null;
  perplexity_score: number | null;
  hallucination_rate: number | null;
  rouge_score: number | null;
  evaluation?: NlpEvaluationDetail | null;
  response_source?: string;
  response_type?: string;
  operating_mode?: string;
  api_required?: boolean;
  knowledge_record_id?: string | null;
  knowledge_confidence?: number | null;
  knowledge_source_pdf?: string | null;
  knowledge_source_page?: number | null;
}

export interface RequestRecord {
  request_id: string;
  prompt: string;
  output: string;
  complexity: string;
  confidence: number;
  required_tier: number;
  provider: string;
  model: string;
  quality_tier: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost: number;
  baseline_cost: number;
  actual_cost: number | null;
  cost_status?: string | null;
  latency_ms: number;
  quality_score: number | null;
  verification_status: string;
  verification_method: string;
  primary_provider: string;
  primary_model: string;
  final_provider: string;
  final_model: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  quality_escalated: boolean;
  initial_model: string;
  initial_quality_score: number | null;
  final_quality_score: number | null;
  escalation_reason: string | null;
  escalated: boolean;
  routing_reason: string;
  created_at: string;
  inference_time_ms: number | null;
  bleu_score: number | null;
  perplexity_score: number | null;
  hallucination_rate: number | null;
  rouge_score: number | null;
}

export interface HealthResponse {
  status: string;
}

// ── Benchmark ────────────────────────────────────────────────────────────────

export interface BenchmarkItemResult {
  id: number;
  category: string;
  prompt: string;
  reference: string;
  response: string | null;
  inference_ms: number | null;
  bleu: number | null;
  rouge_l: number | null;
  hallucination_rate: number | null;
  perplexity: number | null;
  perplexity_status?: string | null;
  perplexity_model?: string | null;
  perplexity_evaluation_time_ms?: number | null;
  error: string | null;
}

export interface BenchmarkRunResponse {
  run_id: string;
  provider: string;
  model: string;
  started_at: string;
  completed_at: string;
  total_items: number;
  completed_items: number;
  failed_items: number;
  avg_inference_ms: number | null;
  avg_bleu: number | null;
  avg_rouge_l: number | null;
  avg_hallucination: number | null;
  perplexity_score: number | null;
  perplexity_status?: string | null;
  perplexity_model?: string | null;
  perplexity_evaluation_time_ms?: number | null;
  per_item_results: BenchmarkItemResult[];
  error: string | null;
}

// ── Authentication ───────────────────────────────────────────────────────────

export interface UserResponse {
  id: number;
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name?: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

// ── NLP Evaluation System (Standalone Dashboard & Matrix) ────────────────────

export interface ModelTarget {
  provider: string;
  model_id: string;
}

export interface ModelEvaluationSummary {
  provider: string;
  model: string;
  rank: number;
  overall_score: number;
  avg_bleu?: number | null;
  avg_rouge_1?: number | null;
  avg_rouge_2?: number | null;
  avg_rouge_l?: number | null;
  avg_meteor?: number | null;
  avg_bert_score?: number | null;
  avg_factuality: number;
  avg_relevance: number;
  avg_coherence: number;
  avg_fluency: number;
  avg_completeness: number;
  avg_latency_ms: number;
  success_rate: number;
  total_evaluations: number;
  error_count: number;
}

export interface ItemEvaluationResult {
  item_id: number;
  prompt: string;
  reference_answer?: string | null;
  category: string;
  provider: string;
  model: string;
  output: string;
  latency_ms: number;
  reference_metrics?: ReferenceMetrics | null;
  judge_metrics: JudgeMetrics;
  status: string;
  error_message?: string | null;
}

export interface EvaluationRunResponse {
  run_id: string;
  dataset_name: string;
  total_items: number;
  models_evaluated: string[];
  summary_matrix: ModelEvaluationSummary[];
  item_results: ItemEvaluationResult[];
  created_at?: string;
  execution_time_ms: number;
}

export interface EvaluationRunHistoryItem {
  id: number;
  run_id: string;
  dataset_name: string;
  models_evaluated: string[];
  total_items: number;
  top_model?: string | null;
  top_score?: number | null;
  created_at?: string | null;
}

export interface DatasetItem {
  id: number;
  prompt: string;
  reference_answer: string;
  category: string;
  dataset_id: string;
  is_custom: boolean;
  created_at?: string | null;
}

export type ApiKeyProvider =
  | "ollama"
  | "groq"
  | "gemini"
  | "openai"
  | "claude"
  | "cloudflare";

export interface ApiKeyStatus {
  provider: ApiKeyProvider;
  display_name: string;
  tier: number;
  model_id: string;
  is_configured: boolean;
  source: "user" | "env" | "none";
  masked_key?: string | null;
  masked_account_id?: string | null;
  base_url?: string | null;
  connection_status: "untested" | "connected" | "failed";
  last_tested_at?: string | null;
  last_error?: string | null;
  updated_at?: string | null;
}

export interface ApiKeyUpsertPayload {
  api_key: string;
  account_id?: string;
  base_url?: string;
}

export interface ApiKeyTestPayload {
  api_key?: string;
  account_id?: string;
  base_url?: string;
}

export interface ApiKeyTestResponse {
  provider: ApiKeyProvider;
  success: boolean;
  connection_status: "connected" | "failed";
  message: string;
  tested_at: string;
}

export interface ConversationMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  request_id?: string | null;
  provider?: string | null;
  model?: string | null;
  complexity?: string | null;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ConversationMessage[];
}
