# Parked strategies (kept on the side, not deleted)
Date: 2026-12-02. Rule set BEFORE looking at slices: park if (n >= 50 and t-stat of $/trade <= -1.0 on all trades) or n < 30 (too few trades to judge).
Parked variants can return later (new data, new hypothesis). Data stays in trades.json.

## Loser (enough trades, negative)
- b12A_V8_value_migration (n=861, -$31.5k, t -5.2)
- b12A_V7_IVB_pullback (n=88, -$9.5k, t -2.5)
- b12A_V7_IVB_no_filter (n=126, -$7.1k, t -1.6)

## Too few trades (n < 30) - cannot judge (NOT parked since 2026-12-02: back in the journal list, flagged too small)
- TRULLAS_1_5m_bars 38.2 / 61.8 (n=16 each), CREAMER_1_reversal (n=2), CREAMER_1_reversal_loose (n=4), CREAMER_1_reversal_loosest (n=17), b12A_V7_IVB (n=21), b12A_V2 (n=19), b12C_V3 (n=1)

## Controls (kept as baselines, not candidates)
- WILLIAMS_1_control buy-every-open, WILLIAMS_1_close_open up-close control

## Slice scan result (same day)
Strategies with n >= 100: 11. Slices (block, weekday, event day, 30-min range, ADR, gap) with >= 15 trades in each half: 120.
Negative in both halves: 23. Expected from random half labels: mean 25.6 (95th pct 29). => nothing beyond chance; 20 of 23 are V8 (parked, loses everywhere).
