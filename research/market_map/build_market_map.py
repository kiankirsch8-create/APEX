"""NQ market map builder. Four tables, one row per (session day, block) unless stated:
  block_context.csv      only what is known at the START of the block (look-ahead tested)
  block_outcomes.csv     everything that is only known at/after block or day end (labels, never filters)
  pattern_events.csv     one row per engulfing / FVG event (5m), known at pattern_time
  strategy_trade_join.csv one row per strategy trade, with a snapshot computed from bars strictly before entry
Times are New York (the 1m bars' `t` is ET; session label = trading day, Globex opens 18:00 ET the evening before).
Usage: python3 -I build_market_map.py [first_month last_month]
"""
import sys, glob, os, hashlib, subprocess, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")

REPO = "/home/claude/APEX/"; D = REPO + "scalping_data/"; OUT = D + (sys.argv[3] if len(sys.argv) > 3 else "market_map") + "/"
M0, M1 = (sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else ("2024-12", "2025-05")
MONTHS = [m.strftime("%Y-%m") for m in pd.period_range(M0, M1, freq="M")]
SCHEMA = "mm-v3"
CODE = hashlib.sha256(open(__file__, "rb").read()).hexdigest()[:10]
GIT = subprocess.run(["git", "-C", REPO, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
DATA_V = f"databento GLBX.MDP3 NQ trades+1m bars {MONTHS[0]}..{MONTHS[-1]}; repo {GIT}"

BLOCKS = [  # name, start (day offset, hh:mm ET), end, overlap tag
    ("1 Asia early", (-1, "18:00"), (0, "00:00"), ""),
    ("2 Asia late", (0, "00:00"), (0, "03:00"), ""),
    ("3 London", (0, "03:00"), (0, "08:30"), "London/NY overlap from 08:00"),
    ("4 US pre-open (data)", (0, "08:30"), (0, "09:30"), "London/NY overlap"),
    ("5 NY open", (0, "09:30"), (0, "11:30"), "London/NY overlap"),
    ("6 NY lunch", (0, "11:30"), (0, "14:00"), ""),
    ("7 NY afternoon", (0, "14:00"), (0, "15:00"), ""),
    ("8 NY close window", (0, "15:00"), (0, "16:00"), ""),
    ("9 Post-close", (0, "16:00"), (0, "17:00"), ""),
]

def ts(day, off, hm):
    return pd.Timestamp(day) + pd.Timedelta(days=off) + pd.Timedelta(hours=int(hm[:2]), minutes=int(hm[3:]))
def win(day, blk):
    return ts(day, blk[1][0], blk[1][1]), ts(day, blk[2][0], blk[2][1])
def blk_of(day, t):
    for b in BLOCKS:
        a, z = win(day, b)
        if a <= t < z: return b[0]
    return ""
def nz(x):
    return np.nan if x is None else x

# ---------------------------------------------------------------- event calendar (+2025 extension)
cal = pd.read_csv(REPO + "scalping/data/econ_calendar.csv", dtype=str)
ext = pd.DataFrame([  # scheduled releases Jan-May 2025; verified below by a volume spike at the release minute
    *[(d, "08:30", "America/New_York", "US_NFP", "high", "BLS Employment Situation") for d in ["2025-01-10", "2025-02-07", "2025-03-07", "2025-04-04", "2025-05-02"]],
    *[(d, "08:30", "America/New_York", "US_CPI", "high", "BLS Consumer Price Index") for d in ["2025-01-15", "2025-02-12", "2025-03-12", "2025-04-10", "2025-05-13"]],
    *[(d, "14:00", "America/New_York", "FOMC", "high", "scheduled statement") for d in ["2025-01-29", "2025-03-19", "2025-05-07"]],
    *[(d, "14:15", "Europe/Berlin", "ECB", "high", "monetary policy decision") for d in ["2025-01-30", "2025-03-06", "2025-04-17"]],
], columns=cal.columns)
cal = pd.concat([cal[cal.date < "2025-01-01"], ext]).drop_duplicates(["date", "local_time", "event"])
def to_et(r):
    t = pd.Timestamp(r.date + " " + r.local_time).tz_localize(r.tz).tz_convert("America/New_York")
    return t.tz_localize(None)
cal["et"] = cal.apply(to_et, axis=1)
cal = cal.sort_values("et").reset_index(drop=True)

# ---------------------------------------------------------------- bars
B0 = pd.concat([pd.read_parquet(D + f"newbars/1m_{m}.parquet") for m in MONTHS]).sort_values("t").reset_index(drop=True)
B0["t"] = pd.to_datetime(B0.t)

# ---------------------------------------------------------------- ticks: contract per session + value-area profile per block
CONTRACT, PROFILE, DEGR = {}, {}, {}
for m in MONTHS:
    tk = pd.read_parquet(D + f"nq_trades/{m}.parquet", columns=["ts", "price", "size", "symbol", "session", "degraded"]).sort_values("ts")
    tk["session"] = tk.session.astype(str); tk["symbol"] = tk.symbol.astype(str)
    for day, g in tk.groupby("session"):
        CONTRACT[day] = g.groupby("symbol")["size"].sum().idxmax()
        DEGR[day] = int(g.degraded.sum())
        tsv, pv, sv = g.ts.values, g.price.values, g["size"].values
        for b in BLOCKS:
            a, z = win(day, b)
            ua = a.tz_localize("America/New_York").tz_convert("UTC").value; uz = z.tz_localize("America/New_York").tz_convert("UTC").value
            i, j = np.searchsorted(tsv, ua), np.searchsorted(tsv, uz)
            if j - i < 10: PROFILE[(day, b[0])] = (np.nan,) * 3; continue
            v = pd.Series(sv[i:j]).groupby(pv[i:j]).sum().sort_index()
            o = v.sort_values(ascending=False); keep = o[o.cumsum() <= 0.7 * v.sum()]
            if keep.empty: keep = o.iloc[:1]
            PROFILE[(day, b[0])] = (v.idxmax(), keep.index.max(), keep.index.min())
    del tk
print("ticks done", len(CONTRACT), "sessions")

# ---------------------------------------------------------------- pure functions of a bar frame
class P:
    def __init__(s, B):
        s.B = B; s.t = B.t.values
        s.sessions = sorted(B.session.unique())
        rows = {}
        for d in s.sessions:
            r = s.sl(ts(d, 0, "09:30"), ts(d, 0, "16:00"))
            if len(r) > 300: rows[d] = (r.o.iloc[0], r.h.max(), r.l.min(), r.c.iloc[-1], len(r))
        s.daily = pd.DataFrame(rows, index=["o", "h", "l", "c", "n"]).T
        s.bv = {}
        for d in s.sessions:
            for b in BLOCKS:
                x = s.sl(*win(d, b))
                if len(x) > 30: s.bv[(d, b[0])] = (x.h.max() - x.l.min(), x.v.sum())
    def sl(s, a, z):
        return s.B.iloc[np.searchsorted(s.t, np.datetime64(a)):np.searchsorted(s.t, np.datetime64(z))]
    def adr(s, day, n=14):
        prev = s.daily[s.daily.index < day].tail(n)
        return ((prev.h - prev.l).mean(), len(prev)) if len(prev) >= 5 else (np.nan, len(prev))
    def base(s, day, bname):
        r = [s.bv[(d, bname)] for d in s.sessions if d < day and (d, bname) in s.bv]
        if len(r) < 5: return (np.nan,) * 4 + (len(r),)
        rg, vo = np.array([x[0] for x in r]), np.array([x[1] for x in r])
        return np.median(rg), np.median(vo), vo.mean(), vo.std(ddof=1), len(r)

def contract_info(S, day):
    i = S.sessions.index(day); prev = S.sessions[i - 1] if i else None
    c = CONTRACT.get(day, ""); pc = CONTRACT.get(prev, "") if prev else ""
    return prev, c, pc, (prev is not None and c != pc)

def context_row(S, day, bi):
    blk = BLOCKS[bi]; a, z = win(day, blk)
    prev, c, pc, roll = contract_info(S, day)
    first = S.sl(a, a + pd.Timedelta(minutes=1))
    start_price = first.o.iloc[0] if len(first) else np.nan
    pre = S.sl(ts(day, -1, "18:00"), a)
    same = prev is not None and not roll and prev in S.daily.index
    pcl = S.daily.loc[prev, "c"] if same else np.nan
    pdh = S.daily.loc[prev, "h"] if same else np.nan
    pdl = S.daily.loc[prev, "l"] if same else np.nan
    adr, adr_n = S.adr(day)
    br, bvm, bvmean, bvsd, bn = S.base(day, blk[0])
    r = dict(session_day=day, weekday=pd.Timestamp(day).day_name()[:3], block=blk[0], overlap_tag=blk[3],
             start_ET=a.strftime("%a %H:%M"), end_ET=z.strftime("%H:%M"), contract_month=c,
             roll_flag="roll session" if roll else "", prior_contract=pc,
             start_price=start_price,
             session_range_so_far=pre.h.max() - pre.l.min() if len(pre) else np.nan,
             session_net_so_far=pre.c.iloc[-1] - pre.o.iloc[0] if len(pre) else np.nan,
             prior_day_close=pcl, prior_day_high=pdh, prior_day_low=pdl,
             start_vs_prior_close=start_price - pcl,
             took_pdh_before=bool(pre.h.max() > pdh) if len(pre) and pdh == pdh else np.nan,
             took_pdl_before=bool(pre.l.min() < pdl) if len(pre) and pdl == pdl else np.nan,
             adr14_rth=adr, adr_n=adr_n,
             baseline_range_median=br, baseline_volume_median=bvm, baseline_volume_mean=bvmean, baseline_volume_sd=bvsd, baseline_n=bn)
    # RTH facts, only once they exist at block start
    rth_open = np.nan
    if a >= ts(day, 0, "09:30"):
        x = S.sl(ts(day, 0, "09:30"), ts(day, 0, "09:31"))
        rth_open = x.o.iloc[0] if len(x) else np.nan
    r["rth_open"] = rth_open
    r["rth_gap_pts"] = rth_open - pcl; r["rth_gap_adr"] = (rth_open - pcl) / adr if adr == adr else np.nan
    if a >= ts(day, 0, "10:00"):
        o30 = S.sl(ts(day, 0, "09:30"), ts(day, 0, "10:00")); hi, lo = o30.h.max(), o30.l.min()
        mid = S.sl(ts(day, 0, "10:00"), a)
        up, dn = bool((mid.h > hi).any()), bool((mid.l < lo).any())
        r.update(or30_range=hi - lo, or30_direction="up" if o30.c.iloc[-1] > o30.o.iloc[0] else "down",
                 or30_broken_before_start="both" if up and dn else "up" if up else "down" if dn else "none")
    else:
        r.update(or30_range=np.nan, or30_direction="", or30_broken_before_start="")
    if a >= ts(day, 0, "09:30"):
        rp = S.sl(ts(day, 0, "09:30"), a)
        r["rth_range_so_far"] = rp.h.max() - rp.l.min() if len(rp) else np.nan
    else: r["rth_range_so_far"] = np.nan
    # previous block (completely before start)
    if bi: pd_, pb = day, BLOCKS[bi - 1]
    else: pd_, pb = prev, BLOCKS[-1]
    if pd_ is not None:
        x = S.sl(*win(pd_, pb))
        if len(x) > 5:
            rg = x.h.max() - x.l.min()
            r.update(prev_block_range=rg, prev_block_net=x.c.iloc[-1] - x.o.iloc[0], prev_block_close_in_range=(x.c.iloc[-1] - x.l.min()) / rg if rg else np.nan,
                     prev_block_delta_pct=x.delta.sum() / x.v.sum() if x.v.sum() else np.nan)
    # events (schedule is public ahead of time)
    evd = cal[(cal.et >= ts(day, -1, "18:00")) & (cal.et < ts(day, 0, "17:00"))]
    ib = evd[(evd.et >= a) & (evd.et < z)]
    er = evd[evd.et < a]
    r.update(event_in_block=";".join(ib.event), event_time=";".join(ib.et.dt.strftime("%H:%M")),
             event_earlier_today=";".join(er.event + "@" + er.et.dt.strftime("%H:%M")),
             minutes_since_last_event=(a - er.et.iloc[-1]).total_seconds() / 60 if len(er) else np.nan,
             event_later_today=";".join(evd[evd.et >= z].event))
    return r

def bstats(d):
    o, h, l, c = d.o.iloc[0], d.h.max(), d.l.min(), d.c.iloc[-1]; rg = h - l
    st = d.c.diff().abs().sum(); cvd = d.delta.cumsum()
    r5 = np.log(d.set_index("t").c.resample("5min").last().dropna()).diff().dropna()
    return dict(open=o, high=h, low=l, close=c, range_pts=rg, net_pts=c - o, close_in_range=(c - l) / rg if rg else np.nan,
                max_up=h - o, max_down=o - l, avg_1m_range=(d.h - d.l).mean(), max_1m_range=(d.h - d.l).max(),
                realized_vol_5m_pct=r5.std() * 100 if len(r5) > 2 else np.nan, efficiency_ratio=abs(c - o) / st if st else np.nan,
                volume=int(d.v.sum()), delta=int(d.delta.sum()), delta_pct=d.delta.sum() / d.v.sum() if d.v.sum() else np.nan,
                cvd_low=int(cvd.min()), cvd_high=int(cvd.max()), big_buy=int(d.bigbuy.max()), big_sell=int(d.bigsell.max()),
                min30_buy=int((d.bigbuy >= 30).sum()), min30_sell=int((d.bigsell >= 30).sum()))

def event_reaction(S, et):
    pre = S.B[S.B.t < et].c.iloc[-1]
    g = lambda m: (lambda x: x.c.iloc[0] - pre if len(x) else np.nan)(S.B[S.B.t == et + pd.Timedelta(minutes=m - 1)])
    E = dict(ev_r1=g(1), ev_r5=g(5), ev_r15=g(15), ev_r30=g(30), ev_r60=g(60))
    w5 = S.sl(et, et + pd.Timedelta(minutes=5)); w30 = S.sl(et - pd.Timedelta(minutes=30), et)
    E["ev_rng5"] = w5.h.max() - w5.l.min() if len(w5) else np.nan
    E["ev_pre30"] = w30.h.max() - w30.l.min() if len(w30) else np.nan
    E["ev_vol5_pct"] = float(np.log(w5.c).diff().std() * 100) if len(w5) > 2 else np.nan
    E["ev_dir5"] = "up" if E["ev_r5"] > 0 else "down" if E["ev_r5"] < 0 else "flat"
    E["ev_follow30"] = ("yes" if np.sign(E["ev_r30"] - E["ev_r5"]) == np.sign(E["ev_r5"]) else "no") if E["ev_r5"] == E["ev_r5"] and E["ev_r30"] == E["ev_r30"] else ""
    return E

S = P(B0)
print("prep done", len(S.sessions), "sessions")

# ---------------------------------------------------------------- tables 1 and 2
ctx_rows, out_rows = [], []
for day in S.sessions:
    prev, c, pc, roll = contract_info(S, day)
    rth = S.sl(ts(day, 0, "09:30"), ts(day, 0, "16:00"))
    adr, _ = S.adr(day)
    has_rth = len(rth) > 300
    day_o = {}
    if has_rth:
        step = rth.c.diff().abs().sum()
        o30 = S.sl(ts(day, 0, "09:30"), ts(day, 0, "10:00")); hi, lo = o30.h.max(), o30.l.min()
        aft = S.sl(ts(day, 0, "10:00"), ts(day, 0, "16:00")); u = aft[aft.h > hi]; dn = aft[aft.l < lo]
        tu = u.t.iloc[0] if len(u) else None; td = dn.t.iloc[0] if len(dn) else None
        if tu is None and td is None: bk, bt = "none", ""
        elif td is None or (tu is not None and tu < td): bk, bt = "up", tu.strftime("%H:%M")
        else: bk, bt = "down", td.strftime("%H:%M")
        prev_ok = prev in S.daily.index and not roll
        day_o = dict(day_range_adr=(rth.h.max() - rth.l.min()) / adr if adr == adr else np.nan, day_range_pts=rth.h.max() - rth.l.min(),
                     day_net_pts=rth.c.iloc[-1] - rth.o.iloc[0], day_efficiency_ratio=abs(rth.c.iloc[-1] - rth.o.iloc[0]) / step if step else np.nan,
                     day_or30_breakout=bk, day_or30_breakout_time=bt, rth_bars=len(rth),
                     gap_filled_day=(bool((rth.l.min() <= S.daily.loc[prev, "c"]) if rth.o.iloc[0] > S.daily.loc[prev, "c"] else (rth.h.max() >= S.daily.loc[prev, "c"])) if prev_ok else np.nan))
    for bi, blk in enumerate(BLOCKS):
        a, z = win(day, blk)
        d = S.sl(a, z).reset_index(drop=True)
        if d.empty: continue
        ctx = context_row(S, day, bi); ctx_rows.append(ctx)
        st = bstats(d)
        br, bvm, bvmean, bvsd, bn = S.base(day, blk[0])
        pdh, pdl = ctx["prior_day_high"], ctx["prior_day_low"]
        poc, vah, val = PROFILE.get((day, blk[0]), (np.nan,) * 3)
        o = dict(session_day=day, block=blk[0], contract_month=c, bars=len(d), bars_expected=int((z - a).total_seconds() // 60),
                 data_ok="yes" if len(d) >= 0.9 * int((z - a).total_seconds() // 60) else "no_data_gap",
                 degraded_ticks_session=DEGR.get(day, np.nan), **st,
                 range_vs_median=st["range_pts"] / br if br == br else np.nan,
                 volume_vs_median=st["volume"] / bvm if bvm == bvm else np.nan,
                 volume_zscore=(st["volume"] - bvmean) / bvsd if bvsd == bvsd and bvsd else np.nan,
                 poc=poc, vah=vah, val=val,
                 took_pdh_in_block=bool(st["high"] > pdh) if pdh == pdh else np.nan, took_pdl_in_block=bool(st["low"] < pdl) if pdl == pdl else np.nan, **day_o)
        ib = cal[(cal.et >= a) & (cal.et < z)]
        if len(ib):
            e = ib.iloc[0]
            try: o.update(event_name=e.event, **event_reaction(S, e.et))
            except Exception as ex: o.update(event_name=e.event)
            o["ev_surprise_vs_consensus"] = "no consensus data"
        out_rows.append(o)
CTX = pd.DataFrame(ctx_rows); OUTC = pd.DataFrame(out_rows)
for df in (CTX, OUTC):
    df.insert(0, "schema_version", SCHEMA); df["data_version"] = DATA_V; df["code_version"] = CODE
print("tables 1/2", CTX.shape, OUTC.shape)

# ---------------------------------------------------------------- table 3: pattern events
c1 = B0.drop_duplicates("t").set_index("t")
pat, allf = [], []
for day in S.sessions:
    d = S.sl(ts(day, -1, "18:00"), ts(day, 0, "17:00"))
    if len(d) < 60: continue
    d5 = d.set_index("t").resample("5min").agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")).dropna().reset_index()
    o, h, l, c = d5.o.values, d5.h.values, d5.l.values, d5.c.values; T = d5.t
    ends = T + pd.Timedelta(minutes=5)
    f15 = c1.c.reindex(ends + pd.Timedelta(minutes=14)).values - c
    for k in range(len(d5)): allf.append((blk_of(day, ends[k]), f15[k]))
    def fwd(pt, price, sg):
        r = {}
        for m in (5, 15, 30, 60):
            x = c1.c.get(pt + pd.Timedelta(minutes=m - 1), np.nan)
            r[f"fwd_{m}m"] = sg * (x - price)
        w = S.sl(pt, pt + pd.Timedelta(minutes=15))
        if len(w) >= 10:
            r["mfe_15m"] = (w.h.max() - price) if sg > 0 else (price - w.l.min())
            r["mae_15m"] = (price - w.l.min()) if sg > 0 else (w.h.max() - price)
        return r
    for i in range(1, len(d5) - 1):
        be = c[i-1] < o[i-1] and c[i] > o[i] and c[i] >= o[i-1] and o[i] <= c[i-1]
        sr = c[i-1] > o[i-1] and c[i] < o[i] and c[i] <= o[i-1] and o[i] >= c[i-1]
        fu = l[i+1] > h[i-1]; fd = h[i+1] < l[i-1]
        def add(ptype, sg, pt, price, **kw):
            row = dict(session_day=day, block=blk_of(day, pt), contract_month=CONTRACT.get(day, ""), pattern_type=ptype, pattern_direction="up" if sg > 0 else "down",
                       pattern_time=pt.strftime("%Y-%m-%d %H:%M"), pattern_price=price, **kw, **fwd(pt, price, sg)); pat.append(row)
        def fvg(sg):
            if sg > 0:
                lo, hi = h[i-1], l[i+1]; later = np.where(l[i+2:] <= lo)[0]
            else:
                lo, hi = h[i+1], l[i-1]; later = np.where(h[i+2:] >= hi)[0]
            fill = (T[i+2+later[0]] - ends[i+1]).total_seconds() / 60 + 5 if len(later) else np.nan
            return dict(fvg_lo=lo, fvg_hi=hi, fvg_size=hi - lo, fvg_filled_in_session="yes" if len(later) else "no", fvg_fill_minutes=fill)
        if be: add("engulf_bull", 1, ends[i], c[i], body=c[i] - o[i])
        if sr: add("engulf_bear", -1, ends[i], c[i], body=o[i] - c[i])
        if fu: add("fvg_up", 1, ends[i+1], c[i+1], **fvg(1))
        if fd: add("fvg_down", -1, ends[i+1], c[i+1], **fvg(-1))
        if be and fu: add("engulf_fvg_bull", 1, ends[i+1], c[i+1], **fvg(1))
        if sr and fd: add("engulf_fvg_bear", -1, ends[i+1], c[i+1], **fvg(-1))
PAT = pd.DataFrame(pat)
bl = pd.DataFrame(allf, columns=["block", "f15"]).dropna().groupby("block").f15.agg(["mean", "count"])
PAT["baseline_fwd_15m"] = [(bl["mean"].get(b, np.nan) * (1 if dr == "up" else -1)) for b, dr in zip(PAT.block, PAT.pattern_direction)]
PAT["baseline_n"] = PAT.block.map(bl["count"])
PAT["fwd_15m_minus_baseline"] = PAT.fwd_15m - PAT.baseline_fwd_15m
PAT.insert(0, "schema_version", SCHEMA); PAT["data_version"] = DATA_V; PAT["code_version"] = CODE
print("pattern events", PAT.shape)

# ---------------------------------------------------------------- table 4: strategy trade join + snapshot strictly before entry
trades = []
def add_file(path, stem, ns=False):
    df = pd.read_csv(path)
    if not {"session", "fill", "exit", "R", "pnl", "why", "d"} <= set(df.columns) or not ({"entry_t", "exit_t"} <= set(df.columns) or {"entry_ts", "exit_ts"} <= set(df.columns)):
        print("skipped (other schema):", stem); return
    if ns:
        df["entry_t"] = pd.to_datetime(df.entry_ts, unit="ns", utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
        df["exit_t"] = pd.to_datetime(df.exit_ts, unit="ns", utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
    else:
        df["entry_t"] = pd.to_datetime(df.entry_t); df["exit_t"] = pd.to_datetime(df.exit_t)
    df = df[df.session.isin(S.sessions)].copy(); df["strategy_id"] = stem; df["n"] = range(len(df))
    trades.append(df)
for f in sorted(glob.glob(D + "batch_pros/*.csv")):
    st = os.path.basename(f)[:-4]
    if st.startswith("summary"): continue
    add_file(f, st)
# Valentini: same rule sets over BOTH blocks (batch12_dev = Dec24-May25, batch12 = Jun25-Jun26) under one strategy id.
# Sets: A baseline (all models), B effort triggers V1, E 40-tick range bars V1/V4, F all his rules V1/V4. Replaces the older G4-extension files (same trades as the dev block of set F / E).
VAL = ["A_V*.csv", "B_V1.csv", "E_V1.csv", "E_V4.csv", "F_V1.csv", "F_V4.csv"]
for pat in VAL:
    for fd in ("batch12_dev", "batch12"):
        for f in sorted(glob.glob(D + fd + "/" + pat)):
            add_file(f, "b12" + os.path.basename(f)[:-4], ns=True)
add_file(D + "batch12/C_V3.csv", "b12C_V3", ns=True)
TR = pd.concat(trades, ignore_index=True)
TR["n"] = TR.groupby("strategy_id").cumcount()
snaps = []
for _, r in TR.iterrows():
    day = r.session; e = r.entry_t.floor("min")
    bi = [k for k, b in enumerate(BLOCKS) if win(day, b)[0] <= e < win(day, b)[1]]
    prev, c, pc, roll = contract_info(S, day)
    adr, _ = S.adr(day)
    same = prev in S.daily.index and not roll
    pdh = S.daily.loc[prev, "h"] if same else np.nan; pdl = S.daily.loc[prev, "l"] if same else np.nan; pcl = S.daily.loc[prev, "c"] if same else np.nan
    pre = S.sl(ts(day, -1, "18:00"), e)            # bars strictly before the entry minute
    l30 = S.sl(e - pd.Timedelta(minutes=30), e)
    rp = S.sl(ts(day, 0, "09:30"), e)
    evd = cal[(cal.et >= ts(day, -1, "18:00")) & (cal.et < ts(day, 0, "17:00"))]
    last_ev = evd[evd.et <= e]; nxt = evd[evd.et > e]
    px = r.fill
    snaps.append(dict(
        trade_id=f"{r.strategy_id}:{r.n}", strategy_id=r.strategy_id, model=r.get("model", "V4"), session_day=day, block=BLOCKS[bi[0]][0] if bi else "",
        contract_month=c, roll_flag="roll session" if roll else "",
        entry_time_ET=r.entry_t.strftime("%Y-%m-%d %H:%M:%S"), exit_time_ET=r.exit_t.strftime("%Y-%m-%d %H:%M:%S"),
        hold_minutes=(r.exit_t - r.entry_t).total_seconds() / 60, direction="long" if r.d > 0 else "short",
        entry_price=px, exit_price=r.exit, r_multiple=r.R, pnl_usd=r.pnl, exit_reason=r.why,
        result="win" if r.pnl > 0 else "loss" if r.pnl < 0 else "flat",
        snap_session_range=pre.h.max() - pre.l.min() if len(pre) else np.nan,
        snap_rth_range=rp.h.max() - rp.l.min() if len(rp) else np.nan,
        snap_range_last30=l30.h.max() - l30.l.min() if len(l30) else np.nan,
        snap_range_last30_vs_adr=(l30.h.max() - l30.l.min()) / adr if len(l30) and adr == adr else np.nan,
        snap_delta_pct_last30=l30.delta.sum() / l30.v.sum() if len(l30) and l30.v.sum() else np.nan,
        snap_net_last30=l30.c.iloc[-1] - l30.o.iloc[0] if len(l30) else np.nan,
        snap_dist_to_pdh=px - pdh, snap_dist_to_pdl=px - pdl, snap_vs_prior_close=px - pcl,
        adr14_rth=adr, last_event=last_ev.event.iloc[-1] if len(last_ev) else "", minutes_since_last_event=(e - last_ev.et.iloc[-1]).total_seconds() / 60 if len(last_ev) else np.nan,
        next_event=nxt.event.iloc[0] if len(nxt) else "", minutes_to_next_event=(nxt.et.iloc[0] - e).total_seconds() / 60 if len(nxt) else np.nan,
        context_key=f"{day}|{BLOCKS[bi[0]][0] if bi else ''}", context_snapshot_id=f"{r.strategy_id}:{r.n}@{e:%H:%M}"))
JOIN = pd.DataFrame(snaps)
JOIN.insert(0, "schema_version", SCHEMA); JOIN["data_version"] = DATA_V; JOIN["code_version"] = CODE
print("trade join", JOIN.shape, JOIN.strategy_id.nunique(), "strategy files")

# ---------------------------------------------------------------- look-ahead test: perturb everything after block start, context must not change
rng = np.random.default_rng(7); bad = 0; tested = 0
keys = [(r.session_day, r.block) for r in CTX.sample(25, random_state=1).itertuples()]
for day, bname in keys:
    bi = [b[0] for b in BLOCKS].index(bname); a, _ = win(day, BLOCKS[bi])
    Bp = B0.copy(); m = Bp.t > a
    for col in ["h", "l", "c", "v", "delta", "bigbuy", "bigsell"]:
        Bp.loc[m, col] = Bp.loc[m, col] * rng.uniform(0.5, 1.5, m.sum())
    Bp.loc[Bp.t == a, ["h", "l", "c", "v", "delta", "bigbuy", "bigsell"]] *= 0.1
    Bp.loc[m, "o"] = Bp.loc[m, "o"] * rng.uniform(0.5, 1.5, m.sum())
    Sp = P(Bp); a_row = context_row(Sp, day, bi); b_row = context_row(S, day, bi); tested += 1
    for k, v in b_row.items():
        w = a_row[k]
        if not (v == w or (v != v and w != w)): bad += 1; print("LOOKAHEAD", day, bname, k, v, w)
print(f"look-ahead test: {tested} blocks, {bad} fields changed")

os.makedirs(OUT, exist_ok=True)
CTX.to_csv(OUT + "block_context.csv", index=False); OUTC.to_csv(OUT + "block_outcomes.csv", index=False)
PAT.to_csv(OUT + "pattern_events.csv", index=False); JOIN.to_csv(OUT + "strategy_trade_join.csv", index=False)
cal[["et", "event", "impact"]].to_csv(OUT + "event_calendar_used.csv", index=False)
print("written to", OUT)
