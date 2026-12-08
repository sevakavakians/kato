# Pending Updates - Human Review Required

## Purpose
Track issues and updates that require human intervention or review.

## Format
```markdown
## [Timestamp] - [Issue Type]
**Issue**: Brief description
**Impact**: How this affects development
**Suggested Action**: Recommended resolution
**Priority**: Critical/High/Medium/Low
**Status**: Open/In Review/Resolved
```

## Current Issues

## 2026-10-14 - Project venv Broken (Homebrew python@3.13 Removed) -- RESOLVED 2026-10-14
**Resolution**: With user approval, `venv/` rebuilt on Python 3.14.2 (requirements.txt + tests/requirements.txt, `pip check` clean); 17 tests pass against :8000 (6.4.1). Test node `test_verify641_1791984800` purged; `test_issue15_*` already gone. Nothing outstanding.
**Priority**: Medium (closed)
**Status**: Resolved

---

## Resolved Issues

## 2026-09-16 - Decision Needed: Commit and Merge `chore/remediation-pass-1`? — RESOLVED (see also three more Remediation Pass 1 items resolved the same day, immediately below)
**Issue (as originally filed)**: Remediation Pass 1 (7 live bug fixes, SQL-injection parameterization, CORS/store-binding hardening, performance quick-wins, ~10,100 lines of dead code removed, new CI workflow, 43 new tests) was complete and verified but sat entirely uncommitted on branch `chore/remediation-pass-1`.
**Resolution**: Committed as `df9a76a` "fix: repair dead error handling, SQL parameterization, and data-loss bugs (Remediation Pass 1)" and merged to `main` via no-ff merge `7233155`.
**Resolved**: 2026-09-16

## 2026-09-16 - Action Needed: Regenerate `requirements.lock` After `aioredis` Removal — RESOLVED
**Issue (as originally filed)**: Remediation Pass 1 dropped the unused `aioredis` dependency from `requirements.txt` but `requirements.lock` was not regenerated to match.
**Resolution**: A full `pip-compile` regeneration was attempted and rejected as out of scope (see the new "Schedule a Full Dependency Upgrade" item above for that follow-on). Instead, only the `aioredis` entry and its two `# via` back-references were removed surgically from `requirements.lock`, leaving every other pin untouched. Verified the image builds and is free of `aioredis`.
**Resolved**: 2026-09-16

## 2026-09-16 - Decision Needed: Clean Up 4,464 Orphan Redis Prediction Keys? — RESOLVED
**Issue (as originally filed)**: Remediation Pass 1 fixed `RedisWriter.write_prediction`'s unbounded leak going forward, but the 4,464 pre-existing orphan keys (TTL `-1`) it already produced were deliberately left alone pending approval.
**Resolution**: All 4,464 keys deleted with `UNLINK`, after verifying every one matched the expected `<kb_id>:prediction:obs-<hex>` shape (nothing outside the known leak pattern touched). The 549 keys written after the TTL fix were deliberately left — they carry a correct TTL and expire on their own. Redis `DBSIZE` 44057 → 39593; verified zero surviving prediction keys without a TTL afterward.
**Resolved**: 2026-09-16

## 2026-09-16 - Action Needed: Full Stack Recreate to Apply `docker-compose.yml`/`redis.conf` Binding Changes — RESOLVED
**Issue (as originally filed)**: The store-binding security fix (Redis/ClickHouse/Qdrant bound to `127.0.0.1`, `protected-mode no` removed) was written but only the `kato` service had been recreated during verification.
**Resolution**: Full stack recreated. Data integrity verified before/after: Redis `DBSIZE` 39593 unchanged, ClickHouse 8824 patterns / 19513 metadata rows / 301 distinct `kb_id`s unchanged, all 84 Qdrant collections recovered, end-to-end observe/learn/predict verified. A `redis-cli SAVE` was taken first. Loopback bindings were additionally applied to `deployment/docker-compose.yml` (the compose project the running stack actually uses) — the original fix had only touched the root `docker-compose.yml`, which alone had no effect on the live deployment. Separately, the `protected-mode no` removal itself was found invalid and reverted — see the new "Set `REDIS_PASSWORD`" item above.
**Resolved**: 2026-09-16

---

