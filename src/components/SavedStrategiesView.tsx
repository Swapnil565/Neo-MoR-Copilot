import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, Bookmark, Trash2 } from 'lucide-react';
import type { EvaluatedStrategy } from '../shared/types.ts';
import { api, type SavedStrategyItem } from '../lib/api.ts';
import { formatInr, formatSignedInr, formatTimestamp } from '../lib/utils.ts';
import { PayoffChart } from './PayoffChart.tsx';
import { Button, Skeleton, Surface } from './ui/primitives.tsx';

interface SavedStrategiesViewProps {
  onOpenInLab: (strategy: EvaluatedStrategy) => void;
  onGoToExplorer: () => void;
  onNotify: (msg: string) => void;
}

export function SavedStrategiesView({
  onOpenInLab,
  onGoToExplorer,
  onNotify,
}: SavedStrategiesViewProps) {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const savedQuery = useQuery({
    queryKey: ['saved-strategies'],
    queryFn: api.listSavedStrategies,
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteSavedStrategy,
    onSuccess: (_data, deletedId) => {
      if (selectedId === deletedId) setSelectedId(null);
      queryClient.invalidateQueries({ queryKey: ['saved-strategies'] });
      onNotify('Saved strategy removed from SQLite.');
    },
  });

  const items: SavedStrategyItem[] = savedQuery.data?.strategies ?? [];
  const active = items.find((item) => item.id === selectedId) ?? items[0] ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-white">Saved strategies</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Bookmarked options structures persisted in SQLite for side-by-side review and reload into Strategy Lab.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={onGoToExplorer}>
          New analysis
        </Button>
      </div>

      {savedQuery.isLoading ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <Surface className="lg:col-span-5 p-4 space-y-3">
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </Surface>
          <Surface className="lg:col-span-7 p-6">
            <Skeleton className="h-[280px] w-full" />
          </Surface>
        </div>
      ) : items.length === 0 ? (
        <Surface className="p-10 text-center space-y-3">
          <Bookmark className="h-7 w-7 text-[#64748B] mx-auto" aria-hidden="true" />
          <h2 className="text-base font-semibold text-white">No saved strategies yet</h2>
          <p className="text-sm text-[#94A3B8] max-w-md mx-auto">
            Evaluate any strategy in Strategy Explorer or Strategy Lab, then click Save strategy to persist its payoff curve, legs, and assumptions in SQLite.
          </p>
          <div className="pt-2">
            <Button onClick={onGoToExplorer}>Open Strategy Explorer</Button>
          </div>
        </Surface>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <Surface className="lg:col-span-5 overflow-hidden">
            <div className="px-4 py-3 border-b border-[#1E2D45] flex items-center justify-between text-xs text-[#94A3B8]">
              <span className="font-semibold text-white">Library</span>
              <span className="font-mono-num">{items.length} saved</span>
            </div>
            <div className="divide-y divide-[#1E2D45]">
              {items.map((item) => {
                const isSelected = active?.id === item.id;
                return (
                  <div
                    key={item.id}
                    className={`p-3.5 flex items-start justify-between gap-2 transition-colors ${
                      isSelected ? 'bg-[#172235]' : 'hover:bg-[#172235]/50'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      className="text-left min-w-0 flex-1"
                    >
                      <div className="text-sm font-medium text-white truncate">{item.name}</div>
                      <div className="mt-0.5 text-xs text-[#94A3B8] font-mono-num">
                        {item.symbol} · {item.strategy_name} · {item.dte} DTE
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-2 text-xs font-mono-num">
                        <span className={item.is_defined_risk ? 'text-[#22C55E]' : 'text-[#EF4444]'}>
                          {item.is_defined_risk ? 'Defined risk' : 'Undefined risk'}
                        </span>
                        <span className="text-[#64748B]">·</span>
                        <span className="text-[#94A3B8]">
                          PoP {item.probability_of_profit_pct.toFixed(1)}%
                        </span>
                        <span className="text-[#64748B]">·</span>
                        <span className="text-[#64748B]">{formatTimestamp(item.created_at)}</span>
                      </div>
                    </button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete saved strategy ${item.name}`}
                      onClick={() => deleteMutation.mutate(item.id)}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  </div>
                );
              })}
            </div>
          </Surface>

          {active && (
            <div className="lg:col-span-7 space-y-5">
              <Surface className="p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1E2D45] pb-3">
                  <div>
                    <h2 className="text-base font-semibold text-white">{active.name}</h2>
                    <p className="text-xs text-[#94A3B8] mt-0.5">
                      {active.symbol} · Spot {formatInr(active.spot, 0)} · IV {active.iv_pct.toFixed(1)}% · Lot {active.lot_size}
                    </p>
                  </div>
                  <Button size="sm" onClick={() => onOpenInLab(active.strategy)}>
                    Open in Lab
                    <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                </div>

                {active.notes && (
                  <p className="text-sm text-[#CBD5E1] leading-relaxed">{active.notes}</p>
                )}

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-px bg-[#1E2D45] rounded-md overflow-hidden border border-[#1E2D45]">
                  <div className="bg-[#172235] p-3">
                    <div className="text-[11px] text-[#94A3B8]">Max profit</div>
                    <div className="mt-0.5 text-sm font-semibold font-mono-num text-[#22C55E]">
                      {active.strategy.max_profit_unlimited
                        ? 'Unlimited'
                        : formatSignedInr(active.max_profit_inr)}
                    </div>
                  </div>
                  <div className="bg-[#172235] p-3">
                    <div className="text-[11px] text-[#94A3B8]">Max loss</div>
                    <div className="mt-0.5 text-sm font-semibold font-mono-num text-[#EF4444]">
                      {active.strategy.max_loss_unlimited
                        ? 'Unlimited'
                        : formatSignedInr(active.max_loss_inr)}
                    </div>
                  </div>
                  <div className="bg-[#172235] p-3">
                    <div className="text-[11px] text-[#94A3B8]">Est. margin</div>
                    <div className="mt-0.5 text-sm font-semibold font-mono-num text-white">
                      {formatInr(active.estimated_margin_inr)}
                    </div>
                  </div>
                  <div className="bg-[#172235] p-3">
                    <div className="text-[11px] text-[#94A3B8]">PoP</div>
                    <div className="mt-0.5 text-sm font-semibold font-mono-num text-white">
                      {active.probability_of_profit_pct.toFixed(1)}%
                    </div>
                  </div>
                </div>

                <PayoffChart strategy={active.strategy} height={240} />
              </Surface>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
