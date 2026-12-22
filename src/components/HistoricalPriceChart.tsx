import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, AlertTriangle } from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { HistoricalRange, MarketProviderId, MarketSnapshot } from '../shared/types.ts';
import { api } from '../lib/api.ts';
import { formatInr, formatNumber, formatTimestamp } from '../lib/utils.ts';
import { Skeleton, Surface } from './ui/primitives.tsx';

interface HistoricalPriceChartProps {
  symbol: string;
  provider?: MarketProviderId;
  snapshot?: MarketSnapshot | null;
}

const RANGES: Array<{ value: HistoricalRange; label: string }> = [
  { value: '1mo', label: '1M' },
  { value: '3mo', label: '3M' },
  { value: '6mo', label: '6M' },
  { value: '1y', label: '1Y' },
];

function formatCompactVolume(vol: number | null | undefined): string {
  if (vol === null || vol === undefined || !Number.isFinite(vol)) return '—';
  if (vol === 0) return '0';
  if (vol >= 10_000_000) return `${(vol / 10_000_000).toFixed(2)}Cr`;
  if (vol >= 100_000) return `${(vol / 100_000).toFixed(2)}L`;
  if (vol >= 1_000) return `${(vol / 1_000).toFixed(1)}k`;
  return String(Math.round(vol));
}

