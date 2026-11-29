# NQ market map, batch 1: sessions 2024-12-02 .. 2025-05-30 (127 sessions, 1126 session x block rows)
Built by research/market_map/build_market_map.py (schema mm-v3). Times New York. Rebuild: `python3 -I research/market_map/build_market_map.py 2024-12 2025-05`.

| File | Rows | Content | May be used as an entry filter? |
|---|---|---|---|
| block_context.csv | 1126 | only what is known at the START of the block (prior day, gap, so-far ranges, previous block, baselines, scheduled events) | yes |
| block_outcomes.csv | 1126 | block + day results, event reactions, POC/VAH/VAL, range/volume vs baseline | no, labels only |
| pattern_events.csv | 12568 | one row per 5m engulfing / FVG / engulfing+FVG, known at pattern_time; fwd 5/15/30/60 min signed in pattern direction, MFE/MAE 15m, FVG fill, baseline_fwd_15m (all 5m bars of the same block, same direction) | analysis |
| strategy_trade_join.csv | 873 | every trade of 24 strategy files in the window, with a snapshot computed from bars strictly before the entry minute and the context_key to join block_context/outcomes | snapshot yes, rest no |
| event_calendar_used.csv | | NFP, CPI, FOMC, ECB used (2025 rows added by hand, see below) | |

Rules built in
- Look-ahead test: 25 random blocks, every bar after block start perturbed, 0 context fields changed.
- Contract roll: NQZ4 -> NQH5 (2024-12-17) and NQH5 -> NQM5 (2025-03-18). On a roll session prior-day close/high/low, gap and took_pdh/pdl are empty (different contract); ADR uses ranges only (high-low), so it is roll-immune.
- Baselines (median range/volume of the same block in earlier sessions) need at least 5 sessions; otherwise empty.
- data_ok = no_data_gap if fewer than 90% of expected 1m bars (4 blocks: holiday/half-day lunches).
- Strategy files with other schemas (tick-replay file) are skipped; variants of one strategy are separate strategy_ids and must not be counted as independent evidence.

Known limits
- 2025 event dates (NFP/CPI/FOMC/ECB, Jan-May) were entered from my own knowledge, not fetched from BLS/Fed (page fetch needs your approval). Check: every NFP/CPI/FOMC shows a volume and range spike at the release minute (3.9x to 39x the prior 25 minutes). ECB decisions show no NQ reaction (0.9x-1.4x): kept as calendar entries only.
- No consensus values, so surprise is empty. No quote data, so spread/no_spread_too_wide is not filled.
- Only NFP, CPI, FOMC, ECB. PPI, retail sales, PCE, GDP, claims are not in the calendar.
- entry_eligible per strategy is not built yet (needs each strategy's time window and rules).
