import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, AlertTriangle, ArrowUpRight, RefreshCw } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { MarketProviderId, MarketSnapshot } from '../shared/types.ts';
import { api } from '../lib/api.ts';
import { formatInr, formatNumber, formatTimestamp } from '../lib/utils.ts';
import { HistoricalPriceChart } from './HistoricalPriceChart.tsx';
import { OptionsChainPanel } from './OptionsChainPanel.tsx';
import { Button, Skeleton, Surface } from './ui/primitives.tsx';

interface MarketOverviewViewProps {
  selectedSymbol: string;
  onSelectSymbol: (symbol: string) => void;
  onOpenInExplorer: (symbol: string) => void;
}

type DetailTab = 'history' | 'chain' | 'providers';

function formatCompactVolume(vol: number | null | undefined): string {
  if (vol === null || vol === undefined || !Number.isFinite(vol)) return '—';
  if (vol === 0) return '—';
  if (vol >= 10_000_000) return `${(vol / 10_000_000).toFixed(2)}Cr`;
  if (vol >= 100_000) return `${(vol / 100_000).toFixed(1)}L`;
  if (vol >= 1_000) return `${(vol / 1_000).toFixed(1)}k`;
  return String(Math.round(vol));
}

function feedStatusDisplay(snap: MarketSnapshot): { label: string; className: string } {
  if (snap.data_status === 'error' && !snap.fallback_used) {
    return { label: 'Error', className: 'text-[#EF4444]' };
  }
  if (snap.fallback_used) {
    return { label: 'Simulated fallback', className: 'text-[#F59E0B]' };
  }
  if (snap.feed_type === 'simulated') {
    return { label: 'Simulated', className: 'text-[#F59E0B]' };
  }
  if (snap.feed_type === 'historical') {
    return { label: 'Historical EOD', className: 'text-[#00D4FF]' };
  }
  if (snap.provenance === 'live_delayed_feed' || snap.feed_type === 'delayed') {
    return { label: 'Delayed feed', className: 'text-[#22C55E]' };
  }
  return { label: 'Reference baseline', className: 'text-[#F59E0B]' };
}

export function MarketOverviewView({
  selectedSymbol,
  onSelectSymbol,
  onOpenInExplorer,
}: MarketOverviewViewProps) {
  const [refreshTick, setRefreshTick] = useState(false);
  const [providerOverride, setProviderOverride] = useState<MarketProviderId | undefined>(undefined);
  const [detailTab, setDetailTab] = useState<DetailTab>('history');

  const providersQuery = useQuery({
    queryKey: ['providers'],
    queryFn: api.getProviders,
    staleTime: 60_000,
  });

  const marketsQuery = useQuery({
    queryKey: ['markets', providerOverride ?? 'default'],
    queryFn: async () => {
      const res = await api.getMarkets(refreshTick, providerOverride);
      setRefreshTick(false);
      return res;
    },
    staleTime: 45_000,
  });

  const handleRefresh = () => {
    setRefreshTick(true);
    setTimeout(() => {
      marketsQuery.refetch();
    }, 0);
  };

  const snapshots = marketsQuery.data?.snapshots ?? [];
  const selectedSnapshot = snapshots.find((s) => s.symbol === selectedSymbol) ?? snapshots[0] ?? null;
  const indiaVix = snapshots.find((s) => s.india_vix !== null)?.india_vix ?? null;
  const delayedRealCount = snapshots.filter(
    (s) => s.provenance === 'live_delayed_feed' && !s.fallback_used && s.feed_type !== 'simulated',
  ).length;
  const fallbackSnapshots = snapshots.filter((s) => s.fallback_used);
  const activeProviderId =
    marketsQuery.data?.active_provider ?? providersQuery.data?.active_provider ?? 'yahoo';

  const volChartData = snapshots.map((s) => ({
    symbol: s.symbol,
    iv: s.default_iv_used_pct,
    hv: s.realized_vol_pct ?? 0,
  }));

  return (
    <div className="space-y-6">
      {/* Header row with provider switcher & refresh */}
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-white">Market overview</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Indian market OHLC quotes, daily changes, historical volatility, and transparent data-source provenance. Delayed and simulated feeds are never presented as live exchange data.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <label className="flex items-center gap-2 text-xs text-[#94A3B8]">
            <span>Provider</span>
            <select
              aria-label="Market data provider"
              value={providerOverride ?? ''}
              onChange={(e) => {
                const val = e.target.value;
                setProviderOverride(
                  val === 'yahoo' || val === 'twelve_data' || val === 'mock' ? val : undefined,
                );
              }}
              className="h-8 rounded-md border border-[#283A57] bg-[#101827] px-2.5 text-xs font-medium text-white focus:border-[#00D4FF] focus:outline-none cursor-pointer"
            >
              <option value="">Default (Yahoo Finance)</option>
              <option value="twelve_data">Twelve Data (API key)</option>
              <option value="mock">Mock (simulated)</option>
            </select>
          </label>

          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={marketsQuery.isFetching}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${marketsQuery.isFetching ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            Refresh quotes
          </Button>
        </div>
      </div>

      {/* Explicit warning banner when any instrument fell back due to upstream API failure */}
      {fallbackSnapshots.length > 0 && (
        <div className="flex items-start gap-2.5 rounded-md border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-3.5 text-xs text-[#FCD34D]">
          <AlertTriangle className="h-4 w-4 text-[#F59E0B] shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold">
              Primary provider ({activeProviderId}) returned errors for {fallbackSnapshots.length}/{snapshots.length} instruments — simulated fallback displayed
            </div>
            <div className="mt-1 text-[#FDE68A]/90">
              {fallbackSnapshots[0].error ?? 'Upstream API unavailable.'} Fallback rows are explicitly marked as <span className="font-semibold">Simulated fallback</span> and do not reflect real exchange prices.
            </div>
          </div>
        </div>
      )}

      {/* Summary metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-px bg-[#1E2D45] rounded-lg overflow-hidden border border-[#1E2D45]">
        <div className="bg-[#101827] p-4">
          <div className="text-xs text-[#94A3B8]">Tracked instruments</div>
          <div className="mt-1 text-lg font-semibold font-mono-num text-white">
            {snapshots.length || '—'}
          </div>
        </div>
        <div className="bg-[#101827] p-4">
          <div className="text-xs text-[#94A3B8]">Retrieved delayed feeds</div>
          <div className="mt-1 text-lg font-semibold font-mono-num text-white">
            {marketsQuery.isLoading ? '—' : `${delayedRealCount}/${snapshots.length}`}
          </div>
          <div className="mt-0.5 text-[11px] text-[#64748B]">
            Provider: {activeProviderId}
          </div>
        </div>
        <div className="bg-[#101827] p-4">
          <div className="text-xs text-[#94A3B8]">India VIX</div>
          <div
            className={`mt-1 text-lg font-semibold font-mono-num ${
              snapshots.length > 0 && delayedRealCount === 0
                ? 'text-[#F59E0B]'
                : 'text-[#00D4FF]'
            }`}
          >
            {indiaVix !== null ? indiaVix.toFixed(2) : 'Unavailable'}
          </div>
          {snapshots.length > 0 && delayedRealCount === 0 && indiaVix !== null && (
            <div className="mt-0.5 text-[11px] text-[#F59E0B]">Simulated baseline</div>
          )}
        </div>
        <div className="bg-[#101827] p-4">
          <div className="text-xs text-[#94A3B8]">Last retrieved</div>
          <div className="mt-1 text-sm font-medium font-mono-num text-[#E2E8F0]">
            {marketsQuery.data?.updated_at
              ? formatTimestamp(marketsQuery.data.updated_at)
              : '—'}
          </div>
          <div className="mt-0.5 text-[11px] text-[#64748B]">
            Options chain: Simulated BSM
          </div>
        </div>
      </div>

      {marketsQuery.isError && (
        <Surface className="p-4 border-[#EF4444]/40 bg-[#EF4444]/10 flex items-start gap-2.5">
          <AlertCircle className="h-4 w-4 text-[#F87171] mt-0.5 shrink-0" aria-hidden="true" />
          <div className="text-sm text-[#FCA5A5]">
            {marketsQuery.error instanceof Error
              ? marketsQuery.error.message
              : 'Could not load market overview.'}
          </div>
        </Surface>
      )}

      {/* Enhanced Instruments Watchtable */}
      <Surface className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1E2D45] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">Underlying watchtable</h2>
          <span className="text-xs text-[#64748B]">
            Click any row to inspect OHLC history &amp; simulated options chain
          </span>
        </div>

        {marketsQuery.isLoading ? (
          <div className="p-4 space-y-3">
            {[1, 2, 3, 4, 5].map((i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="bg-[#172235] border-b border-[#1E2D45] font-medium text-[#94A3B8]">
                  <th className="py-2.5 px-4 text-left">Symbol</th>
                  <th className="py-2.5 px-3 text-right">Price (INR)</th>
                  <th className="py-2.5 px-3 text-right">Change</th>
                  <th className="py-2.5 px-3 text-right hidden xl:table-cell">Day O / H / L</th>
                  <th className="py-2.5 px-3 text-right hidden md:table-cell">Volume</th>
                  <th className="py-2.5 px-3 text-right">30D HV</th>
                  <th className="py-2.5 px-3 text-left">Source &amp; timestamp</th>
                  <th className="py-2.5 px-3 text-left">Feed status</th>
                  <th className="py-2.5 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2D45]">
                {snapshots.map((snap) => {
                  const isSelected = snap.symbol === selectedSymbol;
                  const chgPct = snap.change_pct;
                  const chgAmt = snap.change;
                  const status = feedStatusDisplay(snap);
                  return (
                    <tr
                      key={snap.symbol}
                      onClick={() => onSelectSymbol(snap.symbol)}
                      className={`cursor-pointer transition-colors ${
                        isSelected ? 'bg-[#172235]/85' : 'hover:bg-[#172235]/40'
                      }`}
                    >
                      <td className="py-2.5 px-4">
                        <div className={`font-semibold ${isSelected ? 'text-[#00D4FF]' : 'text-white'}`}>
                          {snap.symbol}
                        </div>
                        <div className="text-[11px] text-[#64748B] font-mono-num">
                          Lot {snap.lot_size} · Step {snap.strike_step}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono-num text-white font-medium">
                        {formatInr(snap.spot, 2)}
                      </td>
                      <td
                        className={`py-2.5 px-3 text-right font-mono-num whitespace-nowrap ${
                          chgPct === null
                            ? 'text-[#64748B]'
                            : chgPct >= 0
                              ? 'text-[#22C55E]'
                              : 'text-[#EF4444]'
                        }`}
                      >
                        <div>
                          {chgPct === null ? '—' : `${chgPct >= 0 ? '+' : ''}${chgPct.toFixed(2)}%`}
                        </div>
                        {chgAmt !== null && chgAmt !== undefined && (
                          <div className="text-[11px] opacity-85">
                            {chgAmt >= 0 ? '+' : ''}
                            {formatNumber(chgAmt, 2)}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono-num text-[#94A3B8] hidden xl:table-cell whitespace-nowrap">
                        {snap.open != null && snap.high != null && snap.low != null
                          ? `${formatNumber(snap.open, 0)} / ${formatNumber(snap.high, 0)} / ${formatNumber(snap.low, 0)}`
                          : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono-num text-[#94A3B8] hidden md:table-cell">
                        {formatCompactVolume(snap.volume)}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono-num text-[#E2E8F0]">
                        {snap.realized_vol_pct !== null
                          ? `${formatNumber(snap.realized_vol_pct, 1)}%`
                          : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-left max-w-[240px]">
                        <div className="truncate text-[#CBD5E1]" title={snap.source}>
                          {snap.source}
                        </div>
                        <div className="text-[11px] font-mono-num text-[#64748B]">
                          {formatTimestamp(snap.as_of)}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-left whitespace-nowrap">
                        <span className={`font-medium ${status.className}`}>
                          {status.label}
                        </span>
                      </td>
                      <td
                        className="py-2.5 px-4 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            onSelectSymbol(snap.symbol);
                            onOpenInExplorer(snap.symbol);
                          }}
                          className="h-7 px-2 text-xs text-[#00D4FF] hover:text-[#33DDFF]"
                        >
                          Explore
                          <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Surface>

      {/* Tabbed Deep Dive: OHLC History | Simulated Options Chain | Provider Research */}
      <Surface className="p-4 sm:p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1E2D45] pb-3">
          <div className="inline-flex flex-wrap rounded-md border border-[#1E2D45] bg-[#0B1220] p-0.5 gap-0.5">
            {(
              [
                { id: 'history', label: 'Price & OHLC History' },
                { id: 'chain', label: 'Options Chain (Simulated)' },
                { id: 'providers', label: 'Provider Research & Limits' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setDetailTab(tab.id)}
                className={`px-3 py-1.5 text-xs font-medium rounded cursor-pointer transition-colors ${
                  detailTab === tab.id
                    ? 'bg-[#172235] text-[#00D4FF]'
                    : 'text-[#94A3B8] hover:text-white'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <span className="text-xs text-[#64748B] font-mono-num">
            Selected: {selectedSymbol}
          </span>
        </div>

        {detailTab === 'history' && (
          <HistoricalPriceChart
            symbol={selectedSymbol}
            provider={providerOverride}
            snapshot={selectedSnapshot}
          />
        )}

        {detailTab === 'chain' && (
          <OptionsChainPanel symbol={selectedSymbol} provider={providerOverride} />
        )}

        {detailTab === 'providers' && (
          <div className="space-y-4">
            <div>
              <h3 className="text-sm font-semibold text-white">
                Evaluated Indian market-data &amp; options-chain providers
              </h3>
              <p className="text-xs text-[#94A3B8] mt-0.5">
                Verified NSE symbol formats, subscription/rate limits, and legal constraints for Indian market feeds.
              </p>
            </div>

            {providersQuery.isLoading ? (
              <Skeleton className="h-44 w-full" />
            ) : (
              <div className="overflow-x-auto rounded-md border border-[#1E2D45]">
                <table className="w-full text-xs border-collapse">
                  <thead>
                    <tr className="bg-[#172235] border-b border-[#1E2D45] text-[#94A3B8]">
                      <th className="py-2.5 px-3 text-left">Provider</th>
                      <th className="py-2.5 px-3 text-left">NSE Symbol Format</th>
                      <th className="py-2.5 px-3 text-left">NSE Support</th>
                      <th className="py-2.5 px-3 text-left">Rate Limits &amp; Terms</th>
                      <th className="py-2.5 px-3 text-left">Options Chain</th>
                      <th className="py-2.5 px-3 text-left">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1E2D45]">
                    {(providersQuery.data?.catalog ?? []).map((entry) => (
                      <tr key={entry.id} className="hover:bg-[#172235]/40">
                        <td className="py-2.5 px-3 align-top">
                          <div className="font-semibold text-white">{entry.name}</div>
                          <div className="text-[11px] text-[#64748B] capitalize">
                            {entry.category.replace('_', ' ')}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 align-top font-mono-num text-[#CBD5E1]">
                          <div>{entry.nse_equity_format}</div>
                          <div className="text-[11px] text-[#64748B] mt-0.5">
                            {entry.nse_index_format}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 align-top">
                          <span
                            className={`font-medium ${
                              entry.nse_supported === 'Yes (unofficial delayed)'
                                ? 'text-[#22C55E]'
                                : entry.nse_supported === 'Blocked by ToS'
                                  ? 'text-[#EF4444]'
                                  : 'text-[#F59E0B]'
                            }`}
                          >
                            {entry.nse_supported}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 align-top text-[#94A3B8] max-w-[240px]">
                          <div>{entry.rate_limits}</div>
                          <div className="text-[11px] text-[#64748B] mt-0.5">
                            {entry.subscription_notes}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 align-top text-[#94A3B8] max-w-[220px]">
                          {entry.options_chain_support}
                        </td>
                        <td className="py-2.5 px-3 align-top whitespace-nowrap">
                          {entry.active ? (
                            <span className="text-[#00D4FF] font-semibold">Active</span>
                          ) : entry.configured ? (
                            <span className="text-[#22C55E]">Ready</span>
                          ) : (
                            <span className="text-[#64748B]">Not configured</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Surface>

      {/* Volatility Comparison Chart */}
      {snapshots.length > 0 && (
        <Surface className="p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-4">
            <div>
              <h2 className="text-sm font-semibold text-white">Volatility profile comparison</h2>
              <p className="text-xs text-[#94A3B8]">
                Model implied volatility baseline vs 30-day historical realized volatility (%)
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs text-[#94A3B8]">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs bg-[#00D4FF]" aria-hidden="true" />
                Model IV %
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs bg-[#475569]" aria-hidden="true" />
                30D HV %
              </span>
            </div>
          </div>

          <div className="h-[240px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={volChartData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E2D45" vertical={false} />
                <XAxis
                  dataKey="symbol"
                  tick={{ fill: '#94A3B8', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' }}
                  stroke="#283A57"
                />
                <YAxis
                  tickFormatter={(v: number) => `${v}%`}
                  tick={{ fill: '#94A3B8', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' }}
                  stroke="#283A57"
                  width={44}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#101827',
                    borderColor: '#283A57',
                    borderRadius: '6px',
                    color: '#F8FAFC',
                    fontSize: '12px',
                    fontFamily: 'JetBrains Mono, monospace',
                  }}
                />
                <Bar dataKey="iv" name="Model IV %" fill="#00D4FF" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="hv" name="30D HV %" fill="#475569" radius={[3, 3, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Surface>
      )}
    </div>
  );
}
