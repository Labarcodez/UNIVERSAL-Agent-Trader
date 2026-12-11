from pathlib import Path

from jarvis.book import load_book, missing_from_log


def test_production_book_has_love_sfix():
    book = Path("claude/paper-trade-book.csv")
    trades = load_book(book)
    syms = {t.symbol for t in trades if t.status == "open"}
    assert "LOVE" in syms and "SFIX" in syms
    notes = missing_from_log(trades, [{"symbol": "LOVE"}, {"symbol": "SFIX"}])
    assert not notes
    pt14 = next(t for t in trades if t.id == "PT-014")
    assert abs(pt14.qty - 260.2865) < 0.01
    assert abs(pt14.entry - 6.4032) < 1e-4