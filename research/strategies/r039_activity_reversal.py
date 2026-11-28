"""R039: Activity-conditioned liquidity reversal (Campbell-Grossman-Wang 1993).

R017's high-vol M15 band fade, traded only when the signal bar had abnormally high
quote activity (eval 1) or, as the pre-registered control, abnormally low activity
(eval 2).

  act = tick count of the signal M15 bar / median tick count of the previous 95 M15 bars
  r039:  act >= 1.92 (top tercile of 2018-21 R017 signal bars, distribution only)
  r039b: act <= 1.17 (bottom tercile, control)

Everything else is R017. Tick counts come from R038's tick-aware M15 wrapper.
See research/LEDGER.md R039.
"""

from __future__ import annotations

import os
import sys

import numpy as np

from scalping.strategies.base import BarContext, OrderIntent

sys.path.insert(0, os.path.dirname(__file__))
from r017_vol_reversal import R017VolReversal  # noqa: E402
from r038_impact_reversal import _tf  # noqa: E402


class R039ActivityReversal(R017VolReversal):
    name = "r039_activity_reversal"
    mode = "high"

    def __init__(self, act_hi: float = 1.92, act_lo: float = 1.17, act_bars: int = 96, **kw):
        super().__init__(**kw)
        self.act_hi, self.act_lo, self.act_bars = float(act_hi), float(act_lo), int(act_bars)

    def parameters(self) -> dict:
        return {**super().parameters(), "act_hi": self.act_hi, "act_lo": self.act_lo, "act_bars": self.act_bars}

    def on_bar(self, ctx: BarContext) -> list:
        intents = super().on_bar(ctx)
        entries = [i for i in intents if isinstance(i, OrderIntent)]
        if not entries:
            return intents
        ticks = ctx.window.volume
        n = self.act_bars
        rest = [i for i in intents if not isinstance(i, OrderIntent)]
        if len(ticks) < n:
            return rest
        base = float(np.median(ticks[-n:-1]))
        if base <= 0:
            return rest
        act = float(ticks[-1]) / base
        keep = act >= self.act_hi if self.mode == "high" else act <= self.act_lo
        return intents if keep else rest


class R039bActivityReversalLow(R039ActivityReversal):
    name = "r039b_activity_reversal_low"
    mode = "low"


R039ActivityReversalM15 = _tf(R039ActivityReversal, 15)
R039bActivityReversalLowM15 = _tf(R039bActivityReversalLow, 15)
