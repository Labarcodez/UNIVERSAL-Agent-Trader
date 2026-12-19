#!/usr/bin/env python3
"""build_leaderboard.py: reward / punishment engine for the five paper-trading bots. Standard library only. PAPER ONLY.

Computes bot_leaderboard.json from paper-trade-book.csv + live-marks.json (+ guard_checks, risk_rulings, proposals_queue,
execution_log) and keeps a small persistent tier state (tier_state.json) so a bot can be demoted AND can recover.
Implements ops/bot_rewards_policy.md v1.0.1 (risk_policy.md section 10). Rows are attributed to a bot ONLY by their
`batch` column. Legacy sleeves (B1 / RL-1 / RL-X / RC-1) were retired in the 2026-12-11 P&L reset; a row whose batch is
not an active bot tag is an "unknown batch": it fails reconciliation and is also charged to the bot it names.

TIER RULES IN PLAIN ENGLISH (read this first)
=============================================
Each bot sits in exactly one tier. The tier sets its risk multiplier and how many positions it may hold:
    HALT   0.00x  0 positions     no new trades at all
    TIER_0 0.50x  1 position      probation / cooldown (needs a Red Team audit)
    TIER_1 1.00x  2 positions     standard (every new bot starts here)
    TIER_2 1.25x  3 positions     proven
    TIER_3 1.50x  4 positions     elite (first claim on capital slots)

Demotion is immediate and looks only at activity SINCE the bot's current "window" began (the window starts when the bot
last entered HALT / TIER_0, or left TIER_0). Old losses that already caused a demotion are never counted a second time.
  * HALT      when the bot's drawdown in the window is <= -3.5% of its $2,000 sleeve (-$70).
  * TIER_0    when any one of these happens in the window: rolling 5-day drawdown <= -2.0% (-$40); 5 or more losses in a
              row; profit factor < 0.75 over 8 or more closed trades; any rule violation (loss worse than -1.06R, entry
              under $1.00 outside crypto, a crypto short, an unknown batch tag, or a guard / risk breach logged against
              the bot in guard_checks.json / risk_rulings.json).
Recovery needs a written record. Nothing recovers by itself and a good streak alone never lifts a restriction:
  * HALT -> TIER_0   only when BOTH K.A.R.E.N and V.E.R.O.N.I.C.A have recorded a `halt_clearance` for the bot dated AFTER
                     the halt began. The bot resumes at TIER_0 with a fresh window (fresh drawdown, streak and PF).
  * TIER_0 -> TIER_1 only when ALL of: a `redteam_audit` record for the bot dated AFTER Tier 0 began; at least 5 closed
                     trades since Tier 0 began; profit factor >= 1.00 over those trades (wins with no losses passes);
                     zero violations since Tier 0 began. A new trigger while in TIER_0 restarts the Tier 0 clock (the
                     audit must then be dated after the restart); a window drawdown <= -3.5% sends the bot to HALT.
  * TIER_1/2/3 are earned from the bot's WHOLE record (all-time numbers), exactly as before: TIER_3 needs >= 20 closed
    trades, PF >= 1.50, expectancy > +0.25R, max drawdown < 2.5%, zero violations in the last 10 trades; TIER_2 needs
    >= 10 closed trades, PF >= 1.25, expectancy > +0.10R, max drawdown < 3.0%. Moving UP is one tier at a time and needs
    at least one trade closed since the bot entered its current tier (leaving TIER_0 therefore always lands on TIER_1; a
    brand-new state file classifies once from the whole record). Moving DOWN by criteria is immediate.
All-time statistics are still reported unchanged; the windowed numbers are reported under `tier_window`.

THE CLEARANCE CLI (how a human or the desk records the written approvals)
    python3 claude/ops/build_leaderboard.py --record-clearance A.P.O.L.L.O --kind halt_clearance \\
        --by "K.A.R.E.N,V.E.R.O.N.I.C.A" --note "why it is safe to resume"
    python3 claude/ops/build_leaderboard.py --record-clearance A.P.O.L.L.O --kind redteam_audit \\
        --by "V.E.R.O.N.I.C.A" --note "audit findings and path to the report"
  `--kind halt_clearance` is refused unless --by names both K.A.R.E.N and V.E.R.O.N.I.C.A. The record is appended to
  claude/tier_clearances.json (a JSON list of {bot, kind, by, utc, note}); then rerun this script (no flags) to apply it.
  `--utc` overrides the timestamp (default: now). Records dated before the restriction began are ignored on purpose.

FILES  (all paths are resolved by ops/desk_paths.py; env JARVIS_DESK_DATA or a command-line flag overrides them)
  inputs   paper-trade-book.csv, live-marks.json, guard_checks.json, risk_rulings.json, proposals_queue.json,
           execution_log.json                       (feeds that are absent are skipped and noted in `input_warnings`)
  state    claude/tier_state.json, claude/tier_clearances.json   (tracked in git; cross-session memory of the tiers)
  output   ops/bot_leaderboard.json                 (rev is bumped only when the content actually changes)

DESK SCORE (0-100) = 0.35 E + 0.25 PF + 0.25 C + 0.15 X, per the policy. X = 100 - 25 * violations_last_10
  - 5 * max(0, median_slippage_bps - 5); slippage comes from `slippage_bps` on execution_log fills of the bot's last 10
  trades, else the modeled 5 bps. A bot with 0 closed trades is neutral 50 per component, less any violation or slippage
  penalty (never above 50).

Usage:  python3 build_leaderboard.py [--print] [--dry-run] [--book P --marks P --out P --state P --clearances P ...]
Import: from build_leaderboard import compute          (pure; reads files, writes nothing; returns the leaderboard dict)
        from build_leaderboard import compute_with_state, build, record_clearance
Exit:   0 reconciled, 1 not reconciled (unknown batch / P&L mismatch), 2 error (bad state file, bad arguments, no book).
"""
import argparse, copy, csv, hashlib, json, os, statistics, sys, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))     # claude/ops
DESK = os.path.dirname(HERE)                          # claude/
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402

try:
    import fcntl
except ImportError:  # pragma: no cover (non-POSIX): locking becomes a no-op
    fcntl = None

