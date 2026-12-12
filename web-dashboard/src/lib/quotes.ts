import type { CryptoQuote, EquityQuote } from '../types/live';

export interface Tick {
  symbol: string;
  price: number;
  changePct: number | null;
  tag: string;
}

export function n(v: string | undefined): number | null {
  if (v === undefined || v === '') return null;
  const x = parseFloat(v);
  return Number.isFinite(x) ? x : null;
}

export function cryptoTick(q: CryptoQuote): Tick | null {
  const mark = n(q.mark);
  if (mark === null) return null;
  const prev = n(q.prev_close);
  return {
    symbol: q.symbol.replace('-USD', ''),
    price: mark,
    changePct: prev ? ((mark - prev) / prev) * 100 : null,
    tag: '24/7',
  };
}

export function equityTick(q: EquityQuote): Tick | null {
  const reg = n(q.last_reg_trade);
  const ext = n(q.last_ext_trade);
  const regT = q.last_reg_trade_time ? Date.parse(q.last_reg_trade_time) : 0;
  const extT = q.last_ext_trade_time ? Date.parse(q.last_ext_trade_time) : 0;
  const useExt = ext !== null && extT > regT;
  const price = useExt ? ext : reg;
  if (price === null) return null;
  const prev = n(q.official_prior_close);
  return {
    symbol: q.symbol,
    price,
    changePct: prev ? ((price - prev) / prev) * 100 : null,
    tag: useExt ? 'EXT' : 'RTH',
  };
}
