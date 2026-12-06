---
name: Mean Reversion evidence and hand-score contract
description: Statistical Pull/verdicts supersede excursion-based labels; preserve chart geometry and legacy hands.
---

The latest statistical brief replaces page-one Pull and Verdict with residual
AR(1), ADF, and frozen monthly walk-forward evidence. It supersedes the earlier
instruction to reject these diagnostics and use excursion-area Pull for labels.
Keep the existing weighted straight log-price fit and all three drawn channels
unchanged, and keep Steel Hands/Paper Hands numbers unchanged.

**Why:** The user explicitly said fitted-line agreement is not evidence of
reversion and requested real residual diagnostics and out-of-sample validation.
They separately said to keep both hand scores as they are.

**How to apply:** Do not feed new statistical Pull or the new Verdict into
legacy hand-score arithmetic, eligibility, or fixed-reference normalization.
The old excursion factor may remain internal to those scores, but must not be
displayed as statistical Pull. Missing references must not silently rescale scores.
Keep the seven-year recency-weighted fit for the unchanged straight mean;
AR(1) on its daily residuals is ordinary, unweighted OLS with an intercept.

Pull is STRONG only with ADF p < 0.05 and half-life ≤126 trading days; MODERATE
requires p < 0.10 and half-life ≤252; otherwise WEAK. ADF has a constant, no
trend, and AIC-selected lags. Half-life is valid only for 0 < phi < 1.

**Why:** These are the user's explicit thresholds, not values to tune against
the acceptance tickers or illustrated rankings.

**How to apply:** For each completed historical month after three years, fit
only its prefix and freeze the actual historical lower-envelope rule, not a
substituted sigma band. Require a positive slope for BUY and block overlapping
signals for 252 sessions. Evaluate 21/63/126/252-session returns and touches of
the frozen, extended mean, excluding incomplete outcome windows.

WINNER additionally needs at least ten observed 126-session BUY outcomes and
a hit rate ≥60%. Under three years is INSUFFICIENT DATA. Thereafter a
nonpositive slope is LOSER regardless of Pull; positive slopes with fewer than
ten outcomes are INSUFFICIENT DATA before considering TRENDING, NOT
MEAN-REVERTING.

**Why:** The checklist's desired PLTR label can conflict with the explicit
ten-signal minimum. The user instructed reporting differing computed results,
not changing thresholds to force expected answers.

**How to apply:** Show counts and this precedence, and disclose sparse or empty
cohorts rather than manufacturing hit rates. Keep the evidence expandable,
retain existing controls and features, and do not change Tiingo, payments,
authentication, or the independent SOXL/TQQQ tabs.

Keep both illustrated rankings below the Mean Reversion graph with all thirteen
original drawings and perspective-specific significance. Their prescribed
orders are illustrations, not the live numerical ranking.

**Why:** The user explicitly requested the pictures and both rankings, then
supplied all thirteen originals. The external Docker deployment excludes raw
uploads, which previously made the pictures disappear after deployment.

**How to apply:** Bundle the originals as deployable app assets; verify images
in both rankings, not just workspace paths or ranking text. Never fabricate
replacement artwork or retune scores to reproduce the illustrated order.
