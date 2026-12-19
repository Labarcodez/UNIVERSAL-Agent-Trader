#!/usr/bin/env python3
"""UNIVERSAL-Agent-Trader desk: deterministic pre-trade sizing + paper-execution engine.

PAPER_ONLY. Stdlib only. Never places, previews, or routes a real order.

Subcommands
  size-check   Tier-aware sizing + hard risk gates (risk_policy.md v0.3 + ops/bot_rewards_policy.md v1.0.1).
  open-paper   size-check (refuses on VETO) -> flock-atomic append of an 'open' row to paper-trade-book.csv
               -> 'entry' event in ops/execution_log.json.
  close-paper  flock-atomic close of an open trade id at --exit-price/--exit-reason (net of 5 bps entry +
               5 bps exit slippage) -> 'exit' event in ops/execution_log.json [--run-pipeline].
  check-stops  Compare every open row to live-marks.json: stop breach, TP1 hit, 24h crypto time stop, missing mark.

Cost model (per unit, round trip)        cost = entry * (spread_bps + 10) / 10000   (5 bps entry + 5 bps exit slippage)
Cost drag                                cost_drag_pct = 100 * cost / risk_per_unit
Net post-cost R:R to TP1                 net_rr_tp1 = (reward_per_unit - cost) / (risk_per_unit + cost)
Size (risk_policy.md section 2 formula)  qty = allowed_risk_usd / (risk_per_unit + cost)       (options: floor contracts)

Hard VETOs (any one blocks):
  crypto short (Robinhood spot is long-only) | short option / naked premium | equity short without --shortable
  cost drag > 20% | net R:R to TP1 < 1.50 | spread > cap (crypto 50 bps, equity 25 bps, option 500 bps of mid +
  $0.05/$0.03 absolute when mid < $3/$0.50) | stop outside 0.50%-3.00% band (equity/crypto) | price < $1.00 |
  tier HALT (0.00x) | unknown bot or strategy tag not in the bot's batches | desk/asset-class/bot open-risk
  headroom exhausted | desk (12) / RL-X (6) / bot-tier concurrent position cap | duplicate open symbol |
  options contracts < 1 (NOT-EXECUTABLE-SMALL-ACCOUNT) | non-finite inputs |
  risk_policy.md section 4 tripwires: Tier 1 daily loss <= -$100 (MT day realized + unrealized) and Tier 3 drawdown
  <= -$500 HALT all new entries; Tier 2 rolling-5d <= -$250 halves risk and caps desk open risk at $50 |
  RL-1 (regular-session) entries after 15:00 ET or on weekends (risk_policy.md section 5.3).
MODES (2026-12-19): everything above describes STRICT mode. In FREE mode (the committed default, claude/desk_mode.json) every
gate above is a warning in the JSON output, the bot chooses its own risk with --risk-usd, and only data-validity checks refuse
(non-finite numbers, invalid side/class, levels on the wrong side of entry, unknown bot, risk <= 0, a missing journal plan, two
unreflected closed trades). See claude/ops/FREE-PLAY-2026-12-19.md. DESK_MODE=strict restores the rulebook.
check-stops flags: STOP_BREACH | TP1_HIT | TIME_STOP (crypto 24h) | EOD_FLATTEN (RL-1 equity/option at/after 15:55 ET
  or held past its entry session) | NO_MARK | NO_STOP (position without a protective stop = integrity breaker) |
  STALE_MARKS (live-marks.json older than one missed hourly cycle).
The 1.50 net-R:R and 25 bps equity-spread desk gates are deliberate tightenings of risk_policy.md section 1
(0.90 / 0.80%-0.50%), allowed any time under section 8.
"""
import argparse, csv, fcntl, io, json, math, os, re, subprocess, sys, datetime as dt
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
# Data files: $JARVIS_DESK_DATA first, then the original desk layout, then the web-dashboard/public/data mirror in a clone.
DEFAULT_BOOK = DP.input_path("paper-trade-book.csv", DESK)
DEFAULT_LEADERBOARD = DP.input_path("bot_leaderboard.json", HERE)
DEFAULT_EXEC_LOG = DP.input_path("execution_log.json", HERE)
DEFAULT_MARKS = DP.input_path("live-marks.json", DESK)
DESK_MODE_FILE = os.path.join(DESK, "desk_mode.json")
UTC = dt.timezone.utc
try:
    from zoneinfo import ZoneInfo
    MT = ZoneInfo("America/Denver")
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    MT = dt.timezone(dt.timedelta(hours=-7))
    ET = dt.timezone(dt.timedelta(hours=-5))

def desk_mode():
    """'free' (default) or 'strict'. Precedence: $DESK_MODE, then claude/desk_mode.json, then 'free'.
    free   = the desk's own judgment: every numeric gate (stop band, spread, cost drag, net R:R, caps, tiers, tripwires, HALT,
             session windows, notional) is reported as a WARNING and never blocks; the bot chooses its own risk. Only
             data-validity checks still refuse (see size_check). Paper only in both modes.
    strict = the old rulebook (risk_policy.md v0.3 / bot_rewards_policy.md): gates VETO."""
    m = os.environ.get("DESK_MODE", "").strip().lower()
    if not m:
        try:
            with open(DESK_MODE_FILE) as fh:
                m = str(json.load(fh).get("mode", "")).strip().lower()
        except (OSError, ValueError, AttributeError):
            m = ""
    return m if m in ("free", "strict") else "free"


BOOK_HEADER = ["id", "batch", "asset_class", "symbol", "side", "status", "opened_utc", "closed_utc", "entry",
               "mark_or_exit", "qty", "pnl_usd", "r", "reason", "pnl_pct", "cum_pnl_usd", "seq"]

# ---- risk_policy.md v0.3 / bot_rewards_policy.md v1.0.1 (must mirror ops/build_leaderboard.py) ----
REF_EQUITY = 10000.0
HARD_CAP = {"RL-1": 25.0, "RL-X": 10.0}                 # section 1 max risk per trade
BASE = {"RL-1": 16.0, "RL-X": 6.0, "options": 16.0}     # section 10 Tier 1 base unit
MAX_NOTIONAL = {"RL-1": 2000.0, "RL-X": 1000.0}         # section 1 max notional per trade
DESK_MAX_OPEN_RISK = 100.0                              # section 1 / 3: 1.00% total open risk
ASSET_CLASS_MAX_OPEN_RISK = 75.0                        # section 3.2: 0.75% per asset class
DESK_MAX_CONCURRENT = 12
RLX_MAX_CONCURRENT = 6
TIER_MULT = {"HALT": 0.0, "TIER_0": 0.5, "TIER_1": 1.0, "TIER_2": 1.25, "TIER_3": 1.5}
TIER_MAX_POS = {"HALT": 0, "TIER_0": 1, "TIER_1": 2, "TIER_2": 3, "TIER_3": 4}
TIER_OPEN_RISK = {"HALT": 0.0, "TIER_0": 16.0, "TIER_1": 32.0, "TIER_2": 40.0, "TIER_3": 48.0}
SLIPPAGE_BPS_PER_SIDE = 5.0
ROUND_TRIP_SLIPPAGE_BPS = 2 * SLIPPAGE_BPS_PER_SIDE
MAX_COST_DRAG_PCT = 20.0
MIN_NET_RR_TP1 = 1.50
SPREAD_CAP_BPS = {"crypto": 50.0, "equity": 25.0, "option": 500.0}
STOP_BAND_PCT = (0.50, 3.00)
MIN_PRICE = 1.00
CRYPTO_TIME_STOP_HOURS = 24.0
EXPLORATORY_MULT = 0.5             # --exploratory: risk is capped at half of Tier 1 (never raised), whatever the bot's tier
EXPLORATORY_MAX_CONCURRENT = 2     # desk-wide cap on open exploratory positions
# risk_policy.md section 4 tripwires (realized + unrealized, $10k reference equity)
TIER1_DAILY_LOSS_USD = -100.0
TIER2_ROLLING_LOSS_USD = -250.0
TIER2_OPEN_RISK_CAP_USD = 50.0
TIER3_DRAWDOWN_USD = -500.0
RL1_ENTRY_CUTOFF_ET_MIN = 15 * 60          # no new RL-1 trades after 15:00 ET
RL1_FLATTEN_ET_MIN = 15 * 60 + 55          # RL-1 intraday positions flat by 15:55 ET (13:55 MST)
STALE_MARKS_SECONDS = 3600                 # one missed hourly desk cycle: stops can no longer be trusted
OPTION_MULTIPLIER = 100.0

ALPHA = {"V.I.S.I.O.N": ["VI-ORB", "VI-VWAP", "VI-HOD"], "A.T.H.E.N.A": ["PA"], "A.P.O.L.L.O": ["AP", "AP-CRYPTO"],
         "H.E.R.M.E.S": ["HM-EXT"], "P.L.A.T.O": ["PL"]}
ID_PREFIX = {"V.I.S.I.O.N": "VI", "A.T.H.E.N.A": "PA", "A.P.O.L.L.O": "AP", "H.E.R.M.E.S": "HM", "P.L.A.T.O": "PL"}
TAG_ALIASES = {"TRACK A": "PL", "TRACK B": "PL", "PL-TRACK-A": "PL"}   # P.L.A.T.O research tracks book under batch PL
BOOK_CLASS = {"equity": "stock", "option": "option", "crypto": "crypto"}
CLASS_FROM_BOOK = {"stock": "equity", "equity": "equity", "etf": "equity", "option": "option", "crypto": "crypto"}
EXIT_LABEL = {"STOP": "stop", "TP1": "TP1", "TIME_STOP": "time stop", "EOD_FLATTEN": "time stop (EOD flatten)",
              "MANUAL": "manual exit"}


class EngineError(Exception):
    pass


def now_utc():
    return dt.datetime.now(UTC)


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    if not isinstance(s, str) or not s:
        return None
    try:
        if "T" not in s:
            return dt.datetime.fromisoformat(s + "T00:00:00+00:00")
        s2 = s.replace("Z", "+00:00")
        m = re.match(r"^(.*T\d\d:\d\d:\d\d)\.(\d+)(.*)$", s2)   # trim >6 fractional digits (Robinhood nanos)
        if m:
            s2 = m.group(1) + "." + m.group(2)[:6] + m.group(3)
        t = dt.datetime.fromisoformat(s2)
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(UTC)
    except ValueError:
        return None


def fnum(v, default=0.0):
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def canon_symbol(sym, asset_class=""):
    """Duplicate-position key: BTC / BTC-USD / BTC/USD / BTCUSD are one crypto underlying; an option's key is its
    underlying (first token of 'SPY 261218C00600000'); equities are the plain upper-case ticker."""
    s = (sym or "").strip().upper()
    ac = CLASS_FROM_BOOK.get((asset_class or "").lower(), (asset_class or "").lower())
    if ac == "crypto" or re.search(r"[-/](USD|USDT|USDC)$", s):
        s = re.sub(r"[-/ ]?(USDT|USDC|USD)$", "", s) if len(s) > 3 else s
    elif ac == "option":
        s = s.split()[0] if s.split() else s
    return s


def to_et_minutes(t):
    e = t.astimezone(ET)
    return e, e.hour * 60 + e.minute + e.second / 60.0


def r2(x): return round(x + 0.0, 2)


