import { useState } from 'react';
import { ArrowRight, ChevronDown, ChevronRight } from 'lucide-react';
import type { TraceStep } from '../shared/types.ts';

const STATUS_STYLES: Record<TraceStep['status'], { label: string; className: string; barClass: string }> = {
  ok: { label: 'OK', className: 'text-[#22C55E]', barClass: 'bg-[#22C55E]' },
  warn: { label: 'WARN', className: 'text-[#F59E0B]', barClass: 'bg-[#F59E0B]' },
  blocked: { label: 'BLOCKED', className: 'text-[#EF4444]', barClass: 'bg-[#EF4444]' },
  error: { label: 'ERROR', className: 'text-[#EF4444]', barClass: 'bg-[#EF4444]' },
};

const STAGE_LABELS: Record<TraceStep['stage'], string> = {
  request: 'Request',
  intent: 'Intent',
  validation: 'Validation',
  clarification: 'Clarification',
  market_data: 'Market data',
  llm_tool_call: 'Tool selection',
  python_calc: 'Python calc',
  guardrail: 'Guardrail',
  synthesis: 'Final response',
};

export function TraceViewer({ steps }: { steps: TraceStep[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  if (!steps || steps.length === 0) {
    return (
      <div className="py-6 text-sm text-[#94A3B8]">No trace steps recorded for this run.</div>
    );
  }

  const totalDuration = Math.max(1, steps.reduce((sum, s) => sum + Math.max(0, s.duration_ms), 0));

  return (
    <div className="space-y-4" data-testid="trace-viewer">
      {/* Execution Trace Timeline Strip (actual measured timings) */}
      <div
        className="rounded-md border border-[#1E2D45] bg-[#0B1220] p-3"
        data-testid="trace-timeline"
      >
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          {steps.map((step, idx) => {
            const st = STATUS_STYLES[step.status];
            return (
              <div key={step.id} className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    (step.payload !== undefined || step.output !== undefined) &&
                    setExpandedId(expandedId === step.id ? null : step.id)
                  }
                  className="inline-flex items-center gap-1.5 rounded border border-[#24344E] bg-[#101827] px-2 py-1 hover:border-[#00D4FF]/60 transition-colors"
                >
                  <span className={`h-1.5 w-1.5 rounded-full ${st.barClass}`} aria-hidden="true" />
                  <span className="font-medium text-[#E2E8F0] uppercase tracking-wide">
                    {STAGE_LABELS[step.stage] ?? step.stage}
                  </span>
                  <span className="font-mono-num text-[#64748B]">{step.duration_ms}ms</span>
                </button>
                {idx < steps.length - 1 && (
                  <ArrowRight className="h-3 w-3 text-[#475569] shrink-0" aria-hidden="true" />
                )}
              </div>
            );
          })}
        </div>

        {/* Proportional latency bar */}
        <div className="mt-2.5 flex h-1.5 w-full overflow-hidden rounded-full bg-[#172235]">
          {steps.map((step) => {
            const widthPct = Math.max(2, (Math.max(0, step.duration_ms) / totalDuration) * 100);
            const st = STATUS_STYLES[step.status];
            return (
              <div
                key={`bar-${step.id}`}
                title={`${step.title}: ${step.duration_ms}ms`}
                className={`${st.barClass} opacity-85 border-r border-[#0B1220] last:border-r-0`}
                style={{ width: `${widthPct}%` }}
              />
            );
          })}
        </div>
      </div>

      {/* Detailed Step List */}
      <div className="divide-y divide-[#1E2D45]">
        {steps.map((step) => {
          const isOpen = expandedId === step.id;
          const hasDetails = step.payload !== undefined || step.output !== undefined;
          const statusInfo = STATUS_STYLES[step.status];

          return (
            <div key={step.id} className="py-2.5">
              <button
                type="button"
                onClick={() => hasDetails && setExpandedId(isOpen ? null : step.id)}
                aria-expanded={hasDetails ? isOpen : undefined}
                className="w-full text-left flex items-start justify-between gap-3 rounded-md py-1.5 px-2 -mx-2 hover:bg-[#172235] transition-colors disabled:cursor-default"
                disabled={!hasDetails}
              >
                <div className="flex items-start gap-2 min-w-0">
                  <span className="mt-0.5 text-[#64748B] shrink-0">
                    {hasDetails ? (
                      isOpen ? (
                        <ChevronDown className="h-4 w-4 text-[#00D4FF]" aria-hidden="true" />
                      ) : (
                        <ChevronRight className="h-4 w-4" aria-hidden="true" />
                      )
                    ) : (
                      <span className="inline-block w-4" />
                    )}
                  </span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <span className="text-sm font-medium text-white">{step.title}</span>
                      <span className="text-xs text-[#64748B]">
                        {STAGE_LABELS[step.stage] ?? step.stage}
                      </span>
                    </div>
                    <p className="text-xs text-[#94A3B8] mt-0.5">{step.summary}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3 shrink-0 font-mono-num text-xs">
                  <span className={statusInfo.className}>{statusInfo.label}</span>
                  <span className="text-[#94A3B8] w-14 text-right">{step.duration_ms}ms</span>
                </div>
              </button>

              {isOpen && hasDetails && (
                <div className="mt-2 ml-6 space-y-2 rounded-md border border-[#24344E] bg-[#0B1220] p-3 text-xs">
                  {step.payload !== undefined && (
                    <div>
                      <div className="font-medium text-[#94A3B8] mb-1">Input payload</div>
                      <pre className="font-mono-num text-[11px] text-[#E2E8F0] overflow-x-auto max-h-48 whitespace-pre-wrap break-words">
                        {JSON.stringify(step.payload, null, 2)}
                      </pre>
                    </div>
                  )}
                  {step.output !== undefined && (
                    <div>
                      <div className="font-medium text-[#94A3B8] mb-1">Output</div>
                      <pre className="font-mono-num text-[11px] text-[#E2E8F0] overflow-x-auto max-h-48 whitespace-pre-wrap break-words">
                        {JSON.stringify(step.output, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
