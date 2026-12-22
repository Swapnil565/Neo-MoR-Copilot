import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Loader2, Plus, RefreshCw, Trash2 } from 'lucide-react';
import type { EvaluatedStrategy, OptionLegInput, RiskProfile } from '../shared/types.ts';
import { api } from '../lib/api.ts';
import type { AppSettings } from '../lib/settings.ts';
import { formatSignedInr } from '../lib/utils.ts';
import { StrategyDetail } from './StrategyDetail.tsx';
import {
  Button,
  FieldLabel,
  SelectInput,
  Surface,
  TextInput,
} from './ui/primitives.tsx';

function roundToStep(value: number, step: number): number {
  return Math.round(value / step) * step;
}

type PresetKey =
  | 'iron_condor'
  | 'iron_butterfly'
  | 'bull_call_spread'
  | 'bear_put_spread'
  | 'long_strangle'
  | 'short_straddle';

function buildPresetLegs(preset: PresetKey, spot: number, step: number): { name: string; legs: OptionLegInput[] } {
  const atm = roundToStep(spot, step);
  const k = (n: number) => roundToStep(atm + n * step, step);
  switch (preset) {
    case 'iron_butterfly':
      return {
        name: 'Iron Butterfly',
        legs: [
          { id: 'l1', action: 'BUY', option_type: 'PE', strike: k(-4), lots: 1 },
          { id: 'l2', action: 'SELL', option_type: 'PE', strike: k(0), lots: 1 },
          { id: 'l3', action: 'SELL', option_type: 'CE', strike: k(0), lots: 1 },
          { id: 'l4', action: 'BUY', option_type: 'CE', strike: k(4), lots: 1 },
        ],
      };
    case 'bull_call_spread':
      return {
        name: 'Bull Call Spread',
        legs: [
          { id: 'l1', action: 'BUY', option_type: 'CE', strike: k(0), lots: 1 },
          { id: 'l2', action: 'SELL', option_type: 'CE', strike: k(4), lots: 1 },
        ],
      };
    case 'bear_put_spread':
      return {
        name: 'Bear Put Spread',
        legs: [
          { id: 'l1', action: 'BUY', option_type: 'PE', strike: k(0), lots: 1 },
          { id: 'l2', action: 'SELL', option_type: 'PE', strike: k(-4), lots: 1 },
        ],
      };
    case 'long_strangle':
      return {
        name: 'Long Strangle',
        legs: [
          { id: 'l1', action: 'BUY', option_type: 'PE', strike: k(-2), lots: 1 },
          { id: 'l2', action: 'BUY', option_type: 'CE', strike: k(2), lots: 1 },
        ],
      };
    case 'short_straddle':
      return {
        name: 'Short Straddle',
        legs: [
          { id: 'l1', action: 'SELL', option_type: 'PE', strike: k(0), lots: 1 },
          { id: 'l2', action: 'SELL', option_type: 'CE', strike: k(0), lots: 1 },
        ],
      };
    default:
      return {
        name: 'Iron Condor',
        legs: [
          { id: 'l1', action: 'BUY', option_type: 'PE', strike: k(-6), lots: 1 },
          { id: 'l2', action: 'SELL', option_type: 'PE', strike: k(-3), lots: 1 },
          { id: 'l3', action: 'SELL', option_type: 'CE', strike: k(3), lots: 1 },
          { id: 'l4', action: 'BUY', option_type: 'CE', strike: k(6), lots: 1 },
        ],
      };
  }
}

interface StrategyLabViewProps {
  initialSymbol?: string;
  initialStrategy?: EvaluatedStrategy | null;
  onClearPreset?: () => void;
  settings: AppSettings;
  onNotify?: (msg: string) => void;
}

