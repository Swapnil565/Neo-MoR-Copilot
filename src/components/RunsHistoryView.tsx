import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Search, Trash2 } from 'lucide-react';
import { api } from '../lib/api.ts';
import { formatTimestamp } from '../lib/utils.ts';
import { GuardrailList } from './GuardrailList.tsx';
import { TraceViewer } from './TraceViewer.tsx';
import { Button, Skeleton, Surface, TextInput } from './ui/primitives.tsx';

export function RunsHistoryView({ onNotify }: { onNotify?: (msg: string) => void }) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const runsQuery = useQuery({
    queryKey: ['runs', search],
    queryFn: () => api.listRuns(search),
  });

  const detailQuery = useQuery({
    queryKey: ['run-detail', selectedRunId],
    queryFn: () => api.getRun(selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteRun,
    onSuccess: (_data, deletedId) => {
      if (selectedRunId === deletedId) setSelectedRunId(null);
      queryClient.invalidateQueries({ queryKey: ['runs'] });
      queryClient.invalidateQueries({ queryKey: ['architecture'] });
      queryClient.invalidateQueries({ queryKey: ['health'] });
      onNotify?.('Execution trace deleted.');
    },
  });

  const runs = runsQuery.data?.runs ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-white">Execution traces</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            SQLite-persisted conversation runs, guardrail outcomes, and step-level latency traces.
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search
            className="h-4 w-4 text-[#64748B] absolute left-3 top-1/2 -translate-y-1/2"
            aria-hidden="true"
          />
          <TextInput
            aria-label="Search execution traces"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by symbol, prompt, strategy"
            className="pl-9"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <Surface className="lg:col-span-5 overflow-hidden">
          <div className="px-4 py-3 border-b border-[#1E2D45] flex items-center justify-between text-xs text-[#94A3B8]">
            <span className="font-semibold text-white">Recorded runs</span>
            <span className="font-mono-num">{runsQuery.data?.total ?? 0} total</span>
          </div>

          {runsQuery.isLoading ? (
            <div className="p-4 space-y-3">
              {[1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-14 w-full" />
              ))}
            </div>
          ) : runs.length === 0 ? (
            <div className="p-6 text-sm text-[#94A3B8]">
              No traces recorded yet. Submit a strategy brief in Strategy Explorer to capture a full execution trace.
            </div>
          ) : (
            <div className="divide-y divide-[#1E2D45]">
              {runs.map((run) => {
                const active = run.run_id === selectedRunId;
                const statusClass =
                  run.guardrail_status === 'PASS'
                    ? 'text-[#22C55E]'
                    : run.guardrail_status === 'WARN'
                      ? 'text-[#F59E0B]'
                      : 'text-[#EF4444]';

                return (
                  <div
                    key={run.run_id}
                    className={`p-3.5 transition-colors flex items-start justify-between gap-2 ${
                      active ? 'bg-[#172235]' : 'hover:bg-[#172235]/50'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedRunId(run.run_id)}
                      className="text-left min-w-0 flex-1"
                    >
                      <div className="text-sm font-medium text-white line-clamp-2 leading-snug">
                        {run.prompt}
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-[#94A3B8] font-mono-num">
                        <span className={statusClass}>{run.guardrail_status}</span>
                        <span className="text-[#64748B]">·</span>
                        <span>{run.strategy_name ?? run.mode.replace('_', ' ')}</span>
                        <span className="text-[#64748B]">·</span>
                        <span className="text-[#64748B]">{formatTimestamp(run.created_at)}</span>
                      </div>
                    </button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete run ${run.run_id}`}
                      onClick={() => deleteMutation.mutate(run.run_id)}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </Surface>

        <div className="lg:col-span-7 space-y-5">
          {!selectedRunId ? (
            <Surface className="p-8 text-center text-sm text-[#94A3B8]">
              Select a recorded run on the left to inspect its structured intent, guardrails, and step-by-step execution trace.
            </Surface>
          ) : detailQuery.isLoading ? (
            <Surface className="p-6 space-y-3">
              <Skeleton className="h-5 w-48" />
              <Skeleton className="h-32 w-full" />
            </Surface>
          ) : detailQuery.data ? (
            <>
              <Surface className="p-5 space-y-3" data-testid="observability-panel">
                <div className="flex flex-wrap items-baseline justify-between gap-2 pb-3 border-b border-[#1E2D45]">
                  <h2 className="text-sm font-semibold text-white">Observability metadata</h2>
                  <span className="text-xs font-mono-num text-[#64748B]">
                    {detailQuery.data.observability?.request_id ?? detailQuery.data.run_id} · {detailQuery.data.model_used}
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  <div>
                    <div className="text-[#64748B]">Conversation ID</div>
                    <div className="mt-0.5 font-mono-num text-[#E2E8F0] truncate">
                      {detailQuery.data.observability?.conversation_id ?? detailQuery.data.conversation_id ?? '—'}
                    </div>
                  </div>
                  <div>
                    <div className="text-[#64748B]">Measured latency</div>
                    <div className="mt-0.5 font-mono-num text-white">
                      {detailQuery.data.observability
                        ? `${detailQuery.data.observability.total_latency_ms}ms`
                        : `${detailQuery.data.trace.reduce((s, t) => s + t.duration_ms, 0)}ms`}
                    </div>
                  </div>
                  <div>
                    <div className="text-[#64748B]">Validation status</div>
                    <div
                      className={`mt-0.5 font-semibold font-mono-num ${
                        (detailQuery.data.observability?.validation_status ?? detailQuery.data.guardrails.overall_status) === 'PASS'
                          ? 'text-[#22C55E]'
                          : (detailQuery.data.observability?.validation_status ?? detailQuery.data.guardrails.overall_status) === 'WARN'
                            ? 'text-[#F59E0B]'
                            : 'text-[#EF4444]'
                      }`}
                    >
                      {detailQuery.data.observability?.validation_status ?? detailQuery.data.guardrails.overall_status}
                    </div>
                  </div>
                  <div>
                    <div className="text-[#64748B]">Token usage</div>
                    <div className="mt-0.5 font-mono-num text-[#E2E8F0]">
                      {detailQuery.data.observability?.token_usage?.available
                        ? `${detailQuery.data.observability.token_usage.total_tokens ?? '—'} total`
                        : 'Unavailable'}
                    </div>
                  </div>
                </div>

                <div className="pt-2 border-t border-[#1E2D45]/70 space-y-1">
                  <p className="text-sm text-white">{detailQuery.data.prompt}</p>
                  <p className="text-xs text-[#94A3B8] leading-relaxed">
                    {detailQuery.data.explanation}
                  </p>
                </div>

                {detailQuery.data.observability && detailQuery.data.observability.tool_calls.length > 0 && (
                  <div className="pt-2 border-t border-[#1E2D45]/70 space-y-2">
                    <div className="text-xs font-semibold text-white">
                      Tool calls ({detailQuery.data.observability.tool_calls.length})
                    </div>
                    <div className="space-y-1.5">
                      {detailQuery.data.observability.tool_calls.map((tc) => (
                        <div
                          key={tc.id}
                          className="rounded border border-[#24344E] bg-[#0B1220] px-3 py-2 text-xs flex items-start justify-between gap-3"
                        >
                          <div className="min-w-0">
                            <span className="font-mono-num font-medium text-[#00D4FF]">{tc.name}</span>
                            <p className="text-[#94A3B8] mt-0.5 break-words">{tc.result_summary}</p>
                            {tc.error && <p className="text-[#F87171] mt-0.5">{tc.error}</p>}
                          </div>
                          <div className="font-mono-num shrink-0 text-right">
                            <div className={tc.status === 'ok' ? 'text-[#22C55E]' : tc.status === 'warn' ? 'text-[#F59E0B]' : 'text-[#EF4444]'}>
                              {tc.status.toUpperCase()}
                            </div>
                            <div className="text-[#64748B]">{tc.duration_ms}ms</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {detailQuery.data.observability && detailQuery.data.observability.errors.length > 0 && (
                  <div className="rounded border border-[#EF4444]/40 bg-[#EF4444]/10 p-2.5 text-xs text-[#FCA5A5] space-y-1">
                    <div className="font-semibold">Recorded errors</div>
                    {detailQuery.data.observability.errors.map((err, i) => (
                      <div key={i}>{err}</div>
                    ))}
                  </div>
                )}
              </Surface>

              <Surface className="p-5">
                <h3 className="text-sm font-semibold text-white mb-3">
                  Execution trace timeline ({detailQuery.data.trace.length} steps)
                </h3>
                <TraceViewer steps={detailQuery.data.trace} />
              </Surface>

              <Surface className="p-5">
                <GuardrailList report={detailQuery.data.guardrails} />
              </Surface>
            </>
          ) : (
            <Surface className="p-6 text-sm text-[#F87171]">Could not load selected run.</Surface>
          )}
        </div>
      </div>
    </div>
  );
}
