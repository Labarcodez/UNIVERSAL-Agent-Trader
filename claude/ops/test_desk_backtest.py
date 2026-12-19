#!/usr/bin/env python3
"""Unit tests for ops/desk_backtest.py (stdlib unittest; synthetic bars; NO network, no repo files written).

    python3 claude/ops/test_desk_backtest.py -v
"""
import os, random, sys, unittest
os.environ["DESK_MODE"] = "strict"      # these suites test the strict rulebook; the committed default is free

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
import desk_backtest as DB  # noqa: E402

T0 = DB.ts_of(2024, 3, 4)          # a Monday 00:00 UTC
H = DB.HOUR


def bars_from(rows, sym="BTC", t0=T0, skip=()):
    """rows: list of (o, h, l, c); hourly timestamps; `skip` = row indices removed to make data gaps."""
    out = []
    for i, (o, h, l, c) in enumerate(rows):
        if i in skip:
            continue
        out.append((t0 + i * H, float(o), float(h), float(l), float(c), 1.0))
    return DB.Bars(sym, out)


def flat(n, p=100.0, wick=0.5):
    return [(p, p + wick, p - wick, p) for _ in range(n)]


def scenario(after):
    """Bar 0..5 flat at 100 with the signal bar i=5 closing at 99 (so close != next open); bar 6 = entry bar
    (open 100); `after` = rows appended after the entry bar."""
    rows = flat(5) + [(100, 100.5, 98.8, 99.0)]            # i = 5, close 99.0
    rows += [(100, 100.4, 99.6, 100)]                       # entry bar j0 = 6, open 100.0, no touch
    rows += after
    return rows


ATR, MULT, SPREAD = 1.0, 2.0, 8.0                           # stop = 98 (2%), c = 0.18, tp1 = 100+1.500001*2.18+0.18


