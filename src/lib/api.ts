import type {
  ConversationRecord,
  CopilotAnalyzeResponse,
  EvaluatedStrategy,
  EvalSuiteResult,
  HistoricalRange,
  HistoricalSeries,
  InstrumentConfig,
  MarketOutlook,
  MarketProviderId,
  MarketSnapshot,
  OptionChainResponse,
  OptionLegInput,
  ProvidersStatusResponse,
  RiskProfile,
  StressTestResult,
  TestSuiteRunResult,
} from '../shared/types.ts';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const msg =
      (data as { error?: string } | null)?.error ??
      `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export interface StoredRunSummary {
  run_id: string;
  created_at: string;
  prompt: string;
  mode: CopilotAnalyzeResponse['mode'];
  model_used: string;
  symbol: string | null;
  strategy_name: string | null;
  guardrail_status: 'PASS' | 'WARN' | 'BLOCK';
  total_steps: number;
  total_duration_ms: number;
}

export interface ArchitectureInfo {
  runtime_profile: string;
  parity_blueprint: string;
  cache: {
    entries: number;
    hits: number;
    misses: number;
    evictions: number;
    hit_rate_pct: number;
  };
  persisted_runs: number;
  gemini_configured: boolean;
  layers: Array<{
    index: number;
    name: string;
    live_module: string;
    fastapi_module: string;
    responsibility: string;
  }>;
  adrs: Array<{
    id: string;
    title: string;
    decision: string;
    rationale: string;
  }>;
  disclaimer: string;
}

export interface SavedStrategyItem {
  id: string;
  created_at: string;
  name: string;
  symbol: string;
  strategy_name: string;
  notes: string;
  is_defined_risk: boolean;
  max_profit_inr: number | null;
  max_loss_inr: number | null;
  estimated_margin_inr: number;
  probability_of_profit_pct: number;
  dte: number;
  spot: number;
  lot_size: number;
  iv_pct: number;
  strategy: EvaluatedStrategy;
}

export const api = {
  getHealth: () =>
    requestJson<{
      ok: boolean;
      service: string;
      runtime: string;
      gemini_configured: boolean;
      persisted_runs: number;
      saved_strategies?: number;
      cache: ArchitectureInfo['cache'];
      timestamp?: string;
    }>('/api/health'),

  getInstruments: () =>
    requestJson<{ instruments: InstrumentConfig[] }>('/api/instruments'),

  getProviders: () => requestJson<ProvidersStatusResponse>('/api/providers'),

  getMarketSnapshot: (symbol: string, refresh = false, provider?: MarketProviderId) => {
    const qs = new URLSearchParams();
    if (refresh) qs.set('refresh', '1');
    if (provider) qs.set('provider', provider);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return requestJson<{ snapshot: MarketSnapshot; cache_hit: boolean }>(
      `/api/market/${encodeURIComponent(symbol)}${suffix}`,
    );
  },

  getMarkets: (refresh = false, provider?: MarketProviderId) => {
    const qs = new URLSearchParams();
    if (refresh) qs.set('refresh', '1');
    if (provider) qs.set('provider', provider);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return requestJson<{
      snapshots: Array<MarketSnapshot & { cache_hit: boolean }>;
      active_provider?: MarketProviderId;
      updated_at: string;
    }>(`/api/markets${suffix}`);
  },

  getHistoricalSeries: (
    symbol: string,
    range: HistoricalRange = '3mo',
    refresh = false,
    provider?: MarketProviderId,
  ) => {
    const qs = new URLSearchParams({ range });
    if (refresh) qs.set('refresh', '1');
    if (provider) qs.set('provider', provider);
    return requestJson<{ series: HistoricalSeries; cache_hit: boolean }>(
      `/api/market/${encodeURIComponent(symbol)}/history?${qs.toString()}`,
    );
  },

  getOptionsChain: (
    symbol: string,
    dte = 7,
    strikes = 7,
    refresh = false,
    provider?: MarketProviderId,
  ) => {
    const qs = new URLSearchParams({ dte: String(dte), strikes: String(strikes) });
    if (refresh) qs.set('refresh', '1');
    if (provider) qs.set('provider', provider);
    return requestJson<{ chain: OptionChainResponse; cache_hit: boolean }>(
      `/api/market/${encodeURIComponent(symbol)}/options-chain?${qs.toString()}`,
    );
  },

  clearCache: () =>
    requestJson<{ ok: boolean; cache: ArchitectureInfo['cache'] }>('/api/cache/clear', {
      method: 'POST',
    }),

  getArchitecture: () => requestJson<ArchitectureInfo>('/api/architecture'),

  analyzeCopilot: (payload: {
    prompt: string;
    conversation_id?: string;
    overrides?: {
      symbol?: string;
      outlook?: MarketOutlook;
      horizon_days?: number;
      max_capital_inr?: number;
      risk_profile?: RiskProfile;
    };
    manual_spot?: number;
    manual_iv_pct?: number;
    compare_mode?: boolean;
  }) =>
    requestJson<CopilotAnalyzeResponse>('/api/copilot/analyze', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getConversation: (conversationId: string) =>
    requestJson<ConversationRecord>(`/api/conversations/${encodeURIComponent(conversationId)}`),

  deleteConversation: (conversationId: string) =>
    requestJson<{ deleted: boolean }>(`/api/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'DELETE',
    }),

  evaluateStrategy: (payload: {
    symbol: string;
    spot: number;
    lot_size: number;
    dte: number;
    days_elapsed: number;
    risk_free_rate: number;
    dividend_yield: number;
    iv: number;
    iv_shift: number;
    strategy_name: string;
    max_capital_inr?: number;
    risk_profile?: RiskProfile;
    legs: OptionLegInput[];
  }) =>
    requestJson<{ strategy: EvaluatedStrategy; duration_ms: number; engine: string }>(
      '/api/strategy/evaluate',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),

  stressTest: (payload: {
    symbol: string;
    spot: number;
    lot_size: number;
    dte: number;
    iv: number;
    risk_free_rate: number;
    dividend_yield: number;
    legs: OptionLegInput[];
  }) =>
    requestJson<{ data: StressTestResult; duration_ms: number; engine: string }>(
      '/api/strategy/stress-test',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),

  listRuns: (query = '') =>
    requestJson<{ runs: StoredRunSummary[]; total: number }>(
      `/api/runs${query.trim() ? `?q=${encodeURIComponent(query.trim())}` : ''}`,
    ),

  getRun: (runId: string) =>
    requestJson<CopilotAnalyzeResponse>(`/api/runs/${encodeURIComponent(runId)}`),

  deleteRun: (runId: string) =>
    requestJson<{ deleted: boolean }>(`/api/runs/${encodeURIComponent(runId)}`, {
      method: 'DELETE',
    }),

  listSavedStrategies: () =>
    requestJson<{ strategies: SavedStrategyItem[]; total: number }>('/api/strategies/saved'),

  saveStrategy: (payload: { name: string; notes: string; strategy: EvaluatedStrategy }) =>
    requestJson<{ saved: SavedStrategyItem }>('/api/strategies/saved', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteSavedStrategy: (id: string) =>
    requestJson<{ deleted: boolean }>(`/api/strategies/saved/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  runTests: () =>
    requestJson<TestSuiteRunResult>('/api/tests/run', { method: 'POST' }),

  runEvaluations: () =>
    requestJson<EvalSuiteResult>('/api/evals/run', { method: 'POST' }),
};
