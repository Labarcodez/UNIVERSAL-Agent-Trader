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

## GitHub Pages

Pushes to `main` deploy via `.github/workflows/deploy-dashboard.yml`.

Live URL: [https://labarcodez.github.io/UNIVERSAL-Agent-Trader/](https://labarcodez.github.io/UNIVERSAL-Agent-Trader/)