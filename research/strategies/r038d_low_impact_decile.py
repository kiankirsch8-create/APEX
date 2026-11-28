"""R038 eval 4 (dose-response check of the R038b control, chosen after evals 1-3).

Same as r038b_impact_reversal_low but only the bottom decile of normalised illiquidity
(norm <= 0.29, 10th percentile of the 2857 R017 signal bars in 2018-21, distribution only).
If R038b's +2.15 reflects a real low-price-impact effect, the edge here should be at least as large.
See research/LEDGER.md R038.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from r038_impact_reversal import R038bImpactReversalLow, _tf  # noqa: E402


class R038dLowImpactDecile(R038bImpactReversalLow):
    name = "r038d_low_impact_decile"

    def __init__(self, illiq_lo: float = 0.29, **kw):
        super().__init__(illiq_lo=illiq_lo, **kw)


R038dLowImpactDecileM15 = _tf(R038dLowImpactDecile, 15)
