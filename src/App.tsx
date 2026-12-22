import { useCallback, useEffect, useState } from 'react';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import {
  BarChart3,
  Bookmark,
  CheckCircle2,
  Compass,
  FlaskConical,
  Menu,
  Plus,
  ScrollText,
  Settings,
  X,
} from 'lucide-react';
import type { CopilotAnalyzeResponse, EvaluatedStrategy } from './shared/types.ts';
import { api } from './lib/api.ts';
import { loadSettings, type AppSettings } from './lib/settings.ts';
import { cn, formatTimestamp } from './lib/utils.ts';
import { ArchitectureView } from './components/ArchitectureView.tsx';
import { BrandMark } from './components/BrandMark.tsx';
import { CopilotView } from './components/CopilotView.tsx';
import { MarketOverviewView } from './components/MarketOverviewView.tsx';
import { RunsHistoryView } from './components/RunsHistoryView.tsx';
import { SavedStrategiesView } from './components/SavedStrategiesView.tsx';
import { SettingsView } from './components/SettingsView.tsx';
import { Button } from './components/ui/primitives.tsx';

type NavTab = 'explorer' | 'markets' | 'saved' | 'traces' | 'testing' | 'settings';

const SUPPORTED_SYMBOLS = [
  'NIFTY',
  'BANKNIFTY',
  'FINNIFTY',
  'RELIANCE',
  'HDFCBANK',
  'INFY',
  'TCS',
];

