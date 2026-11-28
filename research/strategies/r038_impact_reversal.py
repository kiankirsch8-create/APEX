"""R038: Price-impact (Amihud) conditioned liquidity reversal.

R017's high-vol M15 band fade, traded only when the signal bar moved far per quote
update (high normalised illiquidity, eval 1) or, as the pre-registered control,
only when it moved little per quote update (eval 2).

Rules (M15 decisions on completed bars, UTC, Mon-Fri), R017 unchanged otherwise:
  skip entries 20:45-23:15 UTC; spread <= 2 pips.
  vol = sd of the last 96 M15 close-to-close changes (pips) >= 5.4.
  close beyond 20-close mean +/- 2 sd -> MARKET fade; TP = mean; SL 1:1; close after 120 min.
  illiq_k = |close_k - close_{k-1}| in pips / max(ticks_k, 1)
  norm = illiq of the signal bar / median(illiq of the previous 95 bars)
  r038:  norm >= 1.91 (top tercile of 2018-21 signal bars, from the variable's distribution only)
  r038b: norm <= 0.95 (bottom tercile, mechanism control)

Tick counts: HistData bars have zero volume, so this module's own timeframe wrapper
stores the per-bucket tick count (sum of M1 tick_end - tick_start, completed bars
only) in the M15 window's ``volume`` array. Same access path as
scalping.strategies.timeframe (ctx.window._market). See research/LEDGER.md R038.
"""

from __future__ import annotations

import os
import sys

import numpy as np

from scalping.strategies.base import BarContext, BarWindow, OrderIntent
from scalping.strategies.timeframe import _NS_PER_MIN, Resampled, _HtfBars

sys.path.insert(0, os.path.dirname(__file__))
from r017_vol_reversal import R017VolReversal  # noqa: E402


class _HtfTickBars(_HtfBars):
    def __init__(self, market, minutes: int):
        super().__init__(market, minutes)
        ns = market.bar_time.view(np.int64)
        bucket = (ns // _NS_PER_MIN) // minutes
        _, first = np.unique(bucket, return_index=True)
        ticks = (market.tick_end - market.tick_start).astype(np.float64)
        self.volume = np.add.reduceat(ticks, first).astype(np.float64)


class R038ImpactReversal(R017VolReversal):
    name = "r038_impact_reversal"
    mode = "high"

    def __init__(self, illiq_hi: float = 1.91, illiq_lo: float = 0.95, illiq_bars: int = 96, **kw):
        super().__init__(**kw)
        self.illiq_hi, self.illiq_lo, self.illiq_bars = float(illiq_hi), float(illiq_lo), int(illiq_bars)

    def parameters(self) -> dict:
        return {**super().parameters(), "illiq_hi": self.illiq_hi, "illiq_lo": self.illiq_lo,
                "illiq_bars": self.illiq_bars}

    def on_bar(self, ctx: BarContext) -> list:
        intents = super().on_bar(ctx)
        entries = [i for i in intents if isinstance(i, OrderIntent)]
        if not entries:
            return intents
        closes = ctx.window.close
        ticks = ctx.window.volume
        n = self.illiq_bars
        if len(closes) < n + 1:
            return [i for i in intents if i not in entries]
        pip = 10.0 * ctx.point
        r = np.abs(np.diff(closes[-(n + 1):])) / pip
        il = r / np.maximum(ticks[-n:], 1.0)
        base = float(np.median(il[:-1]))
        if base <= 0:
            return [i for i in intents if i not in entries]
        norm = float(il[-1]) / base
        keep = norm >= self.illiq_hi if self.mode == "high" else norm <= self.illiq_lo
        return intents if keep else [i for i in intents if i not in entries]


class R038bImpactReversalLow(R038ImpactReversal):
    name = "r038b_impact_reversal_low"
    mode = "low"


class _TickResampled(Resampled):
    def on_bar(self, ctx: BarContext) -> list:
        market = ctx.window._market
        if self._htf is None or self._market_id != id(market):
            self._htf = _HtfTickBars(market, self.minutes)
            self._market_id = id(market)
            self._last_k = -1
        htf = self._htf
        bar_ns = int(market.bar_time.view(np.int64)[ctx.bar_index])
        completed = (bar_ns + _NS_PER_MIN) // _NS_PER_MIN // self.minutes - 1
        k = int(np.searchsorted(htf.ids, completed, side="right")) - 1
        if k <= self._last_k:
            return []
        self._last_k = k
        inner_ctx = BarContext(
            symbol=ctx.symbol, point=ctx.point, bar_index=k, time=ctx.time,
            open=float(htf.open[k]), high=float(htf.high[k]), low=float(htf.low[k]), close=float(htf.close[k]),
            spread_close=ctx.spread_close, spread_mean=ctx.spread_mean, window=BarWindow(htf, k + 1),
            positions=ctx.positions, pending=ctx.pending, equity=ctx.equity,
        )
        return self.inner.on_bar(inner_ctx)


def _tf(inner_cls, minutes: int):
    return type(f"{inner_cls.__name__}_M{minutes}", (_TickResampled,),
                {"name": f"{inner_cls.name}@M{minutes}", "inner_cls": inner_cls, "minutes": minutes})


R038ImpactReversalM15 = _tf(R038ImpactReversal, 15)
R038bImpactReversalLowM15 = _tf(R038bImpactReversalLow, 15)
