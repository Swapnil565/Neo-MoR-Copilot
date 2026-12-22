import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EvaluatedStrategy } from '../shared/types.ts';
import { formatInr, formatNumber, formatSignedInr } from '../lib/utils.ts';

interface PayoffChartProps {
  strategy: EvaluatedStrategy;
  height?: number;
}

function CustomTooltip({
  active,
  payload,
  daysElapsed,
}: {
  active?: boolean;
  payload?: Array<{ payload: { spot: number; pct_move: number; expiry_pnl: number; theoretical_pnl: number } }>;
  daysElapsed: number;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const pt = payload[0].payload;
  return (
    <div className="rounded-md border border-[#283A57] bg-[#0B1220] px-3 py-2 shadow-lg text-xs">
      <div className="font-mono-num font-semibold text-white mb-1">
        Spot {formatNumber(pt.spot, 0)}{' '}
        <span className="font-normal text-[#94A3B8]">
          ({pt.pct_move >= 0 ? '+' : ''}
          {pt.pct_move.toFixed(1)}%)
        </span>
      </div>
      <div className="flex items-center justify-between gap-4 py-0.5">
        <span className="text-[#94A3B8]">Expiry P&amp;L</span>
        <span
          className={`font-mono-num font-medium ${
            pt.expiry_pnl >= 0 ? 'text-[#22C55E]' : 'text-[#EF4444]'
          }`}
        >
          {formatSignedInr(pt.expiry_pnl)}
        </span>
      </div>
      <div className="flex items-center justify-between gap-4 py-0.5">
        <span className="text-[#94A3B8]">Theoretical (T+{daysElapsed})</span>
        <span
          className={`font-mono-num font-medium ${
            pt.theoretical_pnl >= 0 ? 'text-[#00D4FF]' : 'text-[#EF4444]'
          }`}
        >
          {formatSignedInr(pt.theoretical_pnl)}
        </span>
      </div>
    </div>
  );
}

export function PayoffChart({ strategy, height = 290 }: PayoffChartProps) {
  const data = strategy.payoff_curve;
  if (!data || data.length === 0) {
    return (
      <div className="flex h-[240px] items-center justify-center text-sm text-[#94A3B8]">
        No payoff points available.
      </div>
    );
  }

  return (
    <div className="w-full" data-testid="payoff-chart">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 text-xs text-[#94A3B8]">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 bg-[#22C55E]" aria-hidden="true" />
            <span>Expiry payoff</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-[#00D4FF]" aria-hidden="true" />
            <span>
              Theoretical (T+{strategy.days_elapsed}
              {strategy.iv_shift_pct !== 0
                ? `, IV ${strategy.iv_shift_pct > 0 ? '+' : ''}${strategy.iv_shift_pct}%`
                : ''}
              )
            </span>
          </span>
        </div>
        <div className="font-mono-num text-[#94A3B8]">
          Breakeven{strategy.breakevens.length === 1 ? '' : 's'}:{' '}
          <span className="text-white">
            {strategy.breakevens.length > 0
              ? strategy.breakevens.map((be) => formatNumber(be, 0)).join(' / ')
              : 'None in range'}
          </span>
        </div>
      </div>

      <div style={{ width: '100%', height }}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 24, right: 20, left: 8, bottom: 8 }}>
            <defs>
              <linearGradient id="expiryAreaDark" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#22C55E" stopOpacity={0.22} />
                <stop offset="95%" stopColor="#22C55E" stopOpacity={0.01} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#1E2D45" vertical={false} />
            <XAxis
              dataKey="spot"
              type="number"
              domain={['dataMin', 'dataMax']}
              tickFormatter={(val: number) => `${Math.round(val)}`}
              tick={{ fontSize: 11, fill: '#94A3B8', fontFamily: 'JetBrains Mono, monospace' }}
              stroke="#283A57"
              minTickGap={36}
            />
            <YAxis
              tickFormatter={(val: number) => {
                const abs = Math.abs(val);
                const sign = val < 0 ? '-' : '';
                if (abs >= 1000) return `${sign}₹${(abs / 1000).toFixed(0)}k`;
                return `${sign}₹${abs}`;
              }}
              tick={{ fontSize: 11, fill: '#94A3B8', fontFamily: 'JetBrains Mono, monospace' }}
              stroke="#283A57"
              width={64}
            />
            <Tooltip content={<CustomTooltip daysElapsed={strategy.days_elapsed} />} />
            <ReferenceLine y={0} stroke="#475569" strokeWidth={1.25} />
            <ReferenceLine
              x={strategy.spot}
              stroke="#94A3B8"
              strokeDasharray="4 4"
              label={{
                value: `Spot ${Math.round(strategy.spot)}`,
                position: 'top',
                fill: '#F8FAFC',
                fontSize: 11,
                fontFamily: 'JetBrains Mono, monospace',
                offset: 6,
              }}
            />
            <Area
              type="monotone"
              dataKey="expiry_pnl"
              name="Expiry P&L"
              stroke="#22C55E"
              strokeWidth={2}
              fill="url(#expiryAreaDark)"
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="theoretical_pnl"
              name="Theoretical P&L"
              stroke="#00D4FF"
              strokeWidth={1.75}
              strokeDasharray="5 4"
              dot={false}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#64748B]">
        <span>Deterministic Python 3.11 Black-Scholes-Merton model estimates</span>
        <span className="font-mono-num">
          Lot size {strategy.lot_size} · Spot baseline {formatInr(strategy.spot, 0)}
        </span>
      </div>
    </div>
  );
}
