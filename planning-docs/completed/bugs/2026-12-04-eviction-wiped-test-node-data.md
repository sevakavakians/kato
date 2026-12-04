# Processor eviction wiped live `test_` node data (SPRINT_BACKLOG 42, DECISION-059)

**Completed**: 2026-12-04. **Released**: v7.2.2 (PATCH), deployed to :8000 the same day.
**PR**: #41 (merge `aef309e`, fix `a21d165`, planning `27fef5c`). CHANGELOG `284af03`, bump `932239e`, tag `v7.2.2`. CI passed: Lint and security, Unit tests.

## Symptom
Purge API tests were flaky under parallel runs (`-n 4`): a node's data vanished mid-test.

## Root cause
`ProcessorManager._evict_oldest` deleted the Qdrant collection and called `superkb.drop_database()` (ClickHouse partitions, all Redis keys) for `test_`-prefixed nodes whenever a worker LRU-evicted a processor (`max_processors=100`), wiping nodes that were still in use.

## Fix
Eviction only releases the in-memory processor, for every node. Test data is cleaned only by the suite's session-start cleanup. `drop_database` is gone from the image.

## Verification
- On :8000 running 7.2.2: `tests/tests/api` under `-n 4` three times, 116 passed / 1 skipped each.
- 20 minutes of server log: 391 evictions, 0 data wipes, 0 500s.
- Image `ghcr.io/sevakavakians/kato:7.2.2`, digest `sha256:185b72e99762fcf2f2f50505287c70419edac63da86bd272a1f981f2c225ee19` (also `7.2`, `7`, `latest`). Contains only PR #41 on top of 7.2.1; PRs #38-#40 not included.
- Release: https://github.com/sevakavakians/kato/releases/tag/v7.2.2
