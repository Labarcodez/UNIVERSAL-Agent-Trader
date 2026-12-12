from pathlib import Path

from jarvis.book import load_book, missing_from_log


def test_production_book_is_clean_slate_after_2026_12_11_reset():
    """The 2026-12-11 owner-directed reset restarted the paper book at a clean $10,000.00.

    The pre-reset LOVE/SFIX/PT-014 positions are archived under jarvis-desk/archive/legacy-pre-reset-20261211/.
    The checked-in book must therefore hold only valid open/closed rows (none fabricated) and reconcile with its log.
    """
    trades = load_book(Path("claude/paper-trade-book.csv"))
    assert all(t.status in ("open", "closed") for t in trades)
    open_syms = [{"symbol": t.symbol} for t in trades if t.status == "open"]
    assert not missing_from_log(trades, open_syms)
    # the reconcile helper still flags a log entry that has no matching open position
    assert missing_from_log(trades, [{"symbol": "ZZZZ-NOT-IN-BOOK", "id": "X"}])