## 2026-09-10 - Release Needed: Main Has the Deadlock Fix + Phase 1.6 Refactor, But No Released Image Does — RESOLVED
**Issue (as originally filed)**: The "Multi-Worker Uvicorn + Concurrent Training Safety" initiative was COMPLETE on `main` — the observe-path deadlock stopgap (DECISION-025, `9de98c3`) and the Phase 1.6 lock-free refactor that replaced it (DECISION-026, `b155cb5`) were both committed. The released **v5.0.1** image (and every image tagged before it) still had the original deadlock bug: any two overlapping observe requests for the same `node_id` would permanently hang a uvicorn worker. The deployment stack was running an unreleased local `kato:latest` build with the fix, not a published image.
**Impact**: Anyone pulling `ghcr.io/sevakavakians/kato:5.0.1`/`:5.0`/`:5`/`:latest` got a build that deadlocks under realistic concurrent training load (several threads training on one node) — a production-severity bug in every image published at the time.
**Resolution**: The user chose a patch bump. KATO **v5.0.2** was released 2026-09-10 via `./container-manager.sh patch` (AUTO_MODE) — bump commit `b76d955`, tag `v5.0.2` pushed to origin, GitHub release published (https://github.com/sevakavakians/kato/releases/tag/v5.0.2), images `ghcr.io/sevakavakians/kato:5.0.2`/`:5.0`/`:5`/`:latest` built and verified (digest `sha256:6c46ff688321…`). Deployment stack re-pinned from the local build to the registry image. See DECISION-027 (`planning-docs/DECISIONS.md`) and `planning-docs/completed/features/2026-09-10-kato-v5.0.2-release.md`.
**Verification**: Worker-topology suite 18/18 against the deployed image; full suite 482 passed / 4 skipped / 1 xfailed / 0 failed (675.08s); store-parity tool 0 mismatched `kb_id`s. A post-release topology-test fragility (`test_session_count_converges_on_every_worker`, unrelated to the release contents — a shared-Redis global-counter racing the deployment container's own expiry sweep) was found and fixed same day (`61e16cd`); topology suite 18/18 after the fix.
**Resolved**: 2026-09-10

## 2026-09-10 - Observe Path Deadlock: Fix Approach Decision Needed (Blocks Multi-Worker Initiative Closure) — RESOLVED
**Issue (as originally filed)**: While running the new Phase C perf test (`tests/tests/performance/test_multi_worker_throughput.py`) for the "Multi-Worker Uvicorn + Concurrent Training Safety" initiative, discovered that the `observe` path deadlocks any uvicorn worker that receives two overlapping requests for the same `node_id`. `kato/workers/observation_processor.py:346` holds a blocking `multiprocessing.Lock` (created at line 53) across an `async`/`await` boundary in `kato/workers/kato_processor.py:281` (`observe`) — request A holds the lock and awaits, request B blocks the thread trying to acquire it, and A can never resume. `/health` stops responding because the event loop itself is blocked. Reproduced deterministically twice: 8 threads × one session each on one node → 1-worker container dies after exactly 9 patterns; 4-worker container's driver stalls at 28/161 patterns, after which only 2 of 4 worker pids still answer `/health`. This is exactly the initiative's target workload (several threads training on one node). Root design issue: the "BRIDGE" pattern loads session STM into shared `pattern_processor` instance state before the lock is even taken, so concurrent requests on the same processor would corrupt each other's STM at await points regardless of lock placement — this is the CLAUDE.md "TODO (Phase 1.6/1.7)" bridge follow-up. Both the active lock (introduced in `52e9284`) and a second, unused `multiprocessing.Lock` at `kato/workers/kato_processor.py:73` violate this project's no-locks rule.
**Impact**: The Multi-Worker Uvicorn + Concurrent Training Safety initiative could not be verified or closed — Phase C (throughput verification) could not pass while the exact concurrency shape it tests deadlocked the server.
**Resolution**: User decided **"Do A as a stopgap now, then B."** Option A (one `asyncio.Lock` per `KatoProcessor` around the `observe`/`learn`/`get_predictions` bridge sections; both `multiprocessing.Lock`s deleted) shipped the same day, committed as `9de98c3`. Option B (the Phase 1.6 per-request working-state refactor that removes the lock entirely) is now the active task — see DECISION-025 (`planning-docs/DECISIONS.md`) for full rationale, verification, and Phase 1.6 work items.
**Verification**: Deadlock reproduction (8 threads × one session, 20 rounds) now completes 161/161 patterns on both 1- and 4-worker topologies (previously died at 9 and stalled at 28/161); Phase C perf test passes on both topologies with `KATO_PERF=1`; full suite 479 passed / 4 skipped / 1 xfailed / 0 failed (648s).
**Resolved**: 2026-09-10

## 2026-09-09 - Release Version Bump Decision Needed (Breaking API Change, Not Yet Released) — RESOLVED
**Issue (as originally filed)**: DECISION-019 (`planning-docs/DECISIONS.md`) redefined the `anomalies` prediction field (flat deviation list) and added a new `fuzzy_matches` field, moving the `{observed, expected, similarity}` fuzzy-match detail out of `anomalies`. This is a breaking change for any API consumer currently reading fuzzy-match details from `anomalies`. At filing time, nothing from this work had been committed.
**Impact**: Per this repo's semver workflow (`CLAUDE.md` "Container Manager Workflow Protocol"), this warranted a **major** version bump, not patch/minor — the call was deliberately left to the user rather than made unilaterally by the agent doing the code work.
**Resolution**: The user decided to proceed. KATO **v5.0.0** was released the same day (2026-09-09) via `./container-manager.sh major` (AUTO_MODE) — bump commit `5c4b282`, tag `v5.0.0` pushed to origin, GitHub release published (https://github.com/sevakavakians/kato/releases/tag/v5.0.0), images `ghcr.io/sevakavakians/kato:5.0.0`/`:5.0`/`:5`/`:latest` built and verified. No deprecation/compatibility shim for `anomalies` consumers was added — the major bump itself is the compatibility signal. See DECISION-022 (`planning-docs/DECISIONS.md`) and `planning-docs/completed/features/2026-09-09-kato-v5.0.0-release.md`.
**Verification**: Pre-release full suite 475 passed / 4 skipped / 0 failed; ruff finding count in `kato/` unchanged (283, pre-existing).
**Resolved**: 2026-09-09

---

## 2026-09-09 - Cross-Worker WebSocket Broadcaster Fix: Priority Decision Needed — RESOLVED
**Issue (as originally filed)**: DECISION-020 confirmed deterministically that `kato/websocket/event_broadcaster.py`'s in-process `EventBroadcaster` cannot deliver websocket events across uvicorn workers at `KATO_WORKERS=2`/`4` (the container's default). The fix had not been started and needed a human priority decision before the next release.
**Resolution**: The fix was requested and completed the same day (2026-09-09), committed as `ba3d194`. `EventBroadcaster.broadcast_event` now publishes to a Redis pub/sub channel (`kato:ws_events`); every uvicorn worker subscribes at startup and delivers received events to its own local connections, giving exactly-once delivery per client with no locks. See DECISION-021 (`planning-docs/DECISIONS.md`) and `planning-docs/completed/features/2026-09-09-websocket-cross-worker-broadcaster-redis-pubsub.md`.
**Verification**: New `tests/tests/unit/test_event_broadcaster.py` (6 tests) plus the existing `tests/tests/integration/test_worker_topology.py`, now passing 15/15 across `KATO_WORKERS` in {1, 2, 4} (previously 6 deterministic failures at {2, 4}). Full suite: 475 passed / 4 skipped / 0 failed.
**Note**: This resolves only the websocket-delivery half of the broader "Bug: Multi-worker (KATO_WORKERS=4) breaks websocket event delivery and concurrent session modification consistency" backlog entry. The separate `test_concurrent_session_modifications` concurrent-write-loss symptom is **not** addressed by this fix and remains open — see `planning-docs/SPRINT_BACKLOG.md`.
**Resolved**: 2026-09-09

---

*Resolved issues will be moved here with resolution notes*

---

*This file is automatically maintained by the project-manager agent*

---

## 2026-10-05 - Decision Needed (Low): README "100% deterministic" wording
The new README comparison table says "100% deterministic"; `docs/research/deterministic-ml-comparison.md` documents limits (unverified Qdrant HNSW order dependence, lossy VectorObject names, future_potentials ties). Soften, or keep? Awaiting user.

**RESOLVED 2026-10-05**: The "README 100% deterministic wording" decision above is resolved. User chose to scope all four claims; done in README.md, with `docs/research/deterministic-ml-comparison.md` revised to match.

## 2026-10-13 - ACTION NEEDED: Approval to commit + open PR (session prediction settings fix)
Branch `fix/session-prediction-config`, uncommitted (DECISION-049). After merge: PATCH release 6.4.1. Also decide whether to take `future_potentials` shared state (SPRINT_BACKLOG follow-up 11) before the configurable potential formula feature; open decision there: pruning behavior when a formula uses post-pruning metrics.

## 2026-10-14 - RESOLVED (approved; implemented, uncommitted): future_potentials leak fix plan
Approved 2026-10-14 with (a) and (b) as recommended; DECISION-050 ACCEPTED. Full suite running (10:38 EDT). Remaining: user approval to commit/PR and release 6.4.2.

(Original request, historical:)
Confirmed live cross-session data exposure in GET predictions with an empty STM (39/40 on 6.4.1). Plan in SESSION_STATE.md "Current Task"; DECISION-050 PROPOSED. Needs: approval to implement (branch + PATCH 6.4.2 afterwards), and answers to (a) keep future_potentials over the scored candidate set (recommended) vs returned max_predictions, (b) include the deterministic tie-break (recommended). Consider whether the deployment should be updated promptly after release, since 6.4.1 is exposed.

## 2026-10-14 - RESOLVED 2026-10-16: commit/PR/release of future_potentials fix (approved; PR #18 merged, v6.4.2 released, :8000 updated)
Implemented and verified (898 passed, 0 failed), not committed. On approval: commit, open PR, merge, release 6.4.2 (PATCH), then update the :8000 deployment, which is still exposed to the cross-session leak on 6.4.1.

## 2026-11-16 - Release 7.0.0 (MAJOR) prerequisites
- `scripts/recount_pattern_frequencies.py` is not in the image (Dockerfile copies only `kato/`) and has not been run anywhere; the upgrade notes must say how existing nodes run it.
- The 11.5% prediction-path cost was measured on a generated 20,000-pattern node only, not on the live instance.

## 2026-12-02 - Breaking change needs MAJOR bump (SPRINT_BACKLOG 36, DECISION-056)
Removing `KATO_USE_INDEXING`/`performance.use_indexing` makes config files that set the key fail at startup. Per container-manager rules (remove configuration parameters = MAJOR), the release carrying commit `7f70be4` needs a MAJOR bump unless the user decides otherwise. (Correction 2026-12-02: SPRINT_BACKLOG 26, affinity removal, was earlier noted here as another major-release blocker; it is CANCELLED, DECISION-057, so this removal is the only reason for the MAJOR bump.)

## 2026-12-02 - Withdraw affinity deprecation notes (DECISION-057)
Affinity-weighted matching is kept. The 7.2.0 CHANGELOG deprecation entry and the PR #24 "do not use" notes in 12 documentation files must be withdrawn (repo work, outside planning-docs). Backlog item 37 (make the weighted metrics correct) is for the owner's separate session.

## 2026-12-06 - Owner decision needed: multi-platform image publishing (item 47)
- Review verification results, then say "go" before anything is pushed to ghcr.io (no push, no tag change has happened).
- On go: backfill arm64 onto tag 7.2.1 only (amd64 digest sha256:0713a6e1...2eb must stay unchanged); decide which release first carries dual-platform tags (none is cut as part of this task).

## 2026-12-06 - Item 47 verification complete: owner review, "go" and three open questions
- Results are in SPRINT_BACKLOG item 47 and DECISION-065: responses identical amd64 vs arm64 (11,370-call probe; Lesson 1 12,254 responses; exact match to published run), suites 1545 amd64 / 1539 arm64 passed.
- Needs approval: push of throwaway ghcr tag test-arm64-backfill-7.2.1 was denied by the session permission check.
- Decide: (1) test_many_concurrent_sessions (<50 ms) fails under QEMU (193 ms); run natively or exclude for arm64. (2) provenance attestation entries (unknown/unknown) in pushed indexes: keep or disable. (3) backfill 7.2.2/8.x as well as 7.2.1, or only 7.2.1.
- Note: deployment/docker-compose.yml: every image publishes arm64 except kato:latest itself, so the change closes the last gap for Apple Silicon.
- Still true: nothing pushed to ghcr.io, no tag changed (7.2.1=sha256:0713a6e1..., 7.2/7=sha256:185b72e9..., latest=sha256:f9303e37...).
- **CLOSED 2026-12-07**: owner decided to SKIP the 7.2.1 backfill; no released version gets arm64; arm64 starts with the next release built by build-and-push.sh; `scripts/add_arm64_to_release.sh` stays, unused. Item 47 committed to main; release via ./container-manager.sh on owner's word. Earlier items in this section are resolved.
- (superseded) **UPDATE 2026-12-07 (owner answers)**: throwaway tag declined; provenance off (--provenance=false); timing test accepted as is; backfilled index digest change accepted; arm64 starts with the next release, 7.2.2 and 8.0.x not backfilled. REMAINING for owner: explicit confirmation whether to backfill 7.2.1 (kato-tutorials pins it). Local-registry verification of no-provenance build running; changes uncommitted.

## 2026-12-07 - v8.1.0 released, not deployed
- **CLOSED 2026-12-07 ~12:24 EST**: owner approved; 8.1.0 deployed to :8000 (see SESSION_STATE.md). Item 47 closed.

## 2026-12-08 - Owner decisions from the code review (SPRINT_BACKLOG items 48-82)
- Locks in the request path vs CLAUDE.md "no locks" (item 60): change the code or the wording.
- Affinity "Deprecated. Do not use." notes still in 12 docs files and the 7.2.0 CHANGELOG (item 69): withdraw now?
- Redis URL leak (item 52) must be fixed before `REDIS_PASSWORD` is enabled; node_id collisions (item 53) and VectorObject naming (determinism item 3) need migrations.
- Git clean-up list and planning-doc archiving (items 81-82) await per-item approval; nothing was deleted.
