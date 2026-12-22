export type MarketOutlook =
  | 'sideways'
  | 'bullish'
  | 'mildly_bullish'
  | 'bearish'
  | 'mildly_bearish'
  | 'volatile'
  | 'high_volatility'
  | 'low_volatility'
  | 'uncertain';

export type IntentType =
  | 'strategy_recommendation'
  | 'strategy_comparison'
  | 'explain_concept'
  | 'scenario_analysis'
  | 'parameter_update'
  | 'auto_execution_blocked';

export type RiskProfile = 'defined_risk' | 'balanced' | 'income' | 'undefined_allowed';

export type OptionAction = 'BUY' | 'SELL';
export type OptionType = 'CE' | 'PE';

export interface OptionLegInput {
  id?: string;
  action: OptionAction;
  option_type: OptionType;
  strike: number;
  lots: number;
  iv?: number;
  premium?: number | null;
}

export interface EvaluatedLeg {
  id: string;
  action: OptionAction;
  option_type: OptionType;
  strike: number;
  lots: number;
  quantity: number;
  iv: number;
  iv_pct: number;
  premium: number;
  model_price: number;
  intrinsic: number;
  extrinsic: number;
  pricing_source: 'black_scholes_theoretical' | 'supplied_override';
  cashflow_inr: number;
  delta: number;
  delta_total: number;
  gamma: number;
  theta_daily_inr: number;
  vega_per_1pct_inr: number;
  rho_per_1pct_inr: number;
}

export interface PortfolioGreeks {
  delta: number;
  delta_total: number;
  gamma: number;
  theta_daily_inr: number;
  vega_per_1pct_inr: number;
  rho_per_1pct_inr: number;
}

export interface PayoffPoint {
  spot: number;
  pct_move: number;
  expiry_pnl: number;
  theoretical_pnl: number;
}

export interface TailRiskInfo {
  upside_slope: number;
  downside_slope: number;
  unlimited_upside_loss: boolean;
  unlimited_upside_gain: boolean;
  naked_put_downside: boolean;
  is_defined_risk: boolean;
}

export interface EvaluatedStrategy {
  strategy_name: string;
  category?: string;
  summary?: string;
  thesis?: string;
  symbol: string;
  spot: number;
  lot_size: number;
  dte: number;
  days_elapsed: number;
  risk_free_rate: number;
  dividend_yield: number;
  avg_iv_pct: number;
  iv_shift_pct: number;
  pricing_engine: string;
  legs: EvaluatedLeg[];
  net_cashflow_inr: number;
  net_premium_per_unit: number;
  credit_or_debit: 'CREDIT' | 'DEBIT';
  max_profit_inr: number | null;
  max_profit_unlimited: boolean;
  max_loss_inr: number | null;
  max_loss_unlimited: boolean;
  max_loss_zero_floor_risk: boolean;
  is_defined_risk: boolean;
  tail_risk: TailRiskInfo;
  breakevens: number[];
  probability_of_profit_pct: number;
  risk_reward_ratio: number | null;
  estimated_margin_inr: number;
  margin_methodology: string;
  margin_is_proxy: boolean;
  return_on_margin_pct: number | null;
  greeks: PortfolioGreeks;
  payoff_curve: PayoffPoint[];
  eligible?: boolean;
  disqualification_reasons?: string[];
  guardrails?: GuardrailReport;
}

export interface StressTestCell {
  spot_shock_pct: number;
  shocked_spot: number;
  pnl_inr: number;
}

export interface StressTestResult {
  spot_shocks_pct: number[];
  iv_shocks_pct: number[];
  matrix: Array<{
    iv_shift_pct: number;
    cells: StressTestCell[];
  }>;
}

export interface ExtractedIntent {
  symbol: string | null;
  outlook: MarketOutlook | null;
  horizon_days: number | null;
  max_capital_inr: number | null;
  risk_profile: RiskProfile | null;
  preferred_strategy: string | null;
  requests_auto_execution: boolean;
  missing_fields: string[];
  confidence_notes: string;
  // Extended structured schema fields matching Feature B
  intent_type?: IntentType;
  strategy_preferences?: string[];
  additional_constraints?: string[];
  scenario_shock_pct?: number | null;
}

export interface ScenarioImpact {
  symbol: string;
  strategy_name: string;
  base_spot: number;
  shock_pct: number;
  shocked_spot: number;
  pnl_at_shock_t0_inr: number;
  pnl_at_shock_expiry_inr: number;
  max_profit_inr: number | null;
  max_loss_inr: number | null;
  breakevens: number[];
  delta_impact_note: string;
}

export interface ConversationState {
  conversation_id: string;
  symbol: string | null;
  market_outlook: MarketOutlook | null;
  time_horizon_days: number | null;
  risk_preference: RiskProfile | null;
  capital_limit: number | null;
  strategy_preferences: string[];
  additional_constraints: string[];
  active_strategy: EvaluatedStrategy | null;
  updated_at: string;
}

