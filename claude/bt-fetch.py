import sys, time, json, urllib.request, os
import pandas as pd
from datetime import datetime, timezone, timedelta

COINS = ["BTC","ETH","SOL","XRP","DOGE","ADA","AVAX","LINK","LTC","DOT","ATOM","UNI","NEAR","AAVE"]
START = datetime(2021,1,1,tzinfo=timezone.utc)
END = datetime(2026,12,10,tzinfo=timezone.utc)
STEP = timedelta(hours=300)

def get(url):
    for i in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"jarvis-research"}), timeout=20) as r:
                return json.load(r)
        except Exception as e:
            time.sleep(1+i)
    return []

for c in COINS:
    out = f"data/{c}.csv"
    if os.path.exists(out): continue
    rows = []; t = START
    while t < END:
        e = min(t+STEP, END)
        u = f"https://api.exchange.coinbase.com/products/{c}-USD/candles?granularity=3600&start={t.strftime('%Y-%m-%dT%H:%M:%SZ')}&end={e.strftime('%Y-%m-%dT%H:%M:%SZ')}"
        rows += get(u); t = e; time.sleep(0.12)
    if not rows: print(c, "none"); continue
    df = pd.DataFrame(rows, columns=["t","low","high","open","close","vol"]).drop_duplicates("t").sort_values("t")
    os.makedirs("data", exist_ok=True); df.to_csv(out, index=False)
    print(c, len(df), pd.to_datetime(df.t.iloc[0],unit="s"), flush=True)
