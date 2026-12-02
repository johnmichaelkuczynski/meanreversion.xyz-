---
name: PostgreSQL transaction-pool session state
description: Pool-compatible session settings belong inside transactions, not startup connection options.
---

Never rely on a session-level search path surviving a commit when using the
project's PostgreSQL connection pool. Use transaction-local settings inside
every transaction that needs a nondefault schema.

**Why:** An isolated fulfillment test created its tables successfully but later
connections intermittently reported missing tables. Applying the schema inside
each transaction made the real database test reliable.

**How to apply:** Keep synthetic billing events and receipts in a random private
schema, set its search path transaction-locally before queries, and remove only
that schema afterward. Do not test synthetic grants in the live application
tables or let the real payment worker consume fixture events.

Apply statement and lock timeouts with `SET LOCAL` after opening a transaction,
not through libpq connection startup `options`.

**Why:** This project's external pool rejects startup timeout options before a
connection is established, even though the same database accepts the settings
transaction-locally. Reads that worked without those options then failed with
an operational connection error.

**How to apply:** Keep a connection timeout on the client; set SQL execution
limits inside each transaction. A mocked connection test alone cannot establish
compatibility with the external pool.
