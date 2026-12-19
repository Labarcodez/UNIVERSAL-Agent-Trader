#!/usr/bin/env python3
"""Desk-gate backtest (PAPER-ONLY research; no orders, no accounts, no credentials). Stdlib only.

Question: if A.P.O.L.L.O-style long-only crypto setups were taken at their signal bar through the desk's REAL
pre-trade gates (ops/trade_engine.py size_check, called unmodified) and the desk's real exits (stop first, TP1,
24h time stop), what is the net R after the desk's own cost model, split into gate PASS and gate VETO?

The pre-registration (hypothesis, variant grid, split, metric, kill criteria) is in
claude/desk-backtest-2026-12-17.md and was written BEFORE the first full run.

Subcommands (data cache and outputs live under /tmp/deskbt, never in the repo tree):
  fetch         download Coinbase public hourly candles (resumable)
  coverage      exact data coverage and gaps
  verify-gate   call the real size_check on hand-picked tickets (expects PASS 1.976 / VETO 1.044)
  design-check  TRAIN-period-only geometry/gate-mix check (no outcomes computed or printed)
  run           full walk-forward backtest + cluster bootstrap + multiple-testing correction
"""
import argparse, csv, datetime as dt, json, math, os, random, sys, time, urllib.request, urllib.error
from operator import itemgetter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402  (the real gate logic; never modified here)

OUT_DIR = "/tmp/deskbt"
CACHE_DIR = os.path.join(OUT_DIR, "data")
HOUR = 3600
DAY = 86400
UTC = dt.timezone.utc


def ts_of(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=UTC).timestamp())


START_TS = ts_of(2021, 1, 1)
SPLIT_TS = ts_of(2024, 1, 1)          # train: entry < SPLIT_TS ; test: entry >= SPLIT_TS
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "AVAX", "LINK", "LTC", "DOT"]
# ASSUMPTION (candles carry no order book): BTC/ETH 8 bps = the worked example in the task / trade_engine docs;
# every other coin 15 bps = the A.P.O.L.L.O mandate "target <= 15 bps" (new_bot_mandates.md). Constant through time.
BASE_SPREAD_BPS = {c: (8.0 if c in ("BTC", "ETH") else 15.0) for c in COINS}
SPREAD_MULTS = (0.5, 1.0, 2.0)

TIME_STOP_S = int(TE.CRYPTO_TIME_STOP_HOURS * HOUR)
ATR_N = 24            # hourly bars
VOL_N = 336           # 14 days of hourly returns for the momentum z-score
REGIME_N = 480        # BTC regime: BTC close > SMA(480h = 20d)
Z_THR = 2.0
STOP_MULTS = (1.0, 1.5, 2.0)                       # stop = entry - m * ATR24
SIG_CFGS = (("DON", 24), ("DON", 72), ("MOM", 24), ("MOM", 72))
BTC_FILTERS = (False, True)
TP_NET_RR = TE.MIN_NET_RR_TP1 + 1e-6               # TP1 = smallest target that clears the desk's net R:R gate
BOT, TAG = "A.P.O.L.L.O", "AP-CRYPTO"
GATE_NOW = TE.parse_ts("2026-12-14T16:00:00Z")      # crypto has no session window; fixed for determinism
LB = {"bots": [{"name": BOT, "kind": "active_bot", "batches": TE.ALPHA[BOT], "tier": "TIER_1",
                "risk_multiplier": TE.TIER_MULT["TIER_1"], "max_concurrent_positions": TE.TIER_MAX_POS["TIER_1"],
                "open_risk_budget_usd": TE.TIER_OPEN_RISK["TIER_1"]}]}


def variants():
    return [(k, n, b, m) for (k, n) in SIG_CFGS for b in BTC_FILTERS for m in STOP_MULTS]


def vname(v):
    k, n, b, m = v
    return "%s%d|btc%s|atr%g" % (k, n, "ON" if b else "off", m)


# ------------------------------------------------------------------ data
def parse_candles(rows):
    """Coinbase rows [time, low, high, open, close, volume] -> list of (t, o, h, l, c, v) sorted ascending, deduped,
    with obviously invalid bars dropped. Returns (bars, n_dropped)."""
    seen, out, bad = set(), [], 0
    for r in rows:
        try:
            t, lo, hi, op, cl, vo = int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
        except (TypeError, ValueError, IndexError):
            bad += 1
            continue
        if t in seen:
            continue
        seen.add(t)
        if min(lo, hi, op, cl) <= 0 or hi < lo or not (lo <= op <= hi) or not (lo <= cl <= hi) \
                or not all(math.isfinite(x) for x in (lo, hi, op, cl)):
            bad += 1
            continue
        out.append((t, op, hi, lo, cl, vo))
    out.sort()
    return out, bad


def _get(url, tries=6):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "desk-backtest-research"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(2 + 2 * k)
            elif e.code in (400, 404):
                return []                       # unlisted product / empty window
            else:
                time.sleep(1 + k)
        except Exception:
            time.sleep(1 + k)
    return None                                 # hard failure (caller records it)


