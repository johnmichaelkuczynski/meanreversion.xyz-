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
trend, and AIC-selected lags. Half-life is finite only for 0 < phi < 1;
all other estimated phi values have infinite half-life.

**Why:** These are the user's explicit thresholds, not values to tune against
the acceptance tickers or illustrated rankings.

**How to apply:** For each completed historical month after three years, fit
only its prefix. BUY requires a positive slope and the latest residual at or
below the unweighted 20th percentile of that prefix's residuals. Select signals
at least 126 trading sessions apart. This evidence rule does NOT change the
drawn lower channel. Evaluate 21/63/126/252-session returns and touches of the
frozen, extended mean, excluding incomplete outcome windows. The 252-session
outcome windows can overlap under the prescribed 126-session signal spacing.

Apply the verdict rules in exactly this order, stopping at the first match:
nonpositive current slope → LOSER; WEAK Pull → TRENDING, NOT MEAN-REVERTING;
fewer than six selected walk-forward signals → PROMISING — LIMITED TRACK RECORD;
126-day hit rate ≥60% → WINNER; otherwise MEAN-REVERTING, NO PROVEN EDGE.
The six-signal gate counts selected signals; each horizon separately reports its
actually observed outcomes. Show counts and any available 126-day hit rate for
the neutral PROMISING label. Only TRENDING appends the descriptive-only Position note.

**Why:** The user's revised brief explicitly replaced the old lower-envelope
entry, 252-session spacing, ten-outcome gate and insufficient-data precedence.
They required this ordered decision tree and instructed reporting differing
computed results rather than changing thresholds to force expected answers.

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
