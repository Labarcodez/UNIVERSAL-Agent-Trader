# J.A.R.V.I.S Paper Trading Terminal

React 18 + TypeScript + Vite dashboard for the UNIVERSAL-Agent-Trader paper book.

## Commands

```bash
npm ci
npm run dev      # regenerates JSON from ../claude/paper-trade-book.csv
npm run build    # production build to dist/
```

## Data

`scripts/generate-dashboard-data.mjs` reads `claude/paper-trade-book.csv` and writes:

- `public/data/dashboard_data.json` (fetched at runtime on GitHub Pages)
- `src/data/dashboard_data.json` (bundled offline fallback)

## How "live" works (2026-12-19)

- Desk JSON is read straight from `raw.githubusercontent.com/.../main/web-dashboard/public/data/` (falls back to the deployed `./data/`), so it no longer waits for a Pages redeploy. GitHub caches raw files for up to 5 minutes. Only files whose sha changed in `manifest.json` are refetched.
- The paper book (`claude/paper-trade-book.csv`) is read from `main` at most every 5 minutes and drives the Profit Calendar.
- Crypto prices come from Coinbase public tickers in the browser every 15 s. The badge says LIVE PRICES only when the newest quote is under 30 s old. Equities are desk marks and are labelled with their age.
- The desk itself runs about 36 times a week, so desk data (signals, proposals, positions, marks) is only as fresh as the last desk run. The badge shows that age: fresh up to 90 min, aging up to 6 h, stale after that.
- Polling pauses while the tab is hidden.

## Profit Calendar

Realized P&L per America/Denver calendar day = sum of `pnl_usd` of closed rows grouped by `closed_utc`. Open positions are unrealized and shown separately, never added into a day. The book is header-only until the first paper trade closes, so every day reads $0.00 until then. Tests: `node --experimental-strip-types --test src/lib/dailyPnl.test.mjs`.

## GitHub Pages

Pushes to `main` deploy via `.github/workflows/deploy-dashboard.yml`.

Live URL: [https://labarcodez.github.io/UNIVERSAL-Agent-Trader/](https://labarcodez.github.io/UNIVERSAL-Agent-Trader/)