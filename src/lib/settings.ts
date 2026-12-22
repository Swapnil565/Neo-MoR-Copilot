import type { RiskProfile } from '../shared/types.ts';

export interface AppSettings {
  defaultSymbol: string;
  defaultDte: number;
  defaultCapitalInr: number;
  defaultRiskProfile: RiskProfile;
  riskFreeRatePct: number;
  dividendYieldPct: number;
}

export const DEFAULT_SETTINGS: AppSettings = {
  defaultSymbol: 'NIFTY',
  defaultDte: 7,
  defaultCapitalInr: 50000,
  defaultRiskProfile: 'defined_risk',
  riskFreeRatePct: 6.5,
  dividendYieldPct: 1.2,
};

const STORAGE_KEY = 'mor_copilot_settings_v1';

export function loadSettings(): AppSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<AppSettings>;
    return {
      defaultSymbol: typeof parsed.defaultSymbol === 'string' ? parsed.defaultSymbol : DEFAULT_SETTINGS.defaultSymbol,
      defaultDte: Number.isFinite(parsed.defaultDte) && (parsed.defaultDte ?? 0) > 0 ? Number(parsed.defaultDte) : DEFAULT_SETTINGS.defaultDte,
      defaultCapitalInr: Number.isFinite(parsed.defaultCapitalInr) && (parsed.defaultCapitalInr ?? 0) >= 5000 ? Number(parsed.defaultCapitalInr) : DEFAULT_SETTINGS.defaultCapitalInr,
      defaultRiskProfile:
        parsed.defaultRiskProfile === 'undefined_allowed' ||
        parsed.defaultRiskProfile === 'balanced' ||
        parsed.defaultRiskProfile === 'income' ||
        parsed.defaultRiskProfile === 'defined_risk'
          ? parsed.defaultRiskProfile
          : DEFAULT_SETTINGS.defaultRiskProfile,
      riskFreeRatePct: Number.isFinite(parsed.riskFreeRatePct) ? Number(parsed.riskFreeRatePct) : DEFAULT_SETTINGS.riskFreeRatePct,
      dividendYieldPct: Number.isFinite(parsed.dividendYieldPct) ? Number(parsed.dividendYieldPct) : DEFAULT_SETTINGS.dividendYieldPct,
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export function saveSettings(settings: AppSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // ignore storage quota errors
  }
}