export interface ConversationTurn {
  id: string;
  created_at: string;
  user_prompt: string;
  response: CopilotAnalyzeResponse;
}

export interface ConversationRecord {
  conversation_id: string;
  state: ConversationState;
  turns: ConversationTurn[];
}

export interface ClarificationQuestion {
  id: string;
  field: 'symbol' | 'outlook' | 'horizon_days' | 'max_capital_inr' | 'risk_profile';
  question: string;
  why_it_matters: string;
  options: Array<{ label: string; value: string }>;
}

export interface MarketCitation {
  title: string;
  url: string;
}

export type DataFeedMode = 'live' | 'delayed' | 'historical' | 'simulated';
export type DataStatus = 'ok' | 'degraded' | 'error';
export type MarketProviderId = 'yahoo' | 'twelve_data' | 'mock';
export type HistoricalRange = '1mo' | '3mo' | '6mo' | '1y';

export interface OHLCBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface MarketQuote {
  symbol: string;
  name: string;
  provider_id: MarketProviderId;
  provider_symbol: string;
  price: number | null;
  currency: string;
  source: string;
  timestamp: string;
  data_status: DataStatus;
  feed_type: DataFeedMode;
  open: number | null;
  high: number | null;
  low: number | null;
  previous_close: number | null;
  change: number | null;
  change_pct: number | null;
  volume: number | null;
  historical_volatility_pct: number | null;
  india_vix: number | null;
  fallback_used: boolean;
  error: string | null;
  warnings: string[];
}

export interface HistoricalSeries {
  symbol: string;
  provider_id: MarketProviderId;
  provider_symbol: string;
  currency: string;
  source: string;
  timestamp: string;
  data_status: DataStatus;
  feed_type: DataFeedMode;
  interval: '1d';
  range: HistoricalRange;
  bars: OHLCBar[];
  historical_volatility_pct: number | null;
  fallback_used: boolean;
  error: string | null;
  warnings: string[];
}

export interface OptionChainLegQuote {
  premium: number;
  bid: number;
  ask: number;
  open_interest: number;
  volume: number;
  iv_pct: number;
  delta: number;
  gamma: number;
  theta_daily_inr: number;
  vega_per_1pct_inr: number;
}

export interface OptionChainRow {
  strike: number;
  is_atm: boolean;
  call: OptionChainLegQuote;
  put: OptionChainLegQuote;
}

export interface OptionChainResponse {
  symbol: string;
  spot: number;
  lot_size: number;
  strike_step: number;
  currency: string;
  expiry_date: string;
  dte: number;
  available_expiries: Array<{ label: string; date: string; dte: number }>;
  source: string;
  timestamp: string;
  data_status: DataStatus;
  feed_type: DataFeedMode;
  is_live_option_chain: boolean;
  pcr_oi: number;
  max_pain_strike: number;
  total_call_oi: number;
  total_put_oi: number;
  spot_source: string;
  spot_feed_type: DataFeedMode;
  disclaimer: string;
  rows: OptionChainRow[];
}

export interface ProviderCatalogEntry {
  id: string;
  name: string;
  category: 'underlying' | 'options_chain';
  nse_equity_format: string;
  nse_index_format: string;
  nse_supported: 'Yes (unofficial delayed)' | 'Limited / plan-dependent' | 'Unstable / partial' | 'Authorized brokers only' | 'Simulated only' | 'Blocked by ToS';
  options_chain_support: string;
  rate_limits: string;
  subscription_notes: string;
  configured: boolean;
  active: boolean;
}

export interface ProvidersStatusResponse {
  active_provider: MarketProviderId;
  fallback_enabled: boolean;
  fallback_provider: MarketProviderId;
  cache_ttl_seconds: number;
  provider_configs: Array<{
    id: MarketProviderId;
    name: string;
    configured: boolean;
    rate_limit_per_min: number;
    requires_api_key: boolean;
  }>;
  catalog: ProviderCatalogEntry[];
  options_chain_mode: 'simulated_bsm';
  options_chain_note: string;
}

export interface MarketSnapshot {
  symbol: string;
  yahoo_ticker: string;
  lot_size: number;
  strike_step: number;
  spot: number | null;
  previous_close: number | null;
  change_pct: number | null;
  currency: string;
  realized_vol_pct: number | null;
  india_vix: number | null;
  default_iv_used_pct: number;
  source: string;
  provenance: 'live_delayed_feed' | 'search_grounded' | 'unavailable_manual_baseline';
  is_live_option_chain: false;
  option_pricing_note: string;
  as_of: string;
  market_context: string;
  citations: MarketCitation[];
  warnings: string[];
  // Enhanced provider transparency metadata
  provider_id?: MarketProviderId;
  data_status?: DataStatus;
  feed_type?: DataFeedMode;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  change?: number | null;
  volume?: number | null;
  fallback_used?: boolean;
  error?: string | null;
}

