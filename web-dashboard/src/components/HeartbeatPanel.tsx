import { ArrowRight } from 'lucide-react';
import { ageMinutes, fmtMt, relative } from '../lib/time';
import type { LiveFeeds } from '../types/live';
import { GlassCard } from './GlassCard';

function num(v: unknown): number {
  return typeof v === 'number' ? v : 0;
}

function healthTone(h: string | undefined): string {
  if (!h || h === 'OK') return 'text-emerald-400';
  return h === 'WARN' ? 'text-amber-400' : 'text-rose-400';
}

export function PipelineCounts({ feeds }: { feeds: LiveFeeds }) {
  const ops = feeds.ops?.pipeline ?? [];
  const stage = (n: number) => ops.find((s) => s.stage === n);
  const sig = feeds.signals?.items ?? [];
  const watch = sig.filter((s) => s.status === 'watch').length;
  const actionable = sig.filter((s) => s.status === 'actionable').length;
  const props = feeds.proposals?.items ?? [];
  const g = stage(3)?.metrics ?? {};
  const r = stage(4)?.metrics ?? {};
  const guardTotal = feeds.guard?.proposal_checks?.length ?? num(g.proposal_checks);
  const rulings = feeds.risk?.items?.length ?? num(r.rulings);
  const exec = feeds.execution?.items?.length ?? num(stage(5)?.metrics?.log_entries);

  const cells = [
    { label: 'Signals', n: sig.length, sub: `${watch} watch · ${actionable} actionable`, h: stage(1)?.health },
    { label: 'Proposals', n: props.length, sub: `${props.filter((p) => p.status === 'pending_guard').length} pending guard`, h: stage(2)?.health },
    { label: 'Guard', n: guardTotal, sub: `${num(g.pass)} pass · ${num(g.fail)} fail`, h: stage(3)?.health },
    { label: 'Risk', n: rulings, sub: `${num(r.approve)} approve · ${num(r.veto)} veto`, h: stage(4)?.health },
    { label: 'Execution', n: exec, sub: 'paper ledger entries', h: stage(5)?.health },
  ];

  return (
    <div className="flex flex-col items-stretch gap-2 md:flex-row md:items-center">
      {cells.map((c, i) => (
        <div key={c.label} className="flex flex-1 items-center gap-2">
          <div className="flex-1 rounded-lg border border-slate-700/70 bg-slate-900/60 px-3 py-2">
            <p className="text-[10px] uppercase tracking-wider text-slate-500">
              {c.label} <span className={healthTone(c.h)}>● {c.h ?? 'OK'}</span>
            </p>
            <p className="tabular-nums text-xl font-semibold text-white">{c.n}</p>
            <p className="text-[10px] text-slate-500">{c.sub}</p>
          </div>
          {i < cells.length - 1 && <ArrowRight className="hidden h-4 w-4 shrink-0 text-slate-600 md:block" />}
        </div>
      ))}
    </div>
  );
}

export function HeartbeatPanel({ feeds, now }: { feeds: LiveFeeds; now: number }) {
  const hb = feeds.heartbeat;
  const bots = hb?.bots ?? [];
  const active = bots.filter((b) => b.status === 'active').length;
  return (
    <GlassCard
      title={`Live ${bots.length || 12}-Bot Heartbeat & Pipeline`}
      subtitle={
        hb
          ? `${active}/${bots.length} active · desk_heartbeat.json rev ${hb.rev ?? '—'} · updated ${fmtMt(hb.updated_utc)} by ${hb.updated_by ?? '—'}`
          : 'Waiting for desk_heartbeat.json…'
      }
    >
      <PipelineCounts feeds={feeds} />
      <div className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {bots.map((b) => {
          const age = ageMinutes(b.last_seen_utc, now);
          const dot =
            b.status !== 'active'
              ? 'bg-rose-400'
              : age === null || age > 12 * 60
                ? 'bg-slate-500'
                : age > 120
                  ? 'bg-amber-400'
                  : 'bg-emerald-400';
          return (
            <div key={b.name} className="rounded-lg border border-slate-700/70 bg-slate-900/60 p-3">
              <div className="flex items-center justify-between gap-2">
                <p className="flex items-center gap-2 text-sm font-semibold text-white">
                  <span className={`h-2 w-2 rounded-full ${dot}`} />
                  {b.name}
                </p>
                <span className="text-[10px] uppercase tracking-wider text-slate-500">
                  Stage {b.stage}{b.alpha_bot ? ' · Alpha' : ''}
                </span>
              </div>
              <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">{(b.role ?? '').split(';')[0]}</p>
              <p className="mt-2 text-[11px] text-slate-300">
                <span className="capitalize">{b.status}</span> ·{' '}
                {b.last_seen_utc ? (
                  <>
                    last seen <span className="tabular-nums">{fmtMt(b.last_seen_utc)}</span>{' '}
                    <span className="text-slate-500">({relative(b.last_seen_utc, now)})</span>
                  </>
                ) : (
                  <span className="text-slate-500">no heartbeat stamped yet</span>
                )}
              </p>
              {b.last_note && <p className="mt-1 line-clamp-2 text-[10px] text-slate-500">{b.last_note}</p>}
            </div>
          );
        })}
      </div>
    </GlassCard>
  );
}