UTC = dt.timezone.utc
REF_EQUITY = 10000.0
SLEEVE = 2000.0
HARD_CAP = {"RL-1": 25.0, "RL-X": 10.0}
BASE = {"RL-1": 16.0, "RL-X": 6.0, "options": 16.0}
BASE_OPEN_RISK = 32.0
TIERS = {  # key -> (label, multiplier, max concurrent positions, slot priority)
    "HALT":   ("HALT", 0.0, 0, 5),
    "TIER_0": ("Tier 0 - Probation / Cooldown", 0.5, 1, 4),
    "TIER_1": ("Tier 1 - Standard", 1.0, 2, 3),
    "TIER_2": ("Tier 2 - Proven", 1.25, 3, 2),
    "TIER_3": ("Tier 3 - Elite", 1.5, 4, 1),
}
TIER_RANK = {"HALT": 0, "TIER_0": 1, "TIER_1": 2, "TIER_2": 3, "TIER_3": 4}
RANK_TIER = {v: k for k, v in TIER_RANK.items()}
PROMO_REASON = {"TIER_2": "proven criteria met", "TIER_3": "elite criteria met"}
ACTIVE_BOTS = [  # name, batch tags, mandate, agent id
    ("V.I.S.I.O.N", ["VI-ORB", "VI-VWAP", "VI-HOD"], "Intraday momentum & opening-range (equities/ETFs, long-only crypto)", "019423a3-7751-48e3-88c6-2d9008cd51f6"),
    ("A.T.H.E.N.A", ["PA"], "Intraday options & catalysts (defined-risk)", "702fd817-7da2-4bc9-8862-c8d65a2b287f"),
    ("A.P.O.L.L.O", ["AP", "AP-CRYPTO"], "24/7 long-only spot crypto trader (research/apollo_crypto_playbook.md)", "11a6634e-00a6-4eaf-a5c5-23c17655dcd5"),
    ("H.E.R.M.E.S", ["HM-EXT"], "Extended-hours & 24h market trader, RL-X only (research/hermes_extended_playbook.md)", "300e6c1e-b32a-4298-938b-69bcc42e766d"),
    ("P.L.A.T.O", ["PL"], "Track A swing / quant (shadow by default)", None),
]
ID_PREFIX = {"V.I.S.I.O.N": "VI", "A.T.H.E.N.A": "PA", "A.P.O.L.L.O": "AP", "H.E.R.M.E.S": "HM", "P.L.A.T.O": "PL"}  # mirrors trade_engine.py
BOT_NAMES = [b[0] for b in ACTIVE_BOTS]
RESET_UTC = "2026-12-11T23:33:43Z"  # clean $10,000.00 paper start; legacy history archived

# ---- policy thresholds (bot_rewards_policy.md section 3) ----
HALT_DD_PCT = -3.5            # bot drawdown <= this % of sleeve -> HALT
T0_DD5_PCT = -2.0             # rolling 5d drawdown <= this % of sleeve -> Tier 0
T0_STREAK = 5                 # consecutive losses -> Tier 0
T0_PF = 0.75                  # PF below this ...
T0_PF_MIN_TRADES = 8          # ... over at least this many closed trades -> Tier 0
T0_EXIT_TRADES = 5            # closed trades needed at 0.50x before leaving Tier 0
T0_EXIT_PF = 1.00
HALT_CLEARERS = ("K.A.R.E.N", "V.E.R.O.N.I.C.A")   # BOTH must sign a halt clearance
CLEARANCE_KINDS = ("halt_clearance", "redteam_audit")
MODELED_SLIPPAGE_BPS = 5.0    # trade_engine.py fills at 5 bps per side
LOSS_SLACK_R = -1.06          # realized loss beyond the 6% slack is a violation
# Policy section 5 says a "guard/risk breach logged in guard_checks.json / risk_rulings.json against that bot" is a
# violation. Strict reading (default, the most conservative): every guard_checks item with result FAIL and every
# risk_rulings item with ruling VETO that can be attributed to a bot counts. Set False to count only breaches of a
# position that exists or an escalated one (FAIL on open_position_monitor, alert_level red or p0; VETO with
# needs_escalation), i.e. to NOT charge a bot for a proposal the gate simply rejected.
COUNT_ALL_GUARD_FAILS_AND_VETOES = True
STATE_SCHEMA = "1.0"


class TierStateError(RuntimeError):
    """tier_state.json exists but cannot be trusted. We refuse to guess which bots are halted."""


# ===================================================================== small helpers
def f(v):
    return float(v) if v not in (None, "") else 0.0


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def day_of(s):
    return s[:10] if s else None


def parse_utc(s):
    """ISO-8601 string -> aware UTC datetime, or None."""
    if not isinstance(s, str) or not s.strip():
        return None
    try:
        t = dt.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return t.astimezone(UTC)


