"""Reward/punishment learning league for paper-trading agents (hourly crypto, 10 coins).
Each agent = a strategy family with 6-8 parameter 'arms'. Every week (epoch) it picks an arm using only
past rewards (epsilon-greedy), earns that arm's net return, and gets rewarded / punished.
Reward = vol-scaled weekly return; losses count 2x (punishment); extra penalty when drawdown > 10%.
Trust T (0.05..1.0) scales real paper exposure: rewards grow it, punishments shrink it.
All learning is causal. Costs: 15 bps per side on every position change. PAPER ONLY.
"""
import glob, json, sys, numpy as np, pandas as pd
from harness import import_agent
COST=0.0015; EPOCH=168; START_EQ=10000.0
LIVE=pd.Timestamp("2024-01-01",tz="UTC")
LOSS_MULT=2.0; DD_LIMIT=0.10; DD_PEN=0.5; ALPHA_MIN=0.10
EPS0=0.40; EPS_DECAY=0.985; EPS_MIN=0.05; T0=0.5; ETA=0.15

def load_all():
    D={}
    for f in sorted(glob.glob("data/*.csv")):
        df=pd.read_csv(f); df["ts"]=pd.to_datetime(df.t,unit="s",utc=True); D[f.split("/")[-1][:-4]]=df.reset_index(drop=True)
    return D

def arm_weekly(mod,D,week_id):
    """weekly net return of each arm (equal-weight over coins)."""
    out=[]
    for arm in mod.ARMS:
        rets=[]
        for c,df in D.items():
            p=np.nan_to_num(np.asarray(mod.positions(df,**arm),float)).clip(-1,1)
            pos=pd.Series(p,index=df.ts).shift(1).fillna(0.0)   # decided at close i, earns bar i+1
            ret=df.set_index("ts").close.pct_change().fillna(0.0)
            net=pos*ret-COST*pos.diff().abs().fillna(0.0)
            rets.append(net)
        h=pd.concat(rets,axis=1).mean(axis=1)                   # equal-weight, available coins only
        w=(1+h).groupby(week_id.reindex(h.index)).prod()-1
        out.append(w)
    return pd.concat(out,axis=1)

def learn(W,seed):
    rng=np.random.default_rng(seed); n,k=W.shape; vals=W.values
    Q=np.zeros(k); N=np.zeros(k); T=T0; eq=START_EQ; peak=eq; hist=[]; rewards=[]; vol=None
    for e in range(n):
        eps=max(EPS_MIN,EPS0*EPS_DECAY**e)
        if N.min()==0 and rng.random()<0.5: a=int(rng.choice(np.where(N==0)[0]))
        elif rng.random()<eps: a=int(rng.integers(k))
        else: a=int(np.argmax(Q))
        r=vals[e,a]
        past=np.array(rewards[-26:]) if rewards else np.array([0.02])
        vol=max(0.01,float(np.std(past)) if len(past)>5 else 0.03)
        z=r/vol; rew=z if z>=0 else LOSS_MULT*z
        dd=1-eq/peak
        if dd>DD_LIMIT: rew-=DD_PEN
        rew=float(np.clip(rew,-5,5)); N[a]+=1
        Q[a]+=max(1.0/N[a],ALPHA_MIN)*(rew-Q[a])
        eq*=1+T*r; peak=max(peak,eq)
        hist.append(dict(a=a,r=float(r),rew=rew,T=T,eq=eq,Q=Q.copy().tolist()))
        T=float(np.clip(T*np.exp(ETA*np.clip(rew,-3,3)),0.05,1.0))
        rewards.append(r)
    return hist

def stats(eq,idx):
    s=pd.Series(eq,index=idx); r=s.pct_change().dropna()
    if len(r)<10 or r.std()==0: return dict(ret=float(s.iloc[-1]/s.iloc[0]-1),sharpe=0.0,maxdd=0.0,winwk=0.0)
    return dict(ret=float(s.iloc[-1]/s.iloc[0]-1),sharpe=float(r.mean()/r.std()*np.sqrt(52)),maxdd=float((s/s.cummax()-1).min()),winwk=float((r>0).mean()))

def main(files,seeds=30):
    D=load_all()
    allts=sorted(set().union(*[set(d.ts) for d in D.values()])); t0=allts[0]
    idx=pd.DatetimeIndex(allts); week_id=pd.Series(((idx-t0)//pd.Timedelta(hours=EPOCH)).astype(int),index=idx)
    out=dict(meta=dict(epoch_hours=EPOCH,cost_bps_per_side=15,live_start=str(LIVE.date()),coins=list(D),seeds=seeds,
                      reward="vol-scaled weekly return; losses x2; -0.5 when drawdown>10%",loss_mult=LOSS_MULT,start_equity=START_EQ),agents=[])
    for f in files:
        m=import_agent(f); W=arm_weekly(m,D,week_id)
        wk_start=[t0+pd.Timedelta(hours=EPOCH*int(i)) for i in W.index]; widx=pd.DatetimeIndex(wk_start)
        live=widx>=LIVE
        runs=[learn(W,s) for s in range(seeds)]
        per=[]
        for h in runs:
            eq=np.array([x["eq"] for x in h]); per.append(stats(eq[live],widx[live]))
        h0=runs[0]; eq0=[x["eq"] for x in h0]
        arm_live=[stats(START_EQ*(1+W.values[live][:,j]).cumprod(),widx[live]) for j in range(W.shape[1])]
        arm_mean_sh=float(np.mean([a["sharpe"] for a in arm_live])); arm_mean_ret=float(np.mean([a["ret"] for a in arm_live]))
        med=lambda k: float(np.median([p[k] for p in per]))
        counts=np.bincount([x["a"] for x in h0],minlength=W.shape[1]).tolist()
        out["agents"].append(dict(
            name=m.NAME,family=m.FAMILY,description=m.DESCRIPTION,arms=[json.dumps(a) for a in m.ARMS],
            dates=[str(t.date()) for t in widx],equity=[round(v,2) for v in eq0],trust=[round(x["T"],3) for x in h0],
            reward=[round(x["rew"],3) for x in h0],pick=[x["a"] for x in h0],weekly_arm_ret=np.round(W.values,4).tolist(),
            q_final=[round(v,3) for v in h0[-1]["Q"]],arm_counts=counts,
            live=dict(median_sharpe=med("sharpe"),median_ret=med("ret"),median_maxdd=med("maxdd"),median_winwk=med("winwk"),
                      p25_ret=float(np.percentile([p["ret"] for p in per],25)),p75_ret=float(np.percentile([p["ret"] for p in per],75)),
                      frac_seeds_profitable=float(np.mean([p["ret"]>0 for p in per]))),
            arm_avg_live=dict(sharpe=arm_mean_sh,ret=arm_mean_ret),
            best_arm_hindsight=dict(arm=int(np.argmax([a["sharpe"] for a in arm_live])),sharpe=float(max(a["sharpe"] for a in arm_live))),
            uplift_sharpe=med("sharpe")-arm_mean_sh))
        print(m.NAME, "live med Sharpe %.2f ret %.1f%% | avg-arm Sharpe %.2f | uplift %.2f"%(med("sharpe"),100*med("ret"),arm_mean_sh,med("sharpe")-arm_mean_sh),flush=True)
    # benchmark and desk
    px=pd.DataFrame({k:d.set_index("ts").close for k,d in D.items()}); bh=px.pct_change().mean(axis=1).fillna(0)
    bw=(1+bh).groupby(week_id.reindex(bh.index)).prod()-1
    beq=START_EQ*(1+bw).cumprod()
    bl=pd.DatetimeIndex([t0+pd.Timedelta(hours=EPOCH*int(i)) for i in bw.index])>=LIVE
    out["benchmark"]=dict(name="Equal-weight buy & hold (10 coins)",equity=[round(v,2) for v in beq.values],stats=stats(beq.values[bl],pd.DatetimeIndex([t0+pd.Timedelta(hours=EPOCH*int(i)) for i in bw.index])[bl]))
    ln=min(len(a["equity"]) for a in out["agents"]); desk=np.mean([a["equity"][:ln] for a in out["agents"]],axis=0)
    dd=pd.DatetimeIndex(pd.to_datetime(out["agents"][0]["dates"][:ln]),tz="UTC"); dl=dd>=LIVE
    out["desk"]=dict(name="All agents, equal capital",equity=[round(float(v),2) for v in desk],stats=stats(desk[dl],dd[dl]))
    json.dump(out,open("results.json","w"))
    return out

if __name__=="__main__":
    main(sorted(glob.glob(sys.argv[1] if len(sys.argv)>1 else "agents/a*.py")),seeds=int(sys.argv[2]) if len(sys.argv)>2 else 30)
