import glob, itertools, json, numpy as np, pandas as pd
COST = 0.0015  # per side: 10 bps fee + 5 bps slippage (ledger convention)
SPLIT = pd.Timestamp("2024-01-01", tz="UTC")

def load():
    d = {}
    for f in sorted(glob.glob("data/*.csv")):
        df = pd.read_csv(f); df["ts"] = pd.to_datetime(df.t, unit="s", utc=True)
        d[f.split("/")[-1][:-4]] = df.reset_index(drop=True)
    return d

def run(df, side, lb, mv, vr, stop, rr, hold):
    o,h,l,c,v = (df[k].values for k in ["open","high","low","close","vol"])
    s = pd.Series
    hi = s(h).rolling(lb).max().shift(1).values; lo = s(l).rolling(lb).min().shift(1).values
    ret = (s(c)/s(c).shift(24)-1).values
    rv = (s(v)/s(v).rolling(24*14).mean().shift(1)).values
    n = len(df); trades = []; i = max(lb, 24*15)
    while i < n-hold-2:
        if side>0: sig = c[i]>hi[i] and ret[i]>mv and rv[i]>vr
        else: sig = c[i]<lo[i] and ret[i]<-mv and rv[i]>vr
        if not sig: i+=1; continue
        e = o[i+1]*(1+COST*side); sp = e*stop; tp = rr*sp
        stp = e-side*sp; tgt = e+side*tp; ex=None; j=i+1
        for j in range(i+1, i+1+hold):
            if side>0:
                if l[j]<=stp: ex=stp; break
                if h[j]>=tgt: ex=tgt; break
            else:
                if h[j]>=stp: ex=stp; break
                if l[j]<=tgt: ex=tgt; break
        else: ex=c[j]
        ex = ex*(1-COST*side)
        r = side*(ex-e)/sp
        trades.append((df.ts[i+1], r)); i = j+1
    return trades

def stats(r):
    r = np.array(r)
    if len(r)==0: return dict(n=0)
    w=r[r>0].sum(); l=-r[r<0].sum()
    rng=np.random.default_rng(0); bs=[rng.choice(r,len(r)).mean() for _ in range(2000)]
    return dict(n=len(r), exp=r.mean(), pf=w/l if l>0 else np.inf, win=(r>0).mean(), lo=np.percentile(bs,2.5), hi=np.percentile(bs,97.5))

if __name__=="__main__":
    D = load()
    grid = list(itertools.product([1,-1],[24,72,168],[0.03,0.06],[1.5,2.5],[0.02,0.04],[1.5,3],[48]))
    res=[]
    for g in grid:
        tr=[]
        for k,df in D.items(): tr += run(df,*g)
        a=[r for t,r in tr if t<SPLIT]; b=[r for t,r in tr if t>=SPLIT]
        sa,sb=stats(a),stats(b)
        res.append(dict(side=g[0],lb=g[1],mv=g[2],vr=g[3],stop=g[4],rr=g[5],hold=g[6],n_is=sa['n'],exp_is=sa.get('exp'),n_oos=sb['n'],exp_oos=sb.get('exp'),pf_oos=sb.get('pf'),lo_oos=sb.get('lo'),hi_oos=sb.get('hi')))
    R=pd.DataFrame(res); R.to_csv("grid.csv",index=False)
    print("trials:",len(R))
    ok=R[(R.n_is>=100)&(R.n_oos>=100)]
    print("IS-positive:",(ok.exp_is>0).sum(),"of",len(ok)," OOS-positive:",(ok.exp_oos>0).sum()," both:",((ok.exp_is>0)&(ok.exp_oos>0)).sum())
    print("corr IS vs OOS expectancy:",ok[["exp_is","exp_oos"]].corr().iloc[0,1])
    print(ok.sort_values("exp_is",ascending=False).head(8).round(3).to_string())
    print("--- all-variant mean OOS exp by side:"); print(ok.groupby("side").exp_oos.mean().round(3))
