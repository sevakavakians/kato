# Purge thread read through the node's shared ClickHouse client (SPRINT_BACKLOG 35)

**Completed**: 2026-12-01. **Released**: v7.2.1 (PATCH), deployed to :8000 the same day.
**PR**: #36 (merge `ed151af`, fix `50a3e9a`). CHANGELOG `85c0410`, bump `cf5772b`, tag `v7.2.1`.

## Symptom
Under parallel load (`pytest tests/tests/api -n 4` against :8000, 7.2.0), 500s with "Attempt to execute concurrent queries within the same session" on new-node processor start-up, observe, predictions and learn.

## Root cause
`PatternProcessor._purge_one_from_redis` runs in `asyncio.to_thread` with a dedicated purge ClickHouse client. Its call to `_resolve_affinity_contribution`, for a pattern with no affinity ledger (legacy patterns and every pattern learned without emotives), read emotives through `superkb.metadata_router`, which uses the node's shared client, from the worker thread. The read also swallowed errors and returned `{}`, so a legacy pattern's affinity contribution could be silently left unreversed on purge.

## Fix
`kato/workers/pattern_processor.py`: `_resolve_affinity_contribution(name, clickhouse_writer)` reads `clickhouse_writer.get_pattern_metadata_batch([name])` through the purge's own client. Tests: `tests/tests/unit/test_purge_uses_its_own_clickhouse_client.py` (4; all fail without the fix); `test_metrics_collection_after_requests` made worker/cache-aware.

## Verification
- Before release: 4 instrumented parallel runs on :8011, 0 concurrency errors (9 before); unit 901 passed; ruff and pip-audit clean.
- On :8000 running 7.2.1: `tests/tests/api` under `-n 4` twice, 116 passed / 1 skipped each (5 failed before); 15 minutes of server log: 0 "concurrent queries" errors, 0 500s.
- Image `ghcr.io/sevakavakians/kato:7.2.1`, digest `sha256:0713a6e1b7cc14f1904196a976344d2e5d97539b16c7af9d7e88a08cc1e072eb`.

## Known remaining (test timing only)
`test_pattern_purge_endpoints` can see `partial` under `-n 4` (serial ClickHouse mutations).