export function HistoricalPriceChart({
  symbol,
  provider,
  snapshot,
}: HistoricalPriceChartProps) {
  const [range, setRange] = useState<HistoricalRange>('3mo');

  const historyQuery = useQuery({
    queryKey: ['market-history', symbol, range, provider ?? 'default'],
    queryFn: () => api.getHistoricalSeries(symbol, range, false, provider),
    staleTime: 60_000,
  });

  const series = historyQuery.data?.series;
  const bars = series?.bars ?? [];
  const latestBar = bars.length > 0 ? bars[bars.length - 1] : null;
  const firstBar = bars.length > 0 ? bars[0] : null;
  const periodChangePct =
    firstBar && latestBar && firstBar.close > 0
      ? ((latestBar.close - firstBar.close) / firstBar.close) * 100
      : null;

  const isPositive = (periodChangePct ?? 0) >= 0;
  const strokeColor = series?.feed_type === 'simulated' ? '#F59E0B' : isPositive ? '#22C55E' : '#EF4444';

  const openVal = snapshot?.open ?? latestBar?.open ?? null;
  const highVal = snapshot?.high ?? latestBar?.high ?? null;
  const lowVal = snapshot?.low ?? latestBar?.low ?? null;
  const prevCloseVal = snapshot?.previous_close ?? null;
  const volumeVal = snapshot?.volume ?? latestBar?.volume ?? null;
  const hvVal = series?.historical_volatility_pct ?? snapshot?.realized_vol_pct ?? null;

  return (
    <div className="space-y-4">
      {/* Header row with range buttons */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h3 className="text-sm font-semibold text-white">
              {symbol} historical price &amp; OHLC
            </h3>
            {series && (
              <span
                className={`text-[11px] font-medium uppercase tracking-wide ${
                  series.feed_type === 'simulated'
                    ? 'text-[#F59E0B]'
                    : series.feed_type === 'historical'
                      ? 'text-[#00D4FF]'
                      : 'text-[#94A3B8]'
                }`}
              >
                {series.fallback_used
                  ? 'SIMULATED FALLBACK'
                  : series.feed_type === 'simulated'
                    ? 'SIMULATED SERIES'
                    : 'HISTORICAL EOD'}
              </span>
            )}
          </div>
          {series && (
            <div className="mt-0.5 text-xs text-[#64748B]">
              Source: {series.source} · Updated {formatTimestamp(series.timestamp)}
              {periodChangePct !== null && (
                <span
                  className={`ml-2 font-mono-num ${
                    periodChangePct >= 0 ? 'text-[#22C55E]' : 'text-[#EF4444]'
                  }`}
                >
                  {range.replace('mo', 'M').replace('y', 'Y')} {periodChangePct >= 0 ? '+' : ''}
                  {periodChangePct.toFixed(2)}%
                </span>
              )}
            </div>
          )}
        </div>

        <div className="inline-flex rounded-md border border-[#1E2D45] bg-[#0B1220] p-0.5">
          {RANGES.map((item) => {
            const active = range === item.value;
            return (
              <button
                key={item.value}
                type="button"
                onClick={() => setRange(item.value)}
                className={`px-2.5 py-1 text-xs font-medium rounded cursor-pointer transition-colors ${
                  active
                    ? 'bg-[#172235] text-[#00D4FF]'
                    : 'text-[#94A3B8] hover:text-white'
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Explicit fallback / API error notice */}
      {series?.fallback_used && (
        <div className="flex items-start gap-2.5 rounded-md border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-3 text-xs text-[#FCD34D]">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-[#F59E0B]" aria-hidden="true" />
          <div>
            <div className="font-semibold">Simulated fallback active — primary provider failed</div>
            <div className="mt-0.5 text-[#FDE68A]/90">
              {series.error ?? 'Upstream API unavailable.'} Displayed OHLC bars are deterministic synthetic reference data, NOT exchange history.
            </div>
          </div>
        </div>
      )}

      {series?.data_status === 'error' && !series.fallback_used && (
        <div className="flex items-start gap-2.5 rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-xs text-[#FCA5A5]">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-[#EF4444]" aria-hidden="true" />
          <div>{series.error ?? 'Failed to retrieve historical OHLC data.'}</div>
        </div>
      )}

      {/* OHLC metrics strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-px bg-[#1E2D45] rounded-md overflow-hidden border border-[#1E2D45]">
        <div className="bg-[#172235]/60 px-3 py-2.5">
          <div className="text-[11px] text-[#94A3B8]">Open</div>
          <div className="mt-0.5 text-sm font-mono-num text-white">{formatInr(openVal, 2)}</div>
        </div>
        <div className="bg-[#172235]/60 px-3 py-2.5">
          <div className="text-[11px] text-[#94A3B8]">Day High</div>
          <div className="mt-0.5 text-sm font-mono-num text-[#22C55E]">{formatInr(highVal, 2)}</div>
        </div>
        <div className="bg-[#172235]/60 px-3 py-2.5">
          <div className="text-[11px] text-[#94A3B8]">Day Low</div>
          <div className="mt-0.5 text-sm font-mono-num text-[#EF4444]">{formatInr(lowVal, 2)}</div>
        </div>
        <div className="bg-[#172235]/60 px-3 py-2.5">
          <div className="text-[11px] text-[#94A3B8]">Prev Close</div>
          <div className="mt-0.5 text-sm font-mono-num text-[#E2E8F0]">{formatInr(prevCloseVal, 2)}</div>
        </div>
        <div className="bg-[#172235]/60 px-3 py-2.5">
          <div className="text-[11px] text-[#94A3B8]">Volume</div>
          <div className="mt-0.5 text-sm font-mono-num text-[#E2E8F0]">
            {formatCompactVolume(volumeVal)}
          </div>
        </div>
        <div className="bg-[#172235]/60 px-3 py-2.5">
          <div className="text-[11px] text-[#94A3B8]">Annualized HV</div>
          <div className="mt-0.5 text-sm font-mono-num text-[#00D4FF]">
            {hvVal !== null ? `${formatNumber(hvVal, 1)}%` : '—'}
          </div>
        </div>
      </div>

      {/* Price & Volume charts */}
      {historyQuery.isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-[220px] w-full" />
          <Skeleton className="h-[80px] w-full" />
        </div>
      ) : historyQuery.isError ? (
        <Surface className="p-6 text-center text-sm text-[#FCA5A5]">
          {historyQuery.error instanceof Error
            ? historyQuery.error.message
            : 'Unable to fetch historical data.'}
        </Surface>
      ) : bars.length === 0 ? (
        <Surface className="p-6 text-center text-sm text-[#94A3B8]">
          No historical OHLC bars available for {symbol}.
        </Surface>
      ) : (
        <div className="space-y-2">
          <div className="h-[230px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={bars} margin={{ top: 10, right: 16, left: 4, bottom: 0 }}>
                <defs>
                  <linearGradient id={`histFill-${symbol}`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={strokeColor} stopOpacity={0.22} />
                    <stop offset="95%" stopColor={strokeColor} stopOpacity={0.01} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E2D45" vertical={false} />
                <XAxis
                  dataKey="date"
                  tickFormatter={(d: string) => d.slice(5)}
                  tick={{ fill: '#94A3B8', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' }}
                  stroke="#283A57"
                  minTickGap={34}
                />
                <YAxis
                  domain={['auto', 'auto']}
                  tickFormatter={(v: number) => `₹${Math.round(v).toLocaleString('en-IN')}`}
                  tick={{ fill: '#94A3B8', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' }}
                  stroke="#283A57"
                  width={78}
                />
                <Tooltip
                  content={({ active, payload }) => {
                    if (!active || !payload || payload.length === 0) return null;
                    const bar = payload[0].payload as {
                      date: string;
                      open: number;
                      high: number;
                      low: number;
                      close: number;
                      volume: number;
                    };
                    return (
                      <div className="rounded-md border border-[#283A57] bg-[#0B1220] px-3 py-2 text-xs shadow-lg font-mono-num">
                        <div className="font-semibold text-white mb-1">{bar.date}</div>
                        <div className="grid grid-cols-2 gap-x-4 gap-y-0.5">
                          <span className="text-[#94A3B8]">Open</span>
                          <span className="text-right text-white">{formatInr(bar.open, 2)}</span>
                          <span className="text-[#94A3B8]">High</span>
                          <span className="text-right text-[#22C55E]">{formatInr(bar.high, 2)}</span>
                          <span className="text-[#94A3B8]">Low</span>
                          <span className="text-right text-[#EF4444]">{formatInr(bar.low, 2)}</span>
                          <span className="text-[#94A3B8]">Close</span>
                          <span className="text-right text-[#00D4FF]">{formatInr(bar.close, 2)}</span>
                          <span className="text-[#94A3B8]">Vol</span>
                          <span className="text-right text-[#E2E8F0]">
                            {formatCompactVolume(bar.volume)}
                          </span>
                        </div>
                      </div>
                    );
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="close"
                  stroke={strokeColor}
                  strokeWidth={2}
                  fill={`url(#histFill-${symbol})`}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          <div className="h-[72px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bars} margin={{ top: 2, right: 16, left: 4, bottom: 0 }}>
                <XAxis dataKey="date" hide />
                <YAxis
                  tickFormatter={(v: number) => formatCompactVolume(v)}
                  tick={{ fill: '#64748B', fontSize: 10, fontFamily: 'JetBrains Mono, monospace' }}
                  stroke="#1E2D45"
                  width={78}
                  tickCount={2}
                />
                <Bar dataKey="volume" fill="#334155" radius={[2, 2, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}
