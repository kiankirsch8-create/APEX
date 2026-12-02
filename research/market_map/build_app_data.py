"""Builds app_data/trades.json for the APEX Trade Journal page from the market-map tables + 1m bars.
Per trade: result (R, $), hold time, MAE/MFE from 1m bars between entry and exit, snapshot + context fields.
Usage: python3 -I build_app_data.py [map_dir]   (default scalping_data/market_map_full)
"""
import sys, re, json, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
D = "/home/claude/APEX/scalping_data/"
MAP = D + (sys.argv[1] if len(sys.argv) > 1 else "market_map_full") + "/"
OUT = "/home/claude/APEX/scalping_data/app_data/"
import os; os.makedirs(OUT, exist_ok=True)

J = pd.read_csv(MAP + "strategy_trade_join.csv")
C = pd.read_csv(MAP + "block_context.csv"); O = pd.read_csv(MAP + "block_outcomes.csv")
months = sorted({d[:7] for d in J.session_day})
B = pd.concat([pd.read_parquet(D + f"newbars/1m_{m}.parquet", columns=["t", "h", "l"]) for m in sorted(set(months) | {"2026-06"})])
B["t"] = pd.to_datetime(B.t); B = B.sort_values("t").reset_index(drop=True); tv = B.t.values

def mae_mfe(r):
    a = np.datetime64(pd.Timestamp(r.entry_time_ET).floor("min")); z = np.datetime64(pd.Timestamp(r.exit_time_ET).floor("min") + pd.Timedelta(minutes=1))
    x = B.iloc[np.searchsorted(tv, a):np.searchsorted(tv, z)]
    if x.empty: return np.nan, np.nan
    if r.direction == "long": return max(0.0, r.entry_price - x.l.min()), max(0.0, x.h.max() - r.entry_price)
    return max(0.0, x.h.max() - r.entry_price), max(0.0, r.entry_price - x.l.min())
mm = J.apply(mae_mfe, axis=1, result_type="expand"); J["mae_pts"], J["mfe_pts"] = mm[0], mm[1]

ctx = C.set_index(["session_day", "block"])[["rth_gap_adr", "event_in_block", "event_earlier_today", "prev_block_range"]]
out = O.set_index(["session_day", "block"])[["range_vs_median", "day_range_adr", "day_net_pts"]]
J = J.join(ctx, on=["session_day", "block"]).join(out, on=["session_day", "block"])

SETN = {"A": " (baseline)", "B": " (effort triggers)", "C": " (profile bias)", "E": " (40-tick range bars)", "F": " (all his rules)"}
def meta(sid):
    s = sid
    if re.match(r"b12[A-F]_", s):
        fam = "VALENTINI"; core = s[5:]; per = "Dec 2024 – Jun 2026 (both blocks)"
        label = core.replace("___", " + ").replace("__", " ").replace("_", " ").strip() + SETN[s[3]]
        return fam, label, per
    if re.match(r"V\d", s): fam = "VALENTINI"; core = s; per = "Dec 2024 – mid May 2025 (G4 extension)"
    else:
        fam = s.split("_")[0]; core = s; per = "Dec 2024 – Jun 2026 (pros batch)"
    label = core.replace("___", " + ").replace("__", " ").replace("_", " ").strip()
    return fam, label, per
rows = []
for r in J.itertuples():
    fam, label, per = meta(r.strategy_id)
    rows.append(dict(
        sid=r.strategy_id, fam=fam, label=label, per=per, day=r.session_day, blk=r.block, ent=r.entry_time_ET, ext=r.exit_time_ET,
        hold=round(r.hold_minutes, 1), dir=1 if r.direction == "long" else -1, px=r.entry_price, xpx=r.exit_price, R=round(r.r_multiple, 3),
        usd=round(r.pnl_usd, 1), why=r.exit_reason, mae=round(r.mae_pts, 2), mfe=round(r.mfe_pts, 2),
        c30=None if r.snap_range_last30_vs_adr != r.snap_range_last30_vs_adr else round(r.snap_range_last30_vs_adr, 3),
        d30=None if r.snap_delta_pct_last30 != r.snap_delta_pct_last30 else round(r.snap_delta_pct_last30, 3),
        pdh=None if r.snap_dist_to_pdh != r.snap_dist_to_pdh else round(r.snap_dist_to_pdh, 1),
        pdl=None if r.snap_dist_to_pdl != r.snap_dist_to_pdl else round(r.snap_dist_to_pdl, 1),
        gap=None if r.rth_gap_adr != r.rth_gap_adr else round(r.rth_gap_adr, 3), adr=None if r.adr14_rth != r.adr14_rth else round(r.adr14_rth, 1),
        ev=r.last_event if isinstance(r.last_event, str) else "", evm=None if r.minutes_since_last_event != r.minutes_since_last_event else round(r.minutes_since_last_event),
        evday=bool(isinstance(r.event_earlier_today, str) or isinstance(r.event_in_block, str)),
        rvm=None if r.range_vs_median != r.range_vs_median else round(r.range_vs_median, 2),
        dra=None if r.day_range_adr != r.day_range_adr else round(r.day_range_adr, 2),
        ctr=r.contract_month, roll=isinstance(r.roll_flag, str)))
json.dump(rows, open(OUT + "trades.json", "w"), separators=(",", ":"))
print(len(rows), "trades", len({r["sid"] for r in rows}), "strategies", os.path.getsize(OUT + "trades.json") / 1e6, "MB")