def fetch_coin(sym, end_ts, cache_dir=CACHE_DIR, sleep=0.12):
    """Fetch hourly candles START_TS..end_ts for sym-USD in 300-candle windows; write cache_dir/<sym>.csv. Returns failures."""
    os.makedirs(cache_dir, exist_ok=True)
    out = os.path.join(cache_dir, sym + ".csv")
    if os.path.exists(out):
        return []
    rows, fails, t = [], [], START_TS
    while t <= end_ts:
        e = min(t + 299 * HOUR, end_ts)
        url = ("https://api.exchange.coinbase.com/products/%s-USD/candles?granularity=3600&start=%s&end=%s"
               % (sym, dt.datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  dt.datetime.fromtimestamp(e, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")))
        d = _get(url)
        if d is None:
            fails.append(t)
        else:
            rows += d
        t = e + HOUR
        time.sleep(sleep)
    for t in list(fails):                        # one patient retry pass for hard failures
        e = min(t + 299 * HOUR, end_ts)
        url = ("https://api.exchange.coinbase.com/products/%s-USD/candles?granularity=3600&start=%s&end=%s"
               % (sym, dt.datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  dt.datetime.fromtimestamp(e, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")))
        time.sleep(5)
        d = _get(url, tries=8)
        if d is not None:
            rows += d
            fails.remove(t)
    bars, bad = parse_candles(rows)
    with open(out + ".tmp", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "o", "h", "l", "c", "v"])
        w.writerows(bars)
    os.replace(out + ".tmp", out)
    with open(os.path.join(cache_dir, sym + ".meta.json"), "w") as fh:
        json.dump({"sym": sym, "n": len(bars), "dropped_invalid": bad, "failed_windows_start_ts": fails}, fh)
    return fails


class Bars:
    """Parallel lists for one coin on its own (possibly gappy) hourly grid."""
    __slots__ = ("sym", "t", "o", "h", "l", "c", "n", "nzv")

    def __init__(self, sym, rows, nzv=0):
        self.sym = sym
        self.nzv = nzv                      # zero-volume (no-trade) hours removed before building
        self.t = [r[0] for r in rows]
        self.o = [r[1] for r in rows]
        self.h = [r[2] for r in rows]
        self.l = [r[3] for r in rows]
        self.c = [r[4] for r in rows]
        self.n = len(rows)


def load_bars(sym, cache_dir=CACHE_DIR):
    with open(os.path.join(cache_dir, sym + ".csv")) as fh:
        rd = csv.reader(fh)
        next(rd)
        rows = [(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])) for r in rd]
    # Coinbase carries the last price forward as a flat zero-volume candle for hours with no trades (maintenance,
    # XRP's 2021-2023 delisting). Those are not tradeable prices: drop them so they become real gaps, which the
    # contiguity checks and the gap-aware trade walk then handle.
    live = [r for r in rows if r[5] > 0]
    return Bars(sym, live, nzv=len(rows) - len(live))


def coverage(B):
    if B.n == 0:
        return {"sym": B.sym, "n": 0}
    span = (B.t[-1] - B.t[0]) // HOUR + 1
    gaps = [(B.t[i] - B.t[i - 1]) // HOUR - 1 for i in range(1, B.n) if B.t[i] - B.t[i - 1] != HOUR]
    return {"sym": B.sym, "n": B.n, "first": dt.datetime.fromtimestamp(B.t[0], UTC).strftime("%Y-%m-%d %H:%M"),
            "last": dt.datetime.fromtimestamp(B.t[-1], UTC).strftime("%Y-%m-%d %H:%M"), "expected": span,
            "zero_volume_hours_dropped": B.nzv, "missing_hours_after_drop": span - B.n, "n_gaps": len(gaps),
            "max_gap_h": max(gaps) if gaps else 0}


# ------------------------------------------------------------------ indicators (closed bars only; value at i uses bars <= i)
def contiguous(t, i, n):
    """True when bars i-n..i exist and are consecutive hours (so a lookback window of n bars has no hole)."""
    return i - n >= 0 and t[i] - t[i - n] == n * HOUR


def atr_series(B, n=ATR_N):
    tr = [B.h[0] - B.l[0]]
    for i in range(1, B.n):
        pc = B.c[i - 1]
        tr.append(max(B.h[i] - B.l[i], abs(B.h[i] - pc), abs(B.l[i] - pc)))
    cs = [0.0]
    for x in tr:
        cs.append(cs[-1] + x)
    return [((cs[i + 1] - cs[i + 1 - n]) / n if contiguous(B.t, i, n) else None) for i in range(B.n)]


def donchian_signal(B, N):
    """close[i] > max(high[i-N..i-1]) (prior N bars, current bar excluded)."""
    t, h, c = B.t, B.h, B.c
    return [bool(contiguous(t, i, N) and c[i] > max(h[i - N:i])) for i in range(B.n)]


def momentum_signal(B, N, z_thr=Z_THR, vol_n=VOL_N):
    """z = ln(c[i]/c[i-N]) / (rms(hourly log return over last vol_n bars) * sqrt(N)) >= z_thr."""
    t, c = B.t, B.c
    r = [0.0] + [math.log(c[i] / c[i - 1]) for i in range(1, B.n)]
    cs = [0.0]
    for x in r:
        cs.append(cs[-1] + x * x)
    out = []
    for i in range(B.n):
        if not (contiguous(t, i, max(N, vol_n))):
            out.append(False)
            continue
        var = (cs[i + 1] - cs[i + 1 - vol_n]) / vol_n
        if var <= 0:
            out.append(False)
            continue
        z = math.log(c[i] / c[i - N]) / (math.sqrt(var) * math.sqrt(N))
        out.append(z >= z_thr)
    return out


def btc_regime(B, n=REGIME_N):
    """dict timestamp -> True when BTC close > SMA(n) of closes up to and including that bar."""
    cs = [0.0]
    for x in B.c:
        cs.append(cs[-1] + x)
    reg = {}
    for i in range(B.n):
        if contiguous(B.t, i, n - 1):
            reg[B.t[i]] = B.c[i] > (cs[i + 1] - cs[i + 1 - n]) / n
    return reg


# ------------------------------------------------------------------ gate wrapper, ticket geometry, trade simulation
def gate(coin, entry, stop, tp1, spread_bps):
    """The REAL desk gate: trade_engine.size_check with an empty book and a Tier-1 A.P.O.L.L.O leaderboard row."""
    return TE.size_check(BOT, coin + "-USD", "long", entry, stop, tp1, spread_bps, "crypto", TAG, [], LB, None, False,
                         now=GATE_NOW, mode="strict")   # the backtest replays the strict rulebook on purpose


def ticket(entry, atr, m, spread_bps):
    """Ticket geometry. stop = entry - m*ATR24; TP1 = smallest target clearing the desk's net post-cost R:R gate.
    Returns (stop, tp1, rpu, c) with c = entry*(spread_bps+10)/1e4 per unit (the desk's round-trip cost)."""
    rpu = m * atr
    stop = entry - rpu
    c = entry * (spread_bps + TE.ROUND_TRIP_SLIPPAGE_BPS) / 1e4
    tp1 = entry + TP_NET_RR * (rpu + c) + c
    return stop, tp1, rpu, c


def tag_reasons(reasons, entry, rpu):
    """Map the real gate's reason strings to short tags (labeling only; the decision itself is the gate's)."""
    tags = []
    for s in reasons:
        if s.startswith("stop distance"):
            pct = 100.0 * rpu / entry
            tags.append("stop_lt_band" if pct < TE.STOP_BAND_PCT[0] else "stop_gt_band")
        elif s.startswith("cost drag"):
            tags.append("cost_drag")
        elif s.startswith("net post-cost R:R"):
            tags.append("net_rr")
        elif s.startswith("entry $") and "minimum instrument price" in s:
            tags.append("min_price")
        elif s.startswith("spread "):
            tags.append("spread_cap")
        else:
            tags.append("other:" + s[:40])
    return tuple(sorted(set(tags)))


def simulate(B, j0, stop, tp1):
    """Walk bars from the entry bar j0 (entry at its open). Desk conventions:
      - stop checked FIRST when one bar touches both stop and TP1 (exit at the stop price);
      - a bar that opens beyond the stop exits at that open (STOP_GAP); opening beyond TP1 exits at that open (TP1_GAP);
      - 24h time stop: first bar with time >= entry_time + 24h exits at its OPEN.
    Returns (exit_idx, exit_price, reason) or None if data ends before any exit (trade unresolved -> dropped)."""
    t, o, h, l = B.t, B.o, B.h, B.l
    limit = t[j0] + TIME_STOP_S
    for j in range(j0, B.n):
        if j > j0:
            if t[j] >= limit:
                return j, o[j], "TIME"
            if o[j] <= stop:
                return j, o[j], "STOP_GAP"
            if o[j] >= tp1:
                return j, o[j], "TP1_GAP"
        if l[j] <= stop:
            return j, stop, "STOP"
        if h[j] >= tp1:
            return j, tp1, "TP1"
    return None


class Trade:
    __slots__ = ("coin", "i", "t_in", "t_out", "j_out", "r", "dec", "tags", "why", "stop_pct", "entry")

    def __init__(self, coin, i, t_in, t_out, j_out, r, dec, tags, why, stop_pct, entry):
        self.coin, self.i, self.t_in, self.t_out, self.j_out, self.r = coin, i, t_in, t_out, j_out, r
        self.dec, self.tags, self.why, self.stop_pct, self.entry = dec, tags, why, stop_pct, entry


def make_trade(B, i, atr_i, m, spread_bps, with_outcome=True):
    """Signal at the CLOSE of bar i -> entry at the OPEN of bar i+1 (re-priced there). None if no clean entry bar."""
    j0 = i + 1
    if j0 >= B.n or B.t[j0] - B.t[i] != HOUR or atr_i is None or atr_i <= 0:
        return None
    entry = B.o[j0]
    stop, tp1, rpu, c = ticket(entry, atr_i, m, spread_bps)
    g = gate(B.sym, entry, stop, tp1, spread_bps)
    dec = g["decision"]
    tags = tag_reasons(g["reasons"], entry, rpu)
    stop_pct = 100.0 * rpu / entry
    if not with_outcome:
        return Trade(B.sym, i, B.t[j0], None, None, None, dec, tags, None, stop_pct, entry)
    sim = simulate(B, j0, stop, tp1)
    if sim is None:
        return None
    j, px, why = sim
    r = (px - entry - c) / (rpu + c)                 # net R per unit; 1R = risk_per_unit + round-trip cost (engine sizing)
    return Trade(B.sym, i, B.t[j0], B.t[j], j, r, dec, tags, why, stop_pct, entry)


# ------------------------------------------------------------------ chains (one open position per coin per population)
POPS = ("PASS", "VETO", "ALL", "PASSX")


def eligible(pop, tr):
    if pop == "PASS":
        return tr.dec == "PASS"
    if pop == "VETO":
        return tr.dec != "PASS"
    if pop == "PASSX":                 # PASS, or vetoed ONLY by the $1 minimum-price gate (sensitivity)
        return tr.dec == "PASS" or tr.tags == ("min_price",)
    return True                        # ALL = plain strategy, gates ignored


def build_chain(sig_idx, get_trade, pop):
    """Walk signals in time order; take a signal only if the population's previous position on this coin has exited.
    New entry bar (i+1) must be strictly after the previous exit bar. Returns list of Trade."""
    busy, out = -1, []
    for i in sig_idx:
        if i + 1 <= busy:
            continue
        tr = get_trade(i)
        if tr is None or not eligible(pop, tr):
            continue
        out.append(tr)
        busy = tr.j_out
    return out


# ------------------------------------------------------------------ statistics
def week_id(ts):
    return (ts // DAY + 3) // 7          # Monday-based weeks (epoch day 0 was a Thursday)


def day_id(ts):
    return ts // DAY


def summarize(trs):
    n = len(trs)
    if n == 0:
        return {"n": 0, "win": None, "mean": None, "pf": None, "mdd": None, "sum": 0.0}
    rs = [t.r for t in trs]
    wins = sum(1 for x in rs if x > 0)
    gp = sum(x for x in rs if x > 0)
    gl = -sum(x for x in rs if x < 0)
    cum = peak = mdd = 0.0
    for t in sorted(trs, key=lambda t: (t.t_out, t.coin, t.t_in)):
        cum += t.r
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    mean = sum(rs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rs) / (n - 1)) if n > 1 else float("nan")
    return {"n": n, "win": wins / n, "mean": mean, "pf": (gp / gl if gl > 0 else float("inf")), "mdd": mdd,
            "sum": sum(rs), "sd": sd}


def cluster_axis(t0, t1, kind):
    f = week_id if kind == "week" else day_id
    ids = list(range(f(t0), f(t1) + 1))
    return ids, {k: j for j, k in enumerate(ids)}


def cluster_sums(trs, axis_index, kind):
    f = week_id if kind == "week" else day_id
    K = len(axis_index)
    S, N = [0.0] * K, [0] * K
    for t in trs:
        j = axis_index.get(f(t.t_in))
        if j is not None:
            S[j] += t.r
            N[j] += 1
    return S, N


def joint_bootstrap(series, K, B, seed):
    """Cluster bootstrap. series: name -> (S, N) per calendar cluster (same K clusters for every series).
    The SAME resampled cluster indices are used for every series (needed for the joint max-t).
    Returns name -> list of B bootstrap means (None when the resample holds no trade)."""
    rng = random.Random(seed)
    names = list(series)
    out = {k: [] for k in names}
    pop = range(K)
    for _ in range(B):
        idx = rng.choices(pop, k=K)
        g = itemgetter(*idx)
        for k in names:
            S, N = series[k]
            n = sum(g(N))
            out[k].append(sum(g(S)) / n if n else None)
    return out


def pctl(sorted_xs, q):
    if not sorted_xs:
        return None
    k = (len(sorted_xs) - 1) * q
    f = int(math.floor(k))
    c = min(f + 1, len(sorted_xs) - 1)
    return sorted_xs[f] + (sorted_xs[c] - sorted_xs[f]) * (k - f)


def boot_summary(point, draws):
    """point: observed mean (or None). draws: bootstrap means. Returns dict lo/hi (2.5/97.5 pct) and se."""
    xs = sorted(x for x in draws if x is not None)
    if point is None or len(xs) < 10:
        return {"lo": None, "hi": None, "se": None}
    m = sum(xs) / len(xs)
    se = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return {"lo": pctl(xs, 0.025), "hi": pctl(xs, 0.975), "se": se}


def max_t_correction(points, ses, draws, names, alpha=0.05):
    """Studentised max-t over the family `names` (White-style reality check, single step, one-sided).
    t*_vb = (m*_vb - m_v)/se_v ; crit = (1-alpha) quantile of max_v t*_vb ; lb_v = m_v - crit*se_v.
    Variants with no observations or zero se are skipped from the max (they cannot be significant)."""
    use = [k for k in names if points.get(k) is not None and ses.get(k)]
    B = len(next(iter(draws.values())))
    mx = []
    for b in range(B):
        best = -1e18
        for k in use:
            x = draws[k][b]
            if x is None:
                continue
            tt = (x - points[k]) / ses[k]
            if tt > best:
                best = tt
        mx.append(best if best > -1e17 else 0.0)
    mx.sort()
    crit = pctl(mx, 1 - alpha)
    t_obs = {k: points[k] / ses[k] for k in use}
    kbest = max(t_obs, key=lambda k: t_obs[k]) if t_obs else None
    p_adj = (sum(1 for x in mx if x >= t_obs[kbest]) / len(mx)) if kbest else None
    lbs = {k: points[k] - crit * ses[k] for k in use}
    return {"crit": crit, "t_obs": t_obs, "best": kbest, "p_adj": p_adj, "lb": lbs, "n_family": len(use)}


# ------------------------------------------------------------------ pipeline
class Universe:
    def __init__(self, cache_dir=CACHE_DIR, coins=COINS):
        self.bars = {c: load_bars(c, cache_dir) for c in coins if os.path.exists(os.path.join(cache_dir, c + ".csv"))}
        self.coins = list(self.bars)
        self.atr = {c: atr_series(b) for c, b in self.bars.items()}
        self.sig = {}
        for c, b in self.bars.items():
            for (k, n) in SIG_CFGS:
                self.sig[(c, k, n)] = donchian_signal(b, n) if k == "DON" else momentum_signal(b, n)
        reg = btc_regime(self.bars["BTC"]) if "BTC" in self.bars else {}
        self.reg = {c: [reg.get(t, False) for t in b.t] for c, b in self.bars.items()}
        self.t_first = min(b.t[0] for b in self.bars.values())
        self.t_last = max(b.t[-1] for b in self.bars.values())

    def sig_idx(self, coin, kind, n, btc):
        s, rg = self.sig[(coin, kind, n)], self.reg[coin]
        return [i for i in range(self.bars[coin].n) if s[i] and (rg[i] or not btc)]


class Runner:
    """Outcome memo per (coin, stop multiple) at one spread multiplier."""

    def __init__(self, U, spread_mult):
        self.U, self.sm = U, spread_mult
        self.memo = {}

    def spread(self, coin):
        return BASE_SPREAD_BPS[coin] * self.sm

    def trade(self, coin, m, i, with_outcome=True):
        key = (coin, m, i, with_outcome)
        if key in self.memo:
            return self.memo[key]
        b = self.U.bars[coin]
        tr = make_trade(b, i, self.U.atr[coin][i], m, self.spread(coin), with_outcome)
        self.memo[key] = tr
        return tr

    def run_variant(self, v):
        kind, n, btc, m = v
        res = {p: [] for p in POPS}
        for c in self.U.coins:
            sidx = self.U.sig_idx(c, kind, n, btc)
            get = lambda i, c=c: self.trade(c, m, i)
            for p in POPS:
                res[p] += build_chain(sidx, get, p)
        return res


def split_period(trs, period):
    if period == "train":
        return [t for t in trs if t.t_in < SPLIT_TS]
    return [t for t in trs if t.t_in >= SPLIT_TS]


SEED = 20261217
N_BOOT = 4000
MDE_Z_80 = 0.8416          # z for 80% power
CONC_FLAG = 0.50           # ladder rule 7: one symbol or month supplying more than half of total net R


def compute_trades(U, spread_mult):
    R = Runner(U, spread_mult)
    return {vname(v): R.run_variant(v) for v in variants()}


def p_one_sided(point, draws):
    """One-sided percentile-bootstrap p-value for H0: mean net R <= 0 (counterpart of 'CI lower bound > 0')."""
    if point is None or point <= 0:
        return 1.0
    xs = [x for x in draws if x is not None]
    if len(xs) < 10:
        return 1.0
    return (1 + sum(1 for x in xs if x <= 0)) / (len(xs) + 1)


def holm(pvals):
    """Holm step-down adjusted p-values for dict name -> p."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    n, out, run = len(items), {}, 0.0
    for j, (k, p) in enumerate(items):
        run = max(run, min(1.0, (n - j) * p))
        out[k] = run
    return out


def analyze(trades, t_last, cluster="week", B=N_BOOT, seed=SEED, pops=POPS):
    ids, axis = cluster_axis(SPLIT_TS, t_last, cluster)
    K = len(ids)
    series, summ = {}, {}
    for nm, d in trades.items():
        for p in pops:
            te, tr = split_period(d[p], "test"), split_period(d[p], "train")
            summ[(nm, p, "test")] = summarize(te)
            summ[(nm, p, "train")] = summarize(tr)
            series[(nm, p)] = cluster_sums(te, axis, cluster)
    draws = joint_bootstrap(series, K, B, seed)
    points = {k: summ[(k[0], k[1], "test")]["mean"] for k in series}
    boots = {k: boot_summary(points[k], draws[k]) for k in series}
    ses = {k: boots[k]["se"] for k in series}
    pv = {k: p_one_sided(points[k], draws[k]) for k in series}
    holm_adj = {}
    for p in pops:
        holm_adj.update(holm({k: pv[k] for k in series if k[1] == p}))
    names = list(trades)
    res = {"K": K, "B": B, "seed": seed, "cluster": cluster, "summ": summ, "points": points, "boots": boots, "ses": ses, "p": pv,
           "holm": holm_adj, "N": len(names)}
    if "PASS" in pops:
        res["corr_pass"] = max_t_correction(points, ses, draws, [(nm, "PASS") for nm in names])
    if len(pops) > 1:
        res["corr_all"] = max_t_correction(points, ses, draws, list(series))
    return res


def select_on_train(res, min_pass=100):
    """Pre-registered rule: highest TRAIN PASS mean net R among variants with >= min_pass TRAIN PASS trades."""
    best, bm = None, -1e18
    for v in variants():
        s = res["summ"][(vname(v), "PASS", "train")]
        if s["n"] >= min_pass and s["mean"] is not None and s["mean"] > bm:
            best, bm = vname(v), s["mean"]
    return best


def concentration(trs):
    """Share of total net R supplied by the largest single symbol and the largest single calendar month (UTC)."""
    tot = sum(t.r for t in trs)
    if not trs or tot <= 0:
        return {"total_r": tot, "symbol": None, "symbol_share": None, "month": None, "month_share": None, "flag": None}
    by_s, by_m = {}, {}
    for t in trs:
        by_s[t.coin] = by_s.get(t.coin, 0.0) + t.r
        mk = dt.datetime.fromtimestamp(t.t_in, UTC).strftime("%Y-%m")
        by_m[mk] = by_m.get(mk, 0.0) + t.r
    s_k = max(by_s, key=lambda k: by_s[k])
    m_k = max(by_m, key=lambda k: by_m[k])
    ss, ms = by_s[s_k] / tot, by_m[m_k] / tot
    return {"total_r": tot, "symbol": s_k, "symbol_share": ss, "month": m_k, "month_share": ms,
            "flag": bool(ss > CONC_FLAG or ms > CONC_FLAG)}


def exit_mix(trs):
    d = {}
    for t in trs:
        d[t.why] = d.get(t.why, 0) + 1
    n = max(1, len(trs))
    return {k: d[k] / n for k in sorted(d)}


def eff_counts(trs):
    return len(set(day_id(t.t_in) for t in trs)), len(set(week_id(t.t_in) for t in trs))


# ------------------------------------------------------------------ report (markdown)
def f3(x, nd=3, plus=True):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    if isinstance(x, float) and math.isinf(x):
        return "inf"
    return ("%+.*f" if plus else "%.*f") % (nd, x)


def cis(b):
    return "n/a" if not b or b.get("lo") is None else "[%+.3f, %+.3f]" % (b["lo"], b["hi"])


def pct(x):
    return "n/a" if x is None else "%.1f%%" % (100 * x)


def verdict(R, sel):
    """Evaluate the PRE-REGISTERED rules. Returns (label, lines)."""
    r1, r2 = R[1.0]["week"], R[2.0]["week"]
    names = [vname(v) for v in variants()]
    lines, surv = [], []
    for nm in names:
        k = (nm, "PASS")
        if r1["holm"][k] < 0.05 and (r1["points"][k] or 0) > 0:
            te = split_period(R[1.0]["trades"][nm]["PASS"], "test")
            cc = concentration(te)
            m2 = r2["summ"][(nm, "PASS", "test")]["mean"]
            ok = (m2 is not None and m2 > 0 and cc["flag"] is False)
            surv.append((nm, ok, m2, cc))
    lines.append("Variants whose held-out PASS mean net R is > 0 with Holm-adjusted p < 0.05 over N=%d: %d" % (r1["N"], len(surv)))
    for nm, ok, m2, cc in surv:
        lines.append("  %s: mean at 2x spread %s, concentration flag %s, ladder CANDIDATE conditions met: %s"
                     % (nm, f3(m2), cc["flag"], ok))
    b_sel = r1["boots"][(sel, "PASS")]
    ub = b_sel["hi"]
    if any(ok for _, ok, _, _ in surv):
        label = "CANDIDATE-LEVEL EVIDENCE (ladder step CANDIDATE; still paper-only, needs FORWARD evidence)"
    elif ub is not None and ub >= 0.15:
        label = "INCONCLUSIVE (no variant survives the correction, but the train-selected variant's held-out CI cannot exclude +0.15R)"
    else:
        label = "NO EDGE DETECTED (no variant survives the correction; an edge of +0.15R or more is excluded for the train-selected variant)"
    lines.append("Train-selected variant: %s ; held-out 95%% cluster CI %s ; upper bound %s vs +0.15R threshold"
                 % (sel, cis(b_sel), f3(ub)))
    return label, lines


def report(U, R, sel):
    L = []
    w = L.append
    names = [vname(v) for v in variants()]
    r1 = R[1.0]["week"]
    T1 = R[1.0]["trades"]
    w("### R1. Data coverage (Coinbase public hourly candles, fetched %s)" % dt.datetime.now(UTC).strftime("%Y-%m-%d"))
    w("")
    w("| coin | traded bars used | first bar (UTC) | last bar (UTC) | hours in span | zero-volume hours dropped | gaps after drop (count, longest hours) |")
    w("|---|---|---|---|---|---|---|")
    for c in U.coins:
        cv = coverage(U.bars[c])
        w("| %s | %d | %s | %s | %d | %d | %d, %d |" % (c, cv["n"], cv["first"], cv["last"], cv["expected"],
                                                         cv["zero_volume_hours_dropped"], cv["n_gaps"], cv["max_gap_h"]))
    w("")
    w("Assumed spread (bps, constant): " + ", ".join("%s %g" % (c, BASE_SPREAD_BPS[c]) for c in U.coins)
      + ". Sensitivity multipliers: " + ", ".join("%gx" % m for m in SPREAD_MULTS) + ".")
    w("")
    ndays_test = (U.t_last - SPLIT_TS) // DAY + 1
    w("Held-out window: %s to %s = %d calendar days, %d calendar weeks (cluster units)." % (
        dt.datetime.fromtimestamp(SPLIT_TS, UTC).strftime("%Y-%m-%d"), dt.datetime.fromtimestamp(U.t_last, UTC).strftime("%Y-%m-%d"),
        ndays_test, r1["K"]))
    w("")
    w("### R2. Gate mix per variant, trade counts (non-overlapping per coin per population), spread 1x")
    w("")
    w("| variant | train ALL | train PASS | test ALL | test PASS | test VETO | test PASSX |")
    w("|---|---|---|---|---|---|---|")
    for nm in names:
        sm = r1["summ"]
        w("| %s | %d | %d | %d | %d | %d | %d |" % (nm, sm[(nm, "ALL", "train")]["n"], sm[(nm, "PASS", "train")]["n"],
                                                   sm[(nm, "ALL", "test")]["n"], sm[(nm, "PASS", "test")]["n"],
                                                   sm[(nm, "VETO", "test")]["n"], sm[(nm, "PASSX", "test")]["n"]))
    w("")
    w("Veto reasons, held-out window, VETO-chain trades pooled over all %d variants (labels are not exclusive; the same trade can carry several; "
      "variants overlap heavily so these are descriptive, not independent samples):" % len(names))
    w("")
    w("| veto reason tag | trades | mean net R | win rate |")
    w("|---|---|---|---|")
    pool = {}
    for nm in names:
        for t in split_period(T1[nm]["VETO"], "test"):
            for g in t.tags:
                pool.setdefault(g, []).append(t.r)
    for g in sorted(pool):
        xs = pool[g]
        w("| %s | %d | %s | %s |" % (g, len(xs), f3(sum(xs) / len(xs)), pct(sum(1 for x in xs if x > 0) / len(xs))))
    w("")
    w("### R3. PRIMARY TABLE: held-out PASS trades, spread 1x (N = %d variants)" % len(names))
    w("")
    w("Net R per trade after the desk cost model. CI = 95%% two-sided percentile CI from the calendar-week cluster bootstrap (B=%d, seed %d, %d week clusters). "
      "p = one-sided cluster-bootstrap p for mean <= 0; Holm = Holm-adjusted over N=%d; Bonf = min(1, N*p); maxT-LB = simultaneous one-sided 95%% lower bound "
      "(studentised max-t over the %d variants, critical value %s)." % (r1["B"], r1["seed"], r1["K"], len(names), len(names),
                                                                         f3(r1["corr_pass"]["crit"], 2, False)))
    w("")
    w("| variant | train n | train mean R | test n | win | mean net R | CI95 (week) | PF | max DD (R) | p | Holm | Bonf | maxT-LB |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for nm in names:
        k = (nm, "PASS")
        s, tr = r1["summ"][(nm, "PASS", "test")], r1["summ"][(nm, "PASS", "train")]
        w("| %s%s | %d | %s | %d | %s | %s | %s | %s | %s | %.4f | %.3f | %.3f | %s |" % (
            nm, " (SEL)" if nm == sel else "", tr["n"], f3(tr["mean"]), s["n"], pct(s["win"]), f3(s["mean"]), cis(r1["boots"][k]),
            f3(s["pf"], 2, False), f3(s["mdd"], 1, False), r1["p"][k], r1["holm"][k], min(1.0, r1["N"] * r1["p"][k]),
            f3(r1["corr_pass"]["lb"].get(k))))
    w("")
    w("### R4. Held-out comparison populations, spread 1x (mean net R [CI95 week], n)")
    w("")
    w("VETO = signals the real gate refused, simulated anyway (counterfactual, not tradeable). ALL = same signals with gates ignored. "
      "PASSX = PASS plus signals refused ONLY by the $1 minimum-price gate.")
    w("")
    w("| variant | PASS | VETO | ALL (ungated) | PASSX |")
    w("|---|---|---|---|---|")
    for nm in names:
        cells = []
        for p in ("PASS", "VETO", "ALL", "PASSX"):
            s = r1["summ"][(nm, p, "test")]
            cells.append("%s %s n=%d" % (f3(s["mean"]), cis(r1["boots"][(nm, p)]), s["n"]))
        w("| %s | %s |" % (nm, " | ".join(cells)))
    w("")
    w("### R5. Multiple-testing summary (held-out, spread 1x)")
    w("")
    cp, ca = r1["corr_pass"], r1["corr_all"]
    pos = [nm for nm in names if (r1["points"][(nm, 'PASS')] or 0) > 0]
    w("- PASS family (N=%d): variants with a positive held-out mean: %d. Best t-statistic: %s (t=%s). Max-t adjusted p for the best: %.3f. "
      "Smallest Holm-adjusted p: %.3f. Smallest Bonferroni-adjusted p: %.3f." % (
          len(names), len(pos), cp["best"][0] if cp["best"] else "n/a", f3(cp["t_obs"].get(cp["best"]), 2) if cp["best"] else "n/a",
          cp["p_adj"] if cp["p_adj"] is not None else float("nan"), min(r1["holm"][(nm, "PASS")] for nm in names),
          min(min(1.0, r1["N"] * r1["p"][(nm, "PASS")]) for nm in names)))
    w("- All-populations family (PASS, VETO, ALL, PASSX x %d = %d series): critical value %s, best series %s, adjusted p %.3f, any simultaneous LB > 0: %s." % (
        len(names), len(ca["lb"]), f3(ca["crit"], 2, False), "%s/%s" % ca["best"] if ca["best"] else "n/a",
        ca["p_adj"] if ca["p_adj"] is not None else float("nan"), any(v > 0 for v in ca["lb"].values())))
    for p in ("VETO", "ALL", "PASSX"):
        w("- %s family: variants with positive held-out mean %d / %d; smallest Holm-adjusted p %.3f." % (
            p, sum(1 for nm in names if (r1["points"][(nm, p)] or 0) > 0), len(names), min(r1["holm"][(nm, p)] for nm in names)))
    w("")
    w("### R6. Spread sensitivity (held-out PASS; variant fixed by the 1x train rule)")
    w("")
    w("| spread multiplier | selected: n | mean net R | CI95 (week) | win | variants with positive PASS mean | smallest Holm p (PASS family) |")
    w("|---|---|---|---|---|---|---|")
    for sm in SPREAD_MULTS:
        rr = R[sm]["week"]
        s = rr["summ"][(sel, "PASS", "test")]
        w("| %gx | %d | %s | %s | %s | %d / %d | %.3f |" % (
            sm, s["n"], f3(s["mean"]), cis(rr["boots"][(sel, "PASS")]), pct(s["win"]),
            sum(1 for nm in names if (rr["points"][(nm, "PASS")] or 0) > 0), len(names),
            min(rr["holm"][(nm, "PASS")] for nm in names)))
    w("")
    w("### R7. Train-selected variant in detail: %s" % sel)
    w("")
    te = split_period(T1[sel]["PASS"], "test")
    s = r1["summ"][(sel, "PASS", "test")]
    d_, w_ = eff_counts(te)
    se = r1["ses"][(sel, "PASS")]
    day_b = R[1.0]["day"]["boots"][(sel, "PASS")]
    cc = concentration(te)
    w("- Held-out PASS trades: %d; mean net R %s; CI95 (week clusters) %s; CI95 (day clusters, robustness) %s; win rate %s; profit factor %s; max drawdown %s R; trade SD %s R."
      % (s["n"], f3(s["mean"]), cis(r1["boots"][(sel, "PASS")]), cis(day_b), pct(s["win"]), f3(s["pf"], 2, False), f3(s["mdd"], 1, False), f3(s.get("sd"), 2, False)))
    w("- Independent units: %d distinct entry days and %d distinct entry weeks carry at least one trade (of %d days / %d weeks in the window)." % (d_, w_, ndays_test, r1["K"]))
    if se:
        sd = s.get("sd") or float("nan")
        w("- Cluster SE of the mean: %s R. Effective independent trades (SD/SE)^2: %.0f vs %d raw trades. Minimum detectable true mean at 80%% power: %s R (one test, 5%% two-sided) and %s R (Bonferroni one-sided 5%%/%d)." % (
            f3(se, 3, False), (sd / se) ** 2 if se else float("nan"), s["n"], f3((1.96 + MDE_Z_80) * se, 3, False),
            f3((_nz_inv(1 - 0.05 / r1["N"]) + MDE_Z_80) * se, 3, False), r1["N"]))
    w("- Exit mix: " + ", ".join("%s %s" % (k, pct(v)) for k, v in exit_mix(te).items()) + ".")
    if te:
        costR = [(t.entry * (BASE_SPREAD_BPS[t.coin] + TE.ROUND_TRIP_SLIPPAGE_BPS) / 1e4) /
                 (t.entry * t.stop_pct / 100.0 + t.entry * (BASE_SPREAD_BPS[t.coin] + TE.ROUND_TRIP_SLIPPAGE_BPS) / 1e4) for t in te]
        w("- Median stop distance %.2f%% of price; mean round-trip cost %.3f R per trade (cost is already inside every net R above)."
          % (sorted(t.stop_pct for t in te)[len(te) // 2], sum(costR) / len(costR)))
    w("- Concentration (ladder rule 7): largest symbol share of total net R %s (%s), largest month share %s (%s); flag %s (total net R %s)." % (
        pct(cc["symbol_share"]), cc["symbol"], pct(cc["month_share"]), cc["month"], cc["flag"], f3(cc["total_r"], 1)))
    by = {}
    for t in te:
        x = by.setdefault(t.coin, [0, 0.0])
        x[0] += 1
        x[1] += t.r
    w("- By coin (n, sum R): " + ", ".join("%s %d/%s" % (c, by[c][0], f3(by[c][1], 1)) for c in sorted(by)) + ".")
    w("")
    best = max(names, key=lambda nm: (r1["points"][(nm, "PASS")] if r1["points"][(nm, "PASS")] is not None else -9))
    bt = split_period(T1[best]["PASS"], "test")
    bc = concentration(bt)
    w("Best held-out PASS mean by point estimate (reported for transparency, NOT a selection): %s mean %s CI95 %s n=%d, Holm-adjusted p %.3f, max-t LB %s; concentration flag %s."
      % (best, f3(r1["points"][(best, "PASS")]), cis(r1["boots"][(best, "PASS")]), len(bt), r1["holm"][(best, "PASS")],
         f3(r1["corr_pass"]["lb"].get((best, "PASS"))), bc["flag"]))
    w("")
    label, vl = verdict(R, sel)
    w("### R8. Pre-registered verdict rules, evaluated")
    w("")
    for x in vl:
        w("- " + x)
    w("")
    w("**VERDICT: %s**" % label)
    return "\n".join(L), label


def _nz_inv(p):
    """Inverse standard normal CDF (Acklam); stdlib only."""
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > 1 - pl:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


# ------------------------------------------------------------------ CLI
def cmd_fetch(a):
    from concurrent.futures import ThreadPoolExecutor
    end_ts = (int(time.time()) // HOUR) * HOUR - HOUR     # last fully closed hourly candle start
    os.makedirs(CACHE_DIR, exist_ok=True)

    def one(sym):
        f = fetch_coin(sym, end_ts)
        print(sym, "done; failed windows:", len(f), flush=True)
        return sym, f
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        list(ex.map(one, COINS))


def cmd_coverage(a):
    for c in COINS:
        p = os.path.join(CACHE_DIR, c + ".csv")
        if os.path.exists(p):
            print(json.dumps(coverage(load_bars(c))))
        else:
            print(json.dumps({"sym": c, "n": 0}))


def cmd_verify(a):
    for stop in (98500.0, 97000.0):
        g = gate("BTC", 100000.0, stop, 103500.0, 8.0)
        print("entry 100000 stop %g tp1 103500 spread 8 ->" % stop, g["decision"], g["net_rr_tp1"], g["reasons"])


def cmd_design(a):
    """TRAIN-only design check: stop% and gate mix per coin and stop multiple. No exits simulated, no R computed."""
    U = Universe()
    R = Runner(U, 1.0)
    print("coin  m   n_signals  pass%  median_stop%  veto_tags")
    for c in U.coins:
        b = U.bars[c]
        union = sorted(set(i for (k, n) in SIG_CFGS for i in U.sig_idx(c, k, n, False) if b.t[i] < SPLIT_TS))
        for m in STOP_MULTS:
            trs = [R.trade(c, m, i, with_outcome=False) for i in union]
            trs = [t for t in trs if t is not None]
            if not trs:
                continue
            sp = sorted(t.stop_pct for t in trs)
            tg = {}
            for t in trs:
                for g in t.tags:
                    tg[g] = tg.get(g, 0) + 1
            print("%-5s %g  %6d   %5.1f   %6.2f   %s" % (c, m, len(trs), 100.0 * sum(1 for t in trs if t.dec == "PASS") / len(trs),
                                                         sp[len(sp) // 2], json.dumps(tg, sort_keys=True)))


def fmt(x, nd=3):
    return "n/a" if x is None else ("%.*f" % (nd, x))


def cmd_run(a):
    U = Universe()
    os.makedirs(OUT_DIR, exist_ok=True)
    R = {}
    for sm in SPREAD_MULTS:
        t0 = time.time()
        tr = compute_trades(U, sm)
        R[sm] = {"trades": tr, "week": analyze(tr, U.t_last, "week", a.boot, a.seed)}
        print("spread x%g: trades + week-cluster bootstrap in %.0fs" % (sm, time.time() - t0), flush=True)
    sel = select_on_train(R[1.0]["week"])
    R[1.0]["day"] = analyze(R[1.0]["trades"], U.t_last, "day", a.boot, a.seed, pops=("PASS",))
    md, label = report(U, R, sel)
    with open(os.path.join(OUT_DIR, "report.md"), "w") as fh:
        fh.write(md + "\n")
    rows = []
    for (nm, p, per), s in R[1.0]["week"]["summ"].items():
        rows.append({"variant": nm, "pop": p, "period": per, **{k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in s.items()}})
    with open(os.path.join(OUT_DIR, "results_1x.json"), "w") as fh:
        json.dump({"selected": sel, "verdict": label, "rows": rows}, fh)
    print(md)
    print("SELECTED:", sel)
    print("VERDICT:", label)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("fetch"); p.add_argument("--workers", type=int, default=3); p.set_defaults(fn=cmd_fetch)
    p = sub.add_parser("coverage"); p.set_defaults(fn=cmd_coverage)
    p = sub.add_parser("verify-gate"); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("design-check"); p.set_defaults(fn=cmd_design)
    p = sub.add_parser("run"); p.add_argument("--boot", type=int, default=4000); p.add_argument("--seed", type=int, default=20261217)
    p.set_defaults(fn=cmd_run)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    main()
