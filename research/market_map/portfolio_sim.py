"""FTMO Pro 100k portfolio simulation: several strategies in ONE account with its own risk size each (micros = floor(risk$/(stop_pts*2))).
Same rules/costs as account_sim.py (stress costs, EOD trailing DD 4,500 locking at 100k, daily loss 1,500, consistency 50%, target 6,000). Rolling starts every 5th session day.
Usage: python3 -I portfolio_sim.py"""
import numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
ns = {}; exec(open("/home/claude/APEX/research/market_map/account_sim.py").read().split("rows = []")[0], ns)
T = ns["T"]; START, TARGET, DD, DLL = ns["START"], ns["TARGET"], ns["DD"], ns["DLL"]
def build(sizes):
    parts = []
    for lab, rk in sizes.items():
        g = T[T.label == lab].copy(); k = np.minimum(np.floor(rk / (g.risk / 10)), 100)
        g["k"] = np.where(k >= 1, k, 0); g["pnl"] = g.usd2 / 10 * g.k; parts.append(g)
    P = pd.concat(parts).sort_values("ent").reset_index(drop=True); return P
def sim(P, start_day):
    g = P[P.day >= start_day]
    if g.empty: return None
    bal = hwm = START; floor = START - DD; cur = g.day.iloc[0]; dday = 0.0; dpnl = []; nd = 0
    for d, p in zip(g.day.values, g.pnl.values):
        if d != cur:
            dpnl.append(dday); hwm = max(hwm, bal); floor = min(START, hwm - DD); cur = d; dday = 0.0; nd += 1
        bal += p; dday += p
        if bal < floor: return ("breach DD", nd)
        if dday <= -DLL: return ("breach daily", nd)
        prof = bal - START
        if prof >= TARGET and max(dpnl + [dday]) <= 0.5 * prof: return ("pass", nd + 1)
    return ("open", nd + 1)
def report(name, sizes):
    P = build(sizes); starts = pd.Series(sorted(T.day.unique())).iloc[::5].tolist()
    res = [r for r in (sim(P, d) for d in starts) if r]; o = pd.Series([r[0] for r in res]).value_counts(normalize=True)
    eq = START + P.pnl.cumsum(); dd = (eq - np.maximum.accumulate(np.r_[START, eq.values])[1:]).min(); day = P.groupby("day").pnl.sum(); mo = P.groupby(P.day.str[:7]).pnl.sum()
    pd_ = [r[1] for r in res if r[0] == "pass"]
    # peak concurrent micros
    ev = pd.concat([pd.DataFrame({"t": pd.to_datetime(P.ent), "d": P.k}), pd.DataFrame({"t": pd.to_datetime(P.ext), "d": -P.k})]).sort_values(["t", "d"]); peak = ev.d.cumsum().max()
    print(f"\n== {name} ({len(sizes)} strategies, {len(P)} trades)")
    print(f"net {P.pnl.sum():,.0f} | maxDD {dd:,.0f} | worst day {day.min():,.0f} | best day {day.max():,.0f} | peak open micros {peak:.0f} | months up {(mo>0).sum()}/{len(mo)} | worst month {mo.min():,.0f}")
    print(f"rolling starts n={len(res)}: pass {o.get('pass',0):.0%}, breach DD {o.get('breach DD',0):.0%}, breach daily {o.get('breach daily',0):.0%}, open {o.get('open',0):.0%}, median sessions to pass {np.median(pd_) if pd_ else float('nan'):.0f} (p25 {np.percentile(pd_,25) if pd_ else float('nan'):.0f}, p75 {np.percentile(pd_,75) if pd_ else float('nan'):.0f})")
    return P
ALL = {"WILLIAMS 1 close open down close": 750, "TRULLAS 1 fast swings 3 bar 61 8": 500, "WILLIAMS 1 blastoff": 1000, "V1 (all his rules)": 250, "V4 (40-tick range bars)": 350, "TRULLAS 1 target 50": 500,
       "WILLIAMS 1 expansion hold to close": 1000, "V1 (effort triggers)": 250, "V4 (baseline)": 500, "TRULLAS 1 fast swings 3 bar 38 2": 500, "TRULLAS 2 sweep 66": 250, "TRULLAS 1 target 61 8": 350,
       "TRULLAS 1 no trend filter": 250, "TRULLAS 1 main 1m 38 2": 500, "TRULLAS 2 sweep 50": 250, "WILLIAMS 1 control buy every open": 350, "WILLIAMS 1 day of week Mon Tue Thu": 350}
ONE = {k: ALL[k] for k in ["WILLIAMS 1 close open down close", "TRULLAS 1 fast swings 3 bar 61 8", "WILLIAMS 1 blastoff", "WILLIAMS 1 expansion hold to close", "V1 (all his rules)", "V4 (40-tick range bars)", "TRULLAS 2 sweep 66"]}
if __name__ == "__main__":
    report("A: all 17 strategies at their sizes (overlapping variants stack)", ALL)
    P = report("B: one variant per idea", ONE)
    P.groupby(P.day.str[:7]).pnl.sum().round(0).to_csv("/home/claude/APEX/scalping_data/app_data/portfolioB_monthly.csv")
