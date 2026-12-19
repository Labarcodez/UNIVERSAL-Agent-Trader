import { useState } from 'react';
import { CommandBar } from './components/CommandBar';
import { ErrorBoundary } from './components/ErrorBoundary';
import { TickerStrip } from './components/TickerStrip';
import { useDashboardData } from './hooks/useDashboardData';
import { useLiveFeeds, useNow } from './hooks/useLiveFeeds';
import type { TabId } from './types/dashboard';
import { BotArena } from './views/BotArena';
import { CommandCenter } from './views/CommandCenter';
import { LiveDeskView } from './views/LiveDeskView';
import { PipelineView } from './views/PipelineView';
import { PositionsView } from './views/PositionsView';
import { TradeTapeView } from './views/TradeTapeView';

export default function App() {
  const { data, source, loading, reload } = useDashboardData();
  const { feeds, errors, loading: feedsLoading, refresh } = useLiveFeeds();
  const now = useNow();
  const [tab, setTab] = useState<TabId>('live');

  const refreshAll = () => {
    void reload();
    void refresh();
  };

  return (
    <div className="grid-bg min-h-full bg-[var(--color-canvas)]">
      <div className="sticky top-0 z-50">
        <TickerStrip
          marks={feeds.marks}
          schedule={data.schedule}
          now={now}
          loading={feedsLoading}
          onRefresh={refreshAll}
        />
        <CommandBar data={data} source={source} tab={tab} onTab={setTab} />
      </div>

      <main className="mx-auto max-w-[1600px] px-4 py-5">
        {loading && (
          <p className="mb-3 text-xs text-slate-500">Syncing dashboard data…</p>
        )}
        <ErrorBoundary key={tab} label={tab + ' view'}>
          {tab === 'live' && (
            <LiveDeskView data={data} feeds={feeds} errors={errors} now={now} />
          )}
          {tab === 'command' && <CommandCenter data={data} />}
          {tab === 'bots' && <BotArena data={data} />}
          {tab === 'pipeline' && <PipelineView data={data} />}
          {tab === 'positions' && <PositionsView data={data} />}
          {tab === 'tape' && <TradeTapeView data={data} />}
        </ErrorBoundary>
      </main>

      <footer className="border-t border-slate-800/80 px-4 py-4 text-center text-[10px] text-slate-600">
        Research & paper trading only · Source {data.meta.csvSource} · Auto-refresh every 60s ·
        Not financial advice
      </footer>
    </div>
  );
}