export function StrategyLabView({
  initialSymbol = 'NIFTY',
  initialStrategy,
  onClearPreset,
  settings,
  onNotify,
}: StrategyLabViewProps) {
  const instrumentsQuery = useQuery({
    queryKey: ['instruments'],
    queryFn: api.getInstruments,
    staleTime: 5 * 60_000,
  });

  const [symbol, setSymbol] = useState(initialStrategy?.symbol ?? initialSymbol);
  const [spot, setSpot] = useState(initialStrategy?.spot ?? 24000);
  const [lotSize, setLotSize] = useState(initialStrategy?.lot_size ?? 75);
  const [strikeStep, setStrikeStep] = useState(50);
  const [dte, setDte] = useState(initialStrategy?.dte ?? settings.defaultDte);
  const [daysElapsed, setDaysElapsed] = useState(initialStrategy?.days_elapsed ?? 0);
  const [ivPct, setIvPct] = useState(initialStrategy?.avg_iv_pct ?? 14.5);
  const [ivShiftPct, setIvShiftPct] = useState(initialStrategy?.iv_shift_pct ?? 0);
  const [maxCapital, setMaxCapital] = useState(settings.defaultCapitalInr);
  const [riskProfile, setRiskProfile] = useState<RiskProfile>(settings.defaultRiskProfile);
  const [strategyName, setStrategyName] = useState(initialStrategy?.strategy_name ?? 'Iron Condor');
  const [legs, setLegs] = useState<OptionLegInput[]>(() =>
    initialStrategy
      ? initialStrategy.legs.map((l) => ({
          id: l.id,
          action: l.action,
          option_type: l.option_type,
          strike: l.strike,
          lots: l.lots,
          premium: l.pricing_source === 'supplied_override' ? l.premium : null,
        }))
      : buildPresetLegs('iron_condor', 24000, 50).legs,
  );
  const [lastMarketSource, setLastMarketSource] = useState<string>('Default baseline');

  const evaluateMutation = useMutation({ mutationFn: api.evaluateStrategy });
  const stressMutation = useMutation({ mutationFn: api.stressTest });

  const runPricing = (override?: {
    symbol?: string;
    spot?: number;
    lotSize?: number;
    dte?: number;
    daysElapsed?: number;
    ivPct?: number;
    ivShiftPct?: number;
    strategyName?: string;
    maxCapital?: number;
    riskProfile?: RiskProfile;
    legs?: OptionLegInput[];
  }) => {
    const s = override?.spot ?? spot;
    const ls = override?.lotSize ?? lotSize;
    const d = override?.dte ?? dte;
    const de = Math.min(override?.daysElapsed ?? daysElapsed, d);
    const iv = (override?.ivPct ?? ivPct) / 100;
    const ivShift = (override?.ivShiftPct ?? ivShiftPct) / 100;
    const sym = override?.symbol ?? symbol;
    const legList = override?.legs ?? legs;
    if (!Number.isFinite(s) || s <= 0 || legList.length === 0) return;

    evaluateMutation.mutate({
      symbol: sym,
      spot: s,
      lot_size: ls,
      dte: d,
      days_elapsed: de,
      risk_free_rate: settings.riskFreeRatePct / 100,
      dividend_yield: settings.dividendYieldPct / 100,
      iv,
      iv_shift: ivShift,
      strategy_name: override?.strategyName ?? strategyName,
      max_capital_inr: override?.maxCapital ?? maxCapital,
      risk_profile: override?.riskProfile ?? riskProfile,
      legs: legList,
    });
    stressMutation.mutate({
      symbol: sym,
      spot: s,
      lot_size: ls,
      dte: d,
      iv,
      risk_free_rate: settings.riskFreeRatePct / 100,
      dividend_yield: settings.dividendYieldPct / 100,
      legs: legList,
    });
  };

  useEffect(() => {
    runPricing();
    if (initialStrategy && onClearPreset) onClearPreset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleLoadLiveQuote = async (targetSymbol: string) => {
    try {
      const { snapshot } = await api.getMarketSnapshot(targetSymbol, true);
      const nextSpot = snapshot.spot ?? 24000;
      const preset = buildPresetLegs('iron_condor', nextSpot, snapshot.strike_step);
      setSymbol(snapshot.symbol);
      setSpot(nextSpot);
      setLotSize(snapshot.lot_size);
      setStrikeStep(snapshot.strike_step);
      setIvPct(snapshot.default_iv_used_pct);
      setStrategyName(preset.name);
      setLegs(preset.legs);
      setLastMarketSource(
        snapshot.provenance === 'live_delayed_feed'
          ? snapshot.source
          : 'Reference baseline (live quote unavailable)',
      );
      runPricing({
        symbol: snapshot.symbol,
        spot: nextSpot,
        lotSize: snapshot.lot_size,
        ivPct: snapshot.default_iv_used_pct,
        strategyName: preset.name,
        legs: preset.legs,
      });
      onNotify?.(`Updated quote baseline for ${snapshot.symbol}.`);
    } catch {
      setLastMarketSource('Quote fetch failed — keeping manual parameters');
    }
  };

  const applyPreset = (preset: PresetKey) => {
    const built = buildPresetLegs(preset, spot, strikeStep);
    setStrategyName(built.name);
    setLegs(built.legs);
    runPricing({ strategyName: built.name, legs: built.legs });
  };

  const updateLeg = (idx: number, patch: Partial<OptionLegInput>) => {
    setLegs((prev) => prev.map((leg, i) => (i === idx ? { ...leg, ...patch } : leg)));
  };

  const addLeg = () => {
    if (legs.length >= 8) return;
    setLegs((prev) => [
      ...prev,
      {
        id: `l_${Date.now()}`,
        action: 'BUY',
        option_type: 'CE',
        strike: roundToStep(spot, strikeStep),
        lots: 1,
      },
    ]);
  };

  const removeLeg = (idx: number) => {
    if (legs.length <= 1) return;
    setLegs((prev) => prev.filter((_, i) => i !== idx));
  };

  const evaluated = evaluateMutation.data?.strategy ?? null;
  const stress = stressMutation.data?.data ?? null;

  return (
    <div className="space-y-5">
      {/* Presets & recalculate */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-[#64748B] mr-1">Presets:</span>
          {(
            [
              ['iron_condor', 'Iron Condor'],
              ['iron_butterfly', 'Iron Butterfly'],
              ['bull_call_spread', 'Bull Call Spread'],
              ['bear_put_spread', 'Bear Put Spread'],
              ['long_strangle', 'Long Strangle'],
              ['short_straddle', 'Short Straddle (uncapped)'],
            ] as Array<[PresetKey, string]>
          ).map(([key, label]) => {
            const active = strategyName === label.replace(' (uncapped)', '');
            return (
              <button
                key={key}
                type="button"
                onClick={() => applyPreset(key)}
                className={`rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  active
                    ? 'bg-[#00D4FF]/15 text-[#00D4FF] border-[#00D4FF]/60'
                    : 'bg-[#101827] text-[#CBD5E1] border-[#1E2D45] hover:bg-[#172235] hover:text-white'
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>

        <Button size="sm" onClick={() => runPricing()} disabled={evaluateMutation.isPending}>
          {evaluateMutation.isPending ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Calculating
            </>
          ) : (
            <>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Recalculate
            </>
          )}
        </Button>
      </div>

      {/* Parameters */}
      <Surface className="p-4 sm:p-5 space-y-4">
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
          <div className="col-span-2 sm:col-span-2">
            <FieldLabel htmlFor="lab-symbol">Instrument</FieldLabel>
            <div className="flex gap-2">
              <SelectInput
                id="lab-symbol"
                value={symbol}
                onChange={(e) => {
                  const sym = e.target.value;
                  const cfg = instrumentsQuery.data?.instruments.find((i) => i.symbol === sym);
                  if (cfg) {
                    setSymbol(cfg.symbol);
                    setSpot(cfg.fallback_reference_spot);
                    setLotSize(cfg.lot_size);
                    setStrikeStep(cfg.strike_step);
                    setIvPct(cfg.default_iv_pct);
                    const built = buildPresetLegs('iron_condor', cfg.fallback_reference_spot, cfg.strike_step);
                    setStrategyName(built.name);
                    setLegs(built.legs);
                    runPricing({
                      symbol: cfg.symbol,
                      spot: cfg.fallback_reference_spot,
                      lotSize: cfg.lot_size,
                      ivPct: cfg.default_iv_pct,
                      strategyName: built.name,
                      legs: built.legs,
                    });
                  }
                }}
              >
                {(instrumentsQuery.data?.instruments ?? [
                  { symbol: 'NIFTY', name: 'NIFTY 50 Index' },
                  { symbol: 'BANKNIFTY', name: 'NIFTY Bank Index' },
                  { symbol: 'FINNIFTY', name: 'NIFTY Financial Services' },
                  { symbol: 'RELIANCE', name: 'Reliance Industries' },
                  { symbol: 'HDFCBANK', name: 'HDFC Bank' },
                  { symbol: 'INFY', name: 'Infosys' },
                  { symbol: 'TCS', name: 'TCS' },
                ]).map((inst) => (
                  <option key={inst.symbol} value={inst.symbol}>
                    {inst.symbol}
                  </option>
                ))}
              </SelectInput>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-9"
                onClick={() => handleLoadLiveQuote(symbol)}
              >
                Fetch quote
              </Button>
            </div>
          </div>
          <div>
            <FieldLabel htmlFor="lab-spot">Spot</FieldLabel>
            <TextInput id="lab-spot" type="number" className="font-mono-num" value={spot} onChange={(e) => setSpot(Number(e.target.value))} />
          </div>
          <div>
            <FieldLabel htmlFor="lab-dte">DTE (days)</FieldLabel>
            <TextInput id="lab-dte" type="number" min={0} max={365} className="font-mono-num" value={dte} onChange={(e) => setDte(Number(e.target.value))} />
          </div>
          <div>
            <FieldLabel htmlFor="lab-iv">Base IV %</FieldLabel>
            <TextInput id="lab-iv" type="number" step="0.5" min={1} max={200} className="font-mono-num" value={ivPct} onChange={(e) => setIvPct(Number(e.target.value))} />
          </div>
          <div>
            <FieldLabel htmlFor="lab-elapsed">Days elapsed</FieldLabel>
            <TextInput id="lab-elapsed" type="number" min={0} max={dte} className="font-mono-num" value={daysElapsed} onChange={(e) => setDaysElapsed(Number(e.target.value))} />
          </div>
          <div>
            <FieldLabel htmlFor="lab-iv-shift">IV shift %</FieldLabel>
            <TextInput id="lab-iv-shift" type="number" step="0.5" min={-50} max={50} className="font-mono-num" value={ivShiftPct} onChange={(e) => setIvShiftPct(Number(e.target.value))} />
          </div>
          <div>
            <FieldLabel htmlFor="lab-cap">Capital cap (₹)</FieldLabel>
            <TextInput id="lab-cap" type="number" step={5000} min={5000} className="font-mono-num" value={maxCapital} onChange={(e) => setMaxCapital(Number(e.target.value))} />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[#1E2D45] text-xs text-[#94A3B8]">
          <span>
            Quote source: {lastMarketSource} · Lot size: {lotSize} · Step: {strikeStep}
          </span>
          <div className="flex items-center gap-2">
            <label htmlFor="lab-risk" className="text-[#94A3B8]">
              Guardrail profile:
            </label>
            <SelectInput
              id="lab-risk"
              value={riskProfile}
              onChange={(e) => setRiskProfile(e.target.value as RiskProfile)}
              className="h-8 w-auto text-xs"
            >
              <option value="defined_risk">Defined risk only</option>
              <option value="undefined_allowed">Allow undefined risk</option>
            </SelectInput>
          </div>
        </div>
      </Surface>

      {/* Leg Editor */}
      <Surface className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1E2D45] flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">Leg builder ({legs.length}/8)</h2>
          <Button variant="outline" size="sm" onClick={addLeg} disabled={legs.length >= 8}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Add leg
          </Button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="border-b border-[#1E2D45] bg-[#172235] text-xs font-medium text-[#94A3B8]">
                <th className="py-2 px-4 text-left">Action</th>
                <th className="py-2 px-3 text-left">Type</th>
                <th className="py-2 px-3 text-left">Strike</th>
                <th className="py-2 px-3 text-left">Lots</th>
                <th className="py-2 px-3 text-left">Premium override</th>
                <th className="py-2 px-4 text-right">Remove</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1E2D45]">
              {legs.map((leg, idx) => (
                <tr key={leg.id ?? idx} className="hover:bg-[#172235]/40">
                  <td className="py-2 px-4">
                    <SelectInput
                      aria-label={`Leg ${idx + 1} action`}
                      value={leg.action}
                      onChange={(e) => updateLeg(idx, { action: e.target.value as 'BUY' | 'SELL' })}
                      className="h-8 w-24 text-xs"
                    >
                      <option value="BUY">BUY</option>
                      <option value="SELL">SELL</option>
                    </SelectInput>
                  </td>
                  <td className="py-2 px-3">
                    <SelectInput
                      aria-label={`Leg ${idx + 1} option type`}
                      value={leg.option_type}
                      onChange={(e) => updateLeg(idx, { option_type: e.target.value as 'CE' | 'PE' })}
                      className="h-8 w-24 text-xs"
                    >
                      <option value="CE">CE (Call)</option>
                      <option value="PE">PE (Put)</option>
                    </SelectInput>
                  </td>
                  <td className="py-2 px-3">
                    <TextInput
                      aria-label={`Leg ${idx + 1} strike`}
                      type="number"
                      step={strikeStep}
                      value={leg.strike}
                      onChange={(e) => updateLeg(idx, { strike: Number(e.target.value) })}
                      className="h-8 w-28 font-mono-num text-xs"
                    />
                  </td>
                  <td className="py-2 px-3">
                    <TextInput
                      aria-label={`Leg ${idx + 1} lots`}
                      type="number"
                      min={1}
                      max={500}
                      value={leg.lots}
                      onChange={(e) => updateLeg(idx, { lots: Number(e.target.value) })}
                      className="h-8 w-20 font-mono-num text-xs"
                    />
                  </td>
                  <td className="py-2 px-3">
                    <TextInput
                      aria-label={`Leg ${idx + 1} premium override`}
                      type="number"
                      step="0.05"
                      min={0}
                      placeholder="Model BS"
                      value={leg.premium ?? ''}
                      onChange={(e) =>
                        updateLeg(idx, {
                          premium: e.target.value === '' ? null : Number(e.target.value),
                        })
                      }
                      className="h-8 w-28 font-mono-num text-xs"
                    />
                  </td>
                  <td className="py-2 px-4 text-right">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove leg ${idx + 1}`}
                      onClick={() => removeLeg(idx)}
                      disabled={legs.length <= 1}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Surface>

      {evaluateMutation.isError && (
        <Surface className="p-4 border-[#EF4444]/40 bg-[#EF4444]/10 text-sm text-[#FCA5A5]">
          {evaluateMutation.error instanceof Error
            ? evaluateMutation.error.message
            : 'Evaluation error.'}
        </Surface>
      )}

      {evaluated && <StrategyDetail strategy={evaluated} showGuardrails onNotify={onNotify} />}

      {/* Spot x IV Stress Test Heatmap */}
      {stress && (
        <Surface className="overflow-hidden">
          <div className="px-4 py-3 border-b border-[#1E2D45]">
            <h3 className="text-sm font-semibold text-white">Spot × IV stress matrix</h3>
            <p className="text-xs text-[#94A3B8]">
              Parallel spot and implied volatility Black-Scholes-Merton P&amp;L revaluation.
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse font-mono-num">
              <thead>
                <tr className="bg-[#172235] border-b border-[#1E2D45] text-[#94A3B8]">
                  <th className="py-2 px-3 text-left font-sans font-medium">IV shift \ Spot</th>
                  {stress.spot_shocks_pct.map((s) => (
                    <th key={s} className="py-2 px-3 text-right font-medium">
                      {s > 0 ? `+${s}%` : `${s}%`}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2D45]">
                {stress.matrix.map((row) => (
                  <tr key={row.iv_shift_pct}>
                    <td className="py-2 px-3 font-medium text-white bg-[#172235]">
                      {row.iv_shift_pct > 0 ? `+${row.iv_shift_pct}%` : `${row.iv_shift_pct}%`}
                    </td>
                    {row.cells.map((cell) => {
                      const isPos = cell.pnl_inr > 0;
                      const isNeg = cell.pnl_inr < 0;
                      const style = isPos
                        ? 'bg-[#22C55E]/12 text-[#4ADE80]'
                        : isNeg
                          ? 'bg-[#EF4444]/10 text-[#F87171]'
                          : 'bg-[#101827] text-[#94A3B8]';
                      return (
                        <td
                          key={cell.spot_shock_pct}
                          className={`py-2 px-3 text-right border-l border-[#1E2D45] ${style}`}
                        >
                          {formatSignedInr(cell.pnl_inr)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Surface>
      )}
    </div>
  );
}
