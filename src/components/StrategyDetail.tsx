import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Bookmark, Check, Loader2 } from 'lucide-react';
import type { EvaluatedStrategy } from '../shared/types.ts';
import { api } from '../lib/api.ts';
import { formatInr, formatNumber, formatSignedInr } from '../lib/utils.ts';
import { GuardrailList } from './GuardrailList.tsx';
import { PayoffChart } from './PayoffChart.tsx';
import { Button, Surface } from './ui/primitives.tsx';

interface StrategyDetailProps {
  strategy: EvaluatedStrategy;
  showGuardrails?: boolean;
  onNotify?: (msg: string) => void;
}

export function StrategyDetail({
  strategy,
  showGuardrails = true,
  onNotify,
}: StrategyDetailProps) {
  const queryClient = useQueryClient();
  const [savedJustNow, setSavedJustNow] = useState(false);

  const saveMutation = useMutation({
    mutationFn: () =>
      api.saveStrategy({
        name: `${strategy.symbol} ${strategy.strategy_name} (${strategy.dte}d)`,
        notes: `${strategy.is_defined_risk ? 'Defined risk' : 'Undefined tail risk'} · Spot ${formatInr(strategy.spot, 0)} · IV ${strategy.avg_iv_pct.toFixed(1)}% · PoP ${strategy.probability_of_profit_pct.toFixed(1)}%`,
        strategy,
      }),
    onSuccess: () => {
      setSavedJustNow(true);
      queryClient.invalidateQueries({ queryKey: ['saved-strategies'] });
      queryClient.invalidateQueries({ queryKey: ['health'] });
      onNotify?.(`Saved "${strategy.symbol} ${strategy.strategy_name}" to SQLite.`);
      setTimeout(() => setSavedJustNow(false), 2500);
    },
  });

  const maxProfitLabel = strategy.max_profit_unlimited
    ? 'Unlimited'
    : formatSignedInr(strategy.max_profit_inr);

  const maxLossLabel = strategy.max_loss_unlimited
    ? 'Unlimited'
    : formatSignedInr(strategy.max_loss_inr);

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg sm:text-xl font-semibold text-white">
            {strategy.strategy_name}
          </h2>
          <p className="mt-0.5 text-xs text-[#94A3B8]">
            {strategy.symbol} · {strategy.dte} DTE · IV {strategy.avg_iv_pct.toFixed(1)}% ·{' '}
            <span className={strategy.is_defined_risk ? 'text-[#22C55E]' : 'text-[#EF4444]'}>
              {strategy.is_defined_risk ? 'Defined risk' : 'Undefined tail risk'}
            </span>{' '}
            · {strategy.credit_or_debit === 'CREDIT' ? 'Net credit' : 'Net debit'}
          </p>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={() => saveMutation.mutate()}
          disabled={saveMutation.isPending}
        >
          {saveMutation.isPending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          ) : savedJustNow ? (
            <Check className="h-3.5 w-3.5 text-[#22C55E]" aria-hidden="true" />
          ) : (
            <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {savedJustNow ? 'Saved' : 'Save strategy'}
        </Button>
      </div>

      {strategy.disqualification_reasons && strategy.disqualification_reasons.length > 0 && (
        <div className="rounded-md border border-[#EF4444]/35 bg-[#EF4444]/10 px-3.5 py-2 text-xs text-[#FCA5A5]">
          {strategy.disqualification_reasons.join(' ')}
        </div>
      )}

      {/* Primary KPI strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-px bg-[#1E2D45] rounded-lg overflow-hidden border border-[#1E2D45]">
        <div className="bg-[#101827] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">Max profit</div>
          <div className="mt-1 text-sm font-semibold font-mono-num text-[#22C55E]">
            {maxProfitLabel}
          </div>
        </div>
        <div className="bg-[#101827] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">Max loss</div>
          <div className="mt-1 text-sm font-semibold font-mono-num text-[#EF4444]">
            {maxLossLabel}
          </div>
        </div>
        <div className="bg-[#101827] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">Theoretical PoP</div>
          <div className="mt-1 text-sm font-semibold font-mono-num text-white">
            {strategy.probability_of_profit_pct.toFixed(1)}%
          </div>
        </div>
        <div className="bg-[#101827] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">Est. margin</div>
          <div className="mt-1 text-sm font-semibold font-mono-num text-white">
            {formatInr(strategy.estimated_margin_inr)}
          </div>
        </div>
        <div className="bg-[#101827] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">Net cashflow</div>
          <div
            className={`mt-1 text-sm font-semibold font-mono-num ${
              strategy.net_cashflow_inr >= 0 ? 'text-[#22C55E]' : 'text-[#F8FAFC]'
            }`}
          >
            {formatSignedInr(strategy.net_cashflow_inr)}
          </div>
        </div>
        <div className="bg-[#101827] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">Reward / risk</div>
          <div className="mt-1 text-sm font-semibold font-mono-num text-[#00D4FF]">
            {strategy.risk_reward_ratio !== null
              ? `${strategy.risk_reward_ratio.toFixed(2)}:1`
              : 'Uncapped'}
          </div>
        </div>
      </div>

      {/* Payoff curve */}
      <Surface className="p-4 sm:p-5">
        <PayoffChart strategy={strategy} />
      </Surface>

      {/* Legs table */}
      <Surface className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1E2D45] flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white">Option legs</h3>
          <span className="text-xs text-[#64748B]">{strategy.margin_methodology}</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="border-b border-[#1E2D45] bg-[#172235] text-xs font-medium text-[#94A3B8]">
                <th className="py-2.5 px-4 text-left">Side</th>
                <th className="py-2.5 px-3 text-left">Type</th>
                <th className="py-2.5 px-3 text-right">Strike</th>
                <th className="py-2.5 px-3 text-right">Lots</th>
                <th className="py-2.5 px-3 text-right">IV</th>
                <th className="py-2.5 px-3 text-right">Est. premium</th>
                <th className="py-2.5 px-3 text-right">Cashflow</th>
                <th className="py-2.5 px-3 text-right">Delta</th>
                <th className="py-2.5 px-4 text-right">Theta / day</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1E2D45]">
              {strategy.legs.map((leg) => (
                <tr key={leg.id} className="hover:bg-[#172235]/50 transition-colors">
                  <td
                    className={`py-2.5 px-4 font-semibold ${
                      leg.action === 'BUY' ? 'text-[#00D4FF]' : 'text-[#F87171]'
                    }`}
                  >
                    {leg.action}
                  </td>
                  <td className="py-2.5 px-3 text-[#E2E8F0]">
                    {leg.option_type === 'CE' ? 'Call (CE)' : 'Put (PE)'}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-white">
                    {formatNumber(leg.strike, 0)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-[#E2E8F0]">
                    {leg.lots}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-[#94A3B8]">
                    {leg.iv_pct.toFixed(1)}%
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-white">
                    ₹{formatNumber(leg.premium, 2)}
                    {leg.pricing_source === 'supplied_override' ? ' *' : ''}
                  </td>
                  <td
                    className={`py-2.5 px-3 text-right font-mono-num ${
                      leg.cashflow_inr >= 0 ? 'text-[#22C55E]' : 'text-[#E2E8F0]'
                    }`}
                  >
                    {formatSignedInr(leg.cashflow_inr)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-[#94A3B8]">
                    {leg.delta.toFixed(3)}
                  </td>
                  <td className="py-2.5 px-4 text-right font-mono-num text-[#94A3B8]">
                    {formatSignedInr(leg.theta_daily_inr)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="px-4 py-2.5 border-t border-[#1E2D45] bg-[#172235] flex flex-wrap items-center gap-x-6 gap-y-1 text-xs font-mono-num text-[#94A3B8]">
          <span>Net Delta: <span className="text-white">{strategy.greeks.delta.toFixed(3)}</span></span>
          <span>Net Gamma: <span className="text-white">{strategy.greeks.gamma.toFixed(5)}</span></span>
          <span>
            Net Theta:{' '}
            <span className={strategy.greeks.theta_daily_inr >= 0 ? 'text-[#22C55E]' : 'text-[#EF4444]'}>
              {formatSignedInr(strategy.greeks.theta_daily_inr)}/day
            </span>
          </span>
          <span>Vega (1%): <span className="text-white">{formatSignedInr(strategy.greeks.vega_per_1pct_inr)}</span></span>
          <span>Rho (1%): <span className="text-white">{formatSignedInr(strategy.greeks.rho_per_1pct_inr)}</span></span>
        </div>
      </Surface>

      {showGuardrails && strategy.guardrails && (
        <Surface className="p-4 sm:p-5">
          <GuardrailList report={strategy.guardrails} />
        </Surface>
      )}
    </div>
  );
}
