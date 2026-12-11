import { useState } from 'react';
import { CommandBar } from './components/CommandBar';
import { useDashboardData } from './hooks/useDashboardData';
import type { TabId } from './types/dashboard';
import { BotArena } from './views/BotArena';
import { CommandCenter } from './views/CommandCenter';
import { PipelineView } from './views/PipelineView';
import { PositionsView } from './views/PositionsView';
import { TradeTapeView } from './views/TradeTapeView';

export default function App() {
  const { data, source, loading } = useDashboardData();
  const [tab, setTab] = useState<TabId>('command');

  return (
    <div className="grid-bg min-h-full bg-[var(--color-canvas)]">
      <CommandBar data={data} source={source} tab={tab} onTab={setTab} />

      <main className="mx-auto max-w-[1600px] px-4 py-5">
        {loading && (
          <p className="mb-3 text-xs text-slate-500">Syncing dashboard data…</p>
        )}
        {tab === 'command' && <CommandCenter data={data} />}
        {tab === 'bots' && <BotArena data={data} />}
        {tab === 'pipeline' && <PipelineView data={data} />}
        {tab === 'positions' && <PositionsView data={data} />}
        {tab === 'tape' && <TradeTapeView data={data} />}
      </main>

      <footer className="border-t border-slate-800/80 px-4 py-4 text-center text-[10px] text-slate-600">
        Research & paper trading only · Source {data.meta.csvSource} · Not financial advice
      </footer>
    </div>
  );
}