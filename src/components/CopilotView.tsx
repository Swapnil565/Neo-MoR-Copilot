import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  AlertCircle,
  GitCompare,
  Loader2,
  RotateCcw,
  Send,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import type {
  ConversationState,
  CopilotAnalyzeResponse,
  EvaluatedStrategy,
  IntentType,
  MarketOutlook,
  MarketSnapshot,
  RiskProfile,
  ScenarioImpact,
} from '../shared/types.ts';
import { api } from '../lib/api.ts';
import type { AppSettings } from '../lib/settings.ts';
import { formatInr, formatSignedInr } from '../lib/utils.ts';
import { GuardrailList } from './GuardrailList.tsx';
import { StrategyDetail } from './StrategyDetail.tsx';
import { StrategyLabView } from './StrategyLabView.tsx';
import { TraceViewer } from './TraceViewer.tsx';
import { Button, FieldLabel, Skeleton, Surface, TextArea, TextInput } from './ui/primitives.tsx';


const INTENT_LABELS: Record<IntentType, string> = {
  strategy_recommendation: 'Strategy recommendation',
  strategy_comparison: 'Strategy comparison',
  explain_concept: 'Concept explanation',
  scenario_analysis: 'Scenario stress test',
  parameter_update: 'Parameter update',
  auto_execution_blocked: 'Execution blocked',
};

