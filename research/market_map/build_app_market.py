"""Builds app_data/market.json (market analysis section of the journal) from the batch-1 market map (development period).
Forward moves of pattern events are deliberately NOT exported: hypotheses are written before they are looked at."""
import json, numpy as np, pandas as pd
D = "/home/claude/APEX/scalping_data/"; M = D + "market_map/"
C = pd.read_csv(M + "block_context.csv"); O = pd.read_csv(M + "block_outcomes.csv"); P = pd.read_csv(M + "pattern_events.csv")
X = C.merge(O, on=["session_day", "block"], suffixes=("", "_o"))
def r(v, n=2):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else (round(float(v), n) if isinstance(v, (float, np.floating)) else v)
rows = []
for x in X.itertuples():
    rows.append(dict(d=x.session_day, wd=x.weekday, blk=x.block, ctr=x.contract_month, roll=isinstance(x.roll_flag, str), s=x.start_ET[-5:], e=x.end_ET,
        ok=x.data_ok == "yes", rng=r(x.range_pts), net=r(x.net_pts), cir=r(x.close_in_range), rvm=r(x.range_vs_median), vol=int(x.volume), vz=r(x.volume_zscore),
        dp=r(x.delta_pct, 3), er=r(x.efficiency_ratio), poc=r(x.poc, 2), vah=r(x.vah, 2), val=r(x.val, 2),
        gap=r(x.rth_gap_pts, 1), gapadr=r(x.rth_gap_adr), adr=r(x.adr14_rth, 1), pcl=r(x.prior_day_close, 2),
        dra=r(x.day_range_adr), drng=r(x.day_range_pts, 1), dnet=r(x.day_net_pts, 1), der=r(x.day_efficiency_ratio), brk=x.day_or30_breakout if isinstance(x.day_or30_breakout, str) else "", brkt=x.day_or30_breakout_time if isinstance(x.day_or30_breakout_time, str) else "",
        or30=r(x.or30_range, 1), evn=x.event_in_block if isinstance(x.event_in_block, str) else "", evt=x.event_time if isinstance(x.event_time, str) else "",
        evearly=x.event_earlier_today if isinstance(x.event_earlier_today, str) else "",
        r1=r(x.ev_r1), r5=r(x.ev_r5), r15=r(x.ev_r15), r30=r(x.ev_r30), r60=r(x.ev_r60), rng5=r(x.ev_rng5), pre30=r(x.ev_pre30), fol=x.ev_follow30 if isinstance(x.ev_follow30, str) else ""))
pat = []
for t, g in P.groupby("pattern_type"):
    by = g.block.value_counts().to_dict()
    f = g[g.fvg_filled_in_session.notna()]
    pat.append(dict(t=t, n=len(g), perday=round(len(g) / P.session_day.nunique(), 2), blocks=by,
        fill=None if f.empty else round(float((f.fvg_filled_in_session == "yes").mean()), 3), fillmin=None if f.empty else r(f.fvg_fill_minutes.median(), 0),
        size=None if f.empty else r(f.fvg_size.median(), 1), body=None if "body" not in g or g.body.dropna().empty else r(g.body.median(), 1)))
meta = dict(first=C.session_day.min(), last=C.session_day.max(), sessions=int(C.session_day.nunique()), blocks=len(C),
    contracts={k: [v.min(), v.max()] for k, v in C.groupby("contract_month").session_day}, gaps=int((O.data_ok != "yes").sum()))
json.dump(dict(rows=rows, patterns=pat, meta=meta), open(D + "app_data/market.json", "w"), separators=(",", ":"))
print(len(rows), meta, round(len(json.dumps(rows)) / 1e6, 2), "MB")