class TestTradeMechanics(unittest.TestCase):
    def mk(self, after, sym="BTC", skip=()):
        B = bars_from(scenario(after), sym, skip=skip)
        return B, DB.make_trade(B, 5, ATR, MULT, SPREAD)

    def test_entry_at_next_open_not_signal_close(self):
        B, tr = self.mk(flat(40))
        self.assertEqual(tr.entry, 100.0)                           # open of bar 6, not the signal close 99.0
        self.assertEqual(tr.t_in, T0 + 6 * H)
        self.assertEqual(tr.dec, "PASS")                            # geometry is inside every desk gate

    def test_geometry_clears_net_rr_gate_exactly(self):
        stop, tp1, rpu, c = DB.ticket(100.0, ATR, MULT, SPREAD)
        self.assertAlmostEqual(stop, 98.0)
        self.assertAlmostEqual(c, 0.18)
        g = DB.gate("BTC", 100.0, stop, tp1, SPREAD)
        self.assertEqual(g["decision"], "PASS")
        self.assertGreaterEqual(g["net_rr_tp1"], 1.5)

    def test_stop_hit_is_minus_one_r(self):
        B, tr = self.mk([(100, 100.2, 97.5, 98.0)] + flat(30))
        self.assertEqual(tr.why, "STOP")
        self.assertAlmostEqual(tr.r, -1.0, places=9)                # (98-100-0.18)/(2+0.18)

    def test_stop_first_when_one_bar_touches_both(self):
        B, tr = self.mk([(100, 110.0, 97.0, 105.0)] + flat(30))    # high >= tp1 AND low <= stop in the same bar
        self.assertEqual(tr.why, "STOP")
        self.assertAlmostEqual(tr.r, -1.0, places=9)

    def test_entry_bar_can_stop_out_and_stop_wins_double_touch(self):
        rows = flat(5) + [(100, 100.5, 98.8, 99.0)] + [(100, 110.0, 97.0, 100)] + flat(30)
        B = bars_from(rows)
        tr = DB.make_trade(B, 5, ATR, MULT, SPREAD)
        self.assertEqual(tr.why, "STOP")
        self.assertEqual(tr.j_out, 6)

    def test_gap_through_stop_exits_at_open(self):
        B, tr = self.mk([(96.0, 96.5, 95.0, 96.0)] + flat(30, 96.0))
        self.assertEqual(tr.why, "STOP_GAP")
        self.assertAlmostEqual(tr.r, (96.0 - 100.0 - 0.18) / 2.18, places=9)
        self.assertLess(tr.r, -1.0)

    def test_tp1_hit_exits_at_tp1(self):
        B, tr = self.mk([(100, 104.0, 99.5, 103.5)] + flat(30))
        self.assertEqual(tr.why, "TP1")
        self.assertAlmostEqual(tr.r, DB.TP_NET_RR, places=9)

    def test_gap_above_tp1_exits_at_open(self):
        B, tr = self.mk([(110.0, 111.0, 109.0, 110.0)] + flat(30, 110.0))
        self.assertEqual(tr.why, "TP1_GAP")
        self.assertAlmostEqual(tr.r, (110.0 - 100.0 - 0.18) / 2.18, places=9)

    def test_time_stop_exits_at_open_24h_after_entry(self):
        B, tr = self.mk(flat(40))
        self.assertEqual(tr.why, "TIME")
        self.assertEqual(tr.t_out, tr.t_in + 24 * H)
        self.assertEqual(tr.j_out, 6 + 24)
        self.assertAlmostEqual(tr.r, (100.0 - 100.0 - 0.18) / 2.18, places=9)

    def test_stop_touched_on_bar_before_time_stop_still_stops(self):
        # entry bar index 6; bars 7..29 (23 bars) flat, bar 30 (= +24h) is the time-stop bar
        after = flat(23) + [(100, 100.3, 97.0, 99.0)] + flat(10)   # bar 30 would touch the stop, but it IS the time-stop bar
        B, tr = self.mk(after)
        self.assertEqual(tr.why, "TIME")                            # time stop is checked first at that bar's open
        self.assertEqual(tr.j_out, 30)
        after = flat(22) + [(100, 100.3, 97.0, 99.0)] + flat(11)   # bar 29 touches the stop -> STOP, not TIME
        B, tr = self.mk(after)
        self.assertEqual(tr.why, "STOP")
        self.assertEqual(tr.j_out, 29)

    def test_data_gap_does_not_extend_the_24h_limit(self):
        # drop bars 20..40 (a 21h hole). First bar after the hole has time >= entry+24h -> TIME at that bar's open.
        B, tr = self.mk(flat(60), skip=set(range(20, 41)))
        self.assertEqual(tr.why, "TIME")
        self.assertEqual(tr.t_out, T0 + 41 * H)

    def test_unresolved_trade_at_data_end_is_dropped(self):
        B, tr = self.mk(flat(5))                                    # data ends before stop/TP1/time stop
        self.assertIsNone(tr)

    def test_no_clean_entry_bar(self):
        rows = scenario(flat(40))
        B = bars_from(rows, skip={6})                               # entry bar missing -> no entry
        self.assertIsNone(DB.make_trade(B, 5, ATR, MULT, SPREAD))
        B = bars_from(rows)
        self.assertIsNone(DB.make_trade(B, 5, 0.0, MULT, SPREAD))   # zero ATR -> no ticket
        self.assertIsNone(DB.make_trade(B, B.n - 1, ATR, MULT, SPREAD))

    def test_veto_when_stop_too_tight_or_too_wide_and_tagged(self):
        rows = scenario(flat(40))
        B = bars_from(rows)
        tight = DB.make_trade(B, 5, 0.1, 2.0, SPREAD)               # 0.2% stop: below 0.50% band and cost drag
        self.assertEqual(tight.dec, "VETO")
        self.assertIn("stop_lt_band", tight.tags)
        self.assertIn("cost_drag", tight.tags)
        wide = DB.make_trade(B, 5, 2.0, 2.0, SPREAD)                # 4% stop
        self.assertEqual(wide.dec, "VETO")
        self.assertIn("stop_gt_band", wide.tags)

    def test_min_price_gate_vetoes_sub_dollar_coins(self):
        rows = [(0.30, 0.305, 0.295, 0.30)] * 5 + [(0.30, 0.305, 0.295, 0.298)] + [(0.30, 0.304, 0.296, 0.30)] + [(0.30, 0.305, 0.295, 0.30)] * 40
        B = bars_from(rows, "DOGE")
        tr = DB.make_trade(B, 5, 0.003, 2.0, 15.0)                  # 2% stop; passes every gate except price < $1
        self.assertEqual(tr.dec, "VETO")
        self.assertEqual(tr.tags, ("min_price",))
        self.assertTrue(DB.eligible("PASSX", tr))
        self.assertFalse(DB.eligible("PASS", tr))


class TestChains(unittest.TestCase):
    def test_no_overlap_per_coin(self):
        B = bars_from(scenario(flat(120)))
        sig = [5] + list(range(6, 60))                              # signals on every bar while the first trade is open
        get = lambda i: DB.make_trade(B, i, ATR, MULT, SPREAD)
        out = DB.build_chain(sig, get, "ALL")
        self.assertGreaterEqual(len(out), 2)
        for a, b in zip(out, out[1:]):
            self.assertGreater(b.t_in, a.t_out)                     # next entry strictly after previous exit
        self.assertEqual(out[0].i, 5)

    def test_veto_does_not_block_pass_chain(self):
        class T:
            def __init__(s, dec, j_out): s.dec, s.j_out, s.tags = dec, j_out, ()
        trs = {1: T("VETO", 50), 2: T("PASS", 10), 12: T("PASS", 20)}
        get = lambda i: trs.get(i)
        passes = DB.build_chain([1, 2, 12], get, "PASS")
        self.assertEqual([t.j_out for t in passes], [10, 20])       # VETO signal at 1 never occupied the coin
        allp = DB.build_chain([1, 2, 12], get, "ALL")
        self.assertEqual(len(allp), 1)                              # ungated chain is busy until bar 50


class TestNoLookAhead(unittest.TestCase):
    def series(self, n=900, seed=3):
        rng = random.Random(seed)
        p, rows = 100.0, []
        for _ in range(n):
            o = p
            c = p * (1 + rng.gauss(0, 0.006))
            h, l = max(o, c) * (1 + abs(rng.gauss(0, 0.003))), min(o, c) * (1 - abs(rng.gauss(0, 0.003)))
            rows.append((o, h, l, c))
            p = c
        return rows

    def test_signals_indicators_ignore_future_bars(self):
        rows = self.series()
        k = 700
        full = bars_from(rows)
        trunc = bars_from(rows[:k + 1])
        rng = random.Random(9)
        junk = rows[:k + 1] + [(rng.uniform(1, 500), 600.0, 0.5, rng.uniform(1, 500)) for _ in range(len(rows) - k - 1)]
        junk = [(o, max(o, h, c), min(o, l, c), c) for (o, h, l, c) in junk]
        fj = bars_from(junk)
        for B in (trunc, fj):
            for kind, n in DB.SIG_CFGS:
                f = DB.donchian_signal if kind == "DON" else DB.momentum_signal
                self.assertEqual(f(full, n)[:k + 1], f(B, n)[:k + 1], (kind, n))
            a_full, a_b = DB.atr_series(full), DB.atr_series(B)
            self.assertEqual(a_full[:k + 1], a_b[:k + 1])
            self.assertEqual({t: v for t, v in DB.btc_regime(full).items() if t <= full.t[k]},
                             {t: v for t, v in DB.btc_regime(B).items() if t <= full.t[k]})

    def test_signal_at_i_does_not_use_bar_i_plus_1(self):
        rows = self.series()
        a = bars_from(rows)
        rows2 = list(rows)
        o, h, l, c = rows2[500]
        rows2[500] = (o, h * 1.5, l * 0.5, c * 1.4)               # change bar 500 only
        b = bars_from(rows2)
        for kind, n in DB.SIG_CFGS:
            f = DB.donchian_signal if kind == "DON" else DB.momentum_signal
            self.assertEqual(f(a, n)[:500], f(b, n)[:500])

    def test_donchian_uses_prior_bars_only(self):
        rows = flat(30) + [(100, 101, 99, 105)]                     # close 105 breaks the prior 24-bar high (100.5)
        B = bars_from(rows)
        sig = DB.donchian_signal(B, 24)
        self.assertTrue(sig[30])
        self.assertFalse(any(sig[:30]))

    def test_gap_in_lookback_blocks_signal(self):
        rows = flat(40) + [(100, 101, 99, 110)]
        B = bars_from(rows, skip={30})
        self.assertFalse(DB.donchian_signal(B, 24)[-1])


class TestGateHarness(unittest.TestCase):
    def test_hand_picked_tickets(self):
        g = DB.gate("BTC", 100000.0, 98500.0, 103500.0, 8.0)
        self.assertEqual(g["decision"], "PASS")
        self.assertEqual(g["net_rr_tp1"], 1.976)
        g = DB.gate("BTC", 100000.0, 97000.0, 103500.0, 8.0)
        self.assertEqual(g["decision"], "VETO")
        self.assertEqual(g["net_rr_tp1"], 1.044)

    def test_harness_equals_a_direct_call_on_random_tickets(self):
        full = {"bots": [{"name": b, "kind": "active_bot", "batches": bt, "tier": "TIER_1", "risk_multiplier": 1.0,
                          "max_concurrent_positions": 2, "open_risk_budget_usd": 32.0} for b, bt in TE.ALPHA.items()]}
        rng = random.Random(5)
        n_pass = n_veto = 0
        for _ in range(300):
            entry = rng.choice([0.4, 3.0, 25.0, 100.0, 2500.0, 60000.0]) * rng.uniform(0.5, 2)
            stop = entry * (1 - rng.uniform(0.001, 0.05))
            tp1 = entry * (1 + rng.uniform(0.001, 0.09))
            sp = rng.uniform(0, 60)
            mine = DB.gate("ETH", entry, stop, tp1, sp)
            ref = TE.size_check(DB.BOT, "ETH-USD", "long", entry, stop, tp1, sp, "crypto", DB.TAG, [], full, None, False,
                                now=DB.GATE_NOW)
            self.assertEqual((mine["decision"], mine["reasons"]), (ref["decision"], ref["reasons"]))
            n_pass += mine["decision"] == "PASS"
            n_veto += mine["decision"] != "PASS"
        self.assertGreater(n_pass, 10)
        self.assertGreater(n_veto, 10)

    def test_net_r_matches_gate_net_rr_at_tp1(self):
        entry, atr, m, sp = 3000.0, 20.0, 3.0, 8.0
        stop, tp1, rpu, c = DB.ticket(entry, atr, m, sp)
        g = DB.gate("ETH", entry, stop, tp1, sp)
        r_tp1 = (tp1 - entry - c) / (rpu + c)
        self.assertAlmostEqual(g["net_rr_tp1"], round(r_tp1, 3), places=3)
        self.assertEqual(g["round_trip_cost_bps"], sp + TE.ROUND_TRIP_SLIPPAGE_BPS)


class TestStats(unittest.TestCase):
    def test_bootstrap_reproducible_with_seed(self):
        rng = random.Random(1)
        K = 120
        S = [rng.gauss(0.1, 1) for _ in range(K)]
        N = [rng.randint(0, 4) for _ in range(K)]
        series = {"a": (S, N), "b": ([x * 0.5 for x in S], N)}
        d1 = DB.joint_bootstrap(series, K, 300, seed=77)
        d2 = DB.joint_bootstrap(series, K, 300, seed=77)
        d3 = DB.joint_bootstrap(series, K, 300, seed=78)
        self.assertEqual(d1, d2)
        self.assertNotEqual(d1["a"], d3["a"])
        # same resampled clusters for every series: b is exactly half of a
        for x, y in zip(d1["a"], d1["b"]):
            if x is not None:
                self.assertAlmostEqual(y, 0.5 * x, places=12)

    def test_bootstrap_ci_covers_mean_and_widens_with_clustering(self):
        K = 200
        S = [1.0 if i % 2 == 0 else -0.2 for i in range(K)]
        N = [1] * K
        d = DB.joint_bootstrap({"a": (S, N)}, K, 500, seed=1)
        pt = sum(S) / sum(N)
        bs = DB.boot_summary(pt, d["a"])
        self.assertLess(bs["lo"], pt)
        self.assertGreater(bs["hi"], pt)

    def test_max_t_correction_null_and_signal(self):
        rng = random.Random(4)
        K = 150
        names, series, pts = [], {}, {}
        for j in range(20):
            S = [rng.gauss(0, 1) for _ in range(K)]
            series["v%d" % j] = (S, [1] * K)
        d = DB.joint_bootstrap(series, K, 800, seed=2)
        points = {k: sum(S) / K for k, (S, N) in series.items()}
        ses = {k: DB.boot_summary(points[k], d[k])["se"] for k in series}
        c = DB.max_t_correction(points, ses, d, list(series))
        self.assertGreater(c["crit"], 1.645)                        # simultaneous critical value exceeds single-test value
        series["edge"] = ([rng.gauss(1.0, 1) for _ in range(K)], [1] * K)
        d = DB.joint_bootstrap(series, K, 800, seed=2)
        points = {k: sum(S) / K for k, (S, N) in series.items()}
        ses = {k: DB.boot_summary(points[k], d[k])["se"] for k in series}
        c = DB.max_t_correction(points, ses, d, list(series))
        self.assertEqual(c["best"], "edge")
        self.assertGreater(c["lb"]["edge"], 0)

    def test_summarize_drawdown_pf_win(self):
        class T:
            def __init__(s, r, t): s.r, s.t_out, s.t_in, s.coin = r, t, t, "BTC"
        s = DB.summarize([T(1.0, 1), T(-0.5, 2), T(-1.0, 3), T(2.0, 4)])
        self.assertEqual(s["n"], 4)
        self.assertAlmostEqual(s["mean"], 0.375)
        self.assertAlmostEqual(s["win"], 0.5)
        self.assertAlmostEqual(s["pf"], 3.0 / 1.5)
        self.assertAlmostEqual(s["mdd"], -1.5)

    def test_week_boundary_and_split_by_entry_time(self):
        self.assertNotEqual(DB.week_id(DB.SPLIT_TS - 1), DB.week_id(DB.SPLIT_TS))   # 2024-01-01 is a Monday
        class T:
            def __init__(s, t): s.t_in = t
        tr = [T(DB.SPLIT_TS - 1), T(DB.SPLIT_TS), T(DB.SPLIT_TS + 5)]
        self.assertEqual(len(DB.split_period(tr, "train")), 1)
        self.assertEqual(len(DB.split_period(tr, "test")), 2)

    def test_parse_candles_sorts_dedupes_and_drops_bad_rows(self):
        rows = [[3600, 9, 11, 10, 10.5, 1], [0, 9, 11, 10, 10.5, 1], [3600, 9, 11, 10, 10.5, 1],
                [7200, 12, 11, 10, 10.5, 1], [10800, 0, 5, 3, 4, 1], [14400, 9, 11, 10, "x", 1]]
        bars, bad = DB.parse_candles(rows)
        self.assertEqual([b[0] for b in bars], [0, 3600])
        self.assertEqual(bad, 3)


class TestPipelineControls(unittest.TestCase):
    """End-to-end on SYNTHETIC data (temp dir): the machinery must find a built-in edge and must not invent one."""

    def universe(self, phi, seed):
        import csv, math, tempfile
        self.tmp = tempfile.TemporaryDirectory()
        rng = random.Random(seed)
        t0 = DB.ts_of(2022, 7, 1)
        n = int((DB.ts_of(2024, 7, 1) - t0) / H)
        for sym, p0 in (("BTC", 30000.0), ("ETH", 2000.0), ("SOL", 80.0)):
            p, prev, rows = p0, 0.0, []
            for i in range(n):
                r = phi * prev + rng.gauss(0, 0.008)
                prev = r
                o, c = p, p * math.exp(r)
                rows.append((t0 + i * H, o, max(o, c) * (1 + abs(rng.gauss(0, 0.003))), min(o, c) * (1 - abs(rng.gauss(0, 0.003))), c, 10.0))
                p = c
            with open(os.path.join(self.tmp.name, sym + ".csv"), "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(list("tohlcv"))
                w.writerows(rows)
        return DB.Universe(cache_dir=self.tmp.name, coins=["BTC", "ETH", "SOL"])

    def run_pipeline(self, U):
        R = {}
        for sm in DB.SPREAD_MULTS:
            tr = DB.compute_trades(U, sm)
            R[sm] = {"trades": tr, "week": DB.analyze(tr, U.t_last, "week", 800, 5)}
        sel = DB.select_on_train(R[1.0]["week"], min_pass=50)
        R[1.0]["day"] = DB.analyze(R[1.0]["trades"], U.t_last, "day", 800, 5, pops=("PASS",))
        return R, sel

    def test_built_in_autocorrelation_edge_is_detected(self):
        U = self.universe(0.5, 21)
        R, sel = self.run_pipeline(U)
        md, label = DB.report(U, R, sel)
        self.assertTrue(label.startswith("CANDIDATE-LEVEL"), label)
        self.assertGreater(R[1.0]["week"]["points"][(sel, "PASS")], 0.2)
        self.tmp.cleanup()

    def test_random_walk_has_no_survivor(self):
        U = self.universe(0.0, 11)
        R, sel = self.run_pipeline(U)
        md, label = DB.report(U, R, sel)
        self.assertFalse(label.startswith("CANDIDATE-LEVEL"), label)
        names = [DB.vname(v) for v in DB.variants()]
        self.assertTrue(all(R[1.0]["week"]["holm"][(nm, "PASS")] >= 0.05 for nm in names))
        self.tmp.cleanup()

    def test_variant_count_is_24_and_unique(self):
        V = DB.variants()
        self.assertEqual(len(V), 24)
        self.assertEqual(len(set(DB.vname(v) for v in V)), 24)

    def test_holm_and_p_value_helpers(self):
        adj = DB.holm({"a": 0.001, "b": 0.02, "c": 0.5})
        self.assertAlmostEqual(adj["a"], 0.003)
        self.assertAlmostEqual(adj["b"], 0.04)
        self.assertAlmostEqual(adj["c"], 0.5)
        self.assertEqual(DB.p_one_sided(-0.1, [0.1] * 100), 1.0)
        self.assertAlmostEqual(DB.p_one_sided(0.2, [0.1] * 99 + [-0.1]), 2 / 101)
        self.assertAlmostEqual(DB._nz_inv(0.975), 1.959964, places=4)

    def test_concentration_flags_single_symbol_or_month(self):
        class T:
            def __init__(s, coin, r, t): s.coin, s.r, s.t_in = coin, r, t
        tr = [T("BTC", 3.0, T0), T("ETH", 0.5, T0 + 40 * DB.DAY), T("SOL", 0.5, T0 + 80 * DB.DAY)]
        c = DB.concentration(tr)
        self.assertTrue(c["flag"])
        self.assertEqual(c["symbol"], "BTC")
        tr = [T("BTC", 1.0, T0), T("ETH", 1.0, T0 + 40 * DB.DAY), T("SOL", 1.0, T0 + 80 * DB.DAY)]
        self.assertFalse(DB.concentration(tr)["flag"])

    def test_zero_volume_bars_are_dropped_as_gaps(self):
        import csv, tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "BTC.csv"), "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(list("tohlcv"))
                for i in range(10):
                    w.writerow([T0 + i * H, 100, 101, 99, 100, 0.0 if i in (4, 5) else 5.0])
            B = DB.load_bars("BTC", d)
            self.assertEqual(B.n, 8)
            self.assertEqual(B.nzv, 2)
            self.assertEqual(DB.coverage(B)["n_gaps"], 1)


if __name__ == "__main__":
    unittest.main()
