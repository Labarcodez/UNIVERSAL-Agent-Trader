import { FreshnessBadge } from '../components/FreshnessBadge';
import { HeartbeatPanel } from '../components/HeartbeatPanel';
import { LeaderboardMini } from '../components/LeaderboardMini';
import { RegimeStrip } from '../components/RegimeStrip';
import { SignalsPanel } from '../components/SignalsPanel';
import { StackBanner } from '../components/StackBanner';
import type { DashboardData } from '../types/dashboard';
import type { LiveFeeds, LivePrices, PriceStatus } from '../types/live';

interface Props {
  data: DashboardData;
  feeds: LiveFeeds;
  errors: string[];
  now: number;
  /** Optional live-layer props (from useLiveFeeds / useDashboardData). Omitted = no freshness row. */
  livePrices?: LivePrices;
  priceStatus?: PriceStatus;
  deskAsOf?: string | null;
  dashboardError?: string | null;
}

export function LiveDeskView({ data, feeds, errors, now, livePrices, priceStatus, deskAsOf, dashboardError }: Props) {
  return (
    <div className="space-y-4">
      {livePrices && (
        <FreshnessBadge
          livePrices={livePrices}
          deskAsOf={deskAsOf ?? feeds.marks?.as_of_utc}
          now={now}
          priceStatus={priceStatus}
          fetchFailed={Boolean(dashboardError)}
        />
      )}
      {dashboardError && (
        <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          Dashboard data refresh failed, showing the last good copy: {dashboardError}
        </p>
      )}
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
