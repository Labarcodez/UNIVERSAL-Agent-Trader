# ===== agents/a01_donchian_trend.py =====
import numpy as np, pandas as pd
NAME="donchian_trend"; FAMILY="trend"
DESCRIPTION="Long when close breaks the prior N-bar high; exit when close breaks the prior M-bar low. Long/flat."
ARMS=[{"n":n,"m":m} for n,m in ((24,12),(48,24),(96,48),(168,72),(336,168),(480,240),(720,360))]
def positions(df, n, m):
    c=df.close; hi=df.high.rolling(n).max().shift(1); lo=df.low.rolling(m).min().shift(1)
    s=pd.Series(np.nan,index=df.index)
    s[c>hi]=1.0; s[c<lo]=0.0
    s.iloc[0]=0.0 if np.isnan(s.iloc[0]) else s.iloc[0]
    return s.ffill().fillna(0).values

# ===== agents/a02_sma_cross.py =====
import numpy as np, pandas as pd
NAME="sma_cross"; FAMILY="trend"
DESCRIPTION="Long when fast SMA is above slow SMA, else flat."
ARMS=[{"f":f,"s":s} for f,s in ((6,24),(12,48),(24,96),(24,168),(48,168),(72,336),(168,720))]
def positions(df, f, s):
    c=df.close; a=c.rolling(f).mean(); b=c.rolling(s).mean()
    return (a>b).astype(float).values

# ===== agents/a03_tsmom.py =====
import numpy as np, pandas as pd
NAME="tsmom"; FAMILY="momentum"
DESCRIPTION="Time-series momentum: sign of the trailing N-bar return; long/flat, with two long/short arms."
ARMS=[{"n":24,"ls":False},{"n":72,"ls":False},{"n":168,"ls":False},{"n":336,"ls":False},{"n":720,"ls":False},{"n":168,"ls":True},{"n":720,"ls":True}]
def positions(df, n, ls):
    r=df.close/df.close.shift(n)-1
    p=np.sign(r).fillna(0.0)
    if not ls: p=p.clip(lower=0.0)
    return p.values

# ===== agents/a04_volume_breakout.py =====
import numpy as np, pandas as pd
NAME="volume_breakout"; FAMILY="breakout"
DESCRIPTION="Close breaks prior N-bar high with volume above a multiple of its 24h average and a 24h move filter; hold H bars then flat. Some arms also short breakdowns."
ARMS=[
 {"n":24,"vr":1.5,"mv":0.01,"h":12,"short":False},
 {"n":48,"vr":1.5,"mv":0.02,"h":24,"short":False},
 {"n":72,"vr":2.0,"mv":0.02,"h":24,"short":False},
 {"n":168,"vr":1.5,"mv":0.03,"h":48,"short":False},
 {"n":168,"vr":2.0,"mv":0.03,"h":72,"short":False},
 {"n":48,"vr":1.5,"mv":0.02,"h":24,"short":True},
 {"n":168,"vr":1.5,"mv":0.03,"h":48,"short":True},
]
def positions(df, n, vr, mv, h, short):
    c=df.close; v=df.vol
    vratio=v/v.rolling(24).mean().shift(1)
    mv24=c/c.shift(24)-1
    hi=df.high.rolling(n).max().shift(1); lo=df.low.rolling(n).min().shift(1)
    lt=((c>hi)&(vratio>=vr)&(mv24>=mv)).astype(float)
    pos=lt.rolling(h,min_periods=1).max()
    if short:
        st=((c<lo)&(vratio>=vr)&(mv24<=-mv)).astype(float)
        pos=pos-st.rolling(h,min_periods=1).max()
    return pos.clip(-1,1).fillna(0).values

