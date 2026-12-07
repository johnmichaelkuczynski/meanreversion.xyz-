---
name: Mean Reversion historical start date
description: Users must be able to choose the beginning of the selected stock's analysis history.
---

The Mean Reversion page must let users choose the selected stock's analysis
start date, including dates such as January 1, 2015 for SOXX.
The chosen date begins a window ending at the latest available close, rather
than acting as an end-of-history cutoff.

**Why:** The user explicitly said many users need to evaluate a stock using a
chosen historical start date rather than its entire available history.
The user explicitly confirmed that the resulting app was working as intended.

**How to apply:** Apply the selected period to the actual inputs for the
existing analysis and fitted chart, not just axis visibility. Keep this
separate from the future projection date and the position readout date.
Changing historical coverage is not permission to change the financial
methodology, providers, authentication, payments or other pages.
