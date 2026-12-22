import { useMutation, useQuery } from '@tanstack/react-query';
import { CheckCircle2, FlaskConical, Loader2, Play, XCircle } from 'lucide-react';
import { api } from '../lib/api.ts';
import type { CoverageSummary } from '../shared/types.ts';
import { Button, Surface } from './ui/primitives.tsx';

function CoverageBar({ coverage }: { coverage?: CoverageSummary | null }) {
  if (!coverage || coverage.line_coverage_pct === null) {
    return <p className="text-[11px] text-[#64748B]">Coverage summary unavailable for this run.</p>;
  }
  const pct = Math.min(100, Math.max(0, coverage.line_coverage_pct));
  const ok = coverage.meets_target;
  return (
    <div className="space-y-1 pt-1">
      <div className="flex items-center justify-between text-[11px] font-mono-num">
        <span className="text-[#94A3B8]">
          Line coverage (target &ge; {coverage.target_pct}%)
        </span>
        <span className={ok ? 'text-[#22C55E] font-semibold' : 'text-[#F59E0B] font-semibold'}>
          {pct.toFixed(1)}%
          {coverage.covered_lines !== null && coverage.total_lines !== null
            ? ` (${coverage.covered_lines}/${coverage.total_lines})`
            : ''}
        </span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-[#172235] overflow-hidden">
        <div
          className={`h-full transition-all ${ok ? 'bg-[#22C55E]' : 'bg-[#F59E0B]'}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function ArchitectureView({ onNotify }: { onNotify?: (msg: string) => void }) {
  const archQuery = useQuery({
    queryKey: ['architecture'],
    queryFn: api.getArchitecture,
  });

  const testMutation = useMutation({
    mutationFn: api.runTests,
    onSuccess: (res) => {
      const ok = res.python.passed && res.typescript.passed;
      onNotify?.(
        ok
          ? 'All Python options engine & FastAPI pytest suites passed.'
          : 'One or more verification suites reported failures.',
      );
    },
  });

  const evalMutation = useMutation({
    mutationFn: api.runEvaluations,
    onSuccess: (res) => {
      onNotify?.(
        `AI evaluation complete: ${res.passed}/${res.total_cases} passed (${res.pass_rate_pct.toFixed(1)}%).`,
      );
    },
  });

  const info = archQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-white">Evaluation &amp; testing</h1>
          <p className="mt-1 text-sm text-[#94A3B8] max-w-2xl">
            Live verification suites with real line coverage, a 22-case offline AI evaluation matrix, and the ten-layer modular architecture reference.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Button
            variant="secondary"
            onClick={() => evalMutation.mutate()}
            disabled={evalMutation.isPending}
          >
            {evalMutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                Evaluating
              </>
            ) : (
              <>
                <FlaskConical className="h-4 w-4" aria-hidden="true" />
                Run AI evaluation
              </>
            )}
          </Button>
          <Button onClick={() => testMutation.mutate()} disabled={testMutation.isPending}>
            {testMutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                Running suite
              </>
            ) : (
              <>
                <Play className="h-4 w-4" aria-hidden="true" />
                Run verification suite
              </>
            )}
          </Button>
        </div>
      </div>

      {info && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-px bg-[#1E2D45] rounded-lg overflow-hidden border border-[#1E2D45]">
          <div className="bg-[#101827] p-4">
            <div className="text-xs text-[#94A3B8]">Active runtime</div>
            <div className="mt-1 text-sm font-medium text-white">
              {info.runtime_profile}
            </div>
          </div>
          <div className="bg-[#101827] p-4">
            <div className="text-xs text-[#94A3B8]">Persisted runs (SQLite)</div>
            <div className="mt-1 text-sm font-semibold font-mono-num text-white">
              {info.persisted_runs}
            </div>
          </div>
          <div className="bg-[#101827] p-4">
            <div className="text-xs text-[#94A3B8]">In-memory cache hit rate</div>
            <div className="mt-1 text-sm font-semibold font-mono-num text-[#00D4FF]">
              {info.cache.hit_rate_pct.toFixed(1)}% ({info.cache.entries} keys)
            </div>
          </div>
          <div className="bg-[#101827] p-4">
            <div className="text-xs text-[#94A3B8]">Backend architecture</div>
            <div className="mt-1 text-sm font-medium text-white">
              {info.parity_blueprint}
            </div>
          </div>
        </div>
      )}

      {evalMutation.data && (
        <Surface className="overflow-hidden" data-testid="eval-results">
          <div className="px-4 py-3 border-b border-[#1E2D45] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              {evalMutation.data.failed === 0 ? (
                <CheckCircle2 className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
              ) : (
                <XCircle className="h-4 w-4 text-[#EF4444]" aria-hidden="true" />
              )}
              AI Evaluation Matrix ({evalMutation.data.passed}/{evalMutation.data.total_cases})
            </div>
            <div className="text-xs font-mono-num text-[#94A3B8]">
              <span className={evalMutation.data.failed === 0 ? 'text-[#22C55E] font-semibold' : 'text-[#EF4444] font-semibold'}>
                {evalMutation.data.pass_rate_pct.toFixed(1)}%
              </span>
              {' · '}
              {evalMutation.data.total_duration_ms}ms
            </div>
          </div>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-[#1E2D45] bg-[#172235] font-medium text-[#94A3B8] sticky top-0">
                  <th className="py-2 px-3 text-left">ID</th>
                  <th className="py-2 px-3 text-left">Category</th>
                  <th className="py-2 px-3 text-left">Prompt / Scenario</th>
                  <th className="py-2 px-3 text-left">Observed behavior</th>
                  <th className="py-2 px-3 text-right">Time</th>
                  <th className="py-2 px-3 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2D45]">
                {evalMutation.data.cases.map((c) => (
                  <tr key={c.id} className="align-top hover:bg-[#172235]/40">
                    <td className="py-2 px-3 font-mono-num text-[#00D4FF] whitespace-nowrap">{c.id}</td>
                    <td className="py-2 px-3 text-[#94A3B8] whitespace-nowrap">{c.category.replace('_', ' ')}</td>
                    <td className="py-2 px-3 text-[#E2E8F0] min-w-[200px]">
                      <div>{c.prompt}</div>
                      <div className="mt-0.5 text-[11px] text-[#64748B]">Criteria: {c.pass_criteria}</div>
                    </td>
                    <td className="py-2 px-3 text-[#94A3B8] min-w-[200px]">
                      <div>{c.actual_behavior}</div>
                      {c.error && <div className="text-[#F87171] mt-0.5">{c.error}</div>}
                    </td>
                    <td className="py-2 px-3 text-right font-mono-num text-[#64748B] whitespace-nowrap">{c.duration_ms}ms</td>
                    <td className={`py-2 px-3 text-right font-mono-num font-semibold whitespace-nowrap ${c.passed ? 'text-[#22C55E]' : 'text-[#EF4444]'}`}>
                      {c.status_code}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Surface>
      )}

      {testMutation.data && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4" data-testid="test-results">
          <Surface className="p-4 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-white">
                {testMutation.data.python.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
                ) : (
                  <XCircle className="h-4 w-4 text-[#EF4444]" aria-hidden="true" />
                )}
                Python options engine
              </div>
              <span className="text-xs font-mono-num text-[#94A3B8]">
                {testMutation.data.python.duration_ms}ms
              </span>
            </div>
            <p className="text-xs text-[#94A3B8]">{testMutation.data.python.summary}</p>
            <CoverageBar coverage={testMutation.data.python.coverage} />
            <pre className="rounded-md border border-[#24344E] bg-[#0B1220] p-3 text-[11px] font-mono-num text-[#E2E8F0] overflow-x-auto max-h-56 whitespace-pre-wrap break-words">
              {testMutation.data.python.output}
            </pre>
          </Surface>

          <Surface className="p-4 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-white">
                {testMutation.data.typescript.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
                ) : (
                  <XCircle className="h-4 w-4 text-[#EF4444]" aria-hidden="true" />
                )}
                FastAPI backend, guardrails &amp; evals (pytest)
              </div>
              <span className="text-xs font-mono-num text-[#94A3B8]">
                {testMutation.data.typescript.duration_ms}ms
              </span>
            </div>
            <p className="text-xs text-[#94A3B8]">{testMutation.data.typescript.summary}</p>
            <CoverageBar coverage={testMutation.data.typescript.coverage} />
            <pre className="rounded-md border border-[#24344E] bg-[#0B1220] p-3 text-[11px] font-mono-num text-[#E2E8F0] overflow-x-auto max-h-56 whitespace-pre-wrap break-words">
              {testMutation.data.typescript.output}
            </pre>
          </Surface>
        </div>
      )}

      <Surface className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1E2D45]">
          <h2 className="text-sm font-semibold text-white">Ten-layer modular blueprint</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="border-b border-[#1E2D45] bg-[#172235] text-xs font-medium text-[#94A3B8]">
                <th className="py-2.5 px-4 text-left w-10">#</th>
                <th className="py-2.5 px-3 text-left">Layer</th>
                <th className="py-2.5 px-3 text-left">Live runtime module</th>
                <th className="py-2.5 px-3 text-left">Implementation / interface</th>
                <th className="py-2.5 px-4 text-left">Responsibility</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1E2D45]">
              {(info?.layers ?? []).map((layer) => (
                <tr key={layer.index} className="align-top hover:bg-[#172235]/40">
                  <td className="py-2.5 px-4 font-mono-num text-xs text-[#00D4FF]">
                    {String(layer.index).padStart(2, '0')}
                  </td>
                  <td className="py-2.5 px-3 font-medium text-white whitespace-nowrap">
                    {layer.name}
                  </td>
                  <td className="py-2.5 px-3 font-mono-num text-xs text-[#CBD5E1]">
                    {layer.live_module}
                  </td>
                  <td className="py-2.5 px-3 font-mono-num text-xs text-[#94A3B8]">
                    {layer.fastapi_module}
                  </td>
                  <td className="py-2.5 px-4 text-xs text-[#94A3B8] leading-relaxed">
                    {layer.responsibility}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Surface>

      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-white">Architectural decision records</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {(info?.adrs ?? []).map((adr) => (
            <Surface key={adr.id} className="p-4 space-y-1.5">
              <div className="text-xs font-mono-num text-[#00D4FF]">{adr.id}</div>
              <h3 className="text-sm font-semibold text-white">{adr.title}</h3>
              <p className="text-xs font-medium text-[#E2E8F0]">{adr.decision}</p>
              <p className="text-xs text-[#94A3B8] leading-relaxed">{adr.rationale}</p>
            </Surface>
          ))}
        </div>
      </div>
    </div>
  );
}
