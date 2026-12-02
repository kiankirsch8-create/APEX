"""Re-simulates every strategy at different sizings from trades.json.
Stop risk at 1 NQ = |usd / R| (trades with |R|<0.05 use the strategy median). Fixed-risk sizing: MNQ ($2/pt) contracts = floor(risk$ / (stop_pts*2)), cap 100, skipped if <1.
Usage: python3 -I sizing_scan.py"""
import json, pandas as pd, numpy as np
T = pd.DataFrame(json.load(open("/home/claude/APEX/scalping_data/app_data/trades.json")))
ok = T.R.abs() >= 0.05; T["risk"] = np.where(ok, (T.usd / T.R).abs(), np.nan)
T["risk"] = T.risk.fillna(T.groupby("sid").risk.transform("median"))
rows = []
for sid, g in T.groupby("sid"):
    r = dict(sid=sid, n=len(g), R=g.R.sum(), nq1=g.usd.sum())
    for rd in (250, 500, 1000):
        k = np.floor(rd / (g.risk / 20 * 2)).clip(upper=100); r[f"risk{rd}"] = np.where(k >= 1, g.usd / 10 * k, 0).sum()
    r["signs"] = "".join("+" if r[c] > 0 else "-" for c in ["nq1", "R", "risk250", "risk500", "risk1000"]); rows.append(r)
print(pd.DataFrame(rows).round(0).sort_values("nq1").to_string(index=False))
