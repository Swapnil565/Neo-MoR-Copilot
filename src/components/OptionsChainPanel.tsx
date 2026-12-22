import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, AlertTriangle } from 'lucide-react';
import type { MarketProviderId } from '../shared/types.ts';
import { api } from '../lib/api.ts';
import { formatInr, formatNumber, formatTimestamp } from '../lib/utils.ts';
import { Skeleton, Surface } from './ui/primitives.tsx';

interface OptionsChainPanelProps {
  symbol: string;
  provider?: MarketProviderId;
}

const DTE_OPTIONS = [
  { label: '7 DTE', value: 7 },
  { label: '14 DTE', value: 14 },
  { label: '30 DTE', value: 30 },
];

function formatOi(oi: number): string {
  if (oi >= 10_000_000) return `${(oi / 10_000_000).toFixed(2)}Cr`;
  if (oi >= 100_000) return `${(oi / 100_000).toFixed(1)}L`;
  if (oi >= 1_000) return `${(oi / 1_000).toFixed(1)}k`;
  return String(oi);
}

export function OptionsChainPanel({ symbol, provider }: OptionsChainPanelProps) {
  const [dte, setDte] = useState(7);
  const [selectedStrike, setSelectedStrike] = useState<number | null>(null);

  const chainQuery = useQuery({
    queryKey: ['options-chain', symbol, dte, provider ?? 'default'],
    queryFn: () => api.getOptionsChain(symbol, dte, 7, false, provider),
    staleTime: 60_000,
  });

  const chain = chainQuery.data?.chain;
  const activeRow =
    chain?.rows.find((r) => r.strike === selectedStrike) ??
    chain?.rows.find((r) => r.is_atm) ??
    null;

  return (
    <div className="space-y-4">
      {/* Honest simulated disclosure banner */}
      <div className="flex items-start gap-2.5 rounded-md border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-3 text-xs text-[#FCD34D]">
        <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-[#F59E0B]" aria-hidden="true" />
        <div>
          <div className="font-semibold">
            SIMULATED OPTIONS CHAIN — Not live NSE exchange bid/ask quotes
          </div>
          <div className="mt-0.5 text-[#FDE68A]/90">
            Live NSE option-chain feeds require authorized vendor licenses or SEBI-registered broker APIs (Upstox, DhanHQ, Kite Connect). Premiums and Greeks below are deterministic Python 3.11 Black-Scholes-Merton calculations; OI, volume, and bid/ask spreads are modeled illustrative values.
          </div>
        </div>
      </div>

      {/* Controls & summary stats */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-white">
            {symbol} option chain (theoretical BSM)
          </h3>
          {chain && (
            <div className="mt-0.5 text-xs text-[#64748B]">
              Expiry {chain.expiry_date} ({chain.dte} DTE) · Spot {formatInr(chain.spot, 2)}{' '}
              <span className="uppercase text-[#F59E0B]">({chain.spot_feed_type} spot)</span> ·{' '}
              Updated {formatTimestamp(chain.timestamp)}
            </div>
          )}
        </div>

        <div className="inline-flex rounded-md border border-[#1E2D45] bg-[#0B1220] p-0.5">
          {DTE_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setDte(opt.value)}
              className={`px-2.5 py-1 text-xs font-medium rounded cursor-pointer transition-colors ${
                dte === opt.value
                  ? 'bg-[#172235] text-[#00D4FF]'
                  : 'text-[#94A3B8] hover:text-white'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {chain && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-px bg-[#1E2D45] rounded-md overflow-hidden border border-[#1E2D45]">
          <div className="bg-[#172235]/60 px-3 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">PCR (OI)</div>
            <div className="mt-0.5 text-sm font-mono-num text-white">{chain.pcr_oi.toFixed(2)}</div>
          </div>
          <div className="bg-[#172235]/60 px-3 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Max Pain (simulated)</div>
            <div className="mt-0.5 text-sm font-mono-num text-[#00D4FF]">
              {formatNumber(chain.max_pain_strike, 0)}
            </div>
          </div>
          <div className="bg-[#172235]/60 px-3 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Total Call OI</div>
            <div className="mt-0.5 text-sm font-mono-num text-[#EF4444]">
              {formatOi(chain.total_call_oi)}
            </div>
          </div>
          <div className="bg-[#172235]/60 px-3 py-2.5">
            <div className="text-[11px] text-[#94A3B8]">Total Put OI</div>
            <div className="mt-0.5 text-sm font-mono-num text-[#22C55E]">
              {formatOi(chain.total_put_oi)}
            </div>
          </div>
        </div>
      )}

      {chainQuery.isLoading ? (
        <div className="space-y-2">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Skeleton key={i} className="h-9 w-full" />
          ))}
        </div>
      ) : chainQuery.isError ? (
        <Surface className="p-4 border-[#EF4444]/40 bg-[#EF4444]/10 flex items-center gap-2 text-sm text-[#FCA5A5]">
          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          {chainQuery.error instanceof Error
            ? chainQuery.error.message
            : 'Could not compute simulated options chain.'}
        </Surface>
      ) : chain ? (
        <>
          <div className="overflow-x-auto rounded-md border border-[#1E2D45]">
            <table className="w-full text-xs border-collapse font-mono-num">
              <thead>
                <tr className="bg-[#0B1220] border-b border-[#1E2D45] text-[#94A3B8] font-sans">
                  <th colSpan={5} className="py-2 px-3 text-center border-r border-[#1E2D45] text-[#22C55E]">
                    CALLS (CE) — Simulated
                  </th>
                  <th className="py-2 px-3 text-center border-r border-[#1E2D45] text-white">
                    Strike
                  </th>
                  <th colSpan={5} className="py-2 px-3 text-center text-[#EF4444]">
                    PUTS (PE) — Simulated
                  </th>
                </tr>
                <tr className="bg-[#172235] border-b border-[#1E2D45] text-[11px] font-sans text-[#94A3B8]">
                  <th className="py-2 px-2 text-right">OI</th>
                  <th className="py-2 px-2 text-right">Vol</th>
                  <th className="py-2 px-2 text-right">IV%</th>
                  <th className="py-2 px-2 text-right">Bid/Ask</th>
                  <th className="py-2 px-2 text-right border-r border-[#1E2D45]">LTP</th>
                  <th className="py-2 px-3 text-center border-r border-[#1E2D45]">Strike</th>
                  <th className="py-2 px-2 text-left">LTP</th>
                  <th className="py-2 px-2 text-left">Bid/Ask</th>
                  <th className="py-2 px-2 text-left">IV%</th>
                  <th className="py-2 px-2 text-left">Vol</th>
                  <th className="py-2 px-2 text-left">OI</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2D45]">
                {chain.rows.map((row) => {
                  const isSelected = activeRow?.strike === row.strike;
                  const callItm = row.strike < chain.spot;
                  const putItm = row.strike > chain.spot;
                  return (
                    <tr
                      key={row.strike}
                      onClick={() => setSelectedStrike(row.strike)}
                      className={`cursor-pointer transition-colors ${
                        row.is_atm
                          ? 'bg-[#00D4FF]/10'
                          : isSelected
                            ? 'bg-[#172235]'
                            : 'hover:bg-[#172235]/50'
                      }`}
                    >
                      <td className={`py-2 px-2 text-right ${callItm ? 'bg-[#172235]/40' : ''} text-[#94A3B8]`}>
                        {formatOi(row.call.open_interest)}
                      </td>
                      <td className={`py-2 px-2 text-right ${callItm ? 'bg-[#172235]/40' : ''} text-[#64748B]`}>
                        {formatOi(row.call.volume)}
                      </td>
                      <td className={`py-2 px-2 text-right ${callItm ? 'bg-[#172235]/40' : ''} text-[#CBD5E1]`}>
                        {row.call.iv_pct.toFixed(1)}
                      </td>
                      <td className={`py-2 px-2 text-right ${callItm ? 'bg-[#172235]/40' : ''} text-[#64748B]`}>
                        {row.call.bid.toFixed(1)}/{row.call.ask.toFixed(1)}
                      </td>
                      <td className={`py-2 px-2 text-right font-semibold border-r border-[#1E2D45] ${callItm ? 'bg-[#172235]/40' : ''} text-[#22C55E]`}>
                        {row.call.premium.toFixed(2)}
                      </td>

                      <td
                        className={`py-2 px-3 text-center font-semibold border-r border-[#1E2D45] ${
                          row.is_atm ? 'text-[#00D4FF]' : 'text-white'
                        }`}
                      >
                        {formatNumber(row.strike, 0)}
                        {row.is_atm && (
                          <span className="ml-1 text-[10px] font-sans uppercase text-[#00D4FF]">
                            ATM
                          </span>
                        )}
                      </td>

                      <td className={`py-2 px-2 text-left font-semibold ${putItm ? 'bg-[#172235]/40' : ''} text-[#EF4444]`}>
                        {row.put.premium.toFixed(2)}
                      </td>
                      <td className={`py-2 px-2 text-left ${putItm ? 'bg-[#172235]/40' : ''} text-[#64748B]`}>
                        {row.put.bid.toFixed(1)}/{row.put.ask.toFixed(1)}
                      </td>
                      <td className={`py-2 px-2 text-left ${putItm ? 'bg-[#172235]/40' : ''} text-[#CBD5E1]`}>
                        {row.put.iv_pct.toFixed(1)}
                      </td>
                      <td className={`py-2 px-2 text-left ${putItm ? 'bg-[#172235]/40' : ''} text-[#64748B]`}>
                        {formatOi(row.put.volume)}
                      </td>
                      <td className={`py-2 px-2 text-left ${putItm ? 'bg-[#172235]/40' : ''} text-[#94A3B8]`}>
                        {formatOi(row.put.open_interest)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Selected strike Greeks breakdown */}
          {activeRow && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="rounded-md border border-[#1E2D45] bg-[#172235]/50 p-3">
                <div className="font-semibold text-[#22C55E] mb-2">
                  {symbol} {formatNumber(activeRow.strike, 0)} CE — Theoretical Greeks (per lot {chain.lot_size})
                </div>
                <div className="grid grid-cols-4 gap-2 font-mono-num">
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Delta</div>
                    <div className="text-white">{activeRow.call.delta.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Gamma</div>
                    <div className="text-white">{activeRow.call.gamma.toFixed(5)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Theta/d</div>
                    <div className="text-[#EF4444]">{formatInr(activeRow.call.theta_daily_inr, 0)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Vega/1%</div>
                    <div className="text-[#00D4FF]">{formatInr(activeRow.call.vega_per_1pct_inr, 0)}</div>
                  </div>
                </div>
              </div>

              <div className="rounded-md border border-[#1E2D45] bg-[#172235]/50 p-3">
                <div className="font-semibold text-[#EF4444] mb-2">
                  {symbol} {formatNumber(activeRow.strike, 0)} PE — Theoretical Greeks (per lot {chain.lot_size})
                </div>
                <div className="grid grid-cols-4 gap-2 font-mono-num">
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Delta</div>
                    <div className="text-white">{activeRow.put.delta.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Gamma</div>
                    <div className="text-white">{activeRow.put.gamma.toFixed(5)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Theta/d</div>
                    <div className="text-[#EF4444]">{formatInr(activeRow.put.theta_daily_inr, 0)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[#64748B] font-sans">Vega/1%</div>
                    <div className="text-[#00D4FF]">{formatInr(activeRow.put.vega_per_1pct_inr, 0)}</div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