const NAV_ITEMS: Array<{
  id: NavTab;
  label: string;
  icon: typeof Compass;
}> = [
  { id: 'explorer', label: 'Strategy Explorer', icon: Compass },
  { id: 'markets', label: 'Market Overview', icon: BarChart3 },
  { id: 'saved', label: 'Saved Strategies', icon: Bookmark },
  { id: 'traces', label: 'Execution Traces', icon: ScrollText },
  { id: 'testing', label: 'Evaluation & Testing', icon: FlaskConical },
  { id: 'settings', label: 'Settings', icon: Settings },
];

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function TerminalShell() {
  const [settings, setSettings] = useState<AppSettings>(() => loadSettings());
  const [activeTab, setActiveTab] = useState<NavTab>('explorer');
  const [selectedSymbol, setSelectedSymbol] = useState<string>(
    () => loadSettings().defaultSymbol,
  );
  const [explorerMode, setExplorerMode] = useState<'copilot' | 'lab'>('copilot');
  const [activeResult, setActiveResult] = useState<CopilotAnalyzeResponse | null>(null);
  const [conversationResetKey, setConversationResetKey] = useState(0);
  const [labPresetStrategy, setLabPresetStrategy] = useState<EvaluatedStrategy | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const notify = useCallback((message: string) => {
    setToast(message);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const id = window.setTimeout(() => setToast(null), 3400);
    return () => window.clearTimeout(id);
  }, [toast]);

  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: api.getHealth,
    refetchInterval: 30_000,
  });

  const marketQuery = useQuery({
    queryKey: ['market-snapshot', selectedSymbol],
    queryFn: () => api.getMarketSnapshot(selectedSymbol),
    staleTime: 45_000,
  });

  const snapshot = marketQuery.data?.snapshot ?? null;
  const apiStatusLabel = healthQuery.isLoading
    ? 'Checking API'
    : healthQuery.isError || !healthQuery.data?.ok
      ? 'API Offline'
      : 'API Connected';

  const marketStatusLabel = marketQuery.isLoading
    ? 'Checking feed'
    : marketQuery.isError || (snapshot?.data_status === 'error' && !snapshot?.fallback_used)
      ? 'Feed error'
      : snapshot?.fallback_used
        ? 'Simulated fallback'
        : snapshot?.feed_type === 'simulated'
          ? 'Simulated'
          : snapshot?.feed_type === 'historical'
            ? 'Historical EOD'
            : snapshot?.provenance === 'live_delayed_feed' || snapshot?.feed_type === 'delayed'
              ? 'Delayed feed'
              : 'Reference baseline';

  const marketStatusClass =
    marketStatusLabel === 'Delayed feed'
      ? 'text-[#22C55E]'
      : marketStatusLabel === 'Historical EOD'
        ? 'text-[#00D4FF]'
        : marketStatusLabel === 'Simulated fallback' ||
            marketStatusLabel === 'Simulated' ||
            marketStatusLabel === 'Reference baseline'
          ? 'text-[#F59E0B]'
          : marketStatusLabel === 'Feed error'
            ? 'text-[#EF4444]'
            : 'text-[#94A3B8]';

  const apiStatusClass =
    apiStatusLabel === 'API Connected'
      ? 'text-[#22C55E]'
      : apiStatusLabel === 'API Offline'
        ? 'text-[#EF4444]'
        : 'text-[#94A3B8]';

  const lastUpdatedText = snapshot?.as_of
    ? formatTimestamp(snapshot.as_of)
    : healthQuery.data?.timestamp
      ? formatTimestamp(healthQuery.data.timestamp)
      : '—';

  const handleNavigate = (tab: NavTab) => {
    setActiveTab(tab);
    setMobileMenuOpen(false);
  };

  const handleNewConversation = () => {
    setActiveResult(null);
    setConversationResetKey((k) => k + 1);
    setLabPresetStrategy(null);
    setExplorerMode('copilot');
    setActiveTab('explorer');
    setMobileMenuOpen(false);
    notify('Started a new strategy conversation.');
  };

  const handleOpenInExplorer = (symbol: string) => {
    setSelectedSymbol(symbol);
    setExplorerMode('copilot');
    setActiveTab('explorer');
    setMobileMenuOpen(false);
  };

  const handleOpenSavedInLab = (strategy: EvaluatedStrategy) => {
    setSelectedSymbol(strategy.symbol);
    setLabPresetStrategy(strategy);
    setExplorerMode('lab');
    setActiveTab('explorer');
    setMobileMenuOpen(false);
  };

  const handleUpdateSettings = (next: AppSettings) => {
    setSettings(next);
    setSelectedSymbol(next.defaultSymbol);
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#101827] border-r border-[#1E2D45]">
      <div className="flex h-14 items-center justify-between px-4 border-b border-[#1E2D45]">
        <button
          type="button"
          onClick={() => handleNavigate('explorer')}
          className="cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-[#00D4FF]/60 rounded"
        >
          <BrandMark />
        </button>
        <button
          type="button"
          onClick={() => setMobileMenuOpen(false)}
          aria-label="Close navigation menu"
          className="lg:hidden rounded-md p-1.5 text-[#94A3B8] hover:bg-[#172235] hover:text-white cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="p-3">
        <Button
          onClick={handleNewConversation}
          size="sm"
          className="w-full justify-center"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          New Conversation
        </Button>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 overflow-y-auto px-2.5 py-1 space-y-0.5">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => handleNavigate(item.id)}
              aria-current={active ? 'page' : undefined}
              className={cn(
                'w-full flex items-center gap-2.5 rounded-md px-3 py-2 text-[13px] font-medium whitespace-nowrap transition-colors cursor-pointer border',
                active
                  ? 'bg-[#172235] text-[#00D4FF] border-[#283A57]'
                  : 'border-transparent text-[#94A3B8] hover:bg-[#172235]/60 hover:text-white',
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span className="truncate">{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="border-t border-[#1E2D45] px-4 py-3 text-[11px] leading-relaxed text-[#64748B]">
        <div className="font-medium text-[#94A3B8]">Read-only terminal</div>
        <div className="mt-0.5">
          Python BSM pricing &bull; zero broker execution &bull; SQLite persistence.
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#080D17] text-[#F8FAFC] flex">
      {/* Desktop sidebar */}
      <aside className="hidden lg:block lg:w-60 lg:shrink-0 lg:sticky lg:top-0 lg:h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/65"
            aria-hidden="true"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative z-50 w-64 max-w-[82vw] h-full">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex-1 min-w-0 flex flex-col min-h-screen">
        <header className="sticky top-0 z-20 h-14 bg-[#080D17]/95 backdrop-blur border-b border-[#1E2D45] px-3 sm:px-5 lg:px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 sm:gap-4 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden rounded-md border border-[#1E2D45] bg-[#101827] p-1.5 text-[#CBD5E1] hover:bg-[#172235] hover:text-white cursor-pointer shrink-0"
            >
              <Menu className="h-4 w-4" aria-hidden="true" />
            </button>

            <span className="text-sm font-semibold text-white whitespace-nowrap shrink-0">
              MoR Copilot
            </span>

            <span className="h-4 w-px bg-[#1E2D45] shrink-0" aria-hidden="true" />

            <label className="flex items-center gap-2 shrink-0">
              <span className="hidden sm:inline text-xs text-[#64748B] whitespace-nowrap">
                Underlying
              </span>
              <select
                aria-label="Selected underlying"
                value={selectedSymbol}
                onChange={(e) => setSelectedSymbol(e.target.value)}
                className="h-8 rounded-md border border-[#283A57] bg-[#101827] px-2.5 text-xs font-medium text-white focus:border-[#00D4FF] focus:outline-none cursor-pointer"
              >
                {SUPPORTED_SYMBOLS.map((sym) => (
                  <option key={sym} value={sym} className="bg-[#101827] text-white">
                    {sym}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="flex items-center gap-3 sm:gap-4 shrink-0 text-xs">
            <div className="hidden md:flex items-center gap-1.5 whitespace-nowrap">
              <span className="text-[#64748B]">Feed:</span>
              <span className={cn('font-medium', marketStatusClass)}>
                {marketStatusLabel}
              </span>
            </div>

            <div className="hidden xl:flex items-center gap-1.5 whitespace-nowrap">
              <span className="text-[#64748B]">Updated:</span>
              <span className="font-mono-num text-[#CBD5E1]">{lastUpdatedText}</span>
            </div>

            <div className="hidden sm:flex items-center gap-1.5 whitespace-nowrap">
              <span className={cn('font-medium', apiStatusClass)}>{apiStatusLabel}</span>
            </div>

            <Button
              variant={activeTab === 'settings' ? 'secondary' : 'outline'}
              size="sm"
              onClick={() => handleNavigate('settings')}
              aria-label="Settings"
              className="h-8 px-2.5"
            >
              <Settings className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Settings</span>
            </Button>
          </div>
        </header>

        <main className="flex-1 w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-6">
          {activeTab === 'explorer' && (
            <CopilotView
              key={conversationResetKey}
              selectedSymbol={selectedSymbol}
              marketSnapshot={snapshot}
              settings={settings}
              activeResult={activeResult}
              setActiveResult={setActiveResult}
              onResetConversation={handleNewConversation}
              explorerMode={explorerMode}
              setExplorerMode={setExplorerMode}
              labPresetStrategy={labPresetStrategy}
              onClearLabPreset={() => setLabPresetStrategy(null)}
              onNotify={notify}
            />
          )}

          {activeTab === 'markets' && (
            <MarketOverviewView
              selectedSymbol={selectedSymbol}
              onSelectSymbol={setSelectedSymbol}
              onOpenInExplorer={handleOpenInExplorer}
            />
          )}

          {activeTab === 'saved' && (
            <SavedStrategiesView
              onOpenInLab={handleOpenSavedInLab}
              onGoToExplorer={() => handleNavigate('explorer')}
              onNotify={notify}
            />
          )}

          {activeTab === 'traces' && <RunsHistoryView onNotify={notify} />}

          {activeTab === 'testing' && <ArchitectureView onNotify={notify} />}

          {activeTab === 'settings' && (
            <SettingsView
              settings={settings}
              onUpdateSettings={handleUpdateSettings}
              onNotify={notify}
            />
          )}
        </main>

        <footer className="border-t border-[#1E2D45] bg-[#080D17] px-4 sm:px-6 lg:px-8 py-3.5 text-xs text-[#64748B]">
          Independent prototype — not an official Neo Group or MoR product, and not SEBI-registered investment advice.
        </footer>
      </div>

      {/* Success / status toast */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-4 right-4 z-50 flex items-center gap-2.5 rounded-md border border-[#283A57] bg-[#172235] px-3.5 py-2.5 text-xs font-medium text-[#F8FAFC] shadow-xl max-w-[90vw]"
        >
          <CheckCircle2 className="h-4 w-4 text-[#00D4FF] shrink-0" aria-hidden="true" />
          <span className="break-words">{toast}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Dismiss notification"
            className="ml-1 rounded p-0.5 text-[#94A3B8] hover:text-white cursor-pointer shrink-0"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TerminalShell />
    </QueryClientProvider>
  );
}
