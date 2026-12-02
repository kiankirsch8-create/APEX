"""FTMO Futures Pro 100k evaluation simulator, per strategy and risk size (not a strategy change: only the contract count).
Rules used (from FTMO page, confirm on configurator): target +6,000; max drawdown 4,500 end-of-day trailing, locks at 100,000; hard daily loss 1,500; consistency: best day <= 50% of total profit (delays the pass); max 100 micros.
Trades: stress costs (+1 tick on entry and on every non-target exit). Size: micros = floor(risk$ / (stop_pts*2)), skipped if <1. Equity checked after every trade (conservative).
Rolling starts: every 5th trading day. Usage: python3 -I account_sim.py"""
import json, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
T = pd.DataFrame(json.load(open("/home/claude/APEX/scalping_data/app_data/trades.json")))
PK = {"b12A_V8_value_migration", "b12A_V7_IVB_pullback", "b12A_V7_IVB_no_filter", "CREAMER_1_continuation"}
ok = T.R.abs() >= 0.05; T["risk"] = np.where(ok, (T.usd / T.R).abs(), np.nan); T["risk"] = T.risk.fillna(T.groupby("sid").risk.transform("median"))
T["usd2"] = T.usd - 5 * (1 + (T.why != "target")); T = T.sort_values("ent").reset_index(drop=True)
START, TARGET, DD, DLL = 100000.0, 6000.0, 4500.0, 1500.0
def run(tr, rsk, start_i=0):
    """tr: arrays day, pnl1nq(usd2), risk. returns outcome, days, final profit, maxdd, worstday"""
    k = np.minimum(np.floor(rsk / (tr["risk"] / 10)), 100); pnl = np.where(k >= 1, tr["usd2"] / 10 * k, 0.0)
    return pnl
def sim(g, rsk, start_day):
    g = g[g.day >= start_day]
    if g.empty: return None
    pnl = run(g, rsk); days = g.day.values; bal = START; hwm = START; floor = START - DD; dpnl = {}; cur = days[0]; dday = 0.0; best = 0.0; n_days = 0
    maxdd = 0.0; worst = 0.0
    for d, p in zip(days, pnl):
        if d != cur:
            hwm = max(hwm, bal); floor = min(START, hwm - DD); dpnl[cur] = dday; worst = min(worst, dday); cur = d; dday = 0.0; n_days += 1
        bal += p; dday += p; maxdd = min(maxdd, bal - max(hwm, bal) if False else min(0, bal - hwm))
        if bal < floor: return ("breach DD", n_days, bal - START, maxdd, worst)
        if dday <= -DLL: return ("breach daily", n_days, bal - START, maxdd, worst)
        prof = bal - START
        if prof >= TARGET:
            best = max([v for v in dpnl.values()] + [dday]); 
            if best <= 0.5 * prof: return ("pass", n_days + 1, prof, maxdd, worst)
    return ("open", n_days + 1, bal - START, maxdd, worst)
rows = []
strats = [s for s, n in T.groupby("sid").size().items() if n >= 50 and s not in PK]
sizes = [100, 150, 200, 250, 350, 500]
for s in strats:
    g = T[T.sid == s]; label = g.label.iloc[0]; alld = sorted(g.day.unique()); starts = pd.Series(sorted(T.day.unique())).iloc[::5].tolist()
    for rk in sizes:
        res = [sim(g, rk, d) for d in starts]; res = [r for r in res if r]
        out = pd.Series([r[0] for r in res]).value_counts(normalize=True)
        full = sim(g, rk, alld[0]); pnl_all = run(g, rk)
        eq = START + np.cumsum(pnl_all); dd_all = (eq - np.maximum.accumulate(np.r_[START, eq])[1:]).min()
        dd = g.assign(p=pnl_all).groupby("day").p.sum()
        rows.append(dict(strategy=label, n=len(g), risk=rk, net=pnl_all.sum(), maxDD=dd_all, worstDay=dd.min(), pass_=out.get("pass", 0), breachDD=out.get("breach DD", 0), breachDay=out.get("breach daily", 0), open_=out.get("open", 0),
                         days_pass=np.median([r[1] for r in res if r[0] == "pass"]) if any(r[0] == "pass" for r in res) else np.nan))
R = pd.DataFrame(rows); R.to_csv("/home/claude/APEX/scalping_data/app_data/account_sim.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 500)
print(R.round(2).to_string(index=False))
