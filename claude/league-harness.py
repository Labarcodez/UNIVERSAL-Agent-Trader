"""Shared harness: loads data, verifies an agent module is causal and well-formed.
Agent module contract:
  NAME (str), FAMILY (str), DESCRIPTION (str, 1-2 sentences)
  ARMS: list of 6-8 dicts of parameters (the agent learns which arm to use)
  positions(df, **arm) -> np.ndarray, len(df), values in [-1, 1]
    position decided at the CLOSE of row i, held over bar i+1 (engine applies the shift).
    Must use only rows <= i. df columns: ts, open, high, low, close, vol (hourly bars).
"""
import importlib.util, glob, numpy as np, pandas as pd
def load(coins=("BTC","ETH","SOL")):
    d={}
    for c in coins:
        df=pd.read_csv(f"data/{c}.csv"); df["ts"]=pd.to_datetime(df.t,unit="s",utc=True); d[c]=df.reset_index(drop=True)
    return d
def import_agent(path):
    s=importlib.util.spec_from_file_location("agent_mod",path); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
def verify(path):
    m=import_agent(path); errs=[]
    for a in ("NAME","FAMILY","DESCRIPTION","ARMS","positions"):
        if not hasattr(m,a): errs.append("missing "+a)
    if errs: return errs
    if not (6<=len(m.ARMS)<=8): errs.append("need 6-8 arms")
    D=load()
    for c,df in D.items():
        df=df.iloc[-6000:].reset_index(drop=True)
        for k,arm in enumerate(m.ARMS):
            p=np.asarray(m.positions(df,**arm),float)
            if len(p)!=len(df): errs.append(f"{c} arm{k}: length"); continue
            if np.isnan(p).any(): p=np.nan_to_num(p)
            if np.abs(p).max()>1.0001: errs.append(f"{c} arm{k}: |pos|>1")
            for cut in (3000,4500):
                q=np.nan_to_num(np.asarray(m.positions(df.iloc[:cut].reset_index(drop=True),**arm),float))
                if not np.allclose(q,p[:cut],atol=1e-9): errs.append(f"{c} arm{k}: LOOK-AHEAD (truncation changed positions at cut {cut})"); break
    return errs
if __name__=="__main__":
    import sys
    for f in sys.argv[1:]:
        e=verify(f); print(f, "OK" if not e else e)
