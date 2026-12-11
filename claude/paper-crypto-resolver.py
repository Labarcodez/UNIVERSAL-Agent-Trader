#!/usr/bin/env python3
"""Resolve open RC-1 crypto paper shorts from Coinbase 5-min candles. Paper only. Usage: mark_crypto.py trades.csv"""
import csv,sys,json,urllib.request,datetime as dt
rows=list(csv.DictReader(open(sys.argv[1])));out=[]
def candles(sym,s,e):
    u=f"https://api.exchange.coinbase.com/products/{sym}/candles?granularity=300&start={s:%Y-%m-%dT%H:%M:%SZ}&end={e:%Y-%m-%dT%H:%M:%SZ}"
    return sorted(json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"x"}))))
now=dt.datetime.now(dt.timezone.utc)
for r in rows:
    if r["batch"]=="RC-1" and r["status"]=="open":
        o=dt.datetime.strptime(r["opened_utc"],"%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
        if now-o<dt.timedelta(minutes=10): out.append(r); continue
        e=float(r["entry"]);stop=e*1.03;tp=e*0.97;ts=o+dt.timedelta(hours=24)
        for t,lo,hi,op,cl,v in candles(r["symbol"],o,min(now,ts)):
            bt=dt.datetime.fromtimestamp(t,dt.timezone.utc)
            if bt<o: continue
            ex=None
            if hi>=stop: ex,why=stop,"stop"
            elif lo<=tp: ex,why=tp,"TP1"
            elif bt+dt.timedelta(minutes=5)>=ts: ex,why=cl,"time stop"
            if ex:
                xa=ex*1.0005;q=float(r["qty"]);p=(e-xa)*q
                r.update(status="closed",closed_utc=bt.strftime("%Y-%m-%dT%H:%MZ"),mark_or_exit=round(xa,6),pnl_usd=round(p,2),pnl_pct=round(p/(e*q)*100,2),r=round(p/(0.03*e*q),3),reason=why);break
    out.append(r)
w=csv.DictWriter(open(sys.argv[1],"w",newline=""),fieldnames=list(rows[0].keys()));w.writeheader();w.writerows(out)