def fmt_utc(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json_file(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def atomic_write_json(path, obj, sort_keys=False):
    """Write JSON to <path>.tmp, fsync, then os.replace over <path> (a reader never sees a half-written file)."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, sort_keys=sort_keys)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class _Lock:
    """Exclusive flock on <path>.lock (same convention as trade_engine.py / bus_write.py)."""
    def __init__(self, path):
        self.path = path + ".lock"
        self.fh = None

    def __enter__(self):
        if fcntl is None:
            return self
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.fh = open(self.path, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self.fh is not None:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()
        return False


# ===================================================================== paths
def resolve_paths(**ov):
    """Where every file lives. Keys: book marks guard rulings proposals exec_log out state clearances.
    Explicit values (command-line flags) win; otherwise ops/desk_paths.py decides (JARVIS_DESK_DATA, desk layout, mirror).
    State and clearances live in claude/ (tracked) unless --out is given, in which case they sit next to that output."""
    out_flag = ov.get("out")
    if out_flag:
        base = os.path.dirname(os.path.abspath(out_flag))
        state_default = os.path.join(base, "tier_state.json")
        clr_default = os.path.join(base, "tier_clearances.json")
    else:
        state_default = DP.output_path("tier_state.json", DESK)
        clr_default = DP.output_path("tier_clearances.json", DESK)
    return {
        "book": ov.get("book") or DP.input_path("paper-trade-book.csv", DESK),
        "marks": ov.get("marks") or DP.input_path("live-marks.json", DESK),
        "guard": ov.get("guard") or DP.input_path("guard_checks.json", HERE),
        "rulings": ov.get("rulings") or DP.input_path("risk_rulings.json", HERE),
        "proposals": ov.get("proposals") or DP.input_path("proposals_queue.json", HERE),
        "exec_log": ov.get("exec_log") or DP.input_path("execution_log.json", HERE),
        "out": out_flag or DP.output_path("bot_leaderboard.json", HERE),
        "state": ov.get("state") or state_default,
        "clearances": ov.get("clearances") or clr_default,
    }


def fingerprint(paths=None):
    """sha256 of the two inputs pipeline_status.py uses to decide whether the leaderboard is stale (unchanged contract)."""
    paths = paths or resolve_paths()
    return {"paper-trade-book.csv": sha(paths["book"]), "live-marks.json": sha(paths["marks"])}


def input_fingerprints(paths):
    """Informational: hashes of the other inputs (None if absent). Not used for the staleness test."""
    out = {}
    for key, name in (("guard", "guard_checks.json"), ("rulings", "risk_rulings.json"), ("proposals", "proposals_queue.json"),
                      ("exec_log", "execution_log.json"), ("clearances", "tier_clearances.json")):
        p = paths[key]
        out[name] = sha(p) if os.path.isfile(p) else None
    return out


# ===================================================================== statistics (all-time and windowed)
def _row_violation_codes(r):
    out = []
    if r["status"] == "closed" and f(r["r"]) < LOSS_SLACK_R:
        out.append(("loss_beyond_slack", "loss beyond 6% R slack"))
    if f(r["entry"]) < 1.0 and r["asset_class"] != "crypto":
        out.append(("entry_below_1", "entry price < $1.00"))
    if r["asset_class"] == "crypto" and r["side"] == "short":
        out.append(("crypto_short", "crypto short (non-executable on Robinhood spot)"))
    return out


def viol_keys(violations):
    """Stable identity of each violation event: '<id>:<code>'. Used to tell old violations from new ones."""
    return {"%s:%s" % (v["id"], c) for v in violations for c in v.get("codes", [])}


def stats(rows, as_of_day, extra_viols=None, fills=None):
    """All statistics for one bot's rows.
    extra_viols: violations that do not come from a trade row (unknown batch, guard, risk): dicts with id, why, codes,
                 source and ts (and optionally trade_id).   fills: [(trade_id, slippage_bps)] logged for this bot."""
    closed = sorted([r for r in rows if r["status"] == "closed"], key=lambda r: f(r["seq"]))
    opened = [r for r in rows if r["status"] == "open"]
    pn = [f(r["pnl_usd"]) for r in closed]
    wins = [p for p in pn if p > 0]; losses = [p for p in pn if p < 0]
    realized = round(sum(pn), 2); unreal = round(sum(f(r["pnl_usd"]) for r in opened), 2)
    gp = round(sum(wins), 2); gl = round(-sum(losses), 2)
    pf = round(gp / gl, 3) if gl > 0 else (None if wins else 0.0)  # None = no losses yet (infinite PF)
    avg_r = round(sum(f(r["r"]) for r in closed) / len(closed), 3) if closed else 0.0
    # equity curve: closed in seq order, then current unrealized as final mark
    def dd_of(events):
        cum, peak, mdd = 0.0, 0.0, 0.0
        for p in events:
            cum += p; peak = max(peak, cum); mdd = min(mdd, cum - peak)
        return round(mdd, 2)
    events = pn + ([unreal] if opened else [])
    mdd = dd_of(events)
    cutoff = (dt.date.fromisoformat(as_of_day) - dt.timedelta(days=7)).isoformat()
    recent = [f(r["pnl_usd"]) for r in closed if (day_of(r["closed_utc"]) or "") >= cutoff] + ([unreal] if opened else [])
    r5 = dd_of(recent)
    streak, max_streak = 0, 0
    for p in pn:
        streak = streak + 1 if p < 0 else 0
        max_streak = max(max_streak, streak)
    cur = 0
    for p in reversed(pn):
        if p < 0: cur += 1
        else: break
    last10 = (closed + opened)[-10:]
    ids10 = {id(r) for r in last10}
    tids10 = {r["id"] for r in last10}
    viol = []
    for r in closed + opened:
        codes = _row_violation_codes(r)
        if codes:
            viol.append({"id": r["id"], "why": [w for _, w in codes], "codes": [c for c, _ in codes], "in_last_10": id(r) in ids10})
    # violations that are not a property of a trade row
    opened_times = [t for t in (parse_utc(r.get("opened_utc")) for r in last10) if t is not None]
    oldest10 = min(opened_times) if opened_times else None
    for v in extra_viols or []:
        if v.get("trade_id"):
            in10 = v["trade_id"] in tids10
        elif len(closed) + len(opened) <= 10 or oldest10 is None:
            in10 = True
        else:
            t = parse_utc(v.get("ts"))
            in10 = True if t is None else t >= oldest10   # unknown time: count it (conservative)
        item = {"id": v["id"], "why": list(v["why"]), "codes": list(v["codes"]), "in_last_10": in10, "source": v.get("source")}
        if v.get("ts"):
            item["utc"] = v["ts"]
        viol.append(item)
    v10 = sum(1 for v in viol if v["in_last_10"])
    slips = [bps for tid, bps in (fills or []) if tid in tids10]
    med_slip = round(statistics.median(slips), 2) if slips else None
    best = max(closed, key=lambda r: f(r["pnl_usd"]), default=None)
    worst = min(closed, key=lambda r: f(r["pnl_usd"]), default=None)
    return {
        "closed": len(closed), "open": len(opened), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(closed), 1) if closed else 0.0,
        "realized_pnl_usd": realized, "unrealized_pnl_usd": unreal, "total_pnl_usd": round(realized + unreal, 2),
        "gross_profit_usd": gp, "gross_loss_usd": gl, "profit_factor": pf,
        "avg_r": avg_r, "expectancy_usd": round(realized / len(closed), 2) if closed else 0.0,
        "max_drawdown_usd": mdd, "max_drawdown_pct_of_sleeve": round(100 * mdd / SLEEVE, 2),
        "rolling_5d_drawdown_usd": r5, "rolling_5d_drawdown_pct_of_sleeve": round(100 * r5 / SLEEVE, 2),
        "max_consecutive_losses": max_streak, "current_loss_streak": cur,
        "violations": viol, "violations_last_10": v10,
        "best_trade": {"id": best["id"], "symbol": best["symbol"], "pnl_usd": f(best["pnl_usd"])} if best else None,
        "worst_trade": {"id": worst["id"], "symbol": worst["symbol"], "pnl_usd": f(worst["pnl_usd"])} if worst else None,
        "trade_ids": [r["id"] for r in closed], "open_ids": [r["id"] for r in opened],
        "median_slippage_bps": med_slip, "slippage_fills_n": len(slips),
        "slippage_source": "logged" if slips else "modeled",
    }


# ===================================================================== tier rules (pure)
def _pf_eff(s):
    pf = s["profit_factor"]
    return pf if pf is not None else (99.0 if s["wins"] else None)


def restriction(s):
    """(halt_reasons, tier0_reasons) for a stats dict. HALT wins over Tier 0. Evaluate on the WINDOW stats."""
    pf_eff = _pf_eff(s)
    if s["max_drawdown_pct_of_sleeve"] <= HALT_DD_PCT:
        return ["bot drawdown %.2f%% <= -3.50%% of sleeve" % s["max_drawdown_pct_of_sleeve"]], []
    reasons = []
    if s["rolling_5d_drawdown_pct_of_sleeve"] <= T0_DD5_PCT:
        reasons.append("rolling 5d drawdown %.2f%% <= -2.00%%" % s["rolling_5d_drawdown_pct_of_sleeve"])
    if s["max_consecutive_losses"] >= T0_STREAK:
        reasons.append("%d consecutive losses" % s["max_consecutive_losses"])
    if s["closed"] >= T0_PF_MIN_TRADES and pf_eff is not None and pf_eff < T0_PF:
        reasons.append("PF %.2f < 0.75 over %d trades" % (pf_eff, s["closed"]))
    if s["violations"]:
        reasons.append("%d rule/venue violation(s)" % len(s["violations"]))
    return [], reasons


def _watch(s):
    pf_eff = _pf_eff(s)
    return s["closed"] >= 8 and pf_eff is not None and 0.75 <= pf_eff < 0.90


def promotion(s):
    """(tier, reasons, watch) among TIER_1..3 from the bot's WHOLE record (all-time stats), as the policy table is coded."""
    pf_eff = _pf_eff(s)
    exp = s["avg_r"] if s["avg_r"] is not None else 0.0
    dd = -s["max_drawdown_pct_of_sleeve"]
    if s["closed"] >= 20 and pf_eff is not None and pf_eff >= 1.5 and exp > 0.25 and dd < 2.5 and s["violations_last_10"] == 0:
        return "TIER_3", ["elite criteria met"], False
    if s["closed"] >= 10 and pf_eff is not None and pf_eff >= 1.25 and exp > 0.10 and dd < 3.0:
        return "TIER_2", ["proven criteria met"], False
    reasons = ["new / small sample (%d closed < 10)" % s["closed"]] if s["closed"] < 10 else ["neutral performance"]
    return "TIER_1", reasons, _watch(s)


def tier_of(s):
    """Stateless all-time classification (the pre-state behaviour). Kept for diagnostics and as the bootstrap reference;
    the live leaderboard uses evaluate_bot(), which adds the persistent state."""
    halt, t0 = restriction(s)
    if halt:
        return "HALT", halt, False
    if t0:
        return "TIER_0", t0, False
    return promotion(s)


def slippage_penalty(s):
    m = s.get("median_slippage_bps")
    m = MODELED_SLIPPAGE_BPS if m is None else m
    return 5.0 * max(0.0, m - MODELED_SLIPPAGE_BPS)


def desk_score(s):
    pen = 25 * s["violations_last_10"] + slippage_penalty(s)
    if s["closed"] == 0:
        # policy: no closed trades -> every component neutral 50; a violation or slippage penalty can only lower X
        c = {"E": 50.0, "PF": 50.0, "C": 50.0, "X": max(0.0, min(50.0, 50.0 - pen))}
    else:
        pf = s["profit_factor"]
        c = {
            "E": 100 * clamp(((s["avg_r"] or 0) + 0.5) / 1.0),
            "PF": 100.0 if pf is None and s["wins"] else 100 * clamp(((pf or 0) - 0.5) / 1.5),
            "C": 70 * clamp(1 + s["max_drawdown_pct_of_sleeve"] / 3.5) + 30 * clamp(1 - s["max_consecutive_losses"] / 5),
            "X": max(0.0, min(100.0, 100.0 - pen)),   # policy: 100 - 25*violations_last_10 - 5*max(0, median_slippage_bps - 5)
        }
    c = {k: round(v, 1) for k, v in c.items()}
    return round(0.35 * c["E"] + 0.25 * c["PF"] + 0.25 * c["C"] + 0.15 * c["X"], 1), c


# ===================================================================== persistent tier state
def _new_window(since, closed_n, keys, open_pnl):
    return {"since_utc": since, "trade_count": closed_n, "known_violation_keys": sorted(keys), "open_baseline": dict(sorted(open_pnl.items()))}


def bootstrap_state():
    """A bot with no recorded state is evaluated over its whole record, starting from Tier 1 at the P&L reset."""
    return {"tier": "TIER_1", "since_utc": RESET_UTC, "entered_from": None, "reason": "no prior state: evaluated over the full record",
            "reasons": ["no prior state: evaluated over the full record"], "trade_count_at_entry": 0,
            "window": _new_window(RESET_UTC, 0, [], {}), "last_clearance": None, "last_audit": None}


def load_state(path):
    """tier_state.json -> {bot: state}. Missing file -> {} (bootstrap). Unreadable / wrong shape -> TierStateError."""
    if not os.path.exists(path):
        return {}, []
    try:
        doc = load_json_file(path)
    except (OSError, ValueError) as e:
        raise TierStateError("%s is unreadable (%s): refusing to guess which bots are halted; fix or remove it by hand" % (path, e))
    if not isinstance(doc, dict) or not isinstance(doc.get("bots"), dict):
        raise TierStateError("%s has no 'bots' object: refusing to guess; fix or remove it by hand" % path)
    if doc.get("reset_utc") != RESET_UTC:
        return {}, ["tier_state.json is from another P&L epoch (reset_utc %s != %s): ignored, all bots re-bootstrapped" % (doc.get("reset_utc"), RESET_UTC)]
    bots = {}
    for name, st in doc["bots"].items():
        need = ("tier", "since_utc", "trade_count_at_entry", "window")
        if (not isinstance(st, dict) or st.get("tier") not in TIERS or any(k not in st for k in need)
                or not isinstance(st["window"], dict) or any(k not in st["window"] for k in ("since_utc", "trade_count", "known_violation_keys", "open_baseline"))):
            raise TierStateError("%s: entry for %s is malformed: refusing to guess; fix or remove it by hand" % (path, name))
        bots[name] = st
    return bots, []


def state_doc(bots):
    return {"schema_version": STATE_SCHEMA, "queue": "tier_state", "reset_utc": RESET_UTC,
            "policy": "ops/bot_rewards_policy.md v1.0.1 section 3 (windowed demotion, written clearance for HALT, Red Team audit + 5 trades for Tier 0)",
            "note": "Written only by ops/build_leaderboard.py. Changes only when a bot changes tier. Do not hand-edit; use --record-clearance.",
            "bots": bots}


# ===================================================================== clearance records
def _norm_name(s):
    return str(s).strip().upper()


def validate_clearance(rec):
    """-> (normalized record, None) or (None, why not)."""
    if not isinstance(rec, dict):
        return None, "not an object"
    bot, kind, by = rec.get("bot"), rec.get("kind"), rec.get("by")
    if bot not in BOT_NAMES:
        return None, "unknown bot %r" % (bot,)
    if kind not in CLEARANCE_KINDS:
        return None, "kind must be one of %s" % ", ".join(CLEARANCE_KINDS)
    if not isinstance(by, list) or not by or not all(isinstance(x, str) and x.strip() for x in by):
        return None, "'by' must be a non-empty list of names"
    t = parse_utc(rec.get("utc"))
    if t is None:
        return None, "'utc' is not an ISO-8601 timestamp"
    if kind == "halt_clearance" and not all(_norm_name(n) in {_norm_name(x) for x in by} for n in HALT_CLEARERS):
        return None, "halt_clearance needs BOTH %s in 'by'" % " and ".join(HALT_CLEARERS)
    return {"bot": bot, "kind": kind, "by": [x.strip() for x in by], "utc": fmt_utc(t), "note": str(rec.get("note", ""))}, None


def load_clearances(path):
    """-> (valid records, warnings). A missing file is fine; an unreadable one clears nothing (HALT stays HALT)."""
    if not os.path.exists(path):
        return [], []
    try:
        raw = load_json_file(path)
    except (OSError, ValueError) as e:
        return [], ["tier_clearances.json unreadable (%s): no clearance or audit is honoured until it is fixed" % e]
    if not isinstance(raw, list):
        return [], ["tier_clearances.json must be a JSON list: no clearance or audit is honoured until it is fixed"]
    out, warns = [], []
    for i, rec in enumerate(raw):
        ok, why = validate_clearance(rec)
        if ok:
            out.append(ok)
        else:
            warns.append("tier_clearances.json[%d] ignored: %s" % (i, why))
    return out, warns


def find_record(records, bot, kind, after):
    """Latest valid record for bot+kind dated STRICTLY after `after` (aware datetime). Later file position wins ties."""
    best = None
    for rec in records:
        if rec["bot"] != bot or rec["kind"] != kind:
            continue
        t = parse_utc(rec["utc"])
        if t is None or t <= after:
            continue
        if best is None or t >= parse_utc(best["utc"]):
            best = rec
    return best


def record_clearance(path, bot, kind, by, note="", utc=None):
    """Validate and append one clearance record to tier_clearances.json (atomic). Returns the record. Raises ValueError."""
    if isinstance(by, str):
        by = [x for x in (p.strip() for p in by.split(",")) if x]
    t = parse_utc(utc) if utc else dt.datetime.now(UTC)
    if t is not None and t > dt.datetime.now(UTC) + dt.timedelta(minutes=5):
        raise ValueError("utc %s is in the future; a clearance must be dated when it is written, or it could lift a later HALT" % fmt_utc(t))
    rec, why = validate_clearance({"bot": bot, "kind": kind, "by": by, "utc": fmt_utc(t) if t else utc, "note": note})
    if rec is None:
        raise ValueError(why)
    with _Lock(path):
        existing = []
        if os.path.exists(path):
            try:
                existing = load_json_file(path)
            except (OSError, ValueError) as e:
                raise ValueError("%s is unreadable (%s); fix it by hand before recording" % (path, e))
            if not isinstance(existing, list):
                raise ValueError("%s must be a JSON list" % path)
        existing.append(rec)
        atomic_write_json(path, existing)
    return rec


# ===================================================================== per-bot evaluation (state machine)
def window_rows(rows, win):
    """The bot's rows as seen from the window start: closed trades after the first `trade_count` (by seq), all open
    positions, each with P&L measured from the window start (a position already open then is measured from its
    unrealized P&L at that moment, so an old loss is not charged again)."""
    base = win["open_baseline"]
    closed = sorted([r for r in rows if r["status"] == "closed"], key=lambda r: f(r["seq"]))
    out = []
    for r in closed[win["trade_count"]:] + [r for r in rows if r["status"] == "open"]:
        r2 = dict(r)
        r2["pnl_usd"] = repr(round(f(r["pnl_usd"]) - base.get(r["id"], 0.0), 2))
        out.append(r2)
    return out


def _filter_new(violations, known):
    out = []
    for v in violations:
        codes = [c for c in v.get("codes", []) if "%s:%s" % (v["id"], c) not in known]
        if codes:
            w = copy.deepcopy(v)
            w["codes"] = codes
            out.append(w)
    return out


def _window_stats(rows, win, all_violations, as_of_day):
    sw = stats(window_rows(rows, win), as_of_day)
    sw["violations"] = _filter_new(all_violations, set(win["known_violation_keys"]))
    return sw


def _pf_ok(sw):
    return (sw["profit_factor"] is None and sw["wins"] > 0) or (sw["profit_factor"] is not None and sw["profit_factor"] >= T0_EXIT_PF)


def evaluate_bot(name, rows, as_of, as_of_day, prev, records, extra_viols, fills):
    """Advance one bot's tier state by one evaluation. Pure: returns a dict, touches no file.
    as_of is the marks timestamp (never the wall clock), so the same inputs always give the same result."""
    s = stats(rows, as_of_day, extra_viols, fills)
    n = s["closed"]
    all_keys = viol_keys(s["violations"])
    open_pnl = {r["id"]: round(f(r["pnl_usd"]), 2) for r in rows if r["status"] == "open"}
    st = copy.deepcopy(prev) if prev else bootstrap_state()
    warnings = []
    for holder, key in ((st, "trade_count_at_entry"), (st["window"], "trade_count")):
        if holder[key] > n:
            warnings.append("%s: tier state recorded %d closed trades but the book has %d (book reset or edited?); window re-anchored, tier %s kept"
                            % (name, holder[key], n, st["tier"]))
            holder[key] = n
    sw = _window_stats(rows, st["window"], s["violations"], as_of_day)
    halt_r, t0_r = restriction(sw)

    def enter(tier, since, reasons, reset_window):
        st["entered_from"] = st["tier"]
        st["tier"], st["since_utc"] = tier, since
        st["reasons"], st["reason"] = list(reasons), "; ".join(reasons)
        st["trade_count_at_entry"] = n
        if reset_window:
            st["window"] = _new_window(since, n, all_keys, open_pnl)

    tier = st["tier"]
    if tier == "HALT":
        clr = find_record(records, name, "halt_clearance", parse_utc(st["since_utc"]))
        if clr:
            st["last_clearance"] = clr
            enter("TIER_0", clr["utc"], ["HALT cleared in writing by %s (%s); resumed at Tier 0 with a fresh window" % (" + ".join(clr["by"]), clr["utc"])], True)
    elif tier == "TIER_0":
        if halt_r:
            enter("HALT", as_of, halt_r, True)
        elif t0_r:
            enter("TIER_0", as_of, t0_r + ["re-triggered during probation: Tier 0 clock restarted"], True)
        else:
            aud = find_record(records, name, "redteam_audit", parse_utc(st["since_utc"]))
            if aud and sw["closed"] >= T0_EXIT_TRADES and _pf_ok(sw) and not sw["violations"]:
                st["last_audit"] = aud
                enter("TIER_1", as_of, ["Tier 0 exit: Red Team audit %s on file, %d closed trades since entry, PF ok, zero violations" % (aud["utc"], sw["closed"])], True)
    else:
        if halt_r:
            enter("HALT", as_of, halt_r, True)
        elif t0_r:
            enter("TIER_0", as_of, t0_r, True)
        else:
            pt, pr, _ = promotion(s)
            if TIER_RANK[pt] < TIER_RANK[tier]:
                enter(pt, as_of, pr, False)                    # demotion by criteria: immediate
            elif TIER_RANK[pt] > TIER_RANK[tier] and (prev is None or n > st["trade_count_at_entry"]):
                # Promotion: one tier at a time (policy section 3) and only after a trade closed since this tier began.
                # A brand-new state file (prev is None) classifies once from the whole record, as the old code did.
                target = pt if prev is None else RANK_TIER[TIER_RANK[tier] + 1]
                enter(target, as_of, pr if target == pt else [PROMO_REASON[target]], False)

    tier = st["tier"]
    sw = _window_stats(rows, st["window"], s["violations"], as_of_day)
    since_dt = parse_utc(st["since_utc"])
    audit = find_record(records, name, "redteam_audit", since_dt) if tier == "TIER_0" else None
    progress = None
    if tier == "HALT":
        reasons = list(st["reasons"]) + ["awaiting a written halt_clearance by %s dated after %s (then resumes at Tier 0)" % (" + ".join(HALT_CLEARERS), st["since_utc"])]
        watch = False
        progress = {"awaiting": "halt_clearance", "required_by": list(HALT_CLEARERS), "dated_after_utc": st["since_utc"], "clearance_on_file": False}
    elif tier == "TIER_0":
        pfv = sw["profit_factor"]
        eligible = bool(audit) and sw["closed"] >= T0_EXIT_TRADES and _pf_ok(sw) and not sw["violations"]
        reasons = list(st["reasons"]) + ["exit to Tier 1 needs: Red Team audit dated after %s (%s); %d/%d closed trades; PF >= %.2f (%s); zero violations (%d)"
                                         % (st["since_utc"], "on file" if audit else "missing", sw["closed"], T0_EXIT_TRADES, T0_EXIT_PF,
                                            "no losses yet" if pfv is None and sw["wins"] else pfv, len(sw["violations"]))]
        watch = False
        progress = {"redteam_audit_on_file": bool(audit), "redteam_audit_utc": audit["utc"] if audit else None, "closed_since_entry": sw["closed"],
                    "closed_required": T0_EXIT_TRADES, "profit_factor_since_entry": pfv, "pf_ok": _pf_ok(sw),
                    "violations_since_entry": len(sw["violations"]), "eligible_for_tier_1": eligible}
    else:
        pt, pr, pw = promotion(s)
        if pt == tier:
            reasons = pr
        else:   # criteria for a higher tier are met but the bot has not closed a trade since entering this tier
            reasons = ["%s criteria met; promotion waits for one more closed trade since this tier began (%s)" % (pt, st["since_utc"])]
        watch = _watch(s) if tier == "TIER_1" else False
    window = {"since_utc": st["window"]["since_utc"], "closed": sw["closed"], "open": sw["open"], "wins": sw["wins"], "losses": sw["losses"],
              "profit_factor": sw["profit_factor"], "avg_r": sw["avg_r"], "max_drawdown_usd": sw["max_drawdown_usd"],
              "max_drawdown_pct_of_sleeve": sw["max_drawdown_pct_of_sleeve"], "rolling_5d_drawdown_pct_of_sleeve": sw["rolling_5d_drawdown_pct_of_sleeve"],
              "max_consecutive_losses": sw["max_consecutive_losses"], "violations": len(sw["violations"])}
    return {"s": s, "tier": tier, "reasons": reasons, "watch": watch, "state": st, "window": window, "progress": progress,
            "audit_on_file": bool(audit), "warnings": warnings}


def entry(name, kind, batches, rows, as_of_day, extra, ev):
    s = ev["s"]
    tier = ev["tier"]
    label, mult, maxpos, prio = TIERS[tier]
    score, comp = desk_score(s)
    alloc_mult = mult if kind == "active_bot" else 0.0
    e = {"name": name, "kind": kind, "batches": batches}
    e.update(extra)
    e.update(s)
    e.update({
        "tier": tier, "tier_label": label, "tier_reasons": ev["reasons"], "watch_flag": ev["watch"],
        "tier_is_diagnostic_only": kind != "active_bot",
        "risk_multiplier": alloc_mult,
        "effective_risk_usd": {"RL-1": round(min(BASE["RL-1"] * alloc_mult, HARD_CAP["RL-1"]), 2),
                               "RL-X": round(min(BASE["RL-X"] * alloc_mult, HARD_CAP["RL-X"]), 2),
                               "options": round(min(BASE["options"] * alloc_mult, HARD_CAP["RL-1"]), 2)},
        "open_risk_budget_usd": round(BASE_OPEN_RISK * alloc_mult, 2),
        "max_concurrent_positions": maxpos if kind == "active_bot" else 0,
        "slot_priority": prio if kind == "active_bot" else None,
        "red_team_audit_required": tier in ("TIER_0", "HALT") and kind == "active_bot",
        "desk_score": score, "desk_score_components": comp,
        # --- added with the persistent tier state (existing keys above are unchanged) ---
        "tier_since_utc": ev["state"]["since_utc"], "tier_entered_from": ev["state"]["entered_from"],
        "tier_trade_count_at_entry": ev["state"]["trade_count_at_entry"],
        "tier_window": ev["window"], "tier_exit_progress": ev["progress"],
        "red_team_audit_on_file": ev["audit_on_file"], "last_clearance": ev["state"]["last_clearance"], "last_audit": ev["state"]["last_audit"],
    })
    return e


# ===================================================================== feeds -> violations and slippage
def _items(path, warnings, label):
    """items[] of a bus file, [] if absent / unreadable (with a warning)."""
    if not os.path.isfile(path):
        warnings.append("%s not found: not used" % label)
        return []
    try:
        doc = load_json_file(path)
    except (OSError, ValueError) as e:
        warnings.append("%s unreadable (%s): not used" % (label, e))
        return []
    items = doc.get("items") if isinstance(doc, dict) else doc
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _bot_from_reason(reason):
    for part in str(reason or "").split("|"):
        part = part.strip()
        if part.startswith("bot="):
            n = part[4:].strip()
            if n in BOT_NAMES:
                return n
    return None


def feed_inputs(paths, rows, known_tags):
    """-> (violations_by_bot, fills_by_bot, unattributed_count, warnings, unknown_rows).
    Attribution never invents a field: a feed item is charged to the bot named by its own `bot`/`source_bot`, else by its
    proposal_id (proposals_queue.source_bot), else by its position_id / trade_id (the book row's batch)."""
    warnings = []
    batch_bot = {t: name for name, tags, _, _ in ACTIVE_BOTS for t in tags}
    trade_bot = {r["id"]: batch_bot.get(r["batch"]) for r in rows}
    prop_bot = {}
    for p in _items(paths["proposals"], warnings, "proposals_queue.json"):
        if p.get("id") and p.get("source_bot") in BOT_NAMES:
            prop_bot[p["id"]] = p["source_bot"]

    def attribute(it):
        for k in ("bot", "source_bot"):
            if it.get(k) in BOT_NAMES:
                return it[k], None
        if it.get("proposal_id") in prop_bot:
            return prop_bot[it["proposal_id"]], None
        for k in ("position_id", "trade_id"):
            tid = it.get(k)
            if tid in trade_bot and trade_bot[tid]:
                return trade_bot[tid], tid
        return None, None

    viol = {n: [] for n in BOT_NAMES}
    unattributed = 0
    for it in _items(paths["guard"], warnings, "guard_checks.json"):
        if it.get("result") != "FAIL":
            continue
        serious = it.get("check_type") == "open_position_monitor" or it.get("alert_level") == "red" or bool(it.get("p0"))
        if not (COUNT_ALL_GUARD_FAILS_AND_VETOES or serious):
            continue
        bot, tid = attribute(it)
        if bot is None:
            unattributed += 1
            continue
        rs = it.get("fail_reasons")
        why = "guard FAIL (%s)%s" % (it.get("check_type", "?"), ": " + "; ".join(str(x) for x in rs[:2]) if isinstance(rs, list) and rs else "")
        viol[bot].append({"id": str(it.get("id")), "why": [why], "codes": ["guard_breach"], "source": "guard_checks.json",
                          "trade_id": tid, "ts": it.get("checked_utc")})
    for it in _items(paths["rulings"], warnings, "risk_rulings.json"):
        if it.get("ruling") != "VETO":
            continue
        if not (COUNT_ALL_GUARD_FAILS_AND_VETOES or it.get("needs_escalation")):
            continue
        bot, tid = attribute(it)
        if bot is None:
            unattributed += 1
            continue
        viol[bot].append({"id": str(it.get("id")), "why": ["risk VETO on proposal %s" % it.get("proposal_id")], "codes": ["risk_breach"],
                          "source": "risk_rulings.json", "trade_id": tid, "ts": it.get("ruled_utc")})
    unknown_rows = [r for r in rows if r["batch"] not in known_tags]
    for r in unknown_rows:   # charged to the bot the row names (reason 'bot=', else the id prefix); the trade itself stays unattributed
        bot = _bot_from_reason(r.get("reason")) or next((n for n, p in ID_PREFIX.items() if r["id"].startswith(p + "-")), None)
        if bot is None:
            unattributed += 1
            continue
        viol[bot].append({"id": r["id"], "why": ["unknown batch tag %r" % r["batch"]], "codes": ["unknown_batch"],
                          "source": "paper-trade-book.csv", "trade_id": None, "ts": r.get("opened_utc")})
    fills = {n: [] for n in BOT_NAMES}
    for it in _items(paths["exec_log"], warnings, "execution_log.json"):
        if it.get("event") not in ("entry", "exit") or not it.get("trade_id"):
            continue
        try:
            bps = float(it["slippage_bps"])
        except (KeyError, TypeError, ValueError):
            continue
        bot = it.get("bot") if it.get("bot") in BOT_NAMES else trade_bot.get(it["trade_id"])
        if bot:
            fills[bot].append((it["trade_id"], bps))
    for lst in viol.values():
        lst.sort(key=lambda v: (v["id"], v["codes"][0]))
    return viol, fills, unattributed, warnings


# ===================================================================== compute / build
def compute_with_state(paths=None, now=None):
    """-> (leaderboard dict, new tier-state document). Reads files, writes nothing."""
    paths = paths or resolve_paths()
    now = now or dt.datetime.now(UTC)
    with open(paths["book"], newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    marks = load_json_file(paths["marks"])
    as_of_raw = marks.get("as_of_utc")
    input_warnings = []
    if parse_utc(as_of_raw) is None:
        input_warnings.append("live-marks.json as_of_utc missing or invalid: wall clock used (output is not reproducible)")
        as_of_raw = fmt_utc(now)
    as_of = fmt_utc(parse_utc(as_of_raw))      # normalized; every tier timestamp derives from this, never from the wall clock
    as_of_day = as_of[:10]
    known = {b for _, tags, _, _ in ACTIVE_BOTS for b in tags}
    unknown = sorted({r["batch"] for r in rows} - known)
    prev_bots, state_warnings = load_state(paths["state"])
    records, cwarn = load_clearances(paths["clearances"])
    input_warnings += cwarn
    viol, fills, unattributed, fwarn = feed_inputs(paths, rows, known)
    input_warnings += fwarn
    bots, new_states = [], {}
    for name, tags, mandate, aid in ACTIVE_BOTS:
        brow = [r for r in rows if r["batch"] in tags]
        ev = evaluate_bot(name, brow, as_of, as_of_day, prev_bots.get(name), records, viol[name], fills[name])
        state_warnings += ev["warnings"]
        new_states[name] = ev["state"]
        bots.append(entry(name, "active_bot", tags, brow, as_of_day,
                          {"mandate": mandate, "agent_id": aid, "status": "ready_for_paper_attribution", "sleeve_equity_usd": SLEEVE}, ev))
    allx = bots
    tot = {k: round(sum(e[k] for e in allx), 2) for k in ("realized_pnl_usd", "unrealized_pnl_usd", "total_pnl_usd")}
    tot.update({"closed": sum(e["closed"] for e in allx), "open": sum(e["open"] for e in allx)})
    book_real = round(sum(f(r["pnl_usd"]) for r in rows if r["status"] == "closed"), 2)
    book_unr = round(sum(f(r["pnl_usd"]) for r in rows if r["status"] == "open"), 2)
    rs, os_ = marks.get("realized_summary", {}), marks.get("open_summary", {})
    recon = {
        "book_realized_usd": book_real, "book_unrealized_usd": book_unr, "book_total_usd": round(book_real + book_unr, 2),
        "marks_realized_usd": rs.get("realized_pnl_usd"), "marks_unrealized_usd": os_.get("unrealized_pnl_usd"), "marks_total_usd": marks.get("total_pnl_usd"),
        "book_rows": len(rows), "attributed_rows": tot["closed"] + tot["open"], "unknown_batches": unknown,
    }
    recon["ok"] = (not unknown and recon["attributed_rows"] == len(rows)
                   and abs(tot["realized_pnl_usd"] - book_real) < 0.005 and abs(tot["unrealized_pnl_usd"] - book_unr) < 0.005
                   and rs.get("realized_pnl_usd") is not None and abs(float(rs["realized_pnl_usd"]) - book_real) < 0.005
                   and os_.get("unrealized_pnl_usd") is not None and abs(float(os_["unrealized_pnl_usd"]) - book_unr) < 0.005
                   and marks.get("total_pnl_usd") is not None and abs(float(marks["total_pnl_usd"]) - (book_real + book_unr)) < 0.005)
    ranked = sorted(bots, key=lambda e: (e["slot_priority"], -e["desk_score"], e["name"]))
    lb = {
        "schema_version": "1.0", "queue": "bot_leaderboard", "rev": 1,
        "updated_utc": fmt_utc(now), "updated_by": "J.A.R.V.I.S (build_leaderboard.py)",
        "mode": "PAPER_ONLY", "policy": "ops/bot_rewards_policy.md v1.0 / risk_policy.md v0.3 §10",
        "marks_as_of_utc": as_of_raw, "source_fingerprint": fingerprint(paths),
        "reference_equity_usd": REF_EQUITY, "sleeve_equity_usd": SLEEVE,
        "tier_table": [{"tier": k, "label": v[0], "multiplier": v[1], "rl1_risk_usd": round(min(BASE["RL-1"] * v[1], 25), 2),
                        "rlx_risk_usd": round(min(BASE["RL-X"] * v[1], 10), 2), "open_risk_budget_usd": round(BASE_OPEN_RISK * v[1], 2),
                        "max_concurrent_positions": v[2], "slot_priority": v[3]} for k, v in TIERS.items()],
        "capital_slot_order": [e["name"] for e in ranked],
        "reset_utc": RESET_UTC, "legacy_archive": "archive/legacy-pre-reset-20261211/",
        "bots": bots, "totals": tot, "reconciliation": recon,
        # --- added with the persistent tier state ---
        "state_warnings": state_warnings, "input_warnings": input_warnings, "unattributed_breaches": unattributed,
        "input_fingerprints": input_fingerprints(paths),
    }
    return lb, state_doc(new_states)


def compute(paths=None, now=None):
    """Pure: the leaderboard dict (no writes). pipeline_status.py calls this with no arguments."""
    return compute_with_state(paths, now)[0]


def _canon(lb):
    return json.dumps({k: v for k, v in lb.items() if k not in ("rev", "updated_utc")}, sort_keys=True)


def build(paths=None, now=None, write=True):
    """compute + persist. Writes the state file (only if it changed) then the leaderboard (only if its content changed,
    bumping rev), both atomically. Running it twice on identical inputs leaves both files byte-identical.
    Returns (leaderboard, {"state_written": bool, "leaderboard_written": bool})."""
    paths = paths or resolve_paths()
    wrote = {"state_written": False, "leaderboard_written": False}
    with _Lock(paths["state"]) if write else _NoLock():
        lb, new_state = compute_with_state(paths, now)
        if not write:
            return lb, wrote
        old_state = None
        if os.path.exists(paths["state"]):
            old_state = load_json_file(paths["state"])
        if old_state != json.loads(json.dumps(new_state)):
            atomic_write_json(paths["state"], new_state, sort_keys=True)
            wrote["state_written"] = True
        old_lb = None
        if os.path.exists(paths["out"]):
            try:
                old_lb = load_json_file(paths["out"])
            except (OSError, ValueError):
                old_lb = None
        if old_lb is not None and _canon(old_lb) == _canon(lb):
            return old_lb, wrote
        if old_lb is not None:
            try:
                lb["rev"] = int(old_lb.get("rev", 0)) + 1
            except (TypeError, ValueError):
                pass
        atomic_write_json(paths["out"], lb)
        wrote["leaderboard_written"] = True
    return lb, wrote


class _NoLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ===================================================================== command line
def make_parser():
    ap = argparse.ArgumentParser(
        prog="build_leaderboard.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="""Compute bot_leaderboard.json (tiers + Desk Score) from the paper book and keep the persistent tier state. PAPER ONLY.

Tiers: HALT 0.00x | TIER_0 0.50x | TIER_1 1.00x | TIER_2 1.25x | TIER_3 1.50x.
Demotion is immediate and counts only activity since the bot's current window began.
  HALT    window drawdown <= -3.5% of the $2,000 sleeve. Lifts ONLY with a halt_clearance record signed by BOTH
          K.A.R.E.N and V.E.R.O.N.I.C.A, dated after the halt began; the bot then resumes at TIER_0.
  TIER_0  rolling 5d drawdown <= -2.0%, 5+ losses in a row, PF < 0.75 over 8+ trades, or any violation.
          Exits to TIER_1 ONLY with: a redteam_audit record dated after Tier 0 began + >= 5 closed trades since
          + PF >= 1.00 + zero violations since.
  TIER_1/2/3 are earned from the whole record (see the module docstring); a promotion needs a newly closed trade.
Full rules: the docstring at the top of this file and ops/bot_rewards_policy.md.""",
        epilog="""Record a clearance (then rerun with no flags to apply it):
  build_leaderboard.py --record-clearance A.P.O.L.L.O --kind halt_clearance --by "K.A.R.E.N,V.E.R.O.N.I.C.A" --note "why"
  build_leaderboard.py --record-clearance A.P.O.L.L.O --kind redteam_audit  --by "V.E.R.O.N.I.C.A" --note "report path"
State files: claude/tier_state.json (written by this script only) and claude/tier_clearances.json (records).
Exit codes: 0 reconciled, 1 not reconciled, 2 error.""")
    ap.add_argument("--print", action="store_true", dest="do_print", help="print a one-line summary per bot after building")
    ap.add_argument("--dry-run", action="store_true", help="compute and print only; write no file")
    for flag, key in (("--book", "book"), ("--marks", "marks"), ("--out", "out"), ("--state", "state"), ("--clearances", "clearances"),
                      ("--guard-checks", "guard"), ("--risk-rulings", "rulings"), ("--proposals", "proposals"), ("--exec-log", "exec_log")):
        ap.add_argument(flag, dest=key, metavar="PATH", help="override the default path (default: ops/desk_paths.py rules)")
    ap.add_argument("--record-clearance", metavar="BOT", help="append a written clearance / audit record for BOT (needs --kind and --by) and exit")
    ap.add_argument("--kind", choices=CLEARANCE_KINDS, help="halt_clearance (lifts HALT to Tier 0; --by must include K.A.R.E.N and V.E.R.O.N.I.C.A) or redteam_audit")
    ap.add_argument("--by", help="comma-separated names who signed the record, e.g. \"K.A.R.E.N,V.E.R.O.N.I.C.A\"")
    ap.add_argument("--note", default="", help="free text: why, and where the written report is")
    ap.add_argument("--utc", help="record timestamp (ISO-8601, default now)")
    return ap


def main(argv=None):
    ap = make_parser()
    a = ap.parse_args(argv)
    paths = resolve_paths(**{k: getattr(a, k) for k in ("book", "marks", "out", "state", "clearances", "guard", "rulings", "proposals", "exec_log")})
    if a.record_clearance:
        if not a.kind or not a.by:
            print("error: --record-clearance needs --kind and --by", file=sys.stderr)
            return 2
        try:
            rec = record_clearance(paths["clearances"], a.record_clearance, a.kind, a.by, a.note, a.utc)
        except ValueError as e:
            print("error: clearance not recorded: %s" % e, file=sys.stderr)
            return 2
        print("recorded %s for %s by %s at %s -> %s" % (rec["kind"], rec["bot"], ", ".join(rec["by"]), rec["utc"], paths["clearances"]))
        print("now rerun build_leaderboard.py (no flags) to apply it; records dated before the restriction began are ignored")
        return 0
    try:
        lb, wrote = build(paths, write=not a.dry_run)
    except TierStateError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print("error: missing input %s (set JARVIS_DESK_DATA or pass --book/--marks)" % e.filename, file=sys.stderr)
        return 2
    t = lb["totals"]
    print("bot_leaderboard.json %s: %d active bots; realized=%.2f unrealized=%.2f total=%.2f; reconciled=%s"
          % ("computed (dry run)" if a.dry_run else ("written" if wrote["leaderboard_written"] else "unchanged"),
             len(lb["bots"]), t["realized_pnl_usd"], t["unrealized_pnl_usd"], t["total_pnl_usd"], lb["reconciliation"]["ok"]))
    for w in lb.get("state_warnings", []) + lb.get("input_warnings", []):
        print("  warning: " + w, file=sys.stderr)
    if a.do_print:
        for e in lb["bots"]:
            print("  %-26s %-14s closed=%2d open=%d real=%8.2f unr=%7.2f tot=%8.2f PF=%s avgR=%s DD=%s%% %s x%.2f score=%.1f %s"
                  % (e["name"], e["kind"], e["closed"], e["open"], e["realized_pnl_usd"], e["unrealized_pnl_usd"], e["total_pnl_usd"],
                     e["profit_factor"], e["avg_r"], e["max_drawdown_pct_of_sleeve"], e["tier"], e["risk_multiplier"], e["desk_score"], "; ".join(e["tier_reasons"])))
    return 0 if lb["reconciliation"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
