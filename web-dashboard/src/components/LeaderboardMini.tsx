import { fmtMt } from '../lib/time';
import { formatSignedUsd } from '../lib/format';
import type { Leaderboard } from '../types/live';
import { GlassCard } from './GlassCard';

export function LeaderboardMini({ board }: { board: Leaderboard | null }) {
  const bots = [...(board?.bots ?? [])].sort(
    (a, b) => (b.desk_score ?? 0) - (a.desk_score ?? 0) || (b.total_pnl_usd ?? 0) - (a.total_pnl_usd ?? 0),
  );
  return (
    <GlassCard
      title="5-Bot Risk/Reward Leaderboard"
      subtitle={
        board
          ? `bot_leaderboard.json rev ${board.rev ?? '—'} · ${fmtMt(board.updated_utc)} · $${(board.sleeve_equity_usd ?? 0).toLocaleString()} sleeve each`
          : 'Waiting for bot_leaderboard.json…'
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-xs">
          <thead className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-500">
            <tr>
              <th className="px-2 py-2 text-left">Bot</th>
              <th className="px-2 py-2 text-left">Tier</th>
              <th className="px-2 py-2 text-right">Closed</th>
              <th className="px-2 py-2 text-right">Open</th>
              <th className="px-2 py-2 text-right">Win %</th>
              <th className="px-2 py-2 text-right">Total P&amp;L</th>
              <th className="px-2 py-2 text-right">Risk ×</th>
            </tr>
          </thead>
          <tbody>
            {bots.map((b) => (
              <tr key={b.name} className="border-b border-slate-800/60">
                <td className="px-2 py-2 font-semibold text-white">{b.name}</td>
                <td className="px-2 py-2 text-slate-300">{b.tier_label ?? '—'}</td>
                <td className="tabular-nums px-2 py-2 text-right">{b.closed}</td>
                <td className="tabular-nums px-2 py-2 text-right">{b.open}</td>
                <td className="tabular-nums px-2 py-2 text-right">{Number(b.win_rate_pct ?? 0).toFixed(1)}</td>
                <td className="tabular-nums px-2 py-2 text-right text-slate-200">{formatSignedUsd(Number(b.total_pnl_usd ?? 0))}</td>
                <td className="tabular-nums px-2 py-2 text-right">{(b.risk_multiplier ?? 1).toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </GlassCard>
  );
}
