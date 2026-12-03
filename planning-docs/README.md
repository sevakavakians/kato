# KATO Planning Documentation

## Overview
This directory contains planning and design documentation for the KATO (Knowledge Abstraction for Traceable Outcomes) project. The documentation is kept minimal and focused on current development needs.

## Quick Start for Development

### Essential Files (Read First)
1. **PROJECT_OVERVIEW.md** - Core project information and current status
2. **DECISIONS.md** - Important architectural and design decisions with rationale

### Reference Files
- **FUTURE_FEATURES.md** - Aspirational features and research ideas
- **ARCHIVE_SUMMARY.md** - Summary of completed major milestones
- **completed/** - Detailed documentation of completed work

### System Status Check
```bash
# Check KATO system status
docker compose ps

# Run all tests
./run_tests.sh

# View API health
curl http://localhost:8000/health
```

## Development Workflow

### Standard Development Commands
```bash
# Start KATO services
./start.sh

# Stop services
docker compose down

# Build and restart
docker compose up -d --build

# Run all tests
./run_tests.sh

# Run specific test categories
./run_tests.sh tests/tests/unit/
./run_tests.sh tests/tests/integration/
./run_tests.sh tests/tests/api/

# View logs
docker compose logs
docker logs kato --tail 50
```

### Service URLs (After Starting)
- **KATO Service**: http://localhost:8000
- **API Documentation**: http://localhost:8000/docs

### Common Development Tasks

#### Making Changes
```bash
# 1. Make code changes
vim kato/workers/kato_processor.py

# 2. Rebuild and restart
docker compose up -d --build

# 3. Run relevant tests
./run_tests.sh tests/tests/unit/test_processor.py

# 4. Run full test suite if major changes
./run_tests.sh
```

#### Adding New Features
1. Review existing code patterns for consistency
2. Implement following established patterns
3. Add comprehensive tests
4. Update documentation if needed
5. Document decisions in **DECISIONS.md** if architectural

#### Troubleshooting
- Check service status: `docker compose ps`
- View system logs: `docker compose logs`
- Test basic functionality: `curl http://localhost:8000/health`
- Run specific failing tests: `./run_tests.sh tests/tests/unit/test_failing.py`

## Current System State

**In flight (2026-12-02)**: SPRINT_BACKLOG item 36 (prune dead prediction-matching paths and write-only search indexes) is pushed with two stacked PRs awaiting owner review: PR #37 (https://github.com/sevakavakians/kato/pull/37) `refactor/prune-prediction-matching-paths` -> `main` (head `441cda1`; dead sync matcher and unreachable MongoDB branch removed, three batch matchers unified, golden-output test, three broken benchmarks deleted) and PR #38 (https://github.com/sevakavakians/kato/pull/38) `refactor/drop-write-only-search-indexes` -> #37's branch (head `7f70be4`; write-only `IndexManager`/`FastSequenceMatcher` upkeep removed; `KATO_USE_INDEXING` removed, so config files setting `performance.use_indexing` are rejected at startup; DECISION-056). #38 is breaking and needs a MAJOR bump on release. Next: owner reviews and merges #37 first, then #38 (retarget to `main`). Separate decision 2026-12-02 (DECISION-057, supersedes DECISION-053): affinity-weighted matching is KEPT; SPRINT_BACKLOG 26 cancelled; item 37 "Make affinity-weighted metrics correct" is open (not started). Released and deployed remain 7.2.1.

**Current state (2026-12-01)**: v7.2.1 RELEASED (PATCH; PR #36, merge `ed151af`, fix `50a3e9a`; changelog `85c0410`, bump `cf5772b`, tag `v7.2.1`; image `ghcr.io/sevakavakians/kato:7.2.1`, digest `sha256:0713a6e1...2eb`, also `:7.2`/`:7`/`:latest`; https://github.com/sevakavakians/kato/releases/tag/v7.2.1) and DEPLOYED to :8000 (pin in the local `deployment/docker-compose.override.yml` 7.2.0 -> 7.2.1 via `./kato-manager.sh update`, only the kato container recreated, healthy, `GET /` reports 7.2.1). Fixes ClickHouse "concurrent queries within the same session" 500s under parallel load (purge worker thread read through the node's shared client; SPRINT_BACKLOG 35). Verified on :8000: `tests/tests/api` under `-n 4` twice, 116 passed / 1 skipped each (5 failed before); 0 concurrency errors and 0 500s in 15 minutes of logs. Released = deployed = 7.2.1; nothing in flight. Prior state (2026-11-30, later): v7.2.0 RELEASED (MINOR; bump `9e8e3a3`, tag `v7.2.0`; image `ghcr.io/sevakavakians/kato:7.2.0`, digest `sha256:a98d7156...f3b`; https://github.com/sevakavakians/kato/releases/tag/v7.2.0). Includes the retired-pattern API fix (DECISION-054, PR #34) and the metrics middleware fix (PR #35). Released = deployed = 7.2.0 (:8000 updated 2026-11-30: pin in the local `deployment/docker-compose.override.yml` moved 7.1.0 -> 7.2.0 via `./kato-manager.sh update`, only the kato container recreated, healthy, `GET /` reports 7.2.0, `GET /pattern/PTRN|doesnotexist` 404; `test_pattern_retirement_endpoints.py` 20 passed against :8000). Not done: pip-audit; fixture-based API tests that only target :8000 (runnable now that it runs 7.2.0). No 7.3.0 cut: only planning docs changed since v7.2.0 and [Unreleased] is empty. Earlier same day: Retired-pattern API fixes (DECISION-054) merged (commit `dca6c75`, PR #34, main `9d49392`; branch deleted), no release cut yet (requested learn on a retired pattern answers 409; auto-learn refuses quietly; `GET /pattern/{id}` 404 for unknown IDs). Prior state (2026-11-18): Ranking benchmark results merged (PR #30, main 337437f, no release). Released = deployed = 7.1.0 (MINOR; tag `v7.1.0`, release commit `fe8e470`). The `deployment/` stack on :8000 runs `ghcr.io/sevakavakians/kato:7.1.0`, healthy, on a store wiped fresh before the gate (user-approved, no backup), so no recount was needed. 7.1.0 adds `ends_here` and makes `future_potentials` share the weight of every candidate (DECISION-052).

**Version**: **7.2.1** — released and deployed 2026-12-01 (PATCH; release commit `cf5772b`, tag `v7.2.1`). Previous release: **7.2.0** — released and deployed 2026-11-30 (MINOR; release commit `9e8e3a3`, tag `v7.2.0`). Previous release: **7.1.0** — released and deployed 2026-11-16 (MINOR; release commit `fe8e470`, tag `v7.1.0`; images `ghcr.io/sevakavakians/kato:7.1.0`/`:7.1`/`:7`/`:latest`, digest `sha256:ced1f185...b0f5`; https://github.com/sevakavakians/kato/releases/tag/v7.1.0). Previous release: **7.0.0** — released 2026-11-16 (MAJOR; release commit `987374c`, tag `v7.0.0`; images `ghcr.io/sevakavakians/kato:7.0.0`/`:7.0`/`:7`/`:latest`, digest `sha256:dcac20b6...5e32b`; https://github.com/sevakavakians/kato/releases/tag/v7.0.0). Prediction metrics rebuilt (DECISION-051, PR #22): `good_odds`, trained `potential`, proper Bayesian fields, next-event `future_potentials` with `chance_posterior`; `pattern_probability` and `weighted_strength` removed; existing nodes need a one-time recount (not applicable to the fresh store). DEPLOYED 2026-11-16 ~16:05 EST to the `deployment/` stack on :8000 (fresh store). Previous release: **6.4.3** — released 2026-11-10 (PATCH; release commit `a24cc8e`, tag `v6.4.3`; images `ghcr.io/sevakavakians/kato:6.4.3`/`:6.4`/`:6`/`:latest`; https://github.com/sevakavakians/kato/releases/tag/v6.4.3). Session accumulator fixes (manual learn, auto-learn, clear_stm_between reset emotives/metadata; `keep_tail` removed), `SessionState.discard_stm`, certifi security floor. Deployed 2026-11-11: the `deployment/` stack on :8000 runs `ghcr.io/sevakavakians/kato:6.4.3` (root-compose stack down). Previous release: **6.4.2** — released 2026-10-16 (PATCH; release commit `d842c6f`, tag `v6.4.2`; image `ghcr.io/sevakavakians/kato:6.4.2`; https://github.com/sevakavakians/kato/releases/tag/v6.4.2). `future_potentials` returned per request (DECISION-050, PR #18): closes cross-session exposure for empty-STM predictions, deterministic tie order, `predictions.md` corrected. Previous release: **6.4.1** — released 2026-10-13 (PATCH; release commit `02614ea`, tag `v6.4.1`; image `ghcr.io/sevakavakians/kato:6.4.1`; https://github.com/sevakavakians/kato/releases/tag/v6.4.1). Session prediction settings plumbing fix (DECISION-049, PR #17): session `rank_sort_algo` honored, observe-path predictions use session settings, cross-session settings race removed, per-session searcher cache. Previous release: **6.4.0** — released 2026-10-12 (MINOR; release commit `dbd47bd`, tag `v6.4.0`; images `ghcr.io/sevakavakians/kato:6.4.0`/`:6.4`/`:6`/`:latest`; https://github.com/sevakavakians/kato/releases/tag/v6.4.0). Single-symbol queries now match the symbol anywhere in a pattern (issue #15, DECISION-048, PR #16); new prediction fields `event_cohesion` and `onset_alignment`. Previous release: **6.3.2** — released 2026-10-06 (PATCH; release commit `372f369`, tag `v6.3.2`; images `ghcr.io/sevakavakians/kato:6.3.2`/`:6.3`/`:6`/`:latest`; https://github.com/sevakavakians/kato/releases/tag/v6.3.2). Pattern-intrinsic metrics (`entropy`, `normalized_entropy`, `global_normalized_entropy`, `tfidf_score`) now computed identically before and after finalize-training (DECISION-047, `c6177b8`); deterministic-ML comparison docs. Previous release: **6.3.1** — released 2026-10-05 (PATCH, `./container-manager.sh patch`; release commit `31923d2`, tag `v6.3.1`; images `ghcr.io/sevakavakians/kato:6.3.1`/`:6.3`/`:6`/`:latest`; https://github.com/sevakavakians/kato/releases/tag/v6.3.1). Fixes the single-symbol prediction path, which returned a different prediction from the normal path (14 fields absent; `potential`, `snr`, `evidence` disagreed): the fast path is now candidate selection only with one shared tail (DECISION-046, `c39ffa1`); one-symbol predictions no longer carry `pattern_data`/`length`. Also removes the last GPU-doc references, corrects four wrong endpoint claims in docs, and adds the evergreen documentation policy. Previous release: **6.3.0** — released 2026-10-01 (MINOR, `./container-manager.sh minor`; release commit `5684a56`, tag `v6.3.0`; images `ghcr.io/sevakavakians/kato:6.3.0`/`:6.3`/`:6`/`:latest`; https://github.com/sevakavakians/kato/releases/tag/v6.3.0). Adds `POST /sessions/{id}/patterns/purge` (permanent deletion of retired patterns with statistics unwound; DECISION-045), plus fixes `7914db1` (Bandit B608) and `fc32c52` (`/patterns/count` no longer queries the shared ClickHouse client off the event loop). Collaborator PR #6 is closed and fully absorbed; no stale branches. Previous release: **6.2.0** — released 2026-10-01 (MINOR, `./container-manager.sh minor`; changelog `1ae3fe1`, bump `04b1bbd`, tag `v6.2.0`). Adds pattern retirement (node-scoped tombstones; `POST /sessions/{id}/patterns/retire` and `/un-retire`; hides patterns without deleting them or reclaiming storage; DECISION-042/043), session-config endpoint normalization (create and update now pair `use_token_matching`/`sort_symbols` identically; per-session `sort_symbols` is still inert; DECISION-044), and 21 files of documentation corrections. Includes the python-client 3.7.0 fix. Physical purge shipped in 6.3.0. Previous release: **6.1.0** — released 2026-09-30, version bump commit `a835433` "chore: bump version to 6.1.0", tag `v6.1.0` pushed to `origin/main`; running container `ghcr.io/sevakavakians/kato:6.1.0`. Covers the vector modes port (DECISION-040), the CI unit-job fix, the `patterns_data` async_insert visibility race fix (DECISION-041), test-pattern-accumulation fix (PR #10), and DECISION-039's fixes. `main` has since advanced to `25703d8` (python-client 3.7.0 fix — not in 6.1.0, ships in the next release). Previous release: **6.0.1** — released 2026-09-21 (PATCH, same day as 6.0.0), version bump commit `e5a4cd6`, fix commits `c687268`/`23f13e9`. Tag `v6.0.1` pushed; GitHub release [v6.0.1](https://github.com/sevakavakians/kato/releases/tag/v6.0.1); images `ghcr.io/sevakavakians/kato:6.0.1`/`:6.0`/`:6`/`:latest` (one manifest, distinct from 6.0.0's). Fixes a `filter_pipeline` validation gap (both create and update paths now return 400 naming the offending filter and listing valid ones, instead of a generic or misleading message) and applies a new standing project rule — **runtime messages must never include deprecation/removal commentary**, now enforced by test (`test_unknown_filter_is_rejected_naming_the_filter`). See DECISION-036/DECISION-037 in `DECISIONS.md` and `completed/features/2026-09-21-kato-v6.0.1-release.md`. Preceded same day by **6.0.0** — released 2026-09-21 from branch `perf/recall-safe-candidate-bound` (merged to `main` as `51f8213`; version bump `419e695`). **MAJOR bump** per `docs/maintenance/releasing.md` ("Remove configuration parameters" = MAJOR — this release removes `length_min_ratio`/`length_max_ratio`/the `'length'` filter and rejects `recall_threshold=0`, both silent breaks for callers using them); a deliberate reversal of the v5.2.0 pattern where the user chose MINOR over a MAJOR recommendation (see DECISION-035 for the contrast). Tag `v6.0.0` pushed; GitHub release [v6.0.0](https://github.com/sevakavakians/kato/releases/tag/v6.0.0) (assets `kato-deployment-v6.0.0.tar.gz` + Helm chart `kato-0.1.1.tgz`); images `ghcr.io/sevakavakians/kato:6.0.0`/`:6.0`/`:6`/`:latest`. Ships the recall-safe candidate bound (DECISION-034) — a lossless necessary-condition predicate pushed into ClickHouse that bounds the default full-corpus candidate pull without ever running KATO's scorer there; `LengthFilter` deleted as recall-unsafe; `recall_threshold=0` now rejected. See DECISION-034/DECISION-035 in `DECISIONS.md` and `completed/optimizations/2026-09-21-recall-safe-candidate-bound.md` + `completed/features/2026-09-21-kato-v6.0.0-release.md`. **This is now included and released** — superseded is the earlier "NOT yet included" note that applied only until this same day. Prior releases (all now folded into 6.0.1): **5.2.0** — 2026-09-18 (metadata-after-prune + cross-worker determinism + security hardening; DECISION-032/033); **5.1.2**/**5.1.1** — 2026-09-17 (dependency-upgrade `.dockerignore`/deprecation-warning fixes; see `project-manager/pending-updates.md`'s documentation-gap note for what wasn't captured at the time); **5.0.2** — 2026-09-10 via `./container-manager.sh patch` (observe-path deadlock fix + Phase 1.6 lock-free refactor; DECISION-027); **5.0.1** — 2026-09-10 (DECISION-023); **5.0.0** — 2026-09-09, major bump for the breaking `anomalies`→`fuzzy_matches` split (DECISION-019/DECISION-022).
**Next up**: ship to staging with `KATO_RECALL_BOUND_AUDIT=true` for 24h before trusting the recall-safe bound on real corpus shapes no synthetic test anticipated, then turn audit off (top priority, promoted from DECISION-034's open items). See `project-manager/pending-updates.md` and `SPRINT_BACKLOG.md`.
**Status**: Stable and production-ready (maintenance mode). The deployed image (v6.3.2, which now includes the entropy-metrics parity fix `c6177b8`) contains everything through and including the recall-safe candidate bound, the `filter_pipeline` validation/messaging fixes, and the 2026-09-30 batch. The user-raised single-event-vs-multi-event pattern grouping concern was investigated and closed as **NOT A BUG** (verified live — see DECISION-039); its test, docstring, doc and cosmetic API-message fixes were committed (`14ea5a8`) and shipped in 6.1.0. Five other items remain open pending a human decision (dependency upgrade, `REDIS_PASSWORD`, dashboard hardening, single-symbol fast-path semantics, `sort_symbols` bug); see `project-manager/pending-updates.md`.
**Architecture**: FastAPI with direct processor embedding (ClickHouse + Redis hybrid)
**Test Coverage**: **1099 passed / 3 skipped / 1 xfailed / 0 failed** (545.88 s) -- 2026-11-16, `main` at `8422680` (PR #23) built `--no-cache` and run via `KATO_WORKERS=4 ./run_tests.sh --no-start --no-stop` on a clean store. Previous: **1092 passed / 3 skipped / 1 xfailed / 0 failed** (11m29s) -- 2026-11-16, `main` at `dff5169` (PR #22) built `--no-cache` and run via `KATO_WORKERS=4 ./run_tests.sh --no-start --no-stop`; skips and xfail identical to the 6.4.3 gate. Earlier: **918 passed / 3 skipped / 1 xfailed / 0 failed** (9m42s) — 2026-11-10, local `main` at `3516685` (merge of `fix/clear-stm-between-accumulators`; released as v6.4.3 with identical code apart from changelog/version files) built as `kato:latest` and run via `./run_tests.sh --no-start --no-stop` with KATO_WORKERS=4; the xfail is the documented one-writer-per-session limitation. Previous run: 908 passed / 3 skipped / 1 xfailed / 0 failed (11m15s) at `2aa6c2e`. Earlier: **868 passed / 1 skipped / 2 unrelated failures** — pre-merge run 2026-10-12 for **v6.4.0** against source (`test_concurrent_session_modifications` fails identically on `main`; `test_metrics_collection_after_requests` flaky). Earlier: **856 passed / 1 failed / 3 skipped / 1 xfailed** — v6.3.2 gate, run 2026-10-05 against an image rebuilt from HEAD; the single failure was `test_multimodal_pattern_persistence`, an intermittent RemoteDisconnected (passed 3/3 on rerun, its file 10/10); ruff clean. Earlier baseline: **855 passed / 3 skipped / 1 xfailed / 0 failed** — verified 2026-10-05 pre-release for **v6.3.1** against an image rebuilt from HEAD; ruff and bandit clean; 52 further tests (21 single-symbol parity + 17 purge + 14 retirement) pass against the published image. Earlier baseline: 625 passed / 3 skipped / 1 xfailed / 0 failed verified 2026-09-18 for **v5.2.0**; ruff, bandit, and pip-audit all clean. Fresh-pull image verification of the published artifact confirmed `attach_pattern_metadata` present, metadata chunk size 500, 35 OpenAPI paths, error handlers live, and 0 `.pyc` files shipped (the 5.1.1 image-hygiene regression stays fixed). See DECISION-032/DECISION-033 and `completed/features/2026-09-18-kato-v5.2.0-release.md`. The documented DECISION-024 same-session concurrent-write limitation remains the single xfail (expected, not a regression). See `planning-docs/SPRINT_BACKLOG.md`
**Performance**: ~10ms average response time; observe/learn/get_predictions now run with **no locks in the request path** (the DECISION-025 `asyncio.Lock` stopgap was removed by the Phase 1.6 refactor, DECISION-026) — perf/integrity test measured 1.83× speedup at 4 workers vs. 1 with full pattern-count/frequency/store-parity integrity holding; ClickHouse pattern writes batched server-side via ClickHouse's own `async_insert` queue (coalesces across all uvicorn workers) — client-side write buffering is deliberately disabled (`DEFAULT_BATCH_SIZE=1`; commit `f809a84` fixed a per-worker orphaned-row bug this way, and `settings.performance.batch_size` was deleted rather than wired for the same reason, see DECISION-017); Redis round-trips batched where read/write shape allows; symbol table cached; MinHash optional xxhash acceleration (not yet in the running container — `xxhash` was missing from `requirements.lock` until 2026-09-08's fix; takes effect on the next `docker compose build --no-cache kato`, silently falls back to SHA-1 until then); prediction pipeline vectorized with top-K pruning and executor parallelism
**Code Quality**: 96% technical debt reduction achieved (6,315 → 67 ruff issues); configuration surface further cleaned 2026-09-09 (29 files, +666/-1950 — dead settings fields, 4 zero-importer modules, and the entire `APIConfig` class removed)
**Last Major Update**: KATO v5.0.2 released (2026-09-10, DECISION-027) — closes the release gap left open when the Multi-Worker Uvicorn + Concurrent Training Safety initiative completed on `main` without a matching published image; every image tagged before v5.0.2 still carried the observe-path deadlock. See "Version" above for full release contents; a post-release topology-test fragility (shared-Redis global-counter churn, not a product bug) was found and fixed same-day (`61e16cd`), logged as a testing pattern in `project-manager/patterns.md`. Preceded same-day by the initiative's closure itself: an observe-path deadlock discovered while verifying the initiative's throughput/integrity test (any two overlapping observe requests for the same `node_id` permanently hung a uvicorn worker) was fixed in two steps: an `asyncio.Lock` stopgap (DECISION-025, `9de98c3`), then Phase 1.6 (DECISION-026, `b155cb5`) removed the shared per-processor request state that lock was protecting — session STM/emotives/metadata are now threaded explicitly through `observation_processor`/`pattern_operations`/`pattern_processor` per request instead of being staged into shared instance state, so the observe/learn/predict path now runs with no lock at all. This completes the `CLAUDE.md`-flagged "TODO (Phase 1.6/1.7)" stateless-processor follow-up. Verified: worker-topology suite 18/18 (new same-processor interleaving test across `KATO_WORKERS` in {1, 2, 4}); perf/integrity test 1.83× speedup at 4 workers with full integrity; full suite 482 passed / 4 skipped / 1 xfailed / 0 failed. See DECISION-024, DECISION-025, DECISION-026, and `planning-docs/completed/features/2026-09-10-phase-1.6-lock-free-refactor.md`. **Not yet released** — see "Release gap" note above. Preceded same-day (earlier) by cross-worker WebSocket delivery fixed via Redis pub/sub — `kato/websocket/event_broadcaster.py`'s `broadcast_event` now publishes to a `kato:ws_events` channel (override: `KATO_WS_EVENTS_CHANNEL`) that every uvicorn worker subscribes to at startup, delivering to each worker's own local connections for exactly-once delivery per client; falls back to local-only delivery with no locks if Redis is unavailable. Committed as `ba3d194`. Closes the open follow-up from the same-day worker-topology test work (DECISION-020): `tests/tests/integration/test_worker_topology.py` now passes 15/15 across `KATO_WORKERS` in {1, 2, 4} (was 6 deterministic failures at {2, 4}); new `tests/tests/unit/test_event_broadcaster.py` (6 tests) pins the transport rules. Full suite: 475 passed / 4 skipped / 0 failed (585s), up from 453 passed / 5 failed. Design choice (Redis pub/sub over per-worker sticky routing or Redis Streams) recorded in DECISION-021 (2026-09-09); DECISION-019's version-bump question remains separately open. Preceded same-day by the worker-topology test infrastructure itself (5 flaky/failing multi-worker tests replaced with the deterministic `test_worker_topology.py`, launching throwaway `kato:latest` containers at `KATO_WORKERS` in {1, 2, 4} and forcing test clients onto ≥2 distinct worker PIDs before asserting cross-worker delivery; also recharacterized the old "session delete does not decrement active-session count" bug as a test-timing issue, not a product bug; added `worker_pid` to `/health` and websocket `state.snapshot`) — see DECISION-020. Preceded same-day by the `anomalies` prediction field split into a flat deviation list (missing, then extras, then each fuzzy match's observed token) plus a new `fuzzy_matches` field holding the `{observed, expected, similarity}` records `anomalies` used to carry — **BREAKING CHANGE** for consumers reading fuzzy detail from `anomalies` (see DECISION-019); bundled with a multiset (`collections.Counter`) fix for repeated-symbol under-reporting in `missing`/`extras`, and a new test file (`tests/tests/unit/test_hello_world_character_predictions.py`) locking in character-level prediction behavior. Release version bump not yet decided — flagged in `planning-docs/project-manager/pending-updates.md`; nothing committed yet. Preceded same-day by the metadata sidecar re-learn path fix — eliminated a duplicate ClickHouse SELECT (2 → 1 per re-learn), and corrected the framing of the P2 backlog item that had proposed an unachievable "batched call shape at `learnPattern`" fix (there is no batch to form — `learn()` produces exactly one Pattern per call; see DECISION-018). Structural follow-up (append-only emotives/metadata) remains open. Preceded that same-day by a full configuration audit — every `Settings` field and documented `KATO_*` env var checked for both binding and actual consumption; corrected and resolved the 2026-09-08 "dead `KATO_*` env names" P2 item; fixed `/concurrency`'s 4x capacity under-report; aliased 5 more dead env names; wired `LOG_FORMAT`/`LOG_OUTPUT`/`CONNECTION_POOL_SIZE`/`REQUEST_TIMEOUT`/`fuzzy_token_threshold`; deleted vestigial fields, the `APIConfig` class, and 4 zero-importer modules. See DECISION-017, DECISION-018, and DECISION-019 (2026-09-09)

## Directory Structure
```
planning-docs/
├── README.md              # This file
├── PROJECT_OVERVIEW.md    # Core project information
├── DECISIONS.md           # Design decisions log
├── FUTURE_FEATURES.md     # Aspirational features
├── ARCHIVE_SUMMARY.md     # Completed milestone summary
├── completed/             # Detailed completed work docs
├── sessions/              # Session logs
├── project-manager/       # Agent workspace and logs
└── archive-2024/          # Archived planning documents
```

## Documentation Philosophy

This documentation follows a "minimal and current" approach:
- **Essential information only** - No outdated or aspirational content mixed with current facts
- **Clear separation** - Historical work in archives, future ideas in dedicated files
- **Developer-focused** - Practical information for getting work done
- **Self-maintaining** - Simple structure that doesn't require constant updates

---

*Keep this documentation clean, current, and focused on what developers actually need.*