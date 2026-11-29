# TQQQ page

`/tqqq` is page 3. It runs the complete page-2 application, with the primary
instrument changed to TQQQ and the former TQQQ comparison changed to SOXL.
Do not maintain a separate copy of the financial calculations.

## Isolation

`tqqq_workspace` loads the existing application and research helpers into an
importable private namespace. Its source transformer exchanges instrument
identifiers, redirects project imports, and scopes Streamlit state and widget
keys. The calculations, controls, chart code, and research procedures are
otherwise the existing implementation. The dynamically loaded packages also
include `area_lab` and its separate job registry.

Authentication, account billing, Stripe webhooks, OAuth, database connections,
API credentials, and Schwab token storage are explicitly shared services.
Their configuration and environment-variable names are not changed.

The TQQQ worker has its own advisory lock, `tqqq_market_state` table,
`tqqq_market_worker_health` table, and local fallback. It never writes the SOXL
market record. Its saved payloads must identify themselves as TQQQ.

The generated JavaScript is built from all original component assets, including
the benchmark-button row and hypothetical-entry slider. The chart and its
controls must use matching TQQQ event names and browser-storage keys. Sibling
components share a build directory so their shared-script paths remain valid.
Builds are atomic, versioned by their source, and kept under ignored
`generated-artifacts/`.

## Real data and research evidence

Primary TQQQ adjusted daily closes and current quotes use the existing owner's
Tiingo feed. Unchanged comparison histories may be reused as comparisons;
SOXL history is never accepted as the TQQQ primary.

The TQQQ short-term rule has its own training-only freeze and held-out
evaluation. Passing SOXL evidence is not reused as TQQQ evidence. The report
procedures are the existing retrospective protocols, not prospective trials.
Research archives and price fallbacks are compressed application assets.
Expanded outputs are regenerated into ignored directories at runtime.

To initialize a new database or refresh the bundled primary snapshot:

    python scripts/prepare_tqqq_data.py

That command preserves an already frozen/evaluated TQQQ rule. It does not
retune it. To initially build the independent historical reports:

    python scripts/prepare_tqqq_reports.py

The report builder refuses to replace a released archive. Its K study freezes
before evaluation. The signal report uses the previously recorded validation
results without re-running the holdout.

`fast_gateway.py` supervises `tqqq_market_worker.py` alongside the existing
services. The existing worker-disable flag also disables this worker.
The public diagnostics endpoint accepts an optional allowlisted instrument;
SOXL remains its default, and TQQQ diagnostics use a separate job registry.