# ------------------------------------------------------------------ io helpers
@contextmanager
def locked(path):
    """Exclusive fcntl.flock on <path>.lock (same convention as ops/bus_write.py)."""
    with open(path + ".lock", "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def read_book(path):
    with open(path, newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != BOOK_HEADER:
            raise EngineError("paper-trade-book.csv header mismatch: %s" % rd.fieldnames)
        return list(rd)


def write_book(path, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=BOOK_HEADER, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in BOOK_HEADER})
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        f.write(buf.getvalue())
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


META_RE = re.compile(r"(\w+)=([^|]*)")


def parse_meta(reason):
    """Open-row metadata lives in the reason column: 'open | tag=VI-ORB | stop=.. | tp1=.. | risk_usd=..'."""
    return {k: v.strip() for k, v in META_RE.findall(reason or "")}


def row_risk_usd(row):
    m = parse_meta(row.get("reason"))
    if "risk_usd" in m:
        return fnum(m["risk_usd"])
    stop = fnum(m.get("stop"), None) if m.get("stop") else None
    if stop is None:
        return 0.0
    mult = OPTION_MULTIPLIER if row.get("asset_class") == "option" else 1.0
    return abs(fnum(row["entry"]) - stop) * fnum(row["qty"]) * mult


# ------------------------------------------------------------------ leaderboard
def bot_entry(leaderboard, bot):
    for b in leaderboard.get("bots", []):
        if b.get("name") == bot and b.get("kind", "active_bot") == "active_bot":
            return b
    return None


def resolve_batch(bot, tag):
    t = (tag or "").strip()
    batch = TAG_ALIASES.get(t.upper(), t)
    if batch.upper().startswith("PA-") or batch.upper() == "PA":
        batch = "PA"
    return batch


# ------------------------------------------------------------------ desk tripwires (risk_policy.md section 4)
def desk_tripwires(book_rows, now):
    """Tier 1 daily loss / Tier 2 rolling-5d / Tier 3 drawdown from the book (mirrors pipeline_status.py)."""
    today = now.astimezone(MT).date()
    cutoff = now - dt.timedelta(days=7)          # 5 trading days ~ 7 calendar days (same window as build_leaderboard.py)
    closed = [r for r in book_rows if r.get("status") == "closed"]
    opens = [r for r in book_rows if r.get("status") == "open"]
    unreal = sum(fnum(r.get("pnl_usd")) for r in opens)
    day_real = window_real = 0.0
    for r in closed:
        c = r.get("closed_utc") or ""
        t = parse_ts(c)
        if t is None:
            continue
        p = fnum(r.get("pnl_usd"))
        if t > now:
            continue                                 # a close stamped after the evaluation clock is not yet history
        if len(c) > 10 and t.astimezone(MT).date() == today:   # date-only stamps are ambiguous: excluded from the day sum
            day_real += p
        if t >= cutoff:
            window_real += p
    cum = peak = mdd = 0.0
    for r in sorted((r for r in closed), key=lambda r: fnum(r.get("seq"))):
        cum += fnum(r.get("pnl_usd")); peak = max(peak, cum); mdd = min(mdd, cum - peak)
    if opens:
        cum += unreal; peak = max(peak, cum); mdd = min(mdd, cum - peak)
    day_total = round(day_real + unreal, 2)
    window_total = round(window_real + unreal, 2)
    return {"day_pnl_usd": day_total, "rolling_5d_pnl_usd": window_total, "drawdown_usd": round(mdd, 2),
            "tier1_halt": day_total <= TIER1_DAILY_LOSS_USD, "tier2_cut": window_total <= TIER2_ROLLING_LOSS_USD,
            "tier3_halt": mdd <= TIER3_DRAWDOWN_USD}


# ------------------------------------------------------------------ size-check
def size_check(bot, symbol, side, entry, stop, tp1, spread_bps, asset_class, strategy_tag,
               book_rows=None, leaderboard=None, profile=None, shortable=False, now=None, exploratory=False,
               mode=None, risk_usd=None):
    free = (mode or desk_mode()) == "free"
    reasons, notes, warnings = [], [], []

    def soft(msg):
        """A gate: blocks in strict mode, is only a warning in free mode."""
        (warnings if free else reasons).append(msg)
    side = (side or "").lower(); asset_class = (asset_class or "").lower(); symbol = (symbol or "").upper()
    entry, stop, tp1, spread_bps = float(entry), float(stop), float(tp1), float(spread_bps)
    now = now or now_utc()
    if not all(math.isfinite(x) for x in (entry, stop, tp1, spread_bps)):
        # NaN/inf would sail through every '<' comparison below and PASS: refuse up front
        return {"decision": "VETO", "reasons": ["entry/stop/tp1/spread_bps must be finite numbers"], "notes": [],
                "bot": bot, "symbol": symbol, "side": side, "asset_class": asset_class, "strategy_tag": strategy_tag,
                "qty": 0.0, "risk_usd": 0.0, "allowed_risk_usd": 0.0, "mode": "PAPER_ONLY"}
    book_rows = book_rows or []
    leaderboard = leaderboard or {}
    if risk_usd is not None:
        risk_usd = float(risk_usd)
        if not math.isfinite(risk_usd) or risk_usd <= 0:
            reasons.append("--risk-usd must be a finite number > 0 (got %r)" % risk_usd)

    if asset_class not in SPREAD_CAP_BPS:
        reasons.append("asset_class %r not in equity/option/crypto" % asset_class)
    if side not in ("long", "short"):
        reasons.append("side %r must be long|short" % side)

    # --- bot, tier, multiplier
    lb = bot_entry(leaderboard, bot)
    tier, mult, bot_max_pos, bot_open_budget = "UNKNOWN", 0.0, 0, 0.0
    if bot not in ALPHA:
        reasons.append("unknown alpha bot %r (expected one of %s)" % (bot, ", ".join(ALPHA)))
    elif lb is None:
        soft("%s missing from bot_leaderboard.json" % bot)
    else:
        tier = lb.get("tier", "UNKNOWN")
        if tier not in TIER_MULT:
            soft("unknown tier %r for %s" % (tier, bot))
        else:
            mult = TIER_MULT[tier]
            lbm = fnum(lb.get("risk_multiplier"), mult)
            if abs(lbm - mult) > 1e-9:
                notes.append("leaderboard risk_multiplier %.2f != tier table %.2f; using the lower" % (lbm, mult))
                mult = min(mult, lbm)
            bot_max_pos = int(min(TIER_MAX_POS[tier], fnum(lb.get("max_concurrent_positions"), TIER_MAX_POS[tier])))
            bot_open_budget = min(TIER_OPEN_RISK[tier], fnum(lb.get("open_risk_budget_usd"), TIER_OPEN_RISK[tier]))
        if tier == "HALT" or mult <= 0:
            soft("%s is HALT (0.00x): strict mode would refuse new entries until K.A.R.E.N + V.E.R.O.N.I.C.A clear it" % bot)
    batch = resolve_batch(bot, strategy_tag)
    if bot in ALPHA and batch not in ALPHA[bot]:
        if free:
            # the book attributes P&L to a bot by its batch column, so a free-form tag still needs one of the bot's batches
            fb = "AP-CRYPTO" if (asset_class == "crypto" and "AP-CRYPTO" in ALPHA[bot]) else ALPHA[bot][0]
            notes.append("strategy tag %r is not one of %s's batches %s: booked under batch %s, tag kept in the row" % (strategy_tag, bot, ALPHA[bot], fb))
            batch = fb
        else:
            reasons.append("strategy tag %r (batch %r) is not one of %s's batches %s" % (strategy_tag, batch, bot, ALPHA[bot]))

    if exploratory and free:
        notes.append("--exploratory has no effect in free mode (every trade is the bot's own risk choice)")
        exploratory = False
    if exploratory and mult > 0:
        if mult > EXPLORATORY_MULT:
            notes.append("EXPLORATORY: risk multiplier capped %.2fx -> %.2fx" % (mult, EXPLORATORY_MULT))
        mult = min(mult, EXPLORATORY_MULT)

    # --- profile
    if profile is None:
        profile = "RL-X" if (asset_class == "crypto" or batch == "HM-EXT") else "RL-1"
    if profile not in HARD_CAP:
        reasons.append("profile %r must be RL-1|RL-X" % profile); profile = "RL-X"

    # --- direction / venue rules
    if asset_class == "crypto" and side == "short":
        soft("crypto short: Robinhood spot crypto is long-only, so this result cannot be reproduced on the venue" if free else
             "crypto short HARD VETO: Robinhood spot crypto is long-only (risk_policy.md / bot_rewards_policy.md section 5)")
    if asset_class == "option" and side == "short":
        soft("short option: undefined-risk; the paper desk models long premium only" if free else
             "short option HARD VETO: defined-risk long premium only (risk_policy.md section 1.1)")
    if asset_class == "equity" and side == "short" and not shortable:
        soft("equity short requires venue-confirmed shortable: true (pass --shortable)")

    # --- regular-session entry window (risk_policy.md section 1 / 5.3: RL-1 enters no new trades after 15:00 ET)
    if profile == "RL-1" and asset_class in ("equity", "option"):
        et_now, et_min = to_et_minutes(now)
        if et_now.weekday() >= 5:
            soft("RL-1 is regular-session only: US equity market is closed on weekends (%s ET)" % et_now.strftime("%a %H:%M"))
        elif et_min > RL1_ENTRY_CUTOFF_ET_MIN:
            soft("RL-1 entry cutoff: %s ET is after 15:00 ET (no new regular-session trades)" % et_now.strftime("%H:%M"))

    # --- desk tripwires (risk_policy.md section 4)
    trip = desk_tripwires(book_rows, now)
    if trip["tier1_halt"]:
        soft("Tier 1 daily-loss HALT: MT-day P&L $%.2f <= -$100.00; no new entries until the next session" % trip["day_pnl_usd"])
    if trip["tier3_halt"]:
        soft("Tier 3 FULL DESK HALT: drawdown $%.2f <= -$500.00; needs Risk Manager + William sign-off" % trip["drawdown_usd"])
    desk_cap = DESK_MAX_OPEN_RISK
    if trip["tier2_cut"]:
        desk_cap = TIER2_OPEN_RISK_CAP_USD
        notes.append("Tier 2 rolling-5d loss $%.2f <= -$250.00: risk halved and desk open-risk capped at $50" % trip["rolling_5d_pnl_usd"])

    # --- geometry
    mult_unit = OPTION_MULTIPLIER if asset_class == "option" else 1.0
    if entry <= 0:
        reasons.append("entry must be > 0")
        entry = 1e-12
    long_ = side != "short"
    if asset_class == "option":
        if not (0 <= stop < entry < tp1):
            reasons.append("option premium levels must satisfy 0 <= stop < entry < tp1")
        risk_per_unit = entry            # section 1.1: size off 100% of premium paid
    else:
        ok = (stop < entry < tp1) if long_ else (tp1 < entry < stop)
        if not ok:
            reasons.append("levels invalid for %s: need %s" % (side, "stop < entry < tp1" if long_ else "tp1 < entry < stop"))
        risk_per_unit = abs(entry - stop)
        stop_pct = 100 * risk_per_unit / entry
        if not (STOP_BAND_PCT[0] <= stop_pct <= STOP_BAND_PCT[1]):
            soft("stop distance %.3f%% outside %.2f%%-%.2f%% band (risk_policy.md section 1)" % (stop_pct, STOP_BAND_PCT[0], STOP_BAND_PCT[1]))
        if entry < MIN_PRICE:
            soft("entry $%.4f < $1.00 minimum instrument price" % entry)
    reward_per_unit = abs(tp1 - entry)

    # --- spread & costs
    cap = SPREAD_CAP_BPS.get(asset_class, 0.0)
    if profile == "RL-X" and asset_class == "equity":
        cap = min(cap, 50.0)
    if spread_bps < 0:
        reasons.append("spread_bps must be >= 0")
    if spread_bps > cap:
        soft("spread %.2f bps > %s cap %.0f bps" % (spread_bps, asset_class, cap))
    if asset_class == "option":
        abs_spread = entry * spread_bps / 1e4
        lim = 0.03 if entry < 0.50 else (0.05 if entry < 3.00 else None)
        if lim is not None and abs_spread > lim + 1e-12:
            soft("option spread $%.3f > $%.2f absolute cap for mid < $%s" % (abs_spread, lim, "0.50" if lim == 0.03 else "3.00"))
    rt_cost_bps = spread_bps + ROUND_TRIP_SLIPPAGE_BPS
    cost = entry * rt_cost_bps / 1e4
    cost_drag_pct = 100 * cost / risk_per_unit if risk_per_unit > 0 else float("inf")
    net_rr = (reward_per_unit - cost) / (risk_per_unit + cost) if (risk_per_unit + cost) > 0 else float("-inf")
    if cost_drag_pct > MAX_COST_DRAG_PCT:
        soft("cost drag %.2f%% > %.0f%% cap (round trip %.2f bps = spread %.2f + 10 slippage)" % (cost_drag_pct, MAX_COST_DRAG_PCT, rt_cost_bps, spread_bps))
    tp1_drag_pct = 100 * cost / reward_per_unit if reward_per_unit > 0 else float("inf")
    if asset_class == "option" and tp1_drag_pct > MAX_COST_DRAG_PCT:
        soft("option costs %.2f%% of TP1 distance > 20%% (risk_policy.md section 1.1)" % tp1_drag_pct)
    if net_rr < MIN_NET_RR_TP1:
        soft("net post-cost R:R to TP1 %.3f < %.2f" % (net_rr, MIN_NET_RR_TP1))

    # --- risk budget & exposure headroom
    base_key = "options" if asset_class == "option" else profile
    allowed = min(BASE[base_key] * mult, HARD_CAP[profile])
    if trip["tier2_cut"]:
        allowed *= 0.5
    tier_allowed = allowed
    if free:
        # the bot chooses its own risk; with no choice made it defaults to the old Tier-1 base unit
        allowed = risk_usd if risk_usd is not None else BASE[base_key]
        if allowed > 0.02 * REF_EQUITY:
            warnings.append("chosen risk $%.2f is %.2f%% of the $%d paper bankroll; it is allowed, and learn.py scores the outcome"
                            % (allowed, 100 * allowed / REF_EQUITY, REF_EQUITY))
    elif risk_usd is not None and risk_usd < allowed:
        notes.append("risk lowered to the requested --risk-usd $%.2f" % risk_usd)
        allowed = risk_usd
    opens = [r for r in book_rows if r.get("status") == "open"]
    desk_open = sum(row_risk_usd(r) for r in opens)
    class_open = sum(row_risk_usd(r) for r in opens if CLASS_FROM_BOOK.get(r.get("asset_class"), r.get("asset_class")) == asset_class)
    bot_batches = set(ALPHA.get(bot, []))
    bot_opens = [r for r in opens if r.get("batch") in bot_batches]
    bot_open = sum(row_risk_usd(r) for r in bot_opens)
    rlx_opens = [r for r in opens if parse_meta(r.get("reason")).get("profile") == "RL-X"]
    heads = {"desk": desk_cap - desk_open, "asset_class": ASSET_CLASS_MAX_OPEN_RISK - class_open,
             "bot_tier_budget": bot_open_budget - bot_open}
    head = min(heads.values())
    if free:
        if allowed > 0 and head < allowed:
            warnings.append("above the old open-risk headroom (%s); not enforced in free mode" % ", ".join("%s $%.2f" % (k, v) for k, v in heads.items()))
    elif allowed > 0 and head < allowed:
        if head <= 0:
            reasons.append("open-risk headroom exhausted (%s)" % ", ".join("%s $%.2f" % (k, v) for k, v in heads.items()))
        else:
            notes.append("risk clipped from $%.2f to $%.2f by open-risk headroom" % (allowed, head))
        allowed = max(0.0, head)
    if len(opens) >= DESK_MAX_CONCURRENT:
        soft("desk concurrent cap %d reached" % DESK_MAX_CONCURRENT)
    if profile == "RL-X" and len(rlx_opens) >= RLX_MAX_CONCURRENT:
        soft("RL-X concurrent cap %d reached" % RLX_MAX_CONCURRENT)
    if lb is not None and tier in TIER_MULT and len(bot_opens) >= bot_max_pos:
        soft("%s %s concurrent cap %d reached (%d open)" % (bot, tier, bot_max_pos, len(bot_opens)))
    if exploratory:
        n_expl = sum(1 for r in opens if parse_meta(r.get("reason")).get("exploratory") == "1")
        if n_expl >= EXPLORATORY_MAX_CONCURRENT:
            reasons.append("exploratory concurrent cap %d reached (%d open)" % (EXPLORATORY_MAX_CONCURRENT, n_expl))
    key = canon_symbol(symbol, asset_class)
    if any(canon_symbol(r.get("symbol", ""), r.get("asset_class", "")) == key for r in opens):
        soft("duplicate symbol: %s already open (max 1 per underlying)" % symbol)

    # --- quantity
    allowed = round(allowed, 2)
    per_unit_total = (risk_per_unit + cost) * mult_unit
    if asset_class == "option":
        qty = float(int(allowed // per_unit_total)) if per_unit_total > 0 else 0.0
        if qty < 1 and allowed > 0:
            if free:
                qty = 1.0
                warnings.append("1 contract costs $%.2f premium+costs, more than the chosen risk $%.2f: booked as 1 contract" % (per_unit_total, allowed))
            else:
                reasons.append("NOT-EXECUTABLE-SMALL-ACCOUNT: $%.2f risk < 1 contract ($%.2f premium+costs)" % (allowed, per_unit_total))
    else:
        qty = (int(allowed / per_unit_total * 1e4) / 1e4) if per_unit_total > 0 else 0.0
    notional = qty * entry * mult_unit
    ncap = MAX_NOTIONAL[profile]
    if free and notional > ncap:
        warnings.append("notional $%.0f is above the old %s cap $%.0f and %.0f%% of the paper bankroll; not enforced in free mode"
                        % (notional, profile, ncap, 100 * notional / REF_EQUITY))
    elif notional > ncap and entry > 0:
        new_qty = float(int(ncap / (entry * mult_unit))) if asset_class == "option" else int(ncap / (entry * mult_unit) * 1e4) / 1e4
        notes.append("qty clipped %.4f -> %.4f by %s max notional $%.0f" % (qty, new_qty, profile, ncap))
        qty = new_qty
        notional = qty * entry * mult_unit
    risk_usd = qty * per_unit_total
    if qty <= 0 and not reasons:
        reasons.append("computed qty is 0")

    def fin(x, nd):
        return round(x, nd) if x not in (float("inf"), float("-inf")) else None

    return {
        "decision": "VETO" if reasons else "PASS",
        "reasons": reasons,
        "notes": notes, "warnings": warnings, "free_mode": free,
        "bot": bot, "symbol": symbol, "side": side, "asset_class": asset_class,
        "strategy_tag": strategy_tag, "batch": batch, "profile": profile,
        "tier": tier, "risk_multiplier": mult, "exploratory": bool(exploratory),
        "tier_risk_usd": round(tier_allowed, 2),
        "allowed_risk_usd": allowed,
        "qty": qty,
        "notional_usd": round(notional, 2),
        "risk_usd": round(risk_usd, 2),
        "entry": entry, "stop": stop, "tp1": tp1, "spread_bps": spread_bps,
        "risk_per_unit": round(risk_per_unit, 8),
        "round_trip_cost_bps": round(rt_cost_bps, 4),
        "round_trip_cost_per_unit": round(cost, 8),
        "cost_drag_pct": fin(cost_drag_pct, 2),
        "net_rr_tp1": fin(net_rr, 3),
        "open_risk_usd": {"desk": round(desk_open, 2), "asset_class": round(class_open, 2), "bot": round(bot_open, 2)},
        "tripwires": trip,
        "policy": ("FREE MODE: only data-validity checks refuse; every old gate is a warning (claude/ops/FREE-PLAY-2026-12-19.md)" if free else
                   "risk_policy.md v0.3 + ops/bot_rewards_policy.md v1.0.1 (desk gates: net R:R >= 1.50, cost drag <= 20%)"),
        "mode": "PAPER_ONLY",
    }


# ------------------------------------------------------------------ execution log
def append_exec_log(path, item, actor):
    with locked(path):
        if os.path.exists(path):
            d = load_json(path)
        else:
            d = {"schema_version": "1.0", "queue": "execution_log", "updated_utc": item["logged_utc"], "updated_by": actor,
                 "rev": 0, "mode": "PAPER_ONLY", "stage": 5, "writers": ["H.O.M.E.R"], "consumers": ["K.A.R.E.N", "J.A.R.V.I.S"], "items": []}
        items = d.setdefault("items", [])
        if any(i.get("id") == item["id"] for i in items):
            raise EngineError("execution_log already has id %s" % item["id"])
        items.append(item)
        d["rev"] = int(d.get("rev", 0)) + 1
        d["updated_utc"] = item["logged_utc"]
        d["updated_by"] = actor
        d["note"] = "Paper fills logged by ops/trade_engine.py (5 bps per-side slippage model)."
        atomic_json(path, d)
        return d["rev"]


def exec_log_has(path, item_id):
    if not os.path.exists(path):
        return False
    with locked(path):
        return any(i.get("id") == item_id for i in load_json(path).get("items", []))


def next_trade_id(rows, bot):
    pref = ID_PREFIX.get(bot, "PT") + "-"
    n = 0
    for r in rows:
        if r["id"].startswith(pref):
            try:
                n = max(n, int(r["id"][len(pref):]))
            except ValueError:
                pass
    return "%s%03d" % (pref, n + 1)


def _journal():
    import trade_journal as TJ
    return TJ


def open_paper(args):
    book, lbp, logp = args.book_csv, args.leaderboard_json, args.exec_log_json
    leaderboard = load_json(lbp)
    free = (args.mode or desk_mode()) == "free"
    jpath = args.journal_jsonl
    plan_ev, jevents = None, []
    if free or args.journal_id:
        TJ = _journal()
        jpath = jpath or TJ.DEFAULT_JOURNAL
        try:
            jevents = TJ.read_events(jpath)
            plan_ev = TJ.check_plan_for_open(args.journal_id, args.bot, args.symbol, args.side, jevents) if (free or args.journal_id) else None
        except TJ.JournalError as e:
            return 2, {"action": "open-paper", "result": "REFUSED", "reason": "journal: " + str(e)}
    if free and not args.proposal_id:
        args.proposal_id = args.journal_id
    if not free and not args.proposal_id:
        raise EngineError("--proposal-id is required in strict mode (an approved proposals_queue id)")
    opened = parse_ts(args.opened_utc) if args.opened_utc else now_utc()
    if opened is None:
        raise EngineError("--opened-utc %r is not an ISO-8601 timestamp" % args.opened_utc)
    with locked(book):
        rows = read_book(book)
        if free and jevents:
            pend = _journal().unreflected(rows, jevents, args.bot)
            if len(pend) >= _journal().MAX_UNREFLECTED:
                return 2, {"action": "open-paper", "result": "REFUSED",
                           "reason": "journal: %s has %d closed trades with no reflection (%s). Write them first: "
                                     "ops/trade_journal.py reflect --trade-id ID ...  (it is how the desk learns, not a risk limit)"
                                     % (args.bot, len(pend), ", ".join(t for t, _, _ in pend)),
                           "pending": [t for t, _, _ in pend]}
        chk = size_check(args.bot, args.symbol, args.side, args.entry, args.stop, args.tp1, args.spread_bps,
                         args.asset_class, args.strategy_tag, rows, leaderboard, args.profile, args.shortable, now=opened,
                         exploratory=args.exploratory, mode=("free" if free else "strict"), risk_usd=args.risk_usd)
        if chk["decision"] != "PASS":
            return 2, {"action": "open-paper", "result": "REFUSED", "size_check": chk}
        long_ = chk["side"] == "long"
        slip = SLIPPAGE_BPS_PER_SIDE / 1e4
        fill = round(chk["entry"] * (1 + slip if long_ else 1 - slip), 8)
        tid = next_trade_id(rows, args.bot)
        if exec_log_has(logp, "EX-%s-ENTRY" % tid):   # refuse BEFORE touching the book so book and log cannot diverge
            raise EngineError("execution_log already has EX-%s-ENTRY (id collision with a previous book); refusing to open" % tid)
        meta = ["open", "tag=" + args.strategy_tag, "bot=" + args.bot, "profile=" + chk["profile"],
                "stop=%s" % repr(chk["stop"]), "tp1=%s" % repr(chk["tp1"]), "risk_usd=%.2f" % chk["risk_usd"],
                "ref_entry=%s" % repr(chk["entry"]), "spread_bps=%s" % repr(chk["spread_bps"]),
                "proposal=" + args.proposal_id]
        if chk.get("exploratory"):
            meta.append("exploratory=1")
        if chk["asset_class"] == "crypto":
            meta.append("time_stop_utc=" + iso(opened + dt.timedelta(hours=args.time_stop_hours)))
        row = {"id": tid, "batch": chk["batch"], "asset_class": BOOK_CLASS[chk["asset_class"]], "symbol": chk["symbol"],
               "side": chk["side"], "status": "open", "opened_utc": iso(opened), "closed_utc": "", "entry": "%.8g" % fill,
               "mark_or_exit": "%.8g" % fill, "qty": "%.4f" % chk["qty"] if chk["asset_class"] != "option" else "%d" % chk["qty"],
               "pnl_usd": "0.0", "r": "0.0", "reason": " | ".join(meta), "pnl_pct": "0.0", "cum_pnl_usd": "", "seq": ""}
        original_rows = [dict(r) for r in rows]
        rows.append(row)
        write_book(book, rows)
        if plan_ev is not None:
            try:      # link the plan to the trade BEFORE the execution log; a failure here rolls the book back
                _journal().append_event({"event": "open", "jid": plan_ev["jid"], "trade_id": tid, "bot": args.bot,
                                         "symbol": chk["symbol"], "side": chk["side"], "ts": iso(opened), "fill": fill,
                                         "qty": chk["qty"], "risk_usd": chk["risk_usd"], "warnings": chk.get("warnings", [])}, jpath)
            except Exception:
                write_book(book, original_rows)
                raise
    item = {"id": "EX-%s-ENTRY" % tid, "logged_utc": iso(opened), "proposal_id": args.proposal_id, "trade_id": tid,
            "event": "entry", "mode": "paper", "bot": args.bot, "symbol": chk["symbol"], "side": chk["side"],
            "asset_class": chk["asset_class"], "strategy_tag": args.strategy_tag, "qty": chk["qty"],
            "ref_price": chk["entry"], "fill_price": fill, "slippage_bps": SLIPPAGE_BPS_PER_SIDE, "stop": chk["stop"],
            "tp1": chk["tp1"], "risk_usd": chk["risk_usd"], "tier": chk["tier"], "risk_multiplier": chk["risk_multiplier"],
            "logged_by": "ops/trade_engine.py"}
    try:
        rev = append_exec_log(logp, item, args.bot + " via trade_engine.py")
    except Exception:
        with locked(book):          # roll the book back: a fill with no execution_log entry would break reconciliation
            write_book(book, original_rows)
        if plan_ev is not None:
            try:
                _journal().append_event({"event": "void", "jid": plan_ev["jid"], "trade_id": tid, "why": "execution_log write failed"}, jpath)
            except Exception:  # noqa: BLE001
                pass
        raise
    return 0, {"action": "open-paper", "result": "OPENED", "trade_id": tid, "row": row, "execution_log_rev": rev,
               "size_check": chk, "journal_id": plan_ev["jid"] if plan_ev else None,
               "after_close": ("ops/trade_journal.py reflect --trade-id %s ... (required before this bot's third open)" % tid) if plan_ev else None,
               "next": "H.O.M.E.R must refresh live-marks.json (open_summary/open_positions) before pipeline_status.py reconciles"}


def close_paper(args):
    book, logp = args.book_csv, args.exec_log_json
    reason_key = args.exit_reason.upper()
    if reason_key not in EXIT_LABEL:
        raise EngineError("--exit-reason must be one of %s" % ", ".join(EXIT_LABEL))
    closed_t = parse_ts(args.closed_utc) if args.closed_utc else now_utc()
    if closed_t is None:
        raise EngineError("--closed-utc %r is not an ISO-8601 timestamp" % args.closed_utc)
    if not math.isfinite(args.exit_price) or args.exit_price <= 0:
        raise EngineError("--exit-price must be a finite number > 0 (got %r)" % args.exit_price)
    with locked(book):
        rows = read_book(book)
        row = next((r for r in rows if r["id"] == args.trade_id), None)
        if row is None:
            raise EngineError("trade id %s not found" % args.trade_id)
        if row["status"] != "open":
            raise EngineError("trade %s is %s, not open" % (args.trade_id, row["status"]))
        meta = parse_meta(row["reason"])
        opened_t = parse_ts(row.get("opened_utc"))
        if opened_t is not None and closed_t < opened_t:
            raise EngineError("closed_utc %s is before opened_utc %s" % (iso(closed_t), row["opened_utc"]))
        if exec_log_has(logp, "EX-%s-EXIT" % args.trade_id):
            raise EngineError("execution_log already has EX-%s-EXIT; refusing to close" % args.trade_id)
        original_rows = [dict(r) for r in rows]
        long_ = row["side"] == "long"
        slip = SLIPPAGE_BPS_PER_SIDE / 1e4
        exit_ref = float(args.exit_price)
        exit_fill = exit_ref * (1 - slip if long_ else 1 + slip)
        entry = fnum(row["entry"]); qty = fnum(row["qty"])
        mult = OPTION_MULTIPLIER if row["asset_class"] == "option" else 1.0
        pnl = ((exit_fill - entry) if long_ else (entry - exit_fill)) * qty * mult
        risk = row_risk_usd(row)
        rmult = pnl / risk if risk > 0 else 0.0
        closed_rows = [r for r in rows if r["status"] == "closed" and r.get("seq")]
        last = max(closed_rows, key=lambda r: fnum(r["seq"]), default=None)
        seq = (fnum(last["seq"]) if last else 0.0) + 1.0
        cum = (fnum(last["cum_pnl_usd"]) if last else 0.0) + round(pnl, 2)
        tail = " | ".join(p.strip() for p in row["reason"].split("|")[1:])
        row.update({"status": "closed", "closed_utc": iso(closed_t), "mark_or_exit": "%.8g" % round(exit_fill, 8),
                    "pnl_usd": "%.2f" % round(pnl, 2), "r": "%.3f" % round(rmult, 3),
                    "reason": EXIT_LABEL[reason_key] + " | exit_ref=%s | " % repr(exit_ref) + tail,
                    "pnl_pct": "%.2f" % round(100 * pnl / (entry * qty * mult), 2) if entry * qty else "0.0",
                    "cum_pnl_usd": "%.2f" % round(cum, 2), "seq": "%.1f" % seq})
        write_book(book, rows)
    item = {"id": "EX-%s-EXIT" % args.trade_id, "logged_utc": iso(closed_t), "proposal_id": meta.get("proposal"),
            "trade_id": args.trade_id, "event": "exit", "mode": "paper", "bot": meta.get("bot"), "symbol": row["symbol"],
            "side": row["side"], "exit_reason": reason_key, "ref_price": exit_ref, "fill_price": round(exit_fill, 8),
            "slippage_bps": SLIPPAGE_BPS_PER_SIDE, "qty": qty, "pnl_usd": round(pnl, 2), "r": round(rmult, 3),
            "logged_by": "ops/trade_engine.py"}
    try:
        rev = append_exec_log(logp, item, str(meta.get("bot")) + " via trade_engine.py")
    except Exception:
        with locked(book):
            write_book(book, original_rows)
        raise
    out = {"action": "close-paper", "result": "CLOSED", "trade_id": args.trade_id, "row": row, "pnl_usd": round(pnl, 2),
           "r": round(rmult, 3), "execution_log_rev": rev}
    try:
        TJ = _journal()
        jpath = args.journal_jsonl or TJ.DEFAULT_JOURNAL
        jev = TJ.read_events(jpath) if os.path.exists(jpath) else []
        opn = next((e for e in jev if e.get("event") == "open" and e.get("trade_id") == args.trade_id), None)
        if opn:
            TJ.append_event({"event": "close", "jid": opn["jid"], "trade_id": args.trade_id, "bot": opn.get("bot"), "ts": iso(closed_t),
                             "exit_reason": reason_key, "exit_price": exit_ref, "exit_fill": round(exit_fill, 8),
                             "pnl_usd": round(pnl, 2), "r": round(rmult, 3)}, jpath)
            out["reflection_due"] = ("ops/trade_journal.py reflect --trade-id %s --thesis-verdict right|wrong|partly --luck-or-skill "
                                     "skill|luck|mixed --what-happened ... --what-worked ... --what-went-wrong ... --do-differently ... "
                                     "--lesson ..." % args.trade_id)
    except Exception as e:  # noqa: BLE001 - the book and execution log are already correct; never fail a close on the journal
        out["journal_warning"] = "close event not written (%s: %s); reflection is still due" % (type(e).__name__, e)
    if args.run_pipeline:
        p = subprocess.run([sys.executable, os.path.join(HERE, "pipeline_status.py"), "--no-write"], capture_output=True, text=True)
        out["pipeline_status"] = {"exit": p.returncode, "tail": p.stdout.strip().splitlines()[:3]}
    return 0, out


# ------------------------------------------------------------------ check-stops
def quote_for(marks, row):
    """Exit-side quote: open_positions[id] first, then reference_quotes by symbol. long -> bid, short -> ask."""
    long_ = row["side"] == "long"
    for o in marks.get("open_positions", []) or []:
        if o.get("id") == row["id"]:
            v = o.get("live_bid" if long_ else "live_ask")
            if v not in (None, ""):
                return fnum(v), "live-marks.open_positions[%s].%s" % (row["id"], "live_bid" if long_ else "live_ask")
    rq = marks.get("reference_quotes", {}) or {}
    for bucket in ("crypto", "equity_etf", "options"):
        for q in rq.get(bucket, []) or []:
            if str(q.get("symbol", "")).upper() == row["symbol"].upper():
                v = q.get("bid" if long_ else "ask") or q.get("mark") or q.get("last_ext_trade") or q.get("last_reg_trade")
                if v not in (None, ""):
                    return fnum(v), "live-marks.reference_quotes.%s[%s]" % (bucket, row["symbol"])
    return None, None


def check_stops(book_rows, marks, now=None):
    now = now or now_utc()
    mt0 = parse_ts(marks.get("as_of_utc"))
    marks_age = int((now - mt0).total_seconds()) if mt0 else None
    marks_stale = marks_age is None or marks_age > STALE_MARKS_SECONDS
    out = []
    for row in (r for r in book_rows if r["status"] == "open"):
        meta = parse_meta(row["reason"])
        stop = fnum(meta.get("stop"), None) if meta.get("stop") else None
        tp1 = fnum(meta.get("tp1"), None) if meta.get("tp1") else None
        mark, src = quote_for(marks, row)
        long_ = row["side"] == "long"
        flags = []
        if mark is not None and mark <= 0:
            mark = None            # a zero/negative quote is a feed fault, not a price
        if mark is None:
            flags.append("NO_MARK")
        else:
            if stop is not None and ((long_ and mark <= stop) or (not long_ and mark >= stop)):
                flags.append("STOP_BREACH")
            if tp1 is not None and ((long_ and mark >= tp1) or (not long_ and mark <= tp1)):
                flags.append("TP1_HIT")
        if stop is None or stop <= 0:
            flags.append("NO_STOP")        # risk_policy.md section 4 integrity breaker: no confirmed protective stop
        if marks_stale:
            flags.append("STALE_MARKS")
        ts = parse_ts(meta.get("time_stop_utc"))
        opened = parse_ts(row["opened_utc"])
        if row["asset_class"] in ("stock", "option", "equity", "etf") and meta.get("profile", "RL-1") == "RL-1" and opened is not None:
            n_et, n_min = to_et_minutes(now)
            o_et = opened.astimezone(ET)
            if o_et.date() < n_et.date() or (n_et.weekday() < 5 and n_min >= RL1_FLATTEN_ET_MIN):
                flags.append("EOD_FLATTEN")
        if row["asset_class"] == "crypto":
            if ts is None and opened is not None:
                ts = opened + dt.timedelta(hours=CRYPTO_TIME_STOP_HOURS)
            if ts is not None and now >= ts:
                flags.append("TIME_STOP")
        action = ("CLOSE STOP" if "STOP_BREACH" in flags else "CLOSE TP1" if "TP1_HIT" in flags else
                  "CLOSE TIME_STOP" if "TIME_STOP" in flags else "CLOSE EOD_FLATTEN" if "EOD_FLATTEN" in flags else
                  "P0 INTEGRITY: re-quote / halt entries" if ({"NO_MARK", "NO_STOP", "STALE_MARKS"} & set(flags)) else "HOLD")
        out.append({"id": row["id"], "symbol": row["symbol"], "side": row["side"], "asset_class": row["asset_class"],
                    "entry": fnum(row["entry"]), "stop": stop, "tp1": tp1, "mark": mark, "mark_source": src,
                    "time_stop_utc": iso(ts) if ts else None, "flags": flags, "action": action,
                    "dist_to_stop_pct": round(100 * ((mark - stop) if long_ else (stop - mark)) / mark, 3) if (mark and stop is not None) else None})
    return {"checked_utc": iso(now), "marks_as_of_utc": marks.get("as_of_utc"),
            "marks_age_seconds": marks_age, "marks_stale": bool(out) and marks_stale,
            "open_positions": len(out), "alerts": [p for p in out if p["flags"]], "positions": out,
            "action_required": any(p["flags"] for p in out), "mode": "PAPER_ONLY"}


# ------------------------------------------------------------------ fit (read-only planner)
def _up(x, nd=2):
    """Round UP to nd decimals with a half-unit margin (0.005 percentage points at nd=2), so a suggested distance clears the
    boundary instead of landing on it where float noise decides the gate."""
    f = 10 ** nd
    return math.ceil((x + 0.5 / f) * f - 1e-9) / f


def gate_fit(side, entry, spread_bps, asset_class, stop=None, room_price=None):
    """What stop and TP1 distance can pass size_check's geometry gates (stop band, spread cap, cost drag, net R:R) at this
    entry and spread? Read-only planning aid: uses the same constants as size_check, changes no threshold, and does not look at
    tiers, headroom or the book. A bot that finds its structural stop or its nearest target below these floors can skip the
    candidate at scan time instead of discovering the VETO afterwards."""
    side = (side or "").lower(); asset_class = (asset_class or "").lower()
    entry, spread_bps = float(entry), float(spread_bps)
    if not (math.isfinite(entry) and entry > 0 and math.isfinite(spread_bps) and spread_bps >= 0):
        raise EngineError("entry must be > 0 and spread_bps >= 0 (finite)")
    if side not in ("long", "short"):
        raise EngineError("side must be long|short")
    if asset_class not in SPREAD_CAP_BPS:
        raise EngineError("asset_class must be equity|option|crypto")
    long_ = side == "long"
    notes, blockers = [], []
    cap = SPREAD_CAP_BPS[asset_class]
    c_pct = (spread_bps + ROUND_TRIP_SLIPPAGE_BPS) / 100.0              # round-trip cost, % of entry
    drag_floor = c_pct * 100.0 / MAX_COST_DRAG_PCT                        # stop % at which drag == 20%
    min_stop = max(STOP_BAND_PCT[0], _up(drag_floor, 2))
    max_stop = STOP_BAND_PCT[1]
    if asset_class == "crypto" and not long_:
        blockers.append("crypto short is a hard veto (Robinhood spot crypto is long-only)")
    if asset_class == "option":
        blockers.append("fit does not model option premium sizing; use size-check")
    if entry < MIN_PRICE:
        blockers.append("entry %.4f < $%.2f minimum instrument price" % (entry, MIN_PRICE))
    if spread_bps > cap:
        blockers.append("spread %.2f bps > %s cap %.0f bps" % (spread_bps, asset_class, cap))
    if min_stop > max_stop:
        blockers.append("cost drag needs a stop of at least %.2f%% but the band tops out at %.2f%%: at %.1f bps spread no stop passes"
                        % (min_stop, max_stop, spread_bps))
    max_spread = round(MAX_COST_DRAG_PCT * max_stop - ROUND_TRIP_SLIPPAGE_BPS, 2)

    def min_tp_pct(stop_pct):                                           # net R:R >= 1.5  <=>  R >= 1.5 r + 2.5 c
        return _up(MIN_NET_RR_TP1 * stop_pct + (MIN_NET_RR_TP1 + 1.0) * c_pct, 2)

    def price(pct, up):
        return round(entry * (1 + pct / 100.0 if (up == long_) else 1 - pct / 100.0), 8)

    out = {"mode": "PAPER_ONLY", "side": side, "asset_class": asset_class, "entry": entry, "spread_bps": spread_bps,
           "round_trip_cost_pct": round(c_pct, 4), "spread_cap_bps": cap, "max_spread_bps_for_any_stop": max_spread,
           "stop_band_pct": list(STOP_BAND_PCT), "min_stop_pct": min_stop, "max_stop_pct": max_stop,
           "min_tp1_pct_at_min_stop": min_tp_pct(min_stop) if min_stop <= max_stop else None,
           "geometry_passes": False, "blockers": blockers, "notes": notes}
    if not blockers:
        out["suggested_stop"] = price(min_stop, False)
        out["suggested_min_tp1"] = price(min_tp_pct(min_stop), True)
    chosen = None
    if stop is not None:
        stop = float(stop)
        ok = (stop < entry) if long_ else (stop > entry)
        if not ok or not math.isfinite(stop):
            blockers.append("stop %.8g is on the wrong side of entry for a %s" % (stop, side))
        else:
            sp = 100.0 * abs(entry - stop) / entry
            out["your_stop_pct"] = round(sp, 3)
            if sp < min_stop - 1e-9:
                notes.append("your stop is %.3f%% away; at this spread the minimum that passes is %.2f%%. Widening to %.2f%% shrinks size "
                             "(risk is fixed) but moves invalidation past your structure: the desk decides, the gate does not care."
                             % (sp, min_stop, min_stop))
            elif sp > max_stop + 1e-9:
                blockers.append("your stop is %.3f%% away, above the %.2f%% band" % (sp, max_stop))
            else:
                chosen = sp
                out["min_tp1_pct_at_your_stop"] = min_tp_pct(sp)
                out["min_tp1_at_your_stop"] = price(min_tp_pct(sp), True)
    if room_price is not None:
        room_price = float(room_price)
        room = 100.0 * ((room_price - entry) if long_ else (entry - room_price)) / entry
        out["room_to_obstacle_pct"] = round(room, 3)
        need = min_tp_pct(chosen if chosen is not None else min_stop) if min_stop <= max_stop else None
        out["room_needed_pct"] = need
        if need is not None and room < need - 1e-9:
            blockers.append("only %.2f%% of room to the obstacle but a passing TP1 needs %.2f%% at the %s stop: a target inside that room "
                            "fails net R:R %.2f; skip or pick a farther target" % (room, need, "your" if chosen is not None else "tightest legal", MIN_NET_RR_TP1))
    out["geometry_passes"] = not blockers and (stop is None or chosen is not None)
    return out


# ------------------------------------------------------------------ cli
def build_parser():
    ap = argparse.ArgumentParser(prog="trade_engine.py", description="Deterministic pre-trade sizing + paper execution (PAPER_ONLY).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--book-csv", default=DEFAULT_BOOK)
        p.add_argument("--leaderboard-json", default=DEFAULT_LEADERBOARD)
        p.add_argument("--exec-log-json", default=DEFAULT_EXEC_LOG)

    def ticket(p):
        p.add_argument("--bot", required=True); p.add_argument("--symbol", required=True)
        p.add_argument("--side", required=True, choices=["long", "short"])
        p.add_argument("--entry", required=True, type=float); p.add_argument("--stop", required=True, type=float)
        p.add_argument("--tp1", required=True, type=float); p.add_argument("--spread-bps", required=True, type=float)
        p.add_argument("--asset-class", required=True, choices=["equity", "option", "crypto"])
        p.add_argument("--strategy-tag", required=True)
        p.add_argument("--profile", choices=["RL-1", "RL-X"], default=None, help="default: RL-X for crypto/HM-EXT, else RL-1")
        p.add_argument("--shortable", action="store_true", help="venue-confirmed shortable (equity shorts only)")
        p.add_argument("--now-utc", default=None, help="clock override for session-window/tripwire checks (tests); open-paper uses --opened-utc")
        p.add_argument("--mode", choices=["free", "strict"], default=None,
                       help="override the desk mode (default: $DESK_MODE, then claude/desk_mode.json, then free)")
        p.add_argument("--risk-usd", type=float, default=None,
                       help="free mode: the dollars you choose to risk on this trade (no cap). strict mode: lowers risk only")
        p.add_argument("--exploratory", action="store_true",
                       help="EXPLORATORY paper trade: risk capped at 0.5x, max %d open desk-wide, tagged exploratory=1 in the book. "
                            "Every other gate (stop band, spread, cost drag, net R:R, caps, tripwires, HALT) still applies. "
                            "Use only as ruled in claude/ops/EXPLORATORY-2026-12-19.md" % EXPLORATORY_MAX_CONCURRENT)

    p = sub.add_parser("size-check"); ticket(p); common(p)
    p.add_argument("--no-shadow", action="store_true",
                   help="do not record this outcome in the shadow ledger (default: every PASS and VETO is recorded)")
    p.add_argument("--shadow-ledger", default=None, help="ledger CSV path (default: $SHADOW_LEDGER, else claude/shadow-ledger.csv)")
    p = sub.add_parser("open-paper"); ticket(p); common(p)
    p.add_argument("--proposal-id", default=None, help="strict mode: approved proposals_queue id (required). free mode: optional, defaults to the journal id")
    p.add_argument("--journal-id", default=None, help="free mode: the TJ-... id returned by ops/trade_journal.py plan (required)")
    p.add_argument("--journal-jsonl", default=None)
    p.add_argument("--opened-utc", default=None); p.add_argument("--time-stop-hours", type=float, default=CRYPTO_TIME_STOP_HOURS)
    p = sub.add_parser("close-paper"); common(p)
    p.add_argument("--trade-id", required=True); p.add_argument("--exit-price", required=True, type=float)
    p.add_argument("--exit-reason", required=True, type=str.upper, choices=list(EXIT_LABEL))
    p.add_argument("--closed-utc", default=None); p.add_argument("--run-pipeline", action="store_true")
    p.add_argument("--journal-jsonl", default=None)
    p = sub.add_parser("fit", help="read-only: smallest stop and TP1 distance that can pass the geometry gates at this entry and spread")
    p.add_argument("--side", required=True, choices=["long", "short"]); p.add_argument("--entry", required=True, type=float)
    p.add_argument("--spread-bps", required=True, type=float); p.add_argument("--asset-class", required=True, choices=["equity", "option", "crypto"])
    p.add_argument("--stop", type=float, default=None, help="your structural stop price (optional)")
    p.add_argument("--room-price", type=float, default=None, help="nearest obstacle for TP1, e.g. the 24h high for a long (optional)")
    p = sub.add_parser("check-stops"); common(p)
    p.add_argument("--marks-json", default=DEFAULT_MARKS); p.add_argument("--now-utc", default=None)
    return ap


def shadow_record(out, clock, path=None):
    """Persist a size-check outcome so vetoed and untaken tickets are not lost. Never raises: logging must not change the gate's answer.
    Warnings go to stderr so stdout stays a single JSON object."""
    try:
        import shadow_ledger as SL
        r = SL.record_ticket(out, ts=clock, path=path)
        if r.get("duplicate_of"):
            print("shadow-ledger: same ticket already logged as %s; not logged again" % r["duplicate_of"], file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - deliberately broad, see docstring
        print("shadow-ledger: not recorded (%s: %s)" % (type(e).__name__, e), file=sys.stderr)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "size-check":
            rows = read_book(args.book_csv) if os.path.exists(args.book_csv) else []
            clock = parse_ts(args.now_utc) if args.now_utc else None
            if args.now_utc and clock is None:
                raise EngineError("--now-utc %r is not an ISO-8601 timestamp" % args.now_utc)
            out = size_check(args.bot, args.symbol, args.side, args.entry, args.stop, args.tp1, args.spread_bps,
                             args.asset_class, args.strategy_tag, rows, load_json(args.leaderboard_json), args.profile, args.shortable, now=clock,
                             exploratory=args.exploratory, mode=args.mode, risk_usd=args.risk_usd)
            code = 0 if out["decision"] == "PASS" else 2
            if not args.no_shadow:
                shadow_record(out, clock, args.shadow_ledger)
        elif args.cmd == "fit":
            out = gate_fit(args.side, args.entry, args.spread_bps, args.asset_class, args.stop, args.room_price)
            code = 0 if out["geometry_passes"] else 2
        elif args.cmd == "open-paper":
            code, out = open_paper(args)
        elif args.cmd == "close-paper":
            code, out = close_paper(args)
        else:
            now = parse_ts(args.now_utc) if args.now_utc else None
            out = check_stops(read_book(args.book_csv), load_json(args.marks_json), now)
            code = 0
    except (EngineError, FileNotFoundError, json.JSONDecodeError) as e:
        print(json.dumps({"error": str(e)}, indent=2)); return 1
    print(json.dumps(out, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
