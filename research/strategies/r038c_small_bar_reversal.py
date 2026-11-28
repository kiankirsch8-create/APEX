"""R038 eval 3 (decomposition check, chosen after evals 1-2): is R038b's edge from tick counts or
from the small size of the signal bar's own move?

R017 rules unchanged, plus: |close_k - close_{k-1}| of the signal M15 bar <= 4.35 pips
(bottom tercile of the 2857 R017 signal bars in 2018-21, from the variable's distribution only).
No tick information is used. See research/LEDGER.md R038.
"""

from __future__ import annotations

import os
import sys

from scalping.strategies.base import BarContext, OrderIntent
from scalping.strategies.timeframe import make_timeframe

sys.path.insert(0, os.path.dirname(__file__))
from r017_vol_reversal import R017VolReversal  # noqa: E402


class R038cSmallBarReversal(R017VolReversal):
    name = "r038c_small_bar_reversal"

    def __init__(self, max_bar_move_pips: float = 4.35, **kw):
        super().__init__(**kw)
        self.max_bar_move_pips = float(max_bar_move_pips)

    def parameters(self) -> dict:
        return {**super().parameters(), "max_bar_move_pips": self.max_bar_move_pips}

    def on_bar(self, ctx: BarContext) -> list:
        intents = super().on_bar(ctx)
        if not any(isinstance(i, OrderIntent) for i in intents):
            return intents
        closes = ctx.window.close
        move = abs(float(closes[-1]) - float(closes[-2])) / (10.0 * ctx.point)
        if move <= self.max_bar_move_pips:
            return intents
        return [i for i in intents if not isinstance(i, OrderIntent)]


R038cSmallBarReversalM15 = make_timeframe(R038cSmallBarReversal, 15)
