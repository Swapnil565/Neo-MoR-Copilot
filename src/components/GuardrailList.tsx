import { AlertTriangle, CheckCircle2, ShieldAlert } from 'lucide-react';
import type { GuardrailReport, GuardrailStatus } from '../shared/types.ts';

function StatusIndicator({ status }: { status: GuardrailStatus }) {
  if (status === 'PASS') {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#22C55E] whitespace-nowrap shrink-0">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        Pass
      </span>
    );
  }
  if (status === 'WARN') {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#F59E0B] whitespace-nowrap shrink-0">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        Warn
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#EF4444] whitespace-nowrap shrink-0">
      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
      Block
    </span>
  );
}

const LAYER_LABELS: Record<string, string> = {
  input: 'Layer 1 · Input Validation',
  business: 'Layer 2 · Business Validation',
  risk: 'Layer 3 · Risk Validation',
  llm_output: 'Layer 4 · LLM Output',
  execution: 'Layer 5 · Execution Safety',
  prompt_injection: 'Layer 6 · Prompt Injection',
  // Legacy labels for previously persisted SQLite runs
  market_data: 'Layer 2 · Data Provenance',
  compliance: 'Layer 4 · Compliance',
};

export function GuardrailList({ report }: { report: GuardrailReport }) {
  return (
    <div data-testid="guardrail-report">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#1E2D45]">
        <div className="flex items-center gap-3">
          <h3 className="text-sm font-semibold text-white">Risk &amp; compliance checks</h3>
          <StatusIndicator status={report.overall_status} />
        </div>
        <div className="text-xs font-mono-num text-[#94A3B8]">
          {report.passed} passed · {report.warned} warnings · {report.blocked} blocked
        </div>
      </div>

      <div className="divide-y divide-[#1E2D45]/70">
        {report.checks.map((check) => (
          <div key={check.id} className="py-3 flex flex-col sm:flex-row sm:items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="text-sm font-medium text-[#F8FAFC]">{check.name}</span>
                <span className="text-xs text-[#64748B]">
                  {LAYER_LABELS[check.layer] ?? check.layer}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-[#94A3B8] leading-relaxed">{check.detail}</p>
              {check.remediation && (
                <p className="mt-1 text-xs text-[#00D4FF]">Action: {check.remediation}</p>
              )}
            </div>
            <div className="sm:pt-0.5 shrink-0">
              <StatusIndicator status={check.status} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