# ===== agents/a05_squeeze_breakout.py =====
import numpy as np, pandas as pd
NAME="squeeze_breakout"; FAMILY="volatility"
DESCRIPTION="After Bollinger-width compression (width below a trailing quantile), trade the break of the prior N-bar range in its direction; hold H bars."
ARMS=[
 {"bb":24,"win":720,"q":0.2,"n":24,"k":6,"h":12,"short":True},
 {"bb":24,"win":720,"q":0.1,"n":24,"k":6,"h":24,"short":True},
 {"bb":48,"win":1440,"q":0.2,"n":48,"k":12,"h":24,"short":True},
 {"bb":48,"win":1440,"q":0.1,"n":48,"k":12,"h":48,"short":True},
 {"bb":24,"win":720,"q":0.2,"n":24,"k":6,"h":24,"short":False},
 {"bb":48,"win":1440,"q":0.2,"n":48,"k":12,"h":48,"short":False},
 {"bb":96,"win":2160,"q":0.2,"n":96,"k":24,"h":72,"short":True},
]
def positions(df, bb, win, q, n, k, h, short):
    c=df.close
    w=(4*c.rolling(bb).std())/c.rolling(bb).mean()
    sq=(w<=w.rolling(win,min_periods=win//2).quantile(q)).astype(float)
    recent=sq.shift(1).rolling(k,min_periods=1).max()>0   # compression within last k bars (before i)
    hi=df.high.rolling(n).max().shift(1); lo=df.low.rolling(n).min().shift(1)
    lt=((c>hi)&recent).astype(float)
    pos=lt.rolling(h,min_periods=1).max()
    if short:
        st=((c<lo)&recent).astype(float)
        pos=pos-st.rolling(h,min_periods=1).max()
    return pos.clip(-1,1).fillna(0).values

# ===== agents/a06_rsi_reversion.py =====
import numpy as np, pandas as pd
NAME="rsi_reversion"; FAMILY="mean_reversion"
DESCRIPTION="Buy when RSI is oversold, sell short when overbought; hold until RSI crosses back to the middle (50)."
ARMS=[{"n":6,"lo":15,"hi":85},{"n":12,"lo":20,"hi":80},{"n":14,"lo":30,"hi":70},{"n":24,"lo":25,"hi":75},{"n":24,"lo":35,"hi":65},{"n":36,"lo":30,"hi":70},{"n":48,"lo":35,"hi":65},{"n":48,"lo":40,"hi":60}]
def positions(df, n, lo, hi):
    d=df.close.diff(); up=d.clip(lower=0).ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    dn=(-d.clip(upper=0)).ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    rsi=(100-100/(1+up/dn.replace(0,np.nan))).values
    out=np.zeros(len(rsi)); p=0.0
    for i,r in enumerate(rsi):
        if np.isnan(r): p=0.0
        elif p==0.0:
            if r<lo: p=1.0
            elif r>hi: p=-1.0
        elif p>0 and r>=50: p=0.0
        elif p<0 and r<=50: p=0.0
        out[i]=p
    return out

# ===== agents/a07_bollinger_fade.py =====
import numpy as np, pandas as pd
NAME="bollinger_fade"; FAMILY="mean_reversion"
DESCRIPTION="Fade closes beyond k-sigma Bollinger bands (long below lower, short above upper); exit when price returns to the rolling mean."
ARMS=[{"n":24,"k":2.0},{"n":24,"k":2.5},{"n":48,"k":2.0},{"n":48,"k":2.5},{"n":96,"k":2.0},{"n":96,"k":3.0},{"n":168,"k":2.0},{"n":168,"k":2.5}]
def positions(df, n, k):
    c=df.close; m=c.rolling(n).mean(); s=c.rolling(n).std()
    cv,mv,sv=c.values,m.values,s.values
    out=np.zeros(len(cv)); p=0.0
    for i in range(len(cv)):
        if np.isnan(mv[i]) or np.isnan(sv[i]): p=0.0
        elif p==0.0:
            if cv[i]<mv[i]-k*sv[i]: p=1.0
            elif cv[i]>mv[i]+k*sv[i]: p=-1.0
        elif p>0 and cv[i]>=mv[i]: p=0.0
        elif p<0 and cv[i]<=mv[i]: p=0.0
        out[i]=p
    return out

# ===== agents/a08_keltner_range.py =====
import numpy as np, pandas as pd
NAME="keltner_range"; FAMILY="mean_reversion"
DESCRIPTION="Fade closes outside an EMA +/- m*ATR Keltner channel, only when ADX shows a ranging market (ADX below threshold); exit at the EMA."
ARMS=[{"n":24,"m":2.0,"adx_n":14,"adx_max":20},{"n":24,"m":2.5,"adx_n":14,"adx_max":25},{"n":48,"m":2.0,"adx_n":14,"adx_max":20},{"n":48,"m":2.5,"adx_n":14,"adx_max":25},{"n":48,"m":3.0,"adx_n":24,"adx_max":30},{"n":96,"m":2.0,"adx_n":24,"adx_max":20},{"n":96,"m":2.5,"adx_n":24,"adx_max":25},{"n":96,"m":3.0,"adx_n":24,"adx_max":30}]
def _adx(df,n):
    h,l,c=df.high,df.low,df.close; pc=c.shift(1)
    tr=pd.concat([h-l,(h-pc).abs(),(l-pc).abs()],axis=1).max(axis=1)
    up=h.diff(); dn=-l.diff()
    pdm=pd.Series(np.where((up>dn)&(up>0),up,0.0),index=df.index); mdm=pd.Series(np.where((dn>up)&(dn>0),dn,0.0),index=df.index)
    a=1/n; atr=tr.ewm(alpha=a,adjust=False,min_periods=n).mean()
    pdi=100*pdm.ewm(alpha=a,adjust=False,min_periods=n).mean()/atr; mdi=100*mdm.ewm(alpha=a,adjust=False,min_periods=n).mean()/atr
    dx=100*(pdi-mdi).abs()/(pdi+mdi).replace(0,np.nan)
    return dx.ewm(alpha=a,adjust=False,min_periods=n).mean(), tr
def positions(df, n, m, adx_n, adx_max):
    adx,tr=_adx(df,adx_n); c=df.close
    ema=c.ewm(span=n,adjust=False,min_periods=n).mean(); atr=tr.ewm(span=n,adjust=False,min_periods=n).mean()
    cv,ev,av,xv=c.values,ema.values,atr.values,adx.values
    out=np.zeros(len(cv)); p=0.0
    for i in range(len(cv)):
        if np.isnan(ev[i]) or np.isnan(av[i]) or np.isnan(xv[i]): p=0.0
        elif p==0.0:
            if xv[i]<adx_max:
                if cv[i]<ev[i]-m*av[i]: p=1.0
                elif cv[i]>ev[i]+m*av[i]: p=-1.0
        elif p>0 and (cv[i]>=ev[i] or xv[i]>=adx_max+10): p=0.0
        elif p<0 and (cv[i]<=ev[i] or xv[i]>=adx_max+10): p=0.0
        out[i]=p
    return out

# ===== agents/a09_lowvol_regime.py =====
import numpy as np, pandas as pd
NAME="lowvol_regime"; FAMILY="regime"
DESCRIPTION="Long only when realized volatility is below its own rolling percentile (calm regime); flat otherwise."
ARMS=[{"win":24,"rank_win":720,"pct":0.3},{"win":24,"rank_win":720,"pct":0.5},{"win":48,"rank_win":1440,"pct":0.3},{"win":48,"rank_win":1440,"pct":0.5},{"win":96,"rank_win":1440,"pct":0.5},{"win":96,"rank_win":2160,"pct":0.7},{"win":168,"rank_win":2160,"pct":0.5},{"win":168,"rank_win":2160,"pct":0.7}]
def positions(df, win, rank_win, pct):
    r=np.log(df.close).diff(); rv=r.rolling(win).std()
    rk=rv.rolling(rank_win,min_periods=rank_win//2).rank(pct=True)
    return ((rk<=pct)&rk.notna()).astype(float).values

# ===== agents/a10_vol_target_hold.py =====
import numpy as np, pandas as pd
NAME="vol_target_hold"; FAMILY="risk_overlay"
DESCRIPTION="Always long, scaled by target_vol / realized_vol (annualized from hourly returns), capped at 1."
ARMS=[{"target":t,"lb":lb} for t,lb in ((0.20,48),(0.20,168),(0.35,48),(0.35,168),(0.50,168),(0.50,336),(0.75,168),(0.75,336))]
def positions(df, target, lb):
    r=np.log(df.close).diff(); rv=r.rolling(lb).std()*np.sqrt(24*365)
    return (target/rv).clip(upper=1.0).values

# ===== agents/a11_streak_momentum.py =====
import numpy as np, pandas as pd
NAME="streak_momentum"; FAMILY="momentum/mean-reversion"
DESCRIPTION="After N consecutive same-direction closes, go with (or fade) the streak and hold H bars."
ARMS=[{"n":3,"h":6,"fade":False},{"n":4,"h":12,"fade":False},{"n":6,"h":24,"fade":False},
      {"n":3,"h":6,"fade":True},{"n":4,"h":12,"fade":True},{"n":6,"h":24,"fade":True},
      {"n":8,"h":48,"fade":False},{"n":8,"h":48,"fade":True}]
def positions(df, n, h, fade):
    d=np.sign(df.close.diff())
    up=(d>0).astype(float).rolling(n).sum()==n
    dn=(d<0).astype(float).rolling(n).sum()==n
    s=np.where(up,1.0,np.where(dn,-1.0,0.0))
    if fade: s=-s
    idx=np.arange(len(s)); trig=s!=0
    last=np.maximum.accumulate(np.where(trig,idx,-1))
    age=idx-last
    pos=np.where((last>=0)&(age<h), s[np.clip(last,0,None)], 0.0)
    return pos

# ===== agents/a12_range_position.py =====
import numpy as np, pandas as pd
NAME="range_position"; FAMILY="trend/mean-reversion"
DESCRIPTION="Close's percentile within trailing N-bar high-low range; breakout-following or fading at the extremes."
ARMS=[{"n":24,"hi":0.8,"lo":0.2,"mode":"trend"},{"n":72,"hi":0.8,"lo":0.2,"mode":"trend"},
      {"n":168,"hi":0.9,"lo":0.1,"mode":"trend"},{"n":336,"hi":0.8,"lo":0.2,"mode":"trend"},
      {"n":24,"hi":0.9,"lo":0.1,"mode":"fade"},{"n":72,"hi":0.8,"lo":0.2,"mode":"fade"},
      {"n":168,"hi":0.9,"lo":0.1,"mode":"fade"},{"n":336,"hi":0.95,"lo":0.05,"mode":"fade"}]
def positions(df, n, hi, lo, mode):
    mx=df.high.rolling(n).max(); mn=df.low.rolling(n).min()
    rng=(mx-mn).replace(0,np.nan)
    pct=((df.close-mn)/rng).values
    s=np.where(pct>=hi,1.0,np.where(pct<=lo,-1.0,0.0))
    return -s if mode=="fade" else s

# ===== agents/a13_hour_of_day.py =====
import numpy as np, pandas as pd
NAME="hour_of_day_control"; FAMILY="control/time"
DESCRIPTION="CONTROL: long only in fixed UTC hour-of-day blocks or weekdays; known no-edge pattern."
ARMS=[{"h0":0,"h1":8,"days":None},{"h0":8,"h1":16,"days":None},{"h0":16,"h1":24,"days":None},
      {"h0":13,"h1":21,"days":None},{"h0":0,"h1":24,"days":[0,1,2,3,4]},
      {"h0":0,"h1":24,"days":[5,6]},{"h0":12,"h1":20,"days":[0,1,2,3,4]}]
def positions(df, h0, h1, days):
    hr=df.ts.dt.hour.values; dw=df.ts.dt.dayofweek.values
    m=(hr>=h0)&(hr<h1)
    if days is not None: m&=np.isin(dw,days)
    return m.astype(float)

# ===== agents/a14_random_control.py =====
import numpy as np
NAME="random_control"; FAMILY="control/random"
DESCRIPTION="CONTROL: random long/short/flat positions from a fixed-seed stream indexed by row; random hold lengths."
ARMS=[{"seed":1,"hold":6},{"seed":2,"hold":6},{"seed":3,"hold":24},{"seed":4,"hold":24},
      {"seed":5,"hold":72},{"seed":6,"hold":72},{"seed":7,"hold":168}]
_NSEG=100000
def positions(df, seed, hold):
    rng=np.random.default_rng(seed)  # local, fixed-size draw: independent of len(df)
    lens=rng.integers(1,2*hold,size=_NSEG)
    vals=rng.choice([-1.0,0.0,1.0],size=_NSEG)
    ends=np.cumsum(lens)
    out=np.repeat(vals,lens)[:len(df)]
    if len(out)<len(df): out=np.concatenate([out,np.zeros(len(df)-len(out))])
    return out

# ===== agents/a15_buy_hold.py =====
import numpy as np
NAME="buy_hold_control"; FAMILY="control/beta"
DESCRIPTION="CONTROL: constant long exposure, or long only in days 1-14 (or 15-31) of each UTC month."
ARMS=[{"x":0.25,"part":"all"},{"x":0.5,"part":"all"},{"x":0.75,"part":"all"},{"x":1.0,"part":"all"},
      {"x":1.0,"part":"first2w"},{"x":0.5,"part":"first2w"},{"x":1.0,"part":"last"}]
def positions(df, x, part):
    d=df.ts.dt.day.values
    m=np.ones(len(df),bool) if part=="all" else (d<=14 if part=="first2w" else d>14)
    return m*float(x)

