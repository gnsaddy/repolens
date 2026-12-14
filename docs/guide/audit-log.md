# Audit log

Who did what, and everything that was refused.

* **Where:** **Audit log** in the sidebar.
* **Who:** admins only. Reading the log is recorded too.

## Use it

1. Filter by **area**, **outcome**, **person** or text.
2. Page through the events. Each shows who, what, the target and, for a refusal, why.
3. **Download CSV** to keep or share a copy. Formulas are made harmless for spreadsheets.

It includes sensitive actions, refused requests and failed sign ins. Passwords and keys are never recorded.

## How long it is kept

730 days by default. The person who runs the server can change it with `REPOLENS_RETENTION_AUDIT_DAYS` (0 keeps it for ever). See [retention](../operations.md#retention-and-deleting-data).