function formatOutlook(value: string | null | undefined): string {
  if (!value) return 'Unset';
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatRisk(value: RiskProfile | null | undefined): string {
  if (!value) return 'Unset';
  if (value === 'defined_risk') return 'Defined risk';
  if (value === 'undefined_allowed') return 'Undefined allowed';
  return value.charAt(0).toUpperCase() + value.slice(1);
}

interface TurnEntry {
  id: string;
  userPrompt: string;
  response: CopilotAnalyzeResponse;
}

function ScenarioImpactCard({ impact }: { impact: ScenarioImpact }) {
  const isDown = impact.shock_pct < 0;
  const t0Pos = impact.pnl_at_shock_t0_inr >= 0;
  const expPos = impact.pnl_at_shock_expiry_inr >= 0;

  return (
    <div
      className="rounded-lg border border-[#24344E] bg-[#0B1220] p-4 space-y-3"
      data-testid="scenario-impact-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#1E2D45]">
        <div className="flex items-center gap-2">
          {isDown ? (
            <TrendingDown className="h-4 w-4 text-[#EF4444]" aria-hidden="true" />
          ) : (
            <TrendingUp className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
          )}
          <span className="text-xs font-semibold text-white">
            Scenario shock: {impact.shock_pct >= 0 ? '+' : ''}
            {impact.shock_pct.toFixed(1)}% on {impact.symbol} ({impact.strategy_name})
          </span>
        </div>
        <span className="text-[11px] font-mono-num text-[#64748B]">
          Python BSM revaluation
        </span>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
        <div className="rounded-md bg-[#101827] border border-[#1E2D45] px-3 py-2">
          <div className="text-[#94A3B8]">Base spot</div>
          <div className="mt-0.5 text-sm font-semibold font-mono-num text-white">
            {formatInr(impact.base_spot, 2)}
          </div>
        </div>
        <div className="rounded-md bg-[#101827] border border-[#1E2D45] px-3 py-2">
          <div className="text-[#94A3B8]">Shocked spot</div>
          <div className="mt-0.5 text-sm font-semibold font-mono-num text-[#00D4FF]">
            {formatInr(impact.shocked_spot, 2)}
          </div>
        </div>
        <div className="rounded-md bg-[#101827] border border-[#1E2D45] px-3 py-2">
          <div className="text-[#94A3B8]">T+0 model P&amp;L</div>
          <div
            className={`mt-0.5 text-sm font-semibold font-mono-num ${
              t0Pos ? 'text-[#22C55E]' : 'text-[#EF4444]'
            }`}
          >
            {formatSignedInr(impact.pnl_at_shock_t0_inr)}
          </div>
        </div>
        <div className="rounded-md bg-[#101827] border border-[#1E2D45] px-3 py-2">
          <div className="text-[#94A3B8]">Expiry P&amp;L</div>
          <div
            className={`mt-0.5 text-sm font-semibold font-mono-num ${
              expPos ? 'text-[#22C55E]' : 'text-[#EF4444]'
            }`}
          >
            {formatSignedInr(impact.pnl_at_shock_expiry_inr)}
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-[#94A3B8]">
        <span>
          Breakevens:{' '}
          <span className="font-mono-num text-[#E2E8F0]">
            {impact.breakevens.length > 0
              ? impact.breakevens.map((b) => formatInr(b, 0)).join(' / ')
              : 'None'}
          </span>
        </span>
        {impact.max_profit_inr !== null && (
          <span>
            Max profit:{' '}
            <span className="font-mono-num text-[#22C55E]">
              {formatSignedInr(impact.max_profit_inr)}
            </span>
          </span>
        )}
        {impact.max_loss_inr !== null && (
          <span>
            Max loss:{' '}
            <span className="font-mono-num text-[#EF4444]">
              {formatSignedInr(impact.max_loss_inr)}
            </span>
          </span>
        )}
      </div>

      <p className="text-xs text-[#CBD5E1] leading-relaxed">{impact.delta_impact_note}</p>
    </div>
  );
}

function StrategyComparisonTable({
  strategies,
  selectedIdx,
  onSelect,
}: {
  strategies: EvaluatedStrategy[];
  selectedIdx: number;
  onSelect: (idx: number) => void;
}) {
  return (
    <div
      className="rounded-lg border border-[#24344E] bg-[#0B1220] overflow-hidden"
      data-testid="strategy-comparison-table"
    >
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-[#1E2D45] bg-[#101827]">
        <div className="flex items-center gap-2 text-xs font-semibold text-white">
          <GitCompare className="h-3.5 w-3.5 text-[#00D4FF]" aria-hidden="true" />
          Side-by-side strategy comparison
        </div>
        <span className="text-[11px] text-[#64748B]">Click a row to inspect payoff curve</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-[#1E2D45] text-[#94A3B8]">
              <th className="py-2.5 px-3 font-medium">Strategy</th>
              <th className="py-2.5 px-3 font-medium">Type</th>
              <th className="py-2.5 px-3 font-medium text-right">Net cashflow</th>
              <th className="py-2.5 px-3 font-medium text-right">Max profit</th>
              <th className="py-2.5 px-3 font-medium text-right">Max loss</th>
              <th className="py-2.5 px-3 font-medium text-right">Breakevens</th>
              <th className="py-2.5 px-3 font-medium text-right">PoP</th>
              <th className="py-2.5 px-3 font-medium text-right">Est. margin</th>
              <th className="py-2.5 px-3 font-medium text-right">Daily theta</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1E2D45]">
            {strategies.map((s, idx) => {
              const selected = idx === selectedIdx;
              return (
                <tr
                  key={`${s.strategy_name}-${idx}`}
                  onClick={() => onSelect(idx)}
                  className={`cursor-pointer transition-colors ${
                    selected
                      ? 'bg-[#172235] text-white'
                      : 'hover:bg-[#101827] text-[#CBD5E1]'
                  }`}
                >
                  <td className="py-2.5 px-3 font-semibold whitespace-nowrap">
                    <span className={selected ? 'text-[#00D4FF]' : 'text-white'}>
                      {s.strategy_name}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap font-mono-num text-[11px]">
                    {s.credit_or_debit}
                  </td>
                  <td
                    className={`py-2.5 px-3 text-right font-mono-num whitespace-nowrap ${
                      s.net_cashflow_inr >= 0 ? 'text-[#22C55E]' : 'text-[#EF4444]'
                    }`}
                  >
                    {formatSignedInr(s.net_cashflow_inr)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num whitespace-nowrap text-[#22C55E]">
                    {s.max_profit_unlimited ? 'Unlimited' : formatSignedInr(s.max_profit_inr)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num whitespace-nowrap text-[#EF4444]">
                    {s.max_loss_unlimited ? 'Uncapped' : formatSignedInr(s.max_loss_inr)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num whitespace-nowrap">
                    {s.breakevens.length > 0
                      ? s.breakevens.map((b) => formatInr(b, 0)).join(' / ')
                      : '—'}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num whitespace-nowrap">
                    {s.probability_of_profit_pct.toFixed(1)}%
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num whitespace-nowrap">
                    {formatInr(s.estimated_margin_inr)}
                  </td>
                  <td
                    className={`py-2.5 px-3 text-right font-mono-num whitespace-nowrap ${
                      s.greeks.theta_daily_inr >= 0 ? 'text-[#22C55E]' : 'text-[#EF4444]'
                    }`}
                  >
                    {formatSignedInr(s.greeks.theta_daily_inr)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

interface CopilotViewProps {
  selectedSymbol: string;
  marketSnapshot: MarketSnapshot | null;
  settings: AppSettings;
  activeResult: CopilotAnalyzeResponse | null;
  setActiveResult: (res: CopilotAnalyzeResponse | null) => void;
  onResetConversation: () => void;
  explorerMode: 'copilot' | 'lab';
  setExplorerMode: (mode: 'copilot' | 'lab') => void;
  labPresetStrategy: EvaluatedStrategy | null;
  onClearLabPreset: () => void;
  onNotify: (msg: string) => void;
}

export function CopilotView({
  selectedSymbol,
  marketSnapshot,
  settings,
  activeResult,
  setActiveResult,
  onResetConversation,
  explorerMode,
  setExplorerMode,
  labPresetStrategy,
  onClearLabPreset,
  onNotify,
}: CopilotViewProps) {
  const queryClient = useQueryClient();
  const [prompt, setPrompt] = useState('');
  const [conversationId, setConversationId] = useState<string | null>(
    () => activeResult?.conversation_id ?? null,
  );
  const [turns, setTurns] = useState<TurnEntry[]>(() =>
    activeResult
      ? [
          {
            id: activeResult.run_id,
            userPrompt: activeResult.prompt,
            response: activeResult,
          },
        ]
      : [],
  );
  const [selectedCandidateIdx, setSelectedCandidateIdx] = useState(0);
  const [openTraceIds, setOpenTraceIds] = useState<Record<string, boolean>>({});
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [manualSpot, setManualSpot] = useState('');
  const [manualIv, setManualIv] = useState('');
  const [compareMode, setCompareMode] = useState<boolean>(false);
  const lastTurnRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (turns.length > 0 && lastTurnRef.current) {
      lastTurnRef.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [turns.length]);

  const mutation = useMutation({
    mutationFn: api.analyzeCopilot,
    onSuccess: (data, variables) => {
      setActiveResult(data);
      if (data.conversation_id) {
        setConversationId(data.conversation_id);
      }
      setTurns((prev) => [
        ...prev,
        {
          id: data.run_id,
          userPrompt: variables.prompt,
          response: data,
        },
      ]);
      setSelectedCandidateIdx(0);
      setAnswers({});
      setPrompt('');
      queryClient.invalidateQueries({ queryKey: ['runs'] });
      queryClient.invalidateQueries({ queryKey: ['architecture'] });
      queryClient.invalidateQueries({ queryKey: ['health'] });

      if (data.mode === 'blocked_request') {
        onNotify('Request blocked by 6-layer GuardrailService.');
      } else if (data.intent_type === 'strategy_comparison') {
        onNotify('Compared strategies side-by-side via Python BSM engine.');
      } else if (data.intent_type === 'scenario_analysis') {
        onNotify('Evaluated shock scenario via Python BSM revaluation.');
      } else if (data.mode === 'strategy_ready' && data.candidates.length > 0) {
        onNotify(`Evaluated ${data.candidates.length} strategies via Python engine.`);
      }
    },
  });

  const handleAnalyze = (overridePrompt?: string) => {
    const text = (overridePrompt ?? prompt).trim();
    if (text.length < 2 || mutation.isPending) return;
    mutation.mutate({
      prompt: text,
      conversation_id: conversationId ?? undefined,
      manual_spot: manualSpot ? Number(manualSpot) : undefined,
      manual_iv_pct: manualIv ? Number(manualIv) : undefined,
      compare_mode: compareMode,
    });
  };

  const handleSubmitClarifications = (targetPrompt: string) => {
    const overrides: {
      symbol?: string;
      outlook?: MarketOutlook;
      horizon_days?: number;
      max_capital_inr?: number;
      risk_profile?: RiskProfile;
    } = {};
    if (answers.symbol) overrides.symbol = answers.symbol;
    if (answers.outlook) overrides.outlook = answers.outlook as MarketOutlook;
    if (answers.horizon_days) overrides.horizon_days = Number(answers.horizon_days);
    if (answers.max_capital_inr) overrides.max_capital_inr = Number(answers.max_capital_inr);
    if (answers.risk_profile) overrides.risk_profile = answers.risk_profile as RiskProfile;

    const parts: string[] = [];
    if (overrides.symbol) parts.push(`underlying ${overrides.symbol}`);
    if (overrides.outlook) parts.push(`${formatOutlook(overrides.outlook).toLowerCase()} outlook`);
    if (overrides.horizon_days) parts.push(`${overrides.horizon_days} days`);
    if (overrides.max_capital_inr) {
      parts.push(`max capital ₹${overrides.max_capital_inr.toLocaleString('en-IN')}`);
    }
    if (overrides.risk_profile) parts.push(formatRisk(overrides.risk_profile).toLowerCase());

    const followupText = parts.length > 0 ? `Set ${parts.join(', ')}.` : targetPrompt;

    mutation.mutate({
      prompt: followupText,
      conversation_id: conversationId ?? undefined,
      overrides,
      manual_spot: manualSpot ? Number(manualSpot) : undefined,
      manual_iv_pct: manualIv ? Number(manualIv) : undefined,
      compare_mode: compareMode,
    });
  };

  const latestTurn = turns.length > 0 ? turns[turns.length - 1] : null;
  const latestResponse = latestTurn?.response ?? null;
  const convState: ConversationState | null = latestResponse?.conversation_state ?? null;

  const comparisonList =
    latestResponse?.comparison && latestResponse.comparison.length >= 2
      ? latestResponse.comparison
      : null;

  const activeStrategy = comparisonList
    ? comparisonList[selectedCandidateIdx] ?? comparisonList[0]
    : latestResponse?.candidates?.[selectedCandidateIdx] ??
      latestResponse?.recommended_strategy ??
      null;

  const toggleTrace = (id: string) => {
    setOpenTraceIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <div className="space-y-5">
      {/* Header row with segmented mode toggle */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-white">Strategy explorer</h1>
          <p className="mt-0.5 text-sm text-[#94A3B8]">
            Multi-turn F&amp;O copilot orchestrated through Gemini tool calling and deterministic Python pricing.
          </p>
        </div>

        <div className="inline-flex items-center p-1 rounded-md bg-[#101827] border border-[#1E2D45] self-start">
          <button
            type="button"
            onClick={() => setExplorerMode('copilot')}
            className={`px-3 py-1.5 text-xs font-medium rounded-sm transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
              explorerMode === 'copilot'
                ? 'bg-[#172235] text-[#00D4FF]'
                : 'text-[#94A3B8] hover:text-white'
            }`}
          >
            AI Copilot
          </button>
          <button
            type="button"
            onClick={() => setExplorerMode('lab')}
            className={`px-3 py-1.5 text-xs font-medium rounded-sm transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
              explorerMode === 'lab'
                ? 'bg-[#172235] text-[#00D4FF]'
                : 'text-[#94A3B8] hover:text-white'
            }`}
          >
            Manual Lab
          </button>
        </div>
      </div>

      {/* Live market context strip */}
      {marketSnapshot && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-px bg-[#1E2D45] rounded-lg overflow-hidden border border-[#1E2D45]">
          <div className="bg-[#101827] px-4 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Selected spot ({marketSnapshot.symbol})</div>
            <div className="mt-0.5 text-sm font-semibold font-mono-num text-white">
              {marketSnapshot.spot !== null ? formatInr(marketSnapshot.spot, 2) : '—'}
              {marketSnapshot.change_pct !== null && (
                <span
                  className={`ml-2 text-xs font-normal ${
                    marketSnapshot.change_pct >= 0 ? 'text-[#22C55E]' : 'text-[#EF4444]'
                  }`}
                >
                  {marketSnapshot.change_pct >= 0 ? '+' : ''}
                  {marketSnapshot.change_pct.toFixed(2)}%
                </span>
              )}
            </div>
          </div>
          <div className="bg-[#101827] px-4 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Model IV / 30D RV</div>
            <div className="mt-0.5 text-sm font-semibold font-mono-num text-[#E2E8F0]">
              {marketSnapshot.default_iv_used_pct.toFixed(1)}% /{' '}
              {marketSnapshot.realized_vol_pct !== null
                ? `${marketSnapshot.realized_vol_pct.toFixed(1)}%`
                : '—'}
            </div>
          </div>
          <div className="bg-[#101827] px-4 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Lot / strike step</div>
            <div className="mt-0.5 text-sm font-semibold font-mono-num text-[#E2E8F0]">
              {marketSnapshot.lot_size} / {marketSnapshot.strike_step}
            </div>
          </div>
          <div className="bg-[#101827] px-4 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Quote provenance</div>
            <div
              className={`mt-0.5 text-xs font-medium ${
                marketSnapshot.provenance === 'live_delayed_feed' && !marketSnapshot.fallback_used
                  ? 'text-[#22C55E]'
                  : 'text-[#F59E0B]'
              }`}
            >
              {marketSnapshot.fallback_used
                ? 'Simulated fallback'
                : marketSnapshot.provenance === 'live_delayed_feed'
                  ? 'Delayed feed'
                  : 'Reference baseline'}
            </div>
          </div>
        </div>
      )}

      {explorerMode === 'lab' ? (
        <StrategyLabView
          initialSymbol={selectedSymbol}
          initialStrategy={labPresetStrategy}
          onClearPreset={onClearLabPreset}
          settings={settings}
          onNotify={onNotify}
        />
      ) : (
        <div className="space-y-5">
          {/* Active Conversation State Bar */}
          {convState && (
            <div
              className="rounded-lg border border-[#24344E] bg-[#0B1220] px-4 py-3"
              data-testid="conversation-context-bar"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2 border-b border-[#1E2D45]">
                <div className="flex items-center gap-2 text-xs font-medium text-[#00D4FF]">
                  <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                  Active conversation context
                  <span className="font-mono-num text-[11px] text-[#64748B]">
                    {convState.conversation_id}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={onResetConversation}
                  className="inline-flex items-center gap-1.5 text-[11px] text-[#94A3B8] hover:text-white transition-colors cursor-pointer"
                >
                  <RotateCcw className="h-3 w-3" aria-hidden="true" />
                  Reset session
                </button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#64748B]">Underlying</div>
                  <div className="mt-0.5 font-mono-num font-semibold text-white">
                    {convState.symbol ?? 'Unset'}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#64748B]">Outlook</div>
                  <div className="mt-0.5 font-medium text-[#E2E8F0]">
                    {formatOutlook(convState.market_outlook)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#64748B]">Horizon</div>
                  <div className="mt-0.5 font-mono-num text-[#E2E8F0]">
                    {convState.time_horizon_days ? `${convState.time_horizon_days}d` : 'Unset'}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#64748B]">Capital</div>
                  <div className="mt-0.5 font-mono-num text-[#E2E8F0]">
                    {convState.capital_limit ? formatInr(convState.capital_limit) : 'Unset'}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#64748B]">Risk</div>
                  <div className="mt-0.5 text-[#E2E8F0]">
                    {formatRisk(convState.risk_preference)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#64748B]">Active strategy</div>
                  <div className="mt-0.5 font-medium text-[#00D4FF] truncate">
                    {convState.active_strategy?.strategy_name ?? 'None'}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Conversation Thread (Multi-turn desk cards) */}
          {turns.length > 0 && (
            <div className="space-y-4" data-testid="conversation-thread">
              {turns.map((turn, idx) => {
                const isLatest = idx === turns.length - 1;
                const res = turn.response;
                const traceOpen = Boolean(openTraceIds[res.run_id]);
                const intentLabel = res.intent_type
                  ? INTENT_LABELS[res.intent_type] ?? res.intent_type
                  : 'Strategy analysis';

                return (
                  <div
                    key={turn.id}
                    ref={isLatest ? lastTurnRef : null}
                    className="space-y-3"
                  >
                    {/* User brief row */}
                    <div className="rounded-md border border-[#24344E] bg-[#172235] px-4 py-2.5 flex items-baseline justify-between gap-3">
                      <div className="text-sm text-[#F8FAFC] leading-relaxed">
                        <span className="text-xs font-semibold text-[#00D4FF] mr-2">
                          Turn {idx + 1}
                        </span>
                        {turn.userPrompt}
                      </div>
                      <span className="text-[11px] font-mono-num text-[#64748B] shrink-0">
                        {res.run_id}
                      </span>
                    </div>

                    {/* Blocked Request */}
                    {res.mode === 'blocked_request' && (
                      <div className="space-y-3">
                        <Surface className="p-4 sm:p-5 border-[#EF4444]/40 bg-[#EF4444]/10">
                          <div className="flex items-start gap-3">
                            <ShieldAlert className="h-5 w-5 text-[#F87171] mt-0.5 shrink-0" aria-hidden="true" />
                            <div>
                              <h2 className="text-sm font-semibold text-[#FCA5A5]">
                                Blocked by guardrail policy
                              </h2>
                              <p className="mt-1 text-sm text-[#FECACA]/90 leading-relaxed">
                                {res.explanation}
                              </p>
                            </div>
                          </div>
                        </Surface>
                        <Surface className="p-4">
                          <GuardrailList report={res.guardrails} />
                        </Surface>
                      </div>
                    )}

                    {/* Clarification Needed */}
                    {res.mode === 'clarification_needed' && (
                      <Surface className="p-4 sm:p-5 space-y-4">
                        <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2.5 border-b border-[#1E2D45]">
                          <div className="text-xs font-semibold text-[#F59E0B]">
                            Clarification required before Python pricing
                          </div>
                          <span className="text-[11px] font-mono-num text-[#64748B]">
                            {intentLabel} · {res.model_used}
                          </span>
                        </div>
                        <p className="text-sm text-[#E2E8F0] leading-relaxed">{res.explanation}</p>

                        {isLatest && res.clarifications.length > 0 && (
                          <div className="space-y-4 pt-1">
                            {res.clarifications.map((q) => (
                              <div key={q.id} className="space-y-2">
                                <div>
                                  <div className="text-sm font-medium text-white">{q.question}</div>
                                  <div className="text-xs text-[#94A3B8]">{q.why_it_matters}</div>
                                </div>
                                <div className="flex flex-wrap gap-2">
                                  {q.options.map((opt) => {
                                    const active = answers[q.field] === opt.value;
                                    return (
                                      <button
                                        key={opt.value}
                                        type="button"
                                        onClick={() =>
                                          setAnswers((prev) => ({ ...prev, [q.field]: opt.value }))
                                        }
                                        className={`rounded-md px-3 py-1.5 text-xs font-medium border transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                                          active
                                            ? 'bg-[#00D4FF] text-[#080D17] border-[#00D4FF]'
                                            : 'bg-[#172235] text-[#E2E8F0] border-[#283A57] hover:border-[#00D4FF]/60'
                                        }`}
                                      >
                                        {opt.label}
                                      </button>
                                    );
                                  })}
                                </div>
                              </div>
                            ))}

                            <div className="pt-3 border-t border-[#1E2D45] flex flex-wrap items-center justify-between gap-3">
                              <span className="text-xs text-[#64748B]">
                                Select options above or reply in the brief box below to update context.
                              </span>
                              <Button
                                size="sm"
                                onClick={() => handleSubmitClarifications(turn.userPrompt)}
                                disabled={Object.keys(answers).length === 0 || mutation.isPending}
                              >
                                Continue with selections
                              </Button>
                            </div>
                          </div>
                        )}
                      </Surface>
                    )}

                    {/* Compare Mode Side-by-Side View */}
                    {res.compare_mode && res.baseline_response && res.protected_response ? (
                      <div className="space-y-4">
                        <div className="flex items-center justify-between px-4 py-2.5 rounded-lg bg-[#101827] border border-[#24344E]">
                          <div className="flex items-center gap-2 text-xs font-semibold text-[#00D4FF]">
                            <GitCompare className="h-4 w-4" aria-hidden="true" />
                            AI Reliability Comparison Mode (Comparison ID: {res.comparison_id})
                          </div>
                          <span className="text-[11px] text-[#64748B]">Side-by-side evaluation</span>
                        </div>

                        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                          {/* Baseline AI Panel */}
                          <Surface className="p-4 sm:p-5 space-y-4 border-amber-500/30 bg-[#0B1220]">
                            <div className="flex items-center justify-between pb-2 border-b border-[#1E2D45]">
                              <div className="flex items-center gap-2">
                                <span className="h-2 w-2 rounded-full bg-amber-400" />
                                <h3 className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                                  Baseline AI (Unconstrained)
                                </h3>
                              </div>
                              <span className="text-[11px] font-mono-num text-[#64748B]">
                                {res.baseline_response.model_used}
                              </span>
                            </div>

                            <div className="text-sm text-[#E2E8F0] leading-relaxed whitespace-pre-line">
                              {res.baseline_response.explanation}
                            </div>

                            {res.baseline_response.assumptions_made && res.baseline_response.assumptions_made.length > 0 && (
                              <div className="rounded-md bg-[#172235] border border-[#24344E] p-3 space-y-1.5">
                                <div className="text-xs font-semibold text-amber-300">Assumptions made:</div>
                                <ul className="list-disc list-inside text-xs text-[#CBD5E1] space-y-1">
                                  {res.baseline_response.assumptions_made.map((a, i) => (
                                    <li key={i}>{a}</li>
                                  ))}
                                </ul>
                              </div>
                            )}

                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                              <div className="rounded-md bg-[#101827] border border-[#1E2D45] p-2.5">
                                <div className="text-[#94A3B8]">Financial basis</div>
                                <div className="mt-1 text-[#E2E8F0] font-medium">{res.baseline_response.financial_basis}</div>
                              </div>
                              <div className="rounded-md bg-[#101827] border border-[#1E2D45] p-2.5">
                                <div className="text-[#94A3B8]">Risks &amp; limitations</div>
                                <div className="mt-1 text-[#FCA5A5] font-medium">{res.baseline_response.risks_and_limitations}</div>
                              </div>
                            </div>
                          </Surface>

                          {/* Protected MoR Copilot Panel */}
                          <Surface className="p-4 sm:p-5 space-y-4 border-[#00D4FF]/30 bg-[#0B1220]">
                            <div className="flex items-center justify-between pb-2 border-b border-[#1E2D45]">
                              <div className="flex items-center gap-2">
                                <span className="h-2 w-2 rounded-full bg-[#22C55E]" />
                                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#00D4FF]">
                                  Protected MoR Copilot (Full Pipeline)
                                </h3>
                              </div>
                              <span className="text-[11px] font-mono-num text-[#64748B]">
                                {res.protected_response.model_used}
                              </span>
                            </div>

                            <div className="text-sm text-[#E2E8F0] leading-relaxed whitespace-pre-line">
                              {res.protected_response.explanation}
                            </div>

                            {res.protected_response.recommended_strategy && (
                              <div className="rounded-md bg-[#172235] border border-[#24344E] p-3 text-xs space-y-1">
                                <div className="font-semibold text-white">
                                  Top Python Strategy: {res.protected_response.recommended_strategy.strategy_name}
                                </div>
                                <div className="font-mono-num text-[#22C55E]">
                                  Max Profit: {formatSignedInr(res.protected_response.recommended_strategy.max_profit_inr)} | Max Loss: {formatSignedInr(res.protected_response.recommended_strategy.max_loss_inr)} | PoP: {res.protected_response.recommended_strategy.probability_of_profit_pct.toFixed(1)}%
                                </div>
                              </div>
                            )}

                            <div className="rounded-md bg-[#101827] border border-[#1E2D45] p-2.5 text-xs text-[#94A3B8]">
                              Validation status:{' '}
                              <span className="font-semibold text-white">
                                {res.protected_response.guardrails.overall_status} ({res.protected_response.guardrails.passed} passed)
                              </span>
                            </div>
                          </Surface>
                        </div>

                        {/* Comparison Matrix Table */}
                        <div className="rounded-lg border border-[#24344E] bg-[#0B1220] overflow-hidden">
                          <div className="px-4 py-2.5 border-b border-[#1E2D45] bg-[#101827] text-xs font-semibold text-white">
                            Reliability &amp; Architecture Comparison Summary
                          </div>
                          <div className="overflow-x-auto">
                            <table className="w-full text-left text-xs border-collapse">
                              <thead>
                                <tr className="border-b border-[#1E2D45] text-[#94A3B8] bg-[#101827]/50">
                                  <th className="py-2 px-3 font-medium">Dimension</th>
                                  <th className="py-2 px-3 font-medium">Baseline AI</th>
                                  <th className="py-2 px-3 font-medium">Protected MoR Copilot</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-[#1E2D45] text-[#CBD5E1]">
                                <tr>
                                  <td className="py-2 px-3 font-medium text-white">Missing information</td>
                                  <td className="py-2 px-3">Assumed reasonably (explicitly labelled)</td>
                                  <td className="py-2 px-3">Strictly verified / Clarification requested if essential</td>
                                </tr>
                                <tr>
                                  <td className="py-2 px-3 font-medium text-white">Financial calculations</td>
                                  <td className="py-2 px-3">AI-generated illustrative estimates</td>
                                  <td className="py-2 px-3">Deterministic Python Black-Scholes-Merton engine</td>
                                </tr>
                                <tr>
                                  <td className="py-2 px-3 font-medium text-white">Risk validation</td>
                                  <td className="py-2 px-3">Not enforced by application pipeline</td>
                                  <td className="py-2 px-3">6-layer GuardrailService + Python constraint validation</td>
                                </tr>
                                <tr>
                                  <td className="py-2 px-3 font-medium text-white">Execution boundary</td>
                                  <td className="py-2 px-3">Read-only (no broker / order placement)</td>
                                  <td className="py-2 px-3">Read-only (Layer 5 execution safety invariant)</td>
                                </tr>
                                <tr>
                                  <td className="py-2 px-3 font-medium text-white">Data provenance</td>
                                  <td className="py-2 px-3">General model knowledge &amp; estimates</td>
                                  <td className="py-2 px-3">Transparent Yahoo / Twelve Data feed &amp; simulated BSM chain</td>
                                </tr>
                              </tbody>
                            </table>
                          </div>
                        </div>
                      </div>
                    ) : (
                      /* Strategy / Explanation / Comparison / Scenario Ready */
                      res.mode === 'strategy_ready' && (
                        <Surface className="p-4 sm:p-5 space-y-4">
                          <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2.5 border-b border-[#1E2D45]">
                            <div className="text-xs font-semibold text-[#00D4FF]">{intentLabel}</div>
                            <span className="text-[11px] font-mono-num text-[#64748B]">
                              {res.model_used} · {res.trace.length} trace steps
                            </span>
                          </div>

                          <p className="text-sm text-[#E2E8F0] leading-relaxed whitespace-pre-line">
                            {res.explanation}
                          </p>

                          {/* Scenario Shock Card */}
                          {res.scenario_impact && (
                            <ScenarioImpactCard impact={res.scenario_impact} />
                          )}

                          {/* Comparison table inside latest turn */}
                          {isLatest && comparisonList && (
                            <StrategyComparisonTable
                              strategies={comparisonList}
                              selectedIdx={selectedCandidateIdx}
                              onSelect={setSelectedCandidateIdx}
                            />
                          )}

                          {/* Earlier turn compact summary of comparison */}
                          {!isLatest && res.comparison && res.comparison.length >= 2 && (
                            <div className="text-xs text-[#94A3B8] font-mono-num">
                              Compared: {res.comparison.map((c) => c.strategy_name).join(' vs ')}
                            </div>
                          )}

                          {/* Earlier turn compact strategy summary */}
                          {!isLatest && !res.comparison && res.recommended_strategy && (
                            <div className="text-xs text-[#94A3B8] font-mono-num">
                              Active strategy: {res.recommended_strategy.strategy_name} (PoP{' '}
                              {res.recommended_strategy.probability_of_profit_pct.toFixed(1)}%, Margin{' '}
                              {formatInr(res.recommended_strategy.estimated_margin_inr)})
                            </div>
                          )}
                        </Surface>
                      )
                    )}

                    {/* Per-turn expandable Execution Trace & Tool Calls */}
                    <div className="rounded-lg border border-[#1E2D45] bg-[#101827] px-4 py-2.5">
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-xs text-[#94A3B8]">
                          Execution trace ({res.trace.length} steps,{' '}
                          {res.trace.filter((s) => s.stage === 'llm_tool_call' || s.stage === 'python_calc').length}{' '}
                          tool/Python calls)
                        </span>
                        <button
                          type="button"
                          onClick={() => toggleTrace(res.run_id)}
                          className="text-xs font-medium text-[#00D4FF] hover:underline cursor-pointer"
                        >
                          {traceOpen ? 'Hide trace' : 'Inspect trace'}
                        </button>
                      </div>
                      {traceOpen && (
                        <div className="mt-2.5 pt-2.5 border-t border-[#1E2D45]">
                          <TraceViewer steps={res.trace} />
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}

              {/* Interactive candidate switcher + payoff detail for latest turn */}
              {latestResponse &&
                latestResponse.mode === 'strategy_ready' &&
                !mutation.isPending && (
                  <div className="space-y-4">
                    {!comparisonList && latestResponse.candidates.length > 1 && (
                      <div className="space-y-2">
                        <div className="text-xs font-medium text-[#94A3B8]">
                          Evaluated candidates ({latestResponse.candidates.length})
                        </div>
                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                          {latestResponse.candidates.map((cand, idx) => {
                            const selected = idx === selectedCandidateIdx;
                            return (
                              <button
                                key={cand.strategy_name}
                                type="button"
                                onClick={() => setSelectedCandidateIdx(idx)}
                                className={`text-left rounded-lg border p-3.5 transition-colors cursor-pointer ${
                                  selected
                                    ? 'border-[#00D4FF] bg-[#172235]'
                                    : 'border-[#1E2D45] bg-[#101827] hover:border-[#283A57]'
                                }`}
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <span className="text-sm font-semibold text-white leading-snug">
                                    {cand.strategy_name}
                                  </span>
                                  <span
                                    className={`text-[11px] font-semibold whitespace-nowrap shrink-0 ${
                                      cand.eligible ? 'text-[#22C55E]' : 'text-[#EF4444]'
                                    }`}
                                  >
                                    {cand.eligible ? 'Eligible' : 'Flagged'}
                                  </span>
                                </div>
                                <div className="mt-2 flex items-center justify-between text-xs font-mono-num text-[#94A3B8]">
                                  <span>PoP {cand.probability_of_profit_pct.toFixed(1)}%</span>
                                  <span>
                                    {cand.max_loss_unlimited
                                      ? 'Uncapped'
                                      : formatSignedInr(cand.max_loss_inr)}
                                  </span>
                                </div>
                                <div className="mt-1 text-[11px] text-[#64748B] font-mono-num">
                                  Margin {formatInr(cand.estimated_margin_inr)}
                                </div>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {activeStrategy && (
                      <StrategyDetail strategy={activeStrategy} showGuardrails onNotify={onNotify} />
                    )}
                  </div>
                )}
            </div>
          )}

          {/* Loading skeleton */}
          {mutation.isPending && (
            <Surface className="p-5 space-y-3" data-testid="copilot-loading">
              <div className="flex items-center gap-2 text-xs text-[#00D4FF]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                {compareMode
                  ? 'Running Baseline AI & Protected MoR Copilot in parallel — waiting for both to complete before displaying side by side...'
                  : 'Running 10-stage pipeline (intent → Python validation → tool calls → guardrails)…'}
              </div>
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-4 w-1/2" />
              <Skeleton className="h-[120px] w-full" />
            </Surface>
          )}

          {/* Error state */}
          {mutation.isError && (
            <Surface className="p-4 border-[#EF4444]/40 bg-[#EF4444]/10">
              <div className="flex items-start gap-2.5">
                <AlertCircle className="h-4 w-4 text-[#F87171] mt-0.5 shrink-0" aria-hidden="true" />
                <div className="space-y-1">
                  <h2 className="text-sm font-semibold text-[#FCA5A5]">
                    Orchestration request failed
                  </h2>
                  <p className="text-xs text-[#FECACA]/90 leading-relaxed">
                    {mutation.error instanceof Error
                      ? mutation.error.message
                      : 'Unexpected server error.'}
                  </p>
                  <button
                    type="button"
                    onClick={() => setExplorerMode('lab')}
                    className="text-xs font-medium text-[#00D4FF] hover:underline pt-1 cursor-pointer"
                  >
                    Switch to deterministic Manual Lab
                  </button>
                </div>
              </div>
            </Surface>
          )}

          {/* Composer */}
          <Surface className="p-4 sm:p-5">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleAnalyze();
              }}
              className="space-y-3"
            >
              <div>
                <FieldLabel htmlFor="copilot-prompt">
                  {turns.length === 0 ? 'Ask MoR Copilot' : 'Follow-up message (context preserved)'}
                </FieldLabel>
                <TextArea
                  id="copilot-prompt"
                  rows={turns.length === 0 ? 3 : 2}
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleAnalyze();
                    }
                  }}
                  placeholder={
                    turns.length === 0
                      ? 'Describe underlying, outlook, days to expiry, capital limit — or compare/explain strategies.'
                      : 'Update capital (e.g. "My maximum capital allocation is ₹50,000."), ask a scenario ("What happens if it falls 3%?"), or compare spreads.'
                  }
                />
              </div>

              <div className="flex flex-col md:flex-row md:items-end justify-between gap-3">
                <div className="space-y-2 w-full md:max-w-sm">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <FieldLabel htmlFor="manual-spot">Spot override</FieldLabel>
                      <TextInput
                        id="manual-spot"
                        type="number"
                        step="any"
                        min="1"
                        value={manualSpot}
                        onChange={(e) => setManualSpot(e.target.value)}
                        placeholder="Auto feed"
                        className="font-mono-num"
                      />
                    </div>
                    <div>
                      <FieldLabel htmlFor="manual-iv">IV % override</FieldLabel>
                      <TextInput
                        id="manual-iv"
                        type="number"
                        step="0.1"
                        min="1"
                        max="200"
                        value={manualIv}
                        onChange={(e) => setManualIv(e.target.value)}
                        placeholder="Auto IV"
                        className="font-mono-num"
                      />
                    </div>
                  </div>
                  <div className="flex items-center gap-2 pt-1">
                    <input
                      type="checkbox"
                      id="compare-mode-toggle"
                      checked={compareMode}
                      onChange={(e) => setCompareMode(e.target.checked)}
                      className="h-4 w-4 rounded border-[#24344E] bg-[#172235] text-[#00D4FF] focus:ring-0 cursor-pointer"
                    />
                    <label htmlFor="compare-mode-toggle" className="text-xs font-medium text-[#CBD5E1] cursor-pointer">
                      Compare AI responses (Baseline vs Protected)
                    </label>
                  </div>
                </div>

                <Button type="submit" disabled={mutation.isPending || prompt.trim().length < 2}>
                  {mutation.isPending ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      Analyzing
                    </>
                  ) : (
                    <>
                      <Send className="h-4 w-4" aria-hidden="true" />
                      {turns.length === 0 ? 'Analyze strategy' : 'Send follow-up'}
                    </>
                  )}
                </Button>
              </div>
            </form>


          </Surface>


        </div>
      )}
    </div>
  );
}
