# Background work survives restarts and is shared by replicas

### Added
- Background work (indexing, pull request and wiki syncs, investigations, automatic agent runs) is kept in a new `jobs` table instead of in-process thread pools. Each API process runs workers that take one job at a time, with `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL and a compare-and-set update everywhere, so several replicas can share the work and no job runs twice at once.
- New settings: `REPOLENS_JOB_WORKERS` (true; false makes a process only serve requests), `REPOLENS_JOB_POLL_SECONDS` (1) and `REPOLENS_JOB_LEASE_SECONDS` (300).

### Changed
- An investigation queued or running when the server restarts now carries on after the restart instead of being failed. Work held by a process that died is taken again once its lease runs out, when running it again is safe (indexing, syncs, investigations). Automatic agent runs that may already have written to GitHub are not run twice.
- Retries after a wait (a failed index, an unreachable GitHub) are queued jobs with a start time, not timers in memory, so a restart no longer drops them.

### Upgrade notes
- Run `alembic upgrade head` (migration 0045 adds the `jobs` table; the Docker image does this on start). SQLite development keeps working.
- Work that was queued in memory by the previous version when you upgrade is lost as before; the startup sweep marks those investigations failed so they can be run again.
