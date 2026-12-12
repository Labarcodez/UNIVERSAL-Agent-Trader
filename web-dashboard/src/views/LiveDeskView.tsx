import { HeartbeatPanel } from '../components/HeartbeatPanel';
import { LeaderboardMini } from '../components/LeaderboardMini';
import { RegimeStrip } from '../components/RegimeStrip';
import { SignalsPanel } from '../components/SignalsPanel';
import { StackBanner } from '../components/StackBanner';
import type { DashboardData } from '../types/dashboard';
import type { LiveFeeds } from '../types/live';

interface Props {
  data: DashboardData;
  feeds: LiveFeeds;
  errors: string[];
  now: number;
}

export function LiveDeskView({ data, feeds, errors, now }: Props) {
  return (
    <div className="space-y-4">
      {errors.length > 0 && (
        <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
          Some feeds failed to load: {errors.join(' · ')}
        </p>
      )}
      <RegimeStrip marks={feeds.marks} schedule={data.schedule} />
      <StackBanner now={now} schedule={data.schedule} />
      <SignalsPanel queue={feeds.signals} now={now} />
      <HeartbeatPanel feeds={feeds} now={now} />
      <LeaderboardMini board={feeds.leaderboard} />
    </div>
  );
}
