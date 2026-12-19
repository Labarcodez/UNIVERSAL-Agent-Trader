import { ArrowRight, Clock } from 'lucide-react';
import { GlassCard } from '../components/GlassCard';
import type { DashboardData } from '../types/dashboard';

const ROSTER_12 = [
  { name: 'F.R.I.D.A.Y', stage: 1, label: 'Scan' },
  { name: 'E.D.I.T.H', stage: 1, label: 'Scan' },
  { name: 'V.I.S.I.O.N', stage: 2, label: 'Alpha' },
  { name: 'A.T.H.E.N.A', stage: 2, label: 'Alpha' },
  { name: 'A.P.O.L.L.O', stage: 2, label: 'Alpha' },
  { name: 'H.E.R.M.E.S', stage: 2, label: 'Alpha' },
  { name: 'P.L.A.T.O', stage: 2, label: 'Alpha' },
  { name: 'M.E.R.C.U.R.Y', stage: 3, label: 'Execution Guard' },
  { name: 'V.E.R.O.N.I.C.A', stage: 4, label: 'Risk Veto' },
  { name: 'H.O.M.E.R', stage: 5, label: 'Paper Book' },
  { name: 'K.A.R.E.N', stage: 6, label: 'Red Team' },
  { name: 'J.A.R.V.I.S', stage: 6, label: 'Command' },
] as const;

export function PipelineView({ data }: { data: DashboardData }) {

  return (
    <div className="space-y-4">
      <GlassCard title="6-Stage Automation Pipeline" subtitle="Scan → Alpha → Guard → Veto → Book → Red Team">
        <div className="overflow-x-auto pb-2">
          <div className="flex min-w-[900px] items-stretch gap-2">
            {data.pipeline.map((stage, idx) => (
              <div key={stage.stage} className="flex flex-1 items-center gap-2">
                <div className="glass flex h-full min-h-[120px] flex-1 flex-col rounded-xl p-3">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-cyan-400">
                    Stage {stage.stage}
                  </p>
                  <p className="text-xs text-slate-400">{stage.label}</p>
                  <ul className="mt-3 space-y-1">
                    {stage.agents.map((a) => (
                      <li
                        key={a}
                        className="rounded border border-slate-700/80 bg-slate-900/60 px-2 py-1 text-xs font-medium text-slate-100"
                      >
                        {a}
                      </li>
                    ))}
                  </ul>
                </div>
                {idx < data.pipeline.length - 1 && (
                  <ArrowRight className="h-5 w-5 shrink-0 text-slate-600" />
                )}
              </div>
            ))}
          </div>
        </div>
      </GlassCard>

      <div className="grid gap-4 lg:grid-cols-2">
        <GlassCard title="12-Bot Roster" subtitle="Active agents in the paper automation mesh">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {ROSTER_12.map((bot) => (
              <RosterCard key={bot.name} bot={bot} />
            ))}
          </div>
        </GlassCard>

        <GlassCard
          title="Live Automation Schedule"
          subtitle="Lean 24/7 schedule · 36 cycles/week · America/Denver (MST/MDT, DST-aware) · paper only"
        >
          <ul className="space-y-3">
            {data.schedule.map((item) => (
              <li
                key={item.id}
                className="rounded-lg border border-slate-700/80 bg-slate-900/50 p-3"
              >
                <div className="flex items-center gap-2 text-sm font-medium text-slate-100">
                  <Clock className="h-4 w-4 text-[var(--color-cyan)]" />
                  {item.label}
                </div>
                <p className="mt-1 text-xs text-cyan-300/90">
                  {item.window ?? item.timesMt.join(' · ') + ' MT'}
                </p>
                {item.cron && (
                  <p className="mt-0.5 font-mono text-[10px] text-slate-500">CRON_TZ=America/Denver {item.cron}</p>
                )}
                {item.window && (
                  <p className="mt-0.5 text-[10px] text-slate-500">{item.timesMt.join(' · ')}</p>
                )}
                <p className="mt-1 text-xs text-slate-500">{item.description}</p>
              </li>
            ))}
          </ul>
        </GlassCard>
      </div>
    </div>
  );
}

function RosterCard({
  bot,
}: {
  bot: { name: string; stage: number; label: string };
}) {
  return (
    <div className="rounded-lg border border-slate-700/70 bg-slate-900/40 p-2">
      <p className="text-xs font-semibold text-white">{bot.name}</p>
      <p className="text-[10px] text-slate-500">
        S{bot.stage} · {bot.label}
      </p>
    </div>
  );
}