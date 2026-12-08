---
name: Mean Reversion historical date interval
description: Users must be able to choose both a start date and an end date for the selected stock's analysis interval.
---

The Mean Reversion page must let users choose both an Analysis start date and
an Analysis end date for the selected stock, evaluating the verdict, pull,
hand scores, trend lines, and chart strictly on that interval, with a one-click
Use full history reset.

**Why:** The user clarified that users need to pick two dates and determine
mean-reversion behavior just for that interval (for example, evaluating INTC
from December 1, 2000 onward or across a bounded historical window), rather
than only choosing a start date through today.

**How to apply:** Slice the stock's daily history to the chosen [start, end]
trading-close interval before running the channel fit, winner analysis,
statistical evidence, and chart rendering. Anchor the default three-year
projection and continuous 0-20 year future controls to the interval's end date
when the user picks an earlier historical end date. Keep this separate from
the future projection date and the above/below-mean position readout date, and
preserve the existing financial methodology, providers, authentication,
payments, and other pages.
