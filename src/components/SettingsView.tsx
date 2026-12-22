import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, RotateCcw, Trash2 } from 'lucide-react';
import type { RiskProfile } from '../shared/types.ts';
import { api } from '../lib/api.ts';
import {
  DEFAULT_SETTINGS,
  saveSettings,
  type AppSettings,
} from '../lib/settings.ts';
import { Button, FieldLabel, SelectInput, Surface, TextInput } from './ui/primitives.tsx';

interface SettingsViewProps {
  settings: AppSettings;
  onUpdateSettings: (next: AppSettings) => void;
  onNotify: (msg: string) => void;
}

export function SettingsView({
  settings,
  onUpdateSettings,
  onNotify,
}: SettingsViewProps) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<AppSettings>(settings);

  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: api.getHealth,
  });

  const clearCacheMutation = useMutation({
    mutationFn: api.clearCache,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['health'] });
      queryClient.invalidateQueries({ queryKey: ['markets'] });
      queryClient.invalidateQueries({ queryKey: ['architecture'] });
      onNotify('In-memory market quote cache cleared.');
    },
  });

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    saveSettings(draft);
    onUpdateSettings(draft);
    onNotify('Terminal preferences saved locally.');
  };

  const handleReset = () => {
    setDraft(DEFAULT_SETTINGS);
    saveSettings(DEFAULT_SETTINGS);
    onUpdateSettings(DEFAULT_SETTINGS);
    onNotify('Terminal preferences reset to defaults.');
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl sm:text-2xl font-semibold text-white">Settings</h1>
        <p className="mt-1 text-sm text-[#94A3B8]">
          Configure default pricing parameters, risk guardrails, and inspect server runtime status.
        </p>
      </div>

      <form onSubmit={handleSave}>
        <Surface className="p-5 sm:p-6 space-y-5">
          <div className="border-b border-[#1E2D45] pb-3">
            <h2 className="text-sm font-semibold text-white">Strategy defaults &amp; pricing assumptions</h2>
            <p className="text-xs text-[#94A3B8] mt-0.5">
              Applied as initial defaults in Strategy Explorer and Strategy Lab.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <FieldLabel htmlFor="set-symbol">Default underlying</FieldLabel>
              <SelectInput
                id="set-symbol"
                value={draft.defaultSymbol}
                onChange={(e) => setDraft({ ...draft, defaultSymbol: e.target.value })}
              >
                {['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'RELIANCE', 'HDFCBANK', 'INFY', 'TCS'].map((sym) => (
                  <option key={sym} value={sym}>
                    {sym}
                  </option>
                ))}
              </SelectInput>
            </div>

            <div>
              <FieldLabel htmlFor="set-dte">Default DTE (days)</FieldLabel>
              <TextInput
                id="set-dte"
                type="number"
                min={1}
                max={180}
                className="font-mono-num"
                value={draft.defaultDte}
                onChange={(e) => setDraft({ ...draft, defaultDte: Number(e.target.value) })}
              />
            </div>

            <div>
              <FieldLabel htmlFor="set-cap">Default capital cap (INR)</FieldLabel>
              <TextInput
                id="set-cap"
                type="number"
                min={5000}
                step={5000}
                className="font-mono-num"
                value={draft.defaultCapitalInr}
                onChange={(e) => setDraft({ ...draft, defaultCapitalInr: Number(e.target.value) })}
              />
            </div>

            <div>
              <FieldLabel htmlFor="set-risk">Default risk mandate</FieldLabel>
              <SelectInput
                id="set-risk"
                value={draft.defaultRiskProfile}
                onChange={(e) =>
                  setDraft({ ...draft, defaultRiskProfile: e.target.value as RiskProfile })
                }
              >
                <option value="defined_risk">Defined risk only</option>
                <option value="balanced">Balanced defined risk</option>
                <option value="undefined_allowed">Allow undefined risk</option>
              </SelectInput>
            </div>

            <div>
              <FieldLabel htmlFor="set-rfr">Risk-free rate (%)</FieldLabel>
              <TextInput
                id="set-rfr"
                type="number"
                step="0.1"
                min={0}
                max={25}
                className="font-mono-num"
                value={draft.riskFreeRatePct}
                onChange={(e) => setDraft({ ...draft, riskFreeRatePct: Number(e.target.value) })}
              />
            </div>

            <div>
              <FieldLabel htmlFor="set-div">Dividend yield (%)</FieldLabel>
              <TextInput
                id="set-div"
                type="number"
                step="0.1"
                min={0}
                max={15}
                className="font-mono-num"
                value={draft.dividendYieldPct}
                onChange={(e) => setDraft({ ...draft, dividendYieldPct: Number(e.target.value) })}
              />
            </div>
          </div>

          <div className="pt-4 border-t border-[#1E2D45] flex flex-wrap items-center justify-between gap-3">
            <Button type="button" variant="outline" size="sm" onClick={handleReset}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Reset defaults
            </Button>
            <Button type="submit" size="sm">
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              Save preferences
            </Button>
          </div>
        </Surface>
      </form>

      {/* Runtime & Cache Controls (Read-only, zero API key input) */}
      <Surface className="p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1E2D45] pb-3">
          <div>
            <h2 className="text-sm font-semibold text-white">Backend runtime &amp; cache</h2>
            <p className="text-xs text-[#94A3B8] mt-0.5">
              Server-side credentials and models are managed externally by the runtime environment.
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => clearCacheMutation.mutate()}
            disabled={clearCacheMutation.isPending}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            Clear quote cache
          </Button>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-px bg-[#1E2D45] rounded-md overflow-hidden border border-[#1E2D45]">
          <div className="bg-[#172235] p-3.5">
            <div className="text-[11px] text-[#94A3B8]">API status</div>
            <div
              className={`mt-1 text-sm font-semibold ${
                healthQuery.data?.ok ? 'text-[#22C55E]' : 'text-[#EF4444]'
              }`}
            >
              {healthQuery.isLoading ? 'Checking' : healthQuery.data?.ok ? 'Connected' : 'Offline'}
            </div>
          </div>
          <div className="bg-[#172235] p-3.5">
            <div className="text-[11px] text-[#94A3B8]">AI orchestration</div>
            <div className="mt-1 text-sm font-semibold text-white">
              {healthQuery.data?.gemini_configured ? 'Ready' : 'Not configured'}
            </div>
          </div>
          <div className="bg-[#172235] p-3.5">
            <div className="text-[11px] text-[#94A3B8]">SQLite records</div>
            <div className="mt-1 text-sm font-semibold font-mono-num text-white">
              {(healthQuery.data?.persisted_runs ?? 0)} runs · {(healthQuery.data?.saved_strategies ?? 0)} saved
            </div>
          </div>
          <div className="bg-[#172235] p-3.5">
            <div className="text-[11px] text-[#94A3B8]">Cache entries</div>
            <div className="mt-1 text-sm font-semibold font-mono-num text-white">
              {healthQuery.data?.cache.entries ?? 0} ({(healthQuery.data?.cache.hit_rate_pct ?? 0).toFixed(1)}% hit)
            </div>
          </div>
        </div>
      </Surface>

      <Surface className="p-5 text-xs text-[#94A3B8] leading-relaxed">
        Independent prototype notice: MoR Copilot is a read-only research and educational prototype inspired by options strategy workflows. It is not an official Neo Group or MoR product, does not provide SEBI-registered investment advice, and never executes live brokerage orders.
      </Surface>
    </div>
  );
}