export type GuardrailLayer =
  | 'input'
  | 'business'
  | 'risk'
  | 'llm_output'
  | 'execution'
  | 'prompt_injection'
  | 'market_data'
  | 'compliance';
export type GuardrailStatus = 'PASS' | 'WARN' | 'BLOCK';

export interface GuardrailCheck {
  id: string;
  layer: GuardrailLayer;
  name: string;
  status: GuardrailStatus;
  detail: string;
  remediation?: string;
}

export interface GuardrailReport {
  overall_status: GuardrailStatus;
  passed: number;
  warned: number;
  blocked: number;
  checks: GuardrailCheck[];
}

export type TraceStage =
  | 'request'
  | 'intent'
  | 'validation'
  | 'clarification'
  | 'market_data'
  | 'llm_tool_call'
  | 'python_calc'
  | 'guardrail'
  | 'synthesis';

export interface TraceStep {
  id: string;
  stage: TraceStage;
  title: string;
  status: 'ok' | 'warn' | 'blocked' | 'error';
  duration_ms: number;
  summary: string;
  payload?: unknown;
  output?: unknown;
  timestamp: string;
}

export interface TokenUsage {
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  available: boolean;
}

export interface ToolCallRecord {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  result_summary: string;
  result?: unknown;
  status: 'ok' | 'warn' | 'error';
  duration_ms: number;
  error: string | null;
  timestamp: string;
}

export interface ObservabilityRecord {
  request_id: string;
  conversation_id: string;
  timestamp: string;
  model_used: string;
  extracted_intent: ExtractedIntent | null;
  structured_output: unknown;
  tool_calls: ToolCallRecord[];
  validation_status: GuardrailStatus;
  errors: string[];
  total_latency_ms: number;
  token_usage: TokenUsage;
  final_response: string;
}

export interface BaselineResponseData {
  mode: string;
  run_id: string;
  prompt: string;
  model_used: string;
  explanation: string;
  assumptions_made: string[];
  financial_basis: string;
  risks_and_limitations: string;
  clarification_requested: boolean;
  trace: TraceStep[];
  error?: string | null;
}

export interface CopilotAnalyzeResponse {
  mode: 'clarification_needed' | 'strategy_ready' | 'blocked_request' | 'baseline_ready';
  run_id: string;
  conversation_id?: string;
  intent_type?: IntentType;
  prompt: string;
  model_used: string;
  intent: ExtractedIntent;
  clarifications: ClarificationQuestion[];
  market: MarketSnapshot | null;
  recommended_strategy: EvaluatedStrategy | null;
  candidates: EvaluatedStrategy[];
  comparison?: EvaluatedStrategy[];
  scenario_impact?: ScenarioImpact | null;
  conversation_state?: ConversationState;
  explanation: string;
  guardrails: GuardrailReport;
  trace: TraceStep[];
  observability?: ObservabilityRecord;
  disclaimer: string;
  compare_mode?: boolean;
  comparison_id?: string;
  baseline_response?: BaselineResponseData | null;
  protected_response?: CopilotAnalyzeResponse | null;
}

export interface CoverageSummary {
  line_coverage_pct: number | null;
  covered_lines: number | null;
  total_lines: number | null;
  target_pct: number;
  meets_target: boolean;
  files: Array<{
    file: string;
    line_coverage_pct: number;
    covered_lines: number;
    total_lines: number;
  }>;
}

export interface TestSuiteRunResult {
  ran_at: string;
  total_duration_ms: number;
  python: {
    passed: boolean;
    duration_ms: number;
    summary: string;
    output: string;
    coverage?: CoverageSummary | null;
  };
  typescript: {
    passed: boolean;
    duration_ms: number;
    summary: string;
    output: string;
    coverage?: CoverageSummary | null;
  };
}

export interface EvalCaseDefinition {
  id: string;
  category:
    | 'valid_request'
    | 'clarification'
    | 'input_validation'
    | 'constraint'
    | 'security'
    | 'resilience'
    | 'comparison';
  prompt: string;
  expected_behavior: string;
  pass_criteria: string;
}

export interface EvalCaseResult extends EvalCaseDefinition {
  passed: boolean;
  actual_behavior: string;
  status_code: 'PASS' | 'FAIL';
  duration_ms: number;
  error?: string | null;
}

export interface EvalSuiteResult {
  ran_at: string;
  total_cases: number;
  passed: number;
  failed: number;
  pass_rate_pct: number;
  total_duration_ms: number;
  cases: EvalCaseResult[];
}

export interface InstrumentConfig {
  symbol: string;
  name: string;
  yahoo_ticker: string;
  twelve_data_symbol?: string;
  twelve_data_exchange?: string;
  lot_size: number;
  strike_step: number;
  fallback_reference_spot: number;
  default_iv_pct: number;
}
