# SESSION_STATE.md - Current Development State
*Last Updated: 2026-12-08 (bug-fix programme approved; starting Wave 0). Prior: 2026-12-08 (planning-docs only: code review findings filed as SPRINT_BACKLOG items 48-82, stale entries closed; no code changed, nothing committed). Prior: 2026-12-07 ~12:24 EST (v8.1.0 DEPLOYED to :8000, owner-approved; released = deployed = 8.1.0; nothing pending). Prior: 2026-12-07 (v8.1.0 RELEASED (MINOR) 2026-12-07, NOT deployed (:8000 still runs 8.0.4); first multi-platform release; item 47 / DECISION-065 released). Prior: 2026-12-07 (item 47 committed to main; 7.2.1 backfill skipped; nothing pushed). Prior: 2026-12-06 (multi-platform image publishing (amd64 + arm64) implemented and verified locally, AWAITING OWNER REVIEW AND GO, uncommitted working tree on main; SPRINT_BACKLOG 47, DECISION-065; nothing pushed to ghcr.io, no tag changed, no release). Prior: 2026-12-06 (v8.0.4 DEPLOYED to :8000; released = deployed = 8.0.4; next items 37, 40, 41). Prior: 2026-12-05 (v8.0.4 RELEASED with items 38 and 46, NOT deployed; :8000 runs 8.0.3). Prior: 2026-12-05 (item 46 DONE on branch fix/causal-belief-off-event-loop, UNCOMMITTED, not released; DECISION-064; items 38 and 46 ship together as the next patch release). Prior: 2026-12-04 (item 38 FIXED on branch fix/causal-belief-off-event-loop, from main 26f1dc3, UNCOMMITTED, not released; DECISION-063; item 46 added OPEN P2). Prior: 2026-12-04 (v8.0.3 DEPLOYED to :8000, owner-approved; released = deployed = 8.0.3; items 37, 38, 40, 41 stay OPEN). Prior: 2026-12-04 (v8.0.3 PATCH RELEASED with PR #45 (item 45, DECISION-062), NOT deployed: :8000 still runs 8.0.2). Prior: 2026-12-04 (item 45 DONE on branch fix/vector-cache-cross-worker, UNCOMMITTED, not released: the vector search result cache never stored anything, so it was removed; DECISION-062). Prior: 2026-12-04 (v8.0.2 DEPLOYED to :8000, owner-approved; released = deployed = 8.0.2; item 45 stays OPEN). Prior: 2026-12-04 (v8.0.2 PATCH RELEASED with PR #44 (items 43-44, DECISION-060/061), NOT deployed: :8000 still runs 8.0.0; item 45 OPEN). Prior: 2026-12-04 (vector clear-all/purge (item 43, DECISION-060) and Redis vector staging (item 44, DECISION-061) COMMITTED as 2aa0624 on fix/vectors-clear-purge-staging, not pushed/merged/released; item 45 OPEN P2; renumbered from stale-branch 36-38/055-056). Prior: 2026-12-04 (docs fix PR #43 MERGED as 453154c, doc only; DECISION-058 verified intact on main; released 8.0.1, deployed 8.0.0 unchanged). Prior: 2026-12-04 (v8.0.1 PATCH RELEASED with item 39, NOT deployed: :8000 still runs 8.0.0). Prior: 2026-12-04 (item 39 DONE, PR #42 MERGED as 165e354, unreleased; PATCH 8.0.1 needed to deploy). Prior: 2026-12-04 (v8.0.0 DEPLOYED to :8000, owner-approved; released = deployed = 8.0.0; item 36 and DECISION-058 released and deployed). Prior: 2026-12-04 (v8.0.0 RELEASED, MAJOR: tag v8.0.0, images 8.0.0/8.0/8/latest, GitHub release and Helm chart published; was NOT yet deployed, :8000 then 7.2.2; item 36 and DECISION-058 released in 8.0.0). Prior: 2026-12-04 (PR #39 MERGED into main as merge commit eafcbf5, unreleased; items 40-41 open, 41 unblocked; next release MAJOR). Prior: 2026-12-04 (PR #38 MERGED into main as 777ae7c, unreleased, MAJOR bump on release; PR #39 merges cleanly with main, no rebase needed, awaiting owner). Prior: 2026-12-04 (PRs #37/#38/#39 rebased onto main after v7.2.2 and force-pushed with owner approval; #37 MERGED as 8f1bd77, unreleased; #38 and #39 mergeable, awaiting owner). Prior: 2026-12-03 (DECISION-058 recorded: token similarity from the alignment, PR #39 open, not merged; backlog 40-41 added). Prior: 2026-12-03 (PR #37 review follow-ups, head b871873, PR #38 needs rebase; SPRINT_BACKLOG 38-39 added). Prior: 2026-12-02 (PRs #37 and #38 open for item 36; affinity-weighted matching KEPT (DECISION-057), item 26 cancelled, item 37 added. Prior: KATO_USE_INDEXING now REMOVED, not deprecated (DECISION-056); Phase 4 and removal are one commit 7f70be4; release would be MAJOR. Prior: SPRINT_BACKLOG 36 COMPLETE PENDING REVIEW: Phases 0-3 and 5 on local branch refactor/prune-prediction-matching-paths, Phase 4 and benchmark clean-up on stacked local branch refactor/drop-write-only-search-indexes; nothing pushed, no PRs. Prior: 2026-12-02 (SPRINT_BACKLOG 36 Phases 0-3 and 5 DONE, Phase 4 deferred. Prior: 2026-12-01 (v7.2.1 RELEASED and DEPLOYED to :8000: purge-thread shared-client fix (PR #36, SPRINT_BACKLOG 35); released = deployed = 7.2.1. Prior: purge-thread bug fixed, uncommitted. Prior: 2026-11-30 (v7.2.0 RELEASED: 9e8e3a3, tag v7.2.0, image 7.2.0; items 33 and 34 released; :8000 redeployed to 7.2.0. Prior: Retired-pattern API fixes MERGED: commit dca6c75, PR #34, main 9d49392, branch deleted; DECISION-054; no release cut; see "Current Task". Prior: 2026-11-18 (Ranking benchmark guide results MERGED, PR #30, main 337437f; conclusions and follow-ups 27-31 recorded; no release. Prior: 2026-11-17 (Ranking benchmark guide suite run on the deployed instance, results on branch bench/ranking-guide-results (851f802), not merged. Prior: 2026-11-17 (DECISION-053 recorded: affinity-weighted matching to be removed before the next major release, backlog item 26 is a major-release blocker; docs deprecated in PR #24, no code changed; item 15 closed. Prior: 2026-11-16 (v7.1.0 RELEASED (MINOR, fe8e470, tag v7.1.0) and DEPLOYED to :8000 on a store wiped before the gate (user-approved, no backup); released = deployed = 7.1.0; gate 1099 passed / 3 skipped / 1 xfailed / 0 failed. Prior: ~16:05 EST (v7.0.0 DEPLOYED to :8000 on a freshly wiped store, user-approved; released = deployed = 7.0.0; recount not needed. Prior: v7.0.0 RELEASED (MAJOR, 987374c, tag v7.0.0); released = 7.0.0, deployed = 6.4.3, recount not run. Prior: PR #22 prediction-metrics rebuild merged to main as dff5169, gated, recorded; release 7.0.0 (MAJOR) is next, not done. Prior: 2026-11-12 (kato-manager.sh override-file bug FIXED in the working tree, in CHANGELOG Unreleased, not released; nothing else open. Prior: 2026-11-11 ~17:50 local (v6.4.3 DEPLOYED to the deployment/ stack on :8000, user-approved; deployed = released = 6.4.3. Prior: 2026-11-10 ~22:04 UTC (v6.4.3 RELEASED (PATCH): commits 70e830b, a24cc8e, tag v6.4.3, origin/main = a24cc8e; image ghcr.io/sevakavakians/kato:6.4.3; NOT deployed. Prior: 2026-11-10 ~21:52 UTC (Branch fix/clear-stm-between-accumulators merged to main as 3516685; full suite PASSED on that build: 918 passed / 3 skipped / 1 xfailed / 0 failed, 9m42s; pushed as part of the 6.4.3 release. Prior: 2026-11-10 (Full suite PASSED against a containerized build of local main 2aa6c2e: 908 passed / 3 skipped / 1 xfailed / 0 failed, 11m15s; see "Current Task". Prior: 2026-10-16 (v6.4.2 RELEASED (PATCH) and DEPLOYED to :8000: PR #18 merged (e38bcf1), changelog 5396be6, version bump d842c6f, tag v6.4.2; DECISION-050 released; live leak test 0/40. Prior: 2026-10-14 (future_potentials per-request fix IMPLEMENTED and VERIFIED, NOT COMMITTED; full suite 898 passed, DECISION-050 accepted. Prior: plan recorded, PLANNED, DECISION-050 proposed. Prior: environment blocker CLOSED: venv rebuilt on Python 3.14.2, 17 tests pass; test-node purge done. Earlier same day: deployment stack UPDATED to 6.4.1 with user approval and verified live on :8000. Prior 2026-10-13: v6.4.1 RELEASED (PATCH): session prediction settings plumbing fix merged (PR #17, 32897c3), changelog 378f920, version bump 02614ea, tag v6.4.1; DECISION-049 released. Prior same day: Session prediction settings plumbing fix IMPLEMENTED and VERIFIED (DECISION-049). Prior: 2026-10-12 (v6.4.0 RELEASED (MINOR): issue #15 fix merged (PR #16, 5252143), changelog eee775a, version bump dbd47bd, tag v6.4.0; DECISION-048 released. Prior same day: Issue #15 fix IMPLEMENTED and VERIFIED, NOT COMMITTED, awaiting user approval to commit + open PR (DECISION-048). Earlier same day: planned and started. Prior: 2026-10-06 (v6.3.2 RELEASED (PATCH): entropy-metrics parity fix (c6177b8, DECISION-047) plus deterministic-ML docs (c2a2b48). Prior 2026-10-05: entropy-metrics fallback/finalize parity bug fixed, then uncommitted, in Unreleased; hamiltonian review claim verified false (renamed in 1bbb3ed). Prior: v6.3.1 RELEASED (PATCH): single-symbol prediction path parity fix (DECISION-046), GPU-doc reference cleanup, endpoint-claim corrections; three stashes dropped 2026-10-02. Prior: 2026-10-01 (v6.3.0 RELEASED; PR #6 closed and branch deleted; kato_ops.py:99 P2 fixed (fc32c52). Prior: Pattern purge merged to `main` as 916f4c0 (DECISION-045); retirement lifecycle complete, unreleased, PR #6 still open; new P2 kato_ops.py:99 shared-client concurrency item. Prior: Three items merged to `main` and released as v6.2.0: pattern retirement re-cut from collaborator PR #6 (PR #14, DECISION-042/043), session-config endpoint normalization (PR #13), documentation corrections (PR #12); DECISION-044. PR #6 stays open for physical purge. See "Current Task". Prior 2026-09-30: Correction of a correction: the python-client 3.7.0 work was NOT lost — it is committed as `289820a` and merged to `main` as `25703d8`, pushed; it had only been invisible because the branch was unmerged. Task is COMPLETE and live-verified. Prior: Four items landed on `main`: vector modes ported from a collaborator's branch (DECISION-040, PR #7), CI unit job fixed to start a KATO service (PR #8), patterns_data async_insert visibility race fixed (DECISION-041, PR #9), test pattern accumulation fixed (PR #10, branch `fix/test-pattern-accumulation`, NOT YET MERGED, CI pending). See "Current Task" below. Prior: Python client 3.7.0 session-config-lost-on-recreation bug fixed, offline-verified, UNCOMMITTED. Prior: 2026-09-22 (Single-event-vs-multi-event pattern grouping investigation — reported bug NOT reproduced, verified live against the running service; coverage gap and doc/docstring/API-message defects fixed instead. COMPLETE, UNCOMMITTED. See "Previous Task" below.)))*

## Current Task
**2026-12-08: Bug-fix programme approved 2026-12-08; starting Wave 0 (isolated live-test stack, safe run_tests.sh, B19 pinning, prerequisites).** Plan: SPRINT_BACKLOG "Bug-fix programme (2026-12-08, approved; not started)", DECISION-066. Nothing started or committed yet.

**2026-12-08: read-only review of main 779a81c filed in SPRINT_BACKLOG "Code review findings (2026-12-08; none started)", items 48-82; stale backlog entries closed in place; README "Current System State" rewritten. P1 items: 48 (`run_tests.sh` FLUSHALL hits the deployment Redis; always use `--no-start --no-stop`), 49-53. Next immediate action: owner picks which P1 item to start; commit of the planning-docs edits is the owner's call.**

**2026-12-07 ~12:24 EST: v8.1.0 DEPLOYED to :8000, owner-approved. Released = deployed = 8.1.0.**
- **Change**: pin in `deployment/docker-compose.override.yml` (local, gitignored) 8.0.4 -> 8.1.0. Only the kato container was recreated (`docker compose up -d --no-deps kato`); redis, clickhouse, qdrant and dashboard untouched.
- **Incident**: the first recreate started the arm64 image under QEMU emulation, because an earlier verification `docker run --platform linux/arm64` had repointed the local 8.1.0 tag at the arm64 image. Fixed within minutes: `docker pull --platform linux/amd64 ghcr.io/sevakavakians/kato:8.1.0` then force-recreate. Lesson: after any `--platform` verification run, re-pull the host platform before recreating from the same tag.
- **Verified**: `uname -m` x86_64; image id sha256:d88604ee... (local id); `/` reports version 8.1.0; `/health` healthy; 682 active sessions; compose config_files include the override.
- **Next immediate action**: none pending. Items 37, 40, 41 remain OPEN.

**2026-12-07: v8.1.0 RELEASED (MINOR; milestone). (At that point NOT deployed; superseded by the deployment entry above.) Multi-platform (linux/amd64 + linux/arm64) image publishing (SPRINT_BACKLOG 47, DECISION-065) is COMPLETE and RELEASED. Released = 8.1.0; deployed = 8.0.4 (NOT deployed).**
- **Release**: `./container-manager.sh minor "Publish the image for linux/arm64 as well as linux/amd64"` (657 s total, started 11:32 EST). Commits `e1a8313` (build change), `572df65` (CHANGELOG promoted to [8.1.0] - 2026-12-07), `e6e2b8d` (chore: bump version to 8.1.0). Tag `v8.1.0` pushed; main in sync with origin. GitHub release https://github.com/sevakavakians/kato/releases/tag/v8.1.0 with deployment bundle. No `kato/` code changes vs 8.0.4; build/publishing change only.
- **Images (first multi-platform release)**: `ghcr.io/sevakavakians/kato:8.1.0` index `sha256:226a5abe70ea8ed38bea671a59598d3672f51727a1a43df26ea7ef315e9f4351`; linux/amd64 `sha256:aaf43c9373f8ec020075af9098d8aefc33fd078ccb1c19d83ea1445a264cf772`, linux/arm64 `sha256:7ab559240a240d8030ae7aa968bc8affdb01c0fbb995efd55274510e75aa812d`; no attestation entries. Tags 8.1, 8, latest point at the same index. Unchanged: 8.0 and 8.0.4 = `sha256:f9303e37...`, 7.2.1 = `sha256:0713a6e1...`. Older releases stay amd64-only (backfill skipped).
- **Verified by pulling**: amd64 runs x86_64, Python 3.10.22, kato 8.1.0; arm64 runs aarch64, Python 3.10.22, kato 8.1.0.
- **Not deployed**: the deployment stack on :8000 still runs 8.0.4; moving it needs the owner's approval.
- **Prior state of item 47 (historical)**: IMPLEMENTED, VERIFIED and COMMITTED to main 2026-12-07 before release.
- **Request**: tutorial learners on Apple Silicon need a native image; nothing may change for amd64 users. NO push to ghcr.io, NO change to any existing tag until the owner reviews results and says go. No release is cut as part of this.
- **Changes in tree**: `build-and-push.sh` (buildx multi-platform via builder `kato-multiarch`, base digest pinned and labelled, per-tag platform verification, `--no-push`, `--check`), `container-manager.sh` (same; `--check` before the version bump), new `scripts/add_arm64_to_release.sh` (7.2.1 arm64 backfill, refuses on any mismatch with the amd64 image, keeps amd64 digest `sha256:0713a6e1...2eb`), docs `docs/maintenance/releasing.md`, `docs/operations/container-deployment.md`, `docs/operations/helm-air-gapped.md`.
- **Facts that differ from the request's premises**: HEAD is 8.0.4, 62 commits past v7.2.1 (not 9); tags 7.2 and 7 now point at 7.2.2, latest/8/8.0/8.0.4 at 8.0.4, so only tag 7.2.1 gets the backfill. Build machine is Intel x86_64 (OrbStack), arm64 under QEMU: cold build 134 s amd64, 634 s arm64. 46 locked packages all install from wheels on both platforms; pip freeze identical; Python 3.10.22 both at HEAD. Published 7.2.1 has Python 3.10.21 (plain `docker build` used a stale cached base), hence the base-digest pin.
- **Verification results (2026-12-06, Intel Mac, arm64 under QEMU)**: Build cold 134 s amd64, 634 s arm64 (HEAD 8.0.4); v7.2.1 arm64 702 s; all 46 lock packages from wheels on both; pip freeze --all identical; Python 3.10.22 both at HEAD; v7.2.1 arm64 on the pinned base = Python 3.10.21, freeze and kato/ files identical to published amd64 7.2.1. Exact response diff at HEAD: probe of 11,370 calls (180,028 prediction objects, 587 pattern names; tokens, chars, 21 ranking configs, rolling STM, vectors, observe-sequence): amd64 vs arm64 identical except random unique_id, created_at/expires_at and one time_ms, the same keys and counts that differ between two amd64 runs (607 s amd64, 7,928 s arm64). Lesson 1 (kato-tutorials) on 7.2.1: control on published amd64 and run on arm64 both print "This matches the published run of this lesson exactly." (fingerprint f577d388..., 11,930 calls); all 12,254 recorded responses identical amd64 vs arm64 except clocks, random ids and node-name timestamp (1,088 s amd64, 4,845 s arm64). Suites (pytest inside each image's own container, stores native): amd64 1545 passed, 1 skipped (ws test hits /ws, 403 also on the release), 1 xfailed (DECISION-024). arm64 1539 passed, same skip/xfail, plus test_many_concurrent_sessions FAILED on its wall-clock assertion (193 ms avg session creation under emulation vs <50 ms limit); 5 ranking-benchmark tests hit the harness's own 600 s cap, then all 5 passed on rerun without it (including the bit-for-bit test). test_worker_topology.py from host against containers of each image: 18/18 both. build-and-push.sh push path verified against a local registry (all 4 tags carry both platforms; labels include the base digest); --no-push verified (amd64 only, loaded). deployment/docker-compose.yml: every image publishes arm64 except ghcr.io/sevakavakians/kato:latest itself. BLOCKED: pushing the throwaway ghcr test tag test-arm64-backfill-7.2.1 was denied by the session permission check; needs owner approval. OPEN: the 50 ms timing test cannot pass under emulation; provenance attestation entries (unknown/unknown) appear in pushed indexes; whether to backfill 7.2.2/8.x too. Tags unchanged: 7.2.1=sha256:0713a6e1..., 7.2/7=sha256:185b72e9..., latest=sha256:f9303e37....
- **Owner answers 2026-12-07**: no throwaway ghcr tag; provenance off (`--provenance=false`); arm64 starts with the next release (7.2.2 and 8.0.x not backfilled; older releases stay amd64-only; backfill script kept); backfilled index digest change accepted; emulated timing-test result accepted. FINAL: the 7.2.1 backfill is SKIPPED (no released version gets arm64; `scripts/add_arm64_to_release.sh` stays, unused). Committed; nothing pushed.
- **Next immediate action**: none pending (8.1.0 deployed to :8000, see top entry). Items 37, 40, 41 remain OPEN.

## Previous Task (v8.0.4 deployed)
**2026-12-06: v8.0.4 DEPLOYED to :8000. Released = deployed = 8.0.4.**
- **Deploy**: the pin in the gitignored deployment/docker-compose.override.yml moved from ghcr.io/sevakavakians/kato:8.0.3 to 8.0.4, then `./kato-manager.sh update` ran. It recreated only the kato container.
- **Verified**: the container runs ghcr.io/sevakavakians/kato:8.0.4 with the override applied; `/` reports version 8.0.4; /health is healthy.
- **Smoke test on a throwaway node (cleared afterwards)**: 2 patterns learned; a 2-symbol prediction and a 1-symbol prediction each returned 2 predictions; no concurrent-query errors or tracebacks in the logs.
- SPRINT_BACKLOG items 38 and 46 and DECISION-063/064: released in 8.0.4 (PR #46, merge `350daee`, fix `7042ab8`; tag `v8.0.4`; https://github.com/sevakavakians/kato/releases/tag/v8.0.4) and now deployed. Items 37, 40, 41 stay OPEN.
- **Next immediate action**: work items 37 (make affinity-weighted metrics correct), 40, 41.

## Previous Task (v8.0.4 release, pre-deploy)
**2026-12-05: v8.0.4 RELEASED (PATCH) with items 38 and 46; at that time :8000 still ran 8.0.3 (now deployed, see above).**
- **Release**: PR #46 merged as `350daee` after CI passed; `71c28bf` changelog, `22be6c7` bump; tag `v8.0.4`; image `ghcr.io/sevakavakians/kato:8.0.4` pushed.
- **Contents**: item 38 (DECISION-063) and item 46 (DECISION-064): predictions run off the event loop, and the ClickHouse client has no session.

## Previous Task (item 46, same branch, pre-release)
**2026-12-05: item 46 DONE on branch fix/causal-belief-off-event-loop (same branch as item 38), UNCOMMITTED, not released, not deployed. DECISION-064.**
- `build_clickhouse_client` now passes `autogenerate_session_id=False`: the shared ClickHouse client has no session and accepts concurrent queries from several threads (KATO keeps no ClickHouse session state). `predictPattern` runs only `ensure_visible` on the loop; the rest runs in sync `_predict_pattern` on a thread. New sync `PatternSearcher.causalBelief`; `run_in_thread` waits for the thread when the caller is cancelled. Supersedes the scope limit of DECISION-063.
- **Verified**: ruff clean; unit 1282 passed; API+integration on a 4-worker branch container 280 passed, 1 skipped, 1 xfailed (expected with KATO_WORKERS=4), 1 failed (test_worker_topology[workers=2], runs two-week-old kato:latest not the branch, passed 3/3 on rerun: unrelated flake). Load test (1,250 patterns): /health p90 237-243 -> 29-32 ms; 8 concurrent predictions /health max 997-1,676 -> 149-375 ms; prediction time unchanged. Remaining latency is GIL contention, not tracked.
- **Next immediate action**: commit, open a PR, merge and release items 38 and 46 together as the next PATCH release; then items 37, 40, 41.

## Previous Task (item 38, same branch)
**2026-12-04: item 38 FIXED on branch fix/causal-belief-off-event-loop (from main 26f1dc3), UNCOMMITTED, not released, not deployed. DECISION-063.**
- `causalBeliefAsync` now runs matching and prediction building in `asyncio.to_thread`; the filter-pipeline candidate query stays on the loop (shared ClickHouse client refuses concurrent queries from two threads, commit 50a3e9a). New test tests/tests/unit/test_causal_belief_off_event_loop.py; CHANGELOG Unreleased Fixed entry.
- **Verified**: ruff clean; 411 matching tests, golden digests unchanged; unit 1276 passed; API+integration on a 4-worker branch container 280 passed, 1 skipped, 1 failed (test_concurrent_session_modifications, also fails on released 8.0.3, DECISION-024 limit). Load test: /health p90 298-329 ms -> 78-93 ms, max 344-360 -> 129-224 ms; prediction time unchanged. With 8 concurrent predictions on one worker /health still ~2.3 s max.
- **Item 46 (opened here, DONE 2026-12-05, see above)**: candidate query, `predictPattern` post-match work and the single-symbol fast path still run on the loop; needs a ClickHouse client that accepts concurrent queries, no locks.
- **Testing note**: set KATO_WORKERS=4 in the test process when testing a 4-worker server (the xfail in test_session_management.py reads it there).
- **Next immediate action**: owner decides on commit/PR for the branch; then items 46, 37, 40, 41.

## Previous Task (context preserved, v8.0.3 deployment)
**2026-12-04: v8.0.3 DEPLOYED to :8000, with the owner's approval. Released = deployed = 8.0.3.**
- **Deploy**: the pin in the gitignored deployment/docker-compose.override.yml moved from ghcr.io/sevakavakians/kato:8.0.2 to 8.0.3, then `./kato-manager.sh update` ran. It recreated only the kato container; Redis, ClickHouse and Qdrant were untouched.
- **Verified**: the container runs ghcr.io/sevakavakians/kato:8.0.3 with the override loaded; `/` reports version 8.0.3; /health is healthy.
- **Smoke test on the 4-worker deployment**: 20 of 20 observed vectors were indexed in Qdrant, and clear-all left 0 points in the collection.
- SPRINT_BACKLOG item 45 and DECISION-062: released in 8.0.3 and now deployed. Items 37, 38, 40, 41 stay OPEN.
- **Next immediate action**: items 37, 38, 40, 41.

## Previous Task (context preserved)
**2026-12-04: v8.0.3 RELEASED (PATCH). (At that point NOT deployed; superseded by the deployment entry above.)**
- Contents: PR #45 merged into main (merge commit `abc4bc4`): SPRINT_BACKLOG item 45 (vector search result cache removed, DECISION-062). Behaviour unchanged: the cache never stored a result.
- Release: CHANGELOG Unreleased promoted to 8.0.3 in `3ffa457`; version bump `401965e`; tag v8.0.3.
- Published: image ghcr.io/sevakavakians/kato:8.0.3 (also :latest) pushed and verified; GitHub release https://github.com/sevakavakians/kato/releases/tag/v8.0.3.
- Deploying 8.0.3 is optional and the owner's call (8.0.3 changes no behaviour); to deploy, bump the pin in deployment/docker-compose.override.yml from 8.0.2 to 8.0.3, then `./kato-manager.sh update`.
- Open items: 37, 38, 40, 41.
- **Next immediate action**: owner decides whether to deploy 8.0.3; then items 37, 38, 40, 41.

## Previous Task (context preserved)
**2026-12-04: item 45 DONE on branch fix/vector-cache-cross-worker (from main), UNCOMMITTED, not pushed, not released. DECISION-062.**
- The item's premise was false: the vector search result cache never stored a result (`if use_cache and self._cache:` is falsy on an empty OrderedDict, since 88699f7), so pre-clear results could not be served. Cache removed rather than repaired (a correct one needs cross-worker invalidation; the store is the source of truth). Behaviour unchanged.
- Changed: kato/searches/vector_search_engine.py, kato/config/vectordb_config.py (CacheConfig kept), docs/reference/configuration-vars.md, docs/operations/configuration.md, CHANGELOG Unreleased "Removed", new tests/tests/unit/test_vector_search_uncached.py (3 tests).
- Verified: ruff clean; unit 1275 passed; API + vector integration 123 passed, 1 skipped on a 4-worker container on :8012; live clear-all check: 0 pre-clear neighbours across 3 workers.
- :8000 still runs 8.0.2 (unaffected). Items 37, 38, 40, 41 stay OPEN.
- **Next immediate action**: owner decides on commit, PR and PATCH release of this fix; then items 37, 38, 40, 41.

## Previous Task (context preserved)
**2026-12-04: v8.0.2 DEPLOYED to :8000, with the owner's approval. Released = deployed = 8.0.2.**
- **Deploy**: the pin in the gitignored deployment/docker-compose.override.yml moved from ghcr.io/sevakavakians/kato:8.0.0 to 8.0.2, then `./kato-manager.sh update` ran. It recreated only the kato container; Redis, ClickHouse and Qdrant were untouched.
- **Verified**: the container runs ghcr.io/sevakavakians/kato:8.0.2 with the override loaded; `/` reports version 8.0.2; /health is healthy.
- **Smoke test on the 4-worker deployment**: 20 of 20 observed vectors were indexed in Qdrant after learns (was 14/20 and 18/20 on 7.2.1), and clear-all left 0 points in the collection.
- SPRINT_BACKLOG items 43 and 44 and DECISION-060/061: released in 8.0.2 and now deployed. Item 45 (P2: per-worker vector search cache can serve pre-clear results after clear-all until evicted) stays OPEN. Items 37, 38, 40, 41 also stay OPEN.
- **Next immediate action**: item 45.

**2026-12-04: v8.0.2 RELEASED (PATCH). (At that point NOT deployed; superseded by the deployment entry above.)**
- Contents: PR #44 merged into main (merge commit `1682232`): SPRINT_BACKLOG items 43 (clear-all and purge remove vectors from Qdrant, DECISION-060) and 44 (observed vectors staged in Redis, DECISION-061).
- Release: CHANGELOG Unreleased promoted to 8.0.2 in `fd2a9e7`; version bump `5571bf3`; tag v8.0.2.
- Published: image ghcr.io/sevakavakians/kato:8.0.2 (also :latest) pushed and verified; GitHub release https://github.com/sevakavakians/kato/releases/tag/v8.0.2.
- Item 45 stays OPEN (P2): per-worker vector search cache can serve pre-clear results after clear-all until evicted. Items 37, 38, 40, 41 also stay OPEN.
- **Next immediate action**: owner decides whether to deploy 8.0.2 to :8000 (bump the pin in deployment/docker-compose.override.yml from 8.0.0 to 8.0.2, then `./kato-manager.sh update`); then item 45.

## Previous Task (context preserved)
**2026-12-04: Vector fixes COMMITTED as `2aa0624` (plus planning commit `94dd907`) on `fix/vectors-clear-purge-staging` (made from main `69902b4`), PUSHED; PR #44 (https://github.com/sevakavakians/kato/pull/44) OPEN against main, NOT merged: SPRINT_BACKLOG items 43 and 44, DECISION-060 and DECISION-061. NOT released, NOT deployed (released = 8.0.1, deployed = 8.0.0).**
- Item 43: clear-all empties the Qdrant collection (kept, dimension kept); purge deletes orphaned `VCTR|` vectors before marking `purged`. Item 44: observed vectors staged in Redis at `{kb_id}:vector_staging:{VCTR|hash}` (`kato/storage/vector_staging.py`) instead of shared processor memory; learn indexes only its own STM's vectors.
- Verified on main+changes: unit 1272 passed; API + vector integration 123 passed, 1 skipped on a 4-worker container on :8012 with `KATO_BASE_URL=http://localhost:8012` (purge/retirement/session API tests need it, else they hit :8000's release); purge and vector tests passed 5 further repeated runs; 20/20 observed vectors indexed vs 14-18/20 on the old release.
- Numbering: these were first written on a stale branch as DECISION-055/056 and items 36/37/38, colliding with main; renumbered to 060/061 and 43/44/45. Main's DECISION-055..059 and items 36..42 untouched (main's item 37, affinity metrics, is unrelated and still OPEN). This resolves the numbering warning in the addendum below.
- Item 45 stays OPEN (P2): each worker's in-process vector search cache can serve pre-clear results after clear-all until evicted.
- **Next immediate action**: review and merge PR #44, then release (CHANGELOG Unreleased); item 45 after.

**2026-12-04 (addendum, EST): DECISION-058 verified on main; docs follow-up PR #43 MERGED as `453154c` (doc only, no release). Released = 8.0.1, deployed = 8.0.0 (unchanged); items 40 and 41 stay OPEN.**
- DECISION-058 implementation (orig `5f35dd4`) reached main intact: `106f930` (range-diff identical), PR #39 `eafcbf5`, lint fix `6cc36f6`, v8.0.0. Its old planning commit `9a34eee` (numbered it DECISION-055) is on no branch; already re-recorded as DECISION-058 (`d07003c`).
- API+integration on :8000 (8.0.0), clean worktree at v8.0.0, pytest direct (14:55-15:00): 278 passed, 1 skipped, 1 failed (`test_concurrent_session_modifications`, documented one-writer-per-session limit; strict xfail only with `KATO_WORKERS>1`, which run_tests.sh exports; not a regression).
- Doc inconsistency fixed: `docs/research/pattern-matching.md` still described the LCS ratio as `similarity` (PR #38 vs #39 merge). Commit `5800c9a`, PR #43, CI green, branch `docs/pattern-matching-similarity-wording` not deleted.
- **Warning**: the main checkout `/Users/sevakavakians/PROGRAMMING/kato` is on stale branch `fix/token-similarity-from-alignment` with another session's uncommitted vector-staging work. Its own planning edits number items 36/37 and DECISION-055/056 differently from main; that session must reconcile numbering with main when it commits.

**2026-12-04: v8.0.1 RELEASED (PATCH), NOT DEPLOYED. :8000 still runs 8.0.0.**
- Contents: SPRINT_BACKLOG item 39 only (PR #42, merge `165e354`): a matching batch that raises now fails the prediction request instead of returning partial predictions.
- Release: `AUTO_MODE=true ./container-manager.sh patch`. Commits `b1af8da` (CHANGELOG Unreleased promoted to 8.0.1) and `76dee26` (version bump to 8.0.1); tag v8.0.1.
- Published: GitHub release https://github.com/sevakavakians/kato/releases/tag/v8.0.1 (assets kato-deployment-v8.0.1.tar.gz, kato-0.1.1.tgz); images ghcr.io/sevakavakians/kato:8.0.1, :8.0, :8, :latest (digest sha256:92f5a4a52e63...); Helm Chart v8.0.1 workflow succeeded.
- Items 37, 38, 40, 41 stay OPEN.
- **Next immediate action**: deploy 8.0.1 to :8000 (needs owner approval): bump the pin in deployment/docker-compose.override.yml from 8.0.0 to 8.0.1, then `./kato-manager.sh update`.

## Previous Task (context preserved)
**2026-12-04: SPRINT_BACKLOG item 39 DONE, PR #42 MERGED into main as `165e354`, UNRELEASED** (fix `ea11833`, docs `f39d5a7`). CI passed (Lint and security, Unit tests); remote and local branch deleted. NOT RELEASED: :8000 still runs 8.0.0; a PATCH release (8.0.1) is needed to deploy it. Original fix detail: commit `ea11833`, branch `fix/matching-batch-errors-fail-request`, https://github.com/sevakavakians/kato/pull/42). New `_collect_batch_results(futures)` in `kato/searches/pattern_search.py` re-raises the first batch error and cancels unstarted batches, so a failing matching batch now fails the request (500) instead of returning partial predictions. Tests: `test_a_failing_batch_fails_the_request` [thread, process, difflib] plus two collector tests; unit suite 1258 passed. CHANGELOG Unreleased/Fixed entry added. **Next immediate action**: PATCH release (8.0.1) to reach :8000 (now 8.0.0); PR #42 is merged. The entry below is the prior state.

**2026-12-04: v8.0.0 DEPLOYED to :8000, with the owner's approval. Released = deployed = 8.0.0.**
- **Config check before deploying**: no `use_indexing` / `KATO_USE_INDEXING` was set anywhere the deployment loads: deployment/docker-compose.yml, the local gitignored docker-compose.override.yml, deployment/.env, the root .env, and the running container's environment. The only remaining occurrence in the repo was the tracked, unused archive/configs/config.yaml; its line was removed in commit `348916b` on main.
- **Deploy**: the pin in deployment/docker-compose.override.yml moved from ghcr.io/sevakavakians/kato:7.2.2 to 8.0.0, then `./kato-manager.sh update` ran. It pulled 8.0.0 and recreated only the kato container; ClickHouse, Redis, Qdrant and the dashboard kept running and their volumes were untouched.
- **Verified**: `/` reports version 8.0.0 and the container image is ghcr.io/sevakavakians/kato:8.0.0; the compose labels list the override; the health check is healthy with no issues and RestartCount is 0; no ERROR/CRITICAL/Traceback lines in the startup logs; active sessions preserved (363 at startup).
- SPRINT_BACKLOG item 36 and DECISION-058: released and now deployed in 8.0.0. Items 37 (affinity metrics), 38, 39, 40, 41 stay OPEN.
- **Outstanding outside the release (unchanged)**: another session's uncommitted vector work (about 25 modified and 4 new files, including `kato/storage/vector_staging.py`) sits in the main folder on the stale `fix/token-similarity-from-alignment` checkout and is on no branch. `stash@{0}` holds an older edit to `test_pattern_purge_endpoints.py`.
- **Next immediate action**: owner decides on the stranded vector work and items 37-41.

## Previous Task (context preserved)
**2026-12-04: v8.0.0 RELEASED (MAJOR). (At that point NOT deployed; superseded by the deployment entry above.)**
- Contents: PR #37 (one matcher for every pool; process-pool drift fixed; sync matcher, MongoDB branch and three dead benchmarks removed; `target_class_candidates` now rejected), PR #38 (learn-time indexes and `KATO_USE_INDEXING`/`use_indexing` removed: breaking for config files), PR #39 (DECISION-058: token similarity from difflib's blocks with LCS only a prefilter, so fewer predictions can be returned).
- Pre-release verification: unit suite on main+#39 1255 passed; CI green on each PR; the image built from main (`b85cd35`) was run as a test container on 127.0.0.1:8012 against the shared services, 44 kato_fixture API/integration files gave 463 passed, 1 skipped; container and image removed afterwards.
- Release commits: `3269c97` promotes CHANGELOG to [8.0.0] - 2026-12-04 (upgrade note added: token-matching predictions can be fewer); `5461733` bumps the version to 8.0.0; tag v8.0.0 via `container-manager.sh major`, run from a clean worktree of main because the main folder holds another session's uncommitted vector work.
- Published: GitHub release https://github.com/sevakavakians/kato/releases/tag/v8.0.0 (assets kato-deployment-v8.0.0.tar.gz, kato-0.1.1.tgz); images ghcr.io/sevakavakians/kato:8.0.0, :8.0, :8, :latest (digest sha256:a9ad421d670a...); Helm Chart v8.0.0 workflow succeeded.
- SPRINT_BACKLOG item 36 and DECISION-058: RELEASED in 8.0.0. Items 37 (affinity metrics), 38, 39, 40, 41 stay OPEN.
- **Deploy caveat**: deployers must remove `use_indexing` from config files before redeploying. Redeploying :8000 awaits the owner.
- **Outstanding outside the release**: another session's uncommitted vector work (about 25 modified and 4 new files, including `kato/storage/vector_staging.py`) sits in the main folder on the stale `fix/token-similarity-from-alignment` checkout and is on no branch. `stash@{0}` holds an older edit to `test_pattern_purge_endpoints.py`.
- **Next immediate action**: owner decides on redeploying :8000 to 8.0.0, the stranded vector work, and items 37-41.

## Previous Task (context preserved)
**Previous entry (kept):**
**2026-12-04: PR #39 MERGED into main as `eafcbf5` (DECISION-058 implementation merged, unreleased).** CI first failed on lint (ruff C420 in `tests/tests/unit/test_fast_vs_exact_matcher.py`); fixed in commit `6cc36f6` (`dict.fromkeys`) and pushed; CI then passed (lint/security, unit tests). Before merging, the full unit suite on main+#39 (after #38) passed: 1255 passed. The PR is NOT released and the branch `fix/token-similarity-from-alignment` was not deleted.
- #37, #38 and #39 are all merged and all sit under `[Unreleased]` in CHANGELOG.md.
- SPRINT_BACKLOG items 40 (opt-in `rapidfuzz` filter stage threshold) and 41 (re-measure `similarity` ranking figures) stay OPEN. Item 41 was waiting for #39 to merge, so it is now UNBLOCKED.
- **Next release is MAJOR** because #38 removed `KATO_USE_INDEXING`. Its release notes must flag that #39 can return fewer predictions (token-mode `similarity` now comes from difflib's blocks).
- **Next immediate action**: cut the MAJOR release (or take items 40/41 first); owner decides.

## Previous Task (context preserved)
**(Superseded) 2026-12-04: PR #38 MERGED; PR #39 awaited the owner.** PR #38 (`refactor/drop-write-only-search-indexes`, head `577cb5f`) was MERGED into main as merge commit `777ae7c` after CI passed (lint/security, unit tests). It is NOT released and the branch was not deleted. It removes `KATO_USE_INDEXING` / `use_indexing`, so the next release is MAJOR; the CHANGELOG [Unreleased] section carries the upgrade note.
- SPRINT_BACKLOG item 36 (matcher clean-up): both PRs (#37 and #38) are merged. DONE (merged, unreleased).
- PR #39 (`fix/token-similarity-from-alignment`, head `106f930`, DECISION-058) targets main. It merges cleanly with main after #38: git auto-merges CHANGELOG.md, `pattern_search.py` and two docs, so NO rebase is needed (this corrects the earlier expectation that the second PR would need one). It still awaits the owner. Its release notes must flag that fewer predictions can be returned. Tracked under DECISION-058 / items 40-41.
- **Next immediate action**: owner decides on #39; then release (MAJOR, because #38 is on main).

## Previous Task (context preserved)
**2026-12-04: PR #37 MERGED; PRs #38 and #39 rebased and awaiting the owner.** All three PRs were rebased onto main after the v7.2.2 release; the only conflict was CHANGELOG.md (their entries now sit in a new [Unreleased] section above 7.2.2). Force-pushed with the owner's approval. New heads: #37 `67b82db`, #38 `577cb5f`, #39 `106f930`. Tests on the rebased heads: #37 golden 295 passed; #38 unit suite 1211 passed; #39 unit suite 1252 passed.
- PR #37 (`refactor/prune-prediction-matching-paths`) MERGED into main 2026-12-04 as merge commit `8f1bd77` after CI passed (lint/security, unit tests). NOT released; it sits under [Unreleased]. The branch was not deleted.
- PR #38 (`577cb5f`, drop learn-time indexes and `KATO_USE_INDEXING`; needs a MAJOR bump on release) and PR #39 (`106f930`, token similarity from the alignment, DECISION-058; fewer predictions can be returned, so flag it in the release notes) were retargeted to main and are MERGEABLE, awaiting the owner. Whichever merges second needs a rebase: both touch `pattern_search.py` and CHANGELOG.md.
- **Next immediate action**: owner merges #38 and #39 (second one rebases); then release (MAJOR if #38 is included).

**Previous entry (kept):**
**2026-12-03: DECISION-058 (token-mode `similarity` from difflib's blocks, RapidFuzz LCS only a prefilter, plus the ulp boundary fix) IMPLEMENTED as commit `5f35dd4` on branch `fix/token-similarity-from-alignment`, PR #39 (https://github.com/sevakavakians/kato/pull/39), stacked on PR #37, NOT MERGED.** Commit `5f35dd4`, branch `fix/token-similarity-from-alignment`, stacked on PR #37 (head `b871873`). PR #38 was rebased onto `b871873` (new head `d3fd749`). Merge order: #37, then #38 and #39 (retarget to main after #37 merges); #38 and #39 both touch `kato/searches/pattern_search.py` and `CHANGELOG.md`, so the second to merge needs a rebase. **Behavior change: fewer predictions can be returned in token-mode fast matching; flag in release notes.** Origin: the fast-vs-exact matcher investigation (the "EXACT difflib compatibility" claim was false; fast `similarity` = 2*LCS/(P+L) while all other fields come from difflib's greedy blocks). Numbering: the originating session called it DECISION-055, which main already uses; recorded as DECISION-058. Its transient golden failures were Python 3.10 vs 3.12+ float summation, fixed by `3023f66` (PR #37). **Next immediate action**: owner review and merge in the order above; then backlog 40 (`rapidfuzz` filter stage threshold) and 41 (re-measure `similarity` ranking figures). Items 36-39 on main are unchanged and still as recorded below.

**Previous entry (kept):**
**2026-12-03: PR #37 (`refactor/prune-prediction-matching-paths`) reviewed; two follow-up commits pushed, head `b871873`. NOT MERGED.** `3023f66`: the golden test rounds floats to 12 significant digits before hashing (the golden file was generated on Python 3.12+, whose float `sum()` is compensated; the venv is now Python 3.10, the Dockerfile's version, so 48 affinity cases failed on last-bit differences; file regenerated for that reason only, the same predictions pass under both summation behaviours); fast-matcher cases skipped when RapidFuzz is missing; the `target_class_candidates` test also covers a warm cache. `b871873`: CHANGELOG and code comment corrected: a non-empty `target_class_candidates` did not always raise before (with a warm pattern cache it matched only the named patterns); it is now rejected; the API is unaffected because KATO passes `[]`. Verification: golden 295 passed; unit suite 1195 passed, 1 failure (`test_emotives_empty_observations_not_stored`), which passes alone and is likely interference from a concurrent pytest run. **Open**: PR #38 (stacked on #37) is not yet rebased onto `b871873`; both branches touch `CHANGELOG.md` and `kato/searches/pattern_search.py`. New backlog items 38 and 39 (pre-existing problems found in review, in `pattern_search.py`). **Next**: rebase #38 onto `b871873`, resolve the two conflicting files, merge #37.

**Previous (2026-12-01, with the 2026-12-02 DECISION-057 and PR #37/#38 notes below):**
**2026-12-01: v7.2.1 RELEASED (PATCH) and DEPLOYED to :8000. Released = deployed = 7.2.1; nothing in flight.** Fix for SPRINT_BACKLOG 35: ClickHouse "concurrent queries within the same session" 500s under parallel load, caused by `PatternProcessor._purge_one_from_redis` (worker thread, own purge client) reading legacy affinity emotives via the node's shared client; `_resolve_affinity_contribution(name, clickhouse_writer)` now reads through the purge's own client (`kato/workers/pattern_processor.py`; 4 tests in `tests/tests/unit/test_purge_uses_its_own_clickhouse_client.py`).

- Release: PR #36 merged (merge `ed151af`, fix `50a3e9a`; CI passed: Lint and security, Unit tests). `85c0410` CHANGELOG promoted, `cf5772b` version bump, tag `v7.2.1`, https://github.com/sevakavakians/kato/releases/tag/v7.2.1. Image `ghcr.io/sevakavakians/kato:7.2.1`, digest `sha256:0713a6e1b7cc14f1904196a976344d2e5d97539b16c7af9d7e88a08cc1e072eb`, also `:7.2`, `:7`, `:latest`.
- Deployment: pin in the local gitignored `deployment/docker-compose.override.yml` 7.2.0 -> 7.2.1; `./kato-manager.sh update` recreated only the kato container; healthy, config_files include the override, `GET /` reports 7.2.1, fix present in the image.
- Verification on :8000: full `tests/tests/api` under `-n 4` twice, 116 passed / 1 skipped each (5 failed before the fix); server log over 15 minutes: 0 "concurrent queries" errors, 0 500s.
- Known remaining, test timing only: `test_pattern_purge_endpoints` can see `partial` under `-n 4` (serial ClickHouse mutations).
- **Next immediate action**: none open; user picks from the remaining backlog (item 26 was cancelled 2026-12-02, DECISION-057; it is no longer a major-release blocker). Archive: `completed/bugs/2026-12-01-purge-thread-shared-clickhouse-client.md`.
- **2026-12-02 DECISION-057 (owner)**: affinity-weighted matching is KEPT; supersedes DECISION-053; SPRINT_BACKLOG item 26 cancelled (no longer a major-release blocker); new item 37 "Make affinity-weighted metrics correct" (not started; the owner will work on it in a separate session). The 7.2.0 CHANGELOG deprecation and the PR #24 "do not use" doc notes must be withdrawn (repo work, not yet done).
- **2026-12-02 PRS OPEN, AWAITING OWNER REVIEW (both branches pushed)**: PR #37 (https://github.com/sevakavakians/kato/pull/37) `refactor/prune-prediction-matching-paths` -> `main`, head `441cda1`; PR #38 (https://github.com/sevakavakians/kato/pull/38) `refactor/drop-write-only-search-indexes` -> `refactor/prune-prediction-matching-paths`, head `7f70be4`, stacked, breaking (MAJOR bump on release). The original paragraph below (written before the push) is kept for detail.
- **2026-12-02 (earlier, before push) COMPLETE PENDING REVIEW (two stacked local branches, not pushed, no PRs)**: SPRINT_BACKLOG item 36, removal of dead and duplicated prediction-matching paths and write-only search indexes. Branch 1 `refactor/prune-prediction-matching-paths` (Phases 0-3 and 5): `9c94198` golden-output test (216 cases), `d73df8f` sync `causalBelief` + helpers deleted, `101e578` unreachable MongoDB branch removed, `8633f63` three batch matchers unified into `_match_batch` (fixes two off-by-default process-pool drifts: dropped affinity weights, ignored `KATO_USE_FAST_MATCHING=false`), `7a06779` CHANGELOG Unreleased, plus `441cda1` deleting three benchmarks that could not run (`benchmarks/baseline.py`, `benchmarks/compare_matchers.py`, `scripts/benchmark_hybrid_architecture.py`; pymongo/MongoDB or `PatternSearcher` without ClickHouse). Branch 2 `refactor/drop-write-only-search-indexes` (Phase 4, stacked on branch 1; the branch checked out now): `7f70be4` (replaces `72d3afa`, which no longer exists; message "refactor(search)!: drop learn-time indexes nothing reads, and KATO_USE_INDEXING") removes searcher `IndexManager` and `FastSequenceMatcher` upkeep on learn/delete/clear (never read, grew unbounded per learn), the unused `FastSequenceMatcher` in every `InformationExtractor`, and deletes `kato/searches/index_manager.py` and `kato/searches/fast_matcher.py`; `KATO_USE_INDEXING` REMOVED from `PerformanceConfig` at the user's instruction (DECISION-056 supersedes DECISION-055): config files still setting `performance.use_indexing` are now rejected at startup ("Extra inputs are not permitted") and must drop the key; the env vars are silently ignored; not set anywhere in the user's deployment; `archive/configs/config.yaml` (only repo file naming it) already failed with 17 MongoDB-era errors and was left untouched; docs no longer list it, CHANGELOG Removed + Upgrade note, new `tests/tests/unit/test_searcher_learn_upkeep.py`. Verification (Phase 4 branch): golden + upkeep tests 299 passed (golden output unchanged); 703 in-process unit tests (706 after the removal, incl. the upkeep test asserting the field is gone; `Settings()` and the FastAPI app import fine); 463 passed / 1 skipped of 44 `kato_fixture`-based files against an image built from the branch (:8012, removed), zero matcher errors in its logs. Tests hard-coding `localhost:8000` hit the 7.2.1 release container, not the branch. **Next immediate action**: owner reviews and merges PR #37 first, then PR #38 (retarget to `main`); no merge or release without approval. Release when merged: MAJOR (breaking config-file key removal; container-manager rule) unless the user decides otherwise.

**Previous: v7.2.0 RELEASED 2026-11-30 (MINOR); superseded by 7.2.1 above.** Version bump commit `9e8e3a3`, CHANGELOG promotion `cd5f5d6`, tag `v7.2.0`, via `container-manager.sh minor`. GitHub release https://github.com/sevakavakians/kato/releases/tag/v7.2.0 (asset `kato-deployment-v7.2.0.tar.gz`). Image `ghcr.io/sevakavakians/kato:7.2.0` (digest `sha256:a98d715676b565d505c8a61d0f2d9a929d135b46cd7dfe1713759ec15e22cf3b`), tags `7.2`, `7`, `latest` present; `kato.__version__ == 7.2.0` and both fixes verified in the image source.

- Contents: retired-pattern API fix (DECISION-054, backlog item 33, PR #34) and metrics middleware fix (item 34, PR #35, merged as `5a7fbb5`). Both now RELEASED.
- Upgrade notes (CHANGELOG [7.2.0]): `learn_at_end` on a retired pattern answers 409 (was 200); `GET /pattern/{id}` unknown ID answers 404 (was 200); auto-learn on a retired pattern no longer 500s.
- DEPLOYED 2026-11-30: the `deployment/` stack on :8000 now runs 7.2.0. Pin in the local, gitignored `deployment/docker-compose.override.yml` changed 7.1.0 -> 7.2.0; `./kato-manager.sh update` pulled the image and recreated only the kato container (redis/clickhouse/qdrant and volumes untouched). Verified: container healthy, config_files include the override, `GET /` reports 7.2.0, `GET /pattern/PTRN|doesnotexist` 404, `tests/tests/api/test_pattern_retirement_endpoints.py` against :8000: 20 passed (the 6 new tests that failed on the 7.1.0 image now pass). No 7.3.0 cut: only planning docs changed since v7.2.0 and [Unreleased] is empty.
- NOT done: `pip-audit`; the fixture-based API tests that only target :8000 (can now run against :8000, which runs 7.2.0).
- **Next immediate action**: optionally run pip-audit and the fixture-based API tests against :8000. Open backlog items otherwise unchanged (item 26 later cancelled, DECISION-057).

## Previous Task (context preserved)
**Retired-pattern API fixes (DECISION-054) IMPLEMENTED, VERIFIED and MERGED 2026-11-30: commit `dca6c75`, PR #34 (https://github.com/sevakavakians/kato/pull/34), merged to `main` as `9d49392`; branch `fix/retired-pattern-learn-paths` deleted. NOT RELEASED (no release cut; version bump undecided).**

- Source: `docs/maintenance/retired-pattern-api-issues.md` (new "Resolution" section). User decisions 2026-11-30: (1) a requested learn (`POST /learn`, observe-sequence `learn_at_end`, `learn_after_each`) on a retired pattern answers 409 `RETIRED_PATTERN` (`learn_at_end` used to return 200 and keep the STM); (2) a refused observe-sequence saves the session as far as it got, then raises the 409 (context: `observation_index` or `learn_at_end`), the `except Exception` around the final learn removed; (3) auto-learn (`max_pattern_length`) on a retired pattern is no longer a 500: observation applied, STM advances per `stm_mode`, nothing learned, new fields `auto_learn_refused_pattern` / `auto_learn_refused_patterns`; (4) `GET /pattern/{id}` returns `retired: true/false`, unknown IDs 404 (was 200 status error); docs say "every prediction path", not "every read path".
- Verification: 895 unit tests pass; 81 tests across the URL-aware API/integration files pass against source on :8011; 6 new API tests fail on the :8000 release image and pass on the fix; ruff clean. Docs and CHANGELOG (Unreleased, Fixed) updated. Full suite not run.
- Modified: `kato/api/endpoints/kato_ops.py`, `sessions.py`, `kato/api/schemas/observation.py`, `kato/workers/kato_processor.py`, `observation_processor.py`, `pattern_operations.py`, two test files, API docs, CHANGELOG; new `docs/maintenance/retired-pattern-api-issues.md`.
- Open: release (no release cut; bump not decided; behavior change 409/404 and new fields).
- **2026-11-30 follow-on: metrics middleware bug (SPRINT_BACKLOG 34) FIXED on branch `fix/metrics-middleware-error-kwargs`, UNCOMMITTED, awaiting commit/PR, unreleased.** `metrics_middleware`'s except branch passed `endpoint=`/`error=` to `record_request(method, path, status_code, duration, session_id)`; the TypeError was swallowed, so unhandled 500s (catch-all handler) were missing from `kato_requests_total`, `kato_request_duration_seconds`, `kato_requests_failed`; typed-handler errors (404/409/422) were always counted. Fix: `path=`, `error=` dropped, explanatory comment. Two new unit tests in `tests/tests/unit/test_error_handlers.py`; unit suite 897 passed; ruff clean; CHANGELOG Unreleased > Fixed.
- **Next immediate action**: commit and open PR for `fix/metrics-middleware-error-kwargs` (item 34); release decision (version bump undecided) covers both fixes.
- Archive: `completed/bugs/2026-11-30-retired-pattern-api-issues.md`. Decision: DECISION-054.

## Previous Task (context preserved)
**(Superseded 2026-11-30 by the retired-pattern fix above.)**
**KATO v7.1.0 RELEASED (MINOR) 2026-11-16 and DEPLOYED to :8000 on a clean store. Released = deployed = 7.1.0. COMPLETE.**

- Change (PR #23, branch `feat/ends-here-share`, merged to main as `8422680`; feature `d11f86a`, docs `690c28e`, `206c7ed`): every candidate takes its share of e^potential; a candidate whose pattern has ended gives it to `ends_here`, a new response field beside `chance_posterior` (`null` when there is no candidate); probabilities and `ends_here` add up to 1; `predictive_information` uses the same shares; requests in which no candidate has ended return the 7.0.0 values with `ends_here` 0.0. Example: a node that learned `a b c` and `a b d` and observed `a`,`b`,`c` returned `d` at 1.0 before; it now returns `d` at 0.0004 and `ends_here` at 0.9996. Decision: DECISION-052. Closes backlog item 14.
- User decisions, 16 Nov 2026: rescale `future_potentials` (not `ends_here` beside an unchanged field); MINOR bump; clear the running instance and its databases before the gate, no backup, deploy 7.1.0 on the empty store. Made in another Claude session without Docker or planning-docs access; this session executed it.
- Wipe: local main fast-forwarded `63b9f73` -> `8422680`; `deployment/` stack stopped and its volumes `kato_clickhouse-data`, `kato_clickhouse-logs`, `kato_qdrant-data`, `kato_redis-data` deleted, no backup. Untouched: `claimsqp_*` volumes (another project) and three unlabeled anonymous volumes not mounted by any container (`80652a4cef1c...`, `5910526a8d55...`, `c9f1e910b9f6...`; owner unknown, reported to the user). Config kept.
- Gate: `--no-cache` build of `8422680`, `KATO_WORKERS=4 ./run_tests.sh --no-start --no-stop` on the clean store: **1099 passed, 3 skipped, 1 xfailed, 0 failed**, 545.88 s; 7.0.0's 1092 plus 6 new unit and 1 new integration test; skips and xfail unchanged. The new e2e test and `ends_here` assertions passed against a live stack for the first time. No test changed. CI on `8422680` green (unit 823).
- Release: `4e59fc5` docs(changelog) promote to 7.1.0; `fe8e470` chore: bump version to 7.1.0 (`AUTO_MODE=true ./container-manager.sh minor`); tag `v7.1.0`; https://github.com/sevakavakians/kato/releases/tag/v7.1.0 (assets `kato-deployment-v7.1.0.tar.gz`, `kato-0.1.1.tgz`; notes replaced via `gh release edit --notes-file`). Image `ghcr.io/sevakavakians/kato:7.1.0`, also `:7.1`, `:7`, `:latest`; digest `sha256:ced1f185772aa3485a1dd6a671273ddcd7d7712942f1e9f8326b5ac98633b0f5`. Post-release verification passed (same digest on all four tags, `__version__` 7.1.0, `ends_here` imports, 0 `.pyc` and 0 `__pycache__`, smoke test on :8012 PASS).
- Deployment: gate stack (compose project `kato`) stopped and its volumes deleted; override pin 7.0.0 -> 7.1.0; `./kato-manager.sh start` on fresh volumes, five containers up. Verified `/` 7.1.0, `/health` healthy, `KATO_WORKERS=4`, dashboard :3001 HTTP 200, Redis DBSIZE 0 with AOF on, ClickHouse 0 rows, Qdrant no collections. Smoke test (node `test_deploy710_1794867920`): observe a,b -> `ends_here` 0.0, `future_potentials` [c 0.5, d 0.5]; observe a,b,c -> `ends_here` 0.99963, [d 0.00037]; sums 1.0; PASS. Leftover `stm:events` stream and `stm:global` entries deleted by hand (item 23). No recount (empty store).
- New open follow-ups: SPRINT_BACKLOG 24 (`ends_here` not measured on sequences that end) and 25 (`ends_here` may come out low on real endings; no term of `potential` reads `future`). Items 15-21 and 23 remain open.
- **Pending with user**: whether to delete the merged remote branch `feat/ends-here-share`.
- **Decision 2026-11-17 (DECISION-053, SUPERSEDED 2026-12-02 by DECISION-057: affinity-weighted matching is kept)**: affinity does not belong in `potential`; affinity-weighted matching (`affinity_emotive`, `weighted_similarity`/`weighted_evidence`/`weighted_confidence`/`weighted_snr`, and those four as `rank_sort_algo` values) is to be removed before the next major release. Docs tell users not to use it (PR #24, `31dcfa0`); no code changed, fields still returned. SPRINT_BACKLOG item 15 CLOSED; new item 26 is a **BLOCKER for the next major release**. Open question for the owner: do the stored affinity sums (`{kb_id}:affinity:{symbol}`) and `/symbols/affinity` endpoints stay.
- **2026-11-17 Ranking benchmark (benchmarks/ranking/, for live instances)**: merged into main 17 Nov 2026 (PRs 25 to 29). The guide suite ran on the deployed instance (localhost:8000) the same day: 1:05:00 wall time, KATO 7.1.0, 4 workers. Machine: Intel Core i9-8950HK, 6 cores (12 threads), 32 GB, macOS 15.8.2; KATO under Docker Desktop (12 CPUs, 23.5 GB), 4 workers. 5,112 query responses recorded, no FAILED lines. Pre-flight passed: 51 tests, data hash matched. Results are on branch `bench/ranking-guide-results` (commit `851f802`, pushed, not merged): `benchmarks/results/ranking/guide/`, `docs/reference/ranking-benchmark.md`, `docs/reference/ranking-benchmark/`. No release needed: nothing under `kato/` changed.
- **Ranking benchmark guide results MERGED 2026-11-18** (PR #30, main = `337437f`; no release, nothing under `kato/` changed, no container rebuild). CI on the PR: 879 unit tests against a running KATO, none skipped. Verified locally 18 Nov 2026: `tests/tests/unit/test_ranking_benchmark.py` + `test_ranking_benchmark_live.py` 56 passed with KATO running; `python -m benchmarks.ranking.report` left git status clean (committed page reproduces byte for byte). The live run was compared with a run of KATO's prediction code in one process: all 15,336 responses carry the same fingerprint and all 1,334,232 stored values are equal, request times aside.
    - Conclusions of `docs/reference/ranking-benchmark.md` ("Reading the Results"; share of queries answered right at `recall_threshold` 0.1, mean of eight kinds of data): top entry of `future_potentials` right in 0.580, first prediction with a future under `potential` in 0.545 (3.5 points, 95% interval 2.1 to 4.9); `potential` is the best ranking key or level with the best in 21 of 22 cases; as `predictions[0]`, `predictive_information` is right in 0.535 and `potential` in 0.478, because potential's top prediction is a pattern that has ended in about 11% of queries (59% on click streams); on the loan-application log (BPI Challenge 2012) `potential` is behind `predictive_information`, 0.660 against 0.785; from `recall_threshold` 0.1 to 0.5 the share right under `potential` falls 0.545 to 0.344 and the share right among answered queries rises on no kind of data; request time here is about 41 ms plus 0.42 ms per candidate and the run cannot tell the ranking keys apart in time.
    - Merged with it: the report sums with `math.fsum` (the page had depended on the Python that built it: 0.278 under 3.10, 0.279 under 3.12+, for a mean of exactly 0.2785); a unit test pins the committed page to the committed results; the docs no longer call `potential` "the most accurate ranking key" without qualification.
    - Open, none started, each waits on the owner's decision: SPRINT_BACKLOG items 27-31 (see "Open follow-ups after the ranking benchmark merge"). Item 32 is DONE (18 Nov 2026): the six merged remote branches `bench/ranking-guide`, `bench/ranking-progress`, `bench/ranking-no-locks`, `bench/ranking-handover`, `bench/ranking-compact-results`, `bench/ranking-guide-results` were deleted from GitHub with the owner's approval after re-confirming each was fully merged into main; the local `bench/ranking-guide-results` was deleted too.
- **Next immediate action**: none open for the release or deployment; user picks from the remaining follow-ups.
- Archive: `completed/features/2026-11-16-kato-v7.1.0-release.md`. Decision: DECISION-052 (RELEASED).

## Previous Task (context preserved)
**(Superseded 2026-11-16 by the v7.1.0 release above.)**
**KATO v7.0.0 RELEASED (MAJOR) 2026-11-16 (published 20:50:25 UTC) and DEPLOYED to :8000 (~16:05 EST, user-approved). Released = deployed = 7.0.0; store wiped fresh; recount not needed and not run. COMPLETE.**

- Deployment (2026-11-16 ~16:05 EST, user-approved): user said no client was learning, purging or using KATO and all databases could be wiped; chose "wipe and deploy fresh" over "keep data and recount". Redis BGSAVE, `./kato-manager.sh stop`, volumes archived to the session scratchpad (`kato_redis-data-pre-7.0.0-wipe.tgz` 103 MB, `kato_clickhouse-data-pre-7.0.0-wipe.tgz` 77 MB; temporary location); `kato_qdrant-data` (100.8 GB) NOT backed up. Deleted `kato_redis-data`, `kato_clickhouse-data`, `kato_qdrant-data`; kept `kato_clickhouse-logs`. Local gitignored `deployment/docker-compose.override.yml` pin 6.4.3 -> 7.0.0; `./kato-manager.sh start` created fresh volumes and started all five containers. Verified: `/` 7.0.0, `/health` healthy (0 sessions), image repo digest `sha256:dcac20b6...5e32b`, `KATO_WORKERS=4`, `NO_PROXY` set, dashboard :3001 HTTP 200, Redis empty with AOF on, ClickHouse schema initialized (0 rows), Qdrant no collections. Live smoke test (node `test_deploy700_1794863159`): learned a,b,c twice -> `total_pattern_frequencies` 2 (counts every learn); observe a,b -> frequency 2, `good_odds` 3.0219, `future_potentials` [c, 1.0, 1], `chance_posterior` 0.1096; repeat request identical. Cleaned up (0 keys, 0 rows); the node's `stm:events:<kb_id>` stream survived clear-all and session delete and was deleted by hand (item 23).
- Previous durable data (813 durable Redis keys, nodes such as user123/diag_w4/concurrent_*/docs_*) is gone except in the two scratchpad archives.

- Release: `92ca099` docs(changelog): promote Unreleased to 7.0.0; `987374c` chore: bump version to 7.0.0 (`AUTO_MODE=true ./container-manager.sh major`); tag `v7.0.0`; origin/main = `987374c`. GitHub release https://github.com/sevakavakians/kato/releases/tag/v7.0.0 (assets `kato-deployment-v7.0.0.tar.gz`, `kato-0.1.1.tgz`; notes replaced via `gh release edit --notes-file`, v6.0.0 style, Upgrade notes first).
- Image `ghcr.io/sevakavakians/kato:7.0.0`, also `:7.0`, `:7`, `:latest`; digest `sha256:dcac20b6d166ee59a698ec1fc2e18c33a97c481b5fcb46e4aa52900dc725e32b`. `:latest` now = 7.0.0; the deployment override pins 6.4.3, so :8000 is unaffected.
- Bump rationale: MAJOR (response schema changed: `future_potentials` keys, `pattern_probability` and `weighted_strength` removed; core algorithms changed; one-time recount needed). Contents: PR #22 (DECISION-051, now RELEASED), PR #21, `02cd5d2`.
- Gate: the PR #22 gate stands (1092 passed / 3 skipped / 1 xfailed / 0 failed on `dff5169`; code identical to `987374c` apart from CHANGELOG/version files/planning-docs, no rerun). CI on `dff5169` green.
- Post-release verification: fresh pull of all four tags, same digest; `__version__` 7.0.0; `POTENTIAL_WEIGHTS` 11 entries; old `predictive_information` module gone; 0 `.pyc`; `/app` holds only `kato/` and `requirements.lock` (`scripts/` not in the image). Container on :8012: `/` 7.0.0, `/health` healthy; smoke test (node `test_verify700_1794862501`) gave `good_odds` 3.0219, new `future_potentials` keys, `chance_posterior` 0.1096; node purged (0 rows, 0 Redis keys), container removed.
- **Operational state**: released = deployed = 7.0.0 on :8000 (`deployment/` stack, healthy, fresh store). `scripts/recount_pattern_frequencies.py` NOT run anywhere (not needed). Merged remote branches `feat/prediction-metrics` and `docs/recall-threshold-observed-share` confirmed merged into origin/main and deleted from origin (user-approved); `main` is the only branch locally and on origin.
- Correction to the first-pass note: it named a deploy plan; none was agreed at the time. Resolved: the user chose wipe and deploy fresh (above).
- Open follow-ups: SPRINT_BACKLOG items 13-22 (13 deploy + recount: DONE by wiping, 14 no "ends here" share in `future_potentials`, 15 affinity not measured / weighted_* overstate (CLOSED 2026-11-17, not to be done: DECISION-053; removal is SPRINT_BACKLOG item 26), 16 fuzzy matches evidence > 1, 17 stored entropy staleness, 18 emotive averaging, 19 pruned potential, 20 scoring cost on live nodes, 21 `examples/python-client.py` lint, 22 delete merged remote branches: DONE; new 23 clear-all/session delete leave the node's `stm:events` stream).
- **Next immediate action**: nothing open for the release or deployment; user picks from the remaining follow-ups (14-21, 23).
- Archive: `completed/features/2026-11-16-kato-v7.0.0-release.md`. Decision: DECISION-051 (RELEASED).

## Previous Task (context preserved)
**(Superseded 2026-11-16 by the v7.0.0 release above.)**
**Prediction metrics rebuild (PR #22, DECISION-051) merged to `main` as `dff5169` 2026-11-16, gated and recorded. Released afterwards as 7.0.0.**

- Delivery: origin/main = `dff5169`, merge of PR #22 (branch `feat/prediction-metrics`), 2026-11-16. Commits: `1cdd8c1` feat(predictions): good-odds, the trained potential and the proper Bayesian fields; `3a6b413` test(predictions): pin the new metric values and the scoring order; `bd221aa` docs(predictions): the delivered formulas, a table of every metric, measured accuracy. Merged before it: PR #21 (`bcc0849` merge, `beed420` docs(config): show how much of a pattern each recall_threshold requires). Also in Unreleased since 6.4.3: `02cd5d2` kato-manager.sh override fix.
- Provenance: the work was done and accepted by the user in another Claude session without Docker or planning-docs access; this session pulled it (local main fast-forwarded `9039d9c` -> `dff5169`), gated it and recorded it.
- Contents (full list in DECISION-051 and CHANGELOG [Unreleased]): `good_odds` on every prediction; `potential` = weighted sum of eleven terms (`POTENTIAL_WEIGHTS` constants in code, nothing fitted at prediction time); `total_pattern_frequencies` counts every learn; proper formulas for `bayesian_prior`/`bayesian_likelihood`/`bayesian_posterior`/`predictive_information`/`confluence`/`future_potentials`; all 24 numeric metrics are `rank_sort_algo` values; `future_potentials` entries are `{next_event, probability, supporting_patterns}` plus `chance_posterior`; `pattern_probability` and `weighted_strength` removed; every candidate above `recall_threshold` scored before the cut to `max_predictions`.
- Evidence: 57 data sets, 117,200 test queries read once. CHANGELOG: top prediction with a future names the right next event 63.1% vs 43.1% for the previous formula (mean of four kinds of data). Tables: `docs/reference/prediction-object.md` "Measured Accuracy".
- Gate (2026-11-16, 15:33-15:44 EST): CI on `dff5169` green (ruff, bandit, pip-audit, `tests/tests/unit/` 817 passed). Full suite `KATO_WORKERS=4 ./run_tests.sh --no-start --no-stop` against a `--no-cache` build of `dff5169`: **1092 passed, 3 skipped, 1 xfailed, 0 failed, 689.62s (11m29s)**. Skips and xfail identical to the 6.4.3 gate (`test_websocket_endpoint`, `test_metrics_collection_after_requests`, `test_multi_worker_throughput_and_integrity` skipped; strict xfail `test_concurrent_session_modifications`). 6 warnings (redis `setex` DeprecationWarning in `test_redis_sessions.py`, pre-existing). Per directory: unit 817, integration 162, api 111, performance 6. At v6.4.3 the same collection gives 644/160/112/6; difference: unit +173 (it was 644 at both v6.4.3 and `9039d9c`, so the earlier "grew from 684" figure was wrong), integration +2 (`test_predictive_information_e2e.py` replaced 4 tests with 6), api -1 (`test_single_symbol_path_parity.py` field parametrize dropped `pattern_probability` and `weighted_strength`, added `good_odds`). The three changed non-unit files passed on the live stack (api parity 20, e2e 6, purge redis 30). No test changed in this session; no commits besides planning-docs.
- Gate procedure (playbook): Redis BGSAVE then snapshot of the `kato_redis-data` volume to the session scratchpad (`kato_redis-data-pre-7.0.0-gate.tgz`, 115 MB); durable Redis keys (not `test*`, `kato:session:`, `stm:`) = 813 (6.4.3 record said 814 on 2026-11-11; stack in use since; full key list diffed, not just counted); `deployment/` stack stopped with `docker compose down` (volumes kept); `docker compose build --no-cache kato`; `./start.sh start` (root compose, same `kato_*` volumes); durable key set identical after start; suite run. After: durable key set identical (813) to the pre-gate snapshot; root stack down; `deployment/` stack restarted with `./kato-manager.sh start` (override pin still `ghcr.io/sevakavakians/kato:6.4.3`, loaded by the `02cd5d2` fix); kato image unchanged, `/health` healthy, `/` reports 6.4.3, `KATO_WORKERS=4`, `NO_PROXY` set, dashboard :3001 HTTP 200.
- Operational state: deployed = released = 6.4.3 on :8000 (`deployment/` stack). `dff5169` is NOT deployed. The `kato:latest` image built locally for the gate is `dff5169`, not running.
- Release impact: **MAJOR (7.0.0)** per `docs/maintenance/releasing.md` -- response schema changed (`future_potentials` keys; `pattern_probability` and `weighted_strength` removed), core algorithms changed. Existing nodes need a one-time recount: `scripts/recount_pattern_frequencies.py`, **NOT run anywhere yet and NOT in the image** (the Dockerfile copies only `kato/`), so the upgrade notes must say how to run it. Release 7.0.0 is NOT done; this pass records nothing about a release.
- Open / not measured: the 11.5% prediction-path cost (generated 20,000-pattern node) is not measured on the live instance; the recount has not been run against the live node data.
- Next action at the time: release 7.0.0 (done, see Current Task). The deploy step was not an agreed plan: it is pending the user's approval (SPRINT_BACKLOG item 13).
- Archive: `completed/features/2026-11-16-prediction-metrics-rebuild.md`. Decision: DECISION-051.

## Previous Task (context preserved)
**(Superseded 2026-11-16 by the prediction metrics rebuild above.)**
**KATO v6.4.3 RELEASED (PATCH) 2026-11-10 (~22:04 UTC) and DEPLOYED to :8000 2026-11-11 (~17:50 local). COMPLETE.**

- Release: `70e830b` docs(changelog): promote Unreleased to 6.4.3; `a24cc8e` chore: bump version to 6.4.3 (`container-manager.sh`, AUTO_MODE); tag `v6.4.3`; `main` pushed, origin/main = `a24cc8e`. GitHub release https://github.com/sevakavakians/kato/releases/tag/v6.4.3 (published 22:04:39Z; assets `kato-deployment-v6.4.3.tar.gz`, `kato-0.1.1.tgz`).
- Image: `ghcr.io/sevakavakians/kato:6.4.3`, also `:6.4`, `:6`, `:latest`, all digest `sha256:0b79f5ecef0dbdb394350122cc36942659b1cb63e4256a4b756a90c1348d8756`.
- Bump rationale: PATCH -- bug fixes plus internal refactors; `keep_tail` removal is an internal Python parameter with no callers, not an HTTP endpoint or config.
- Contents (CHANGELOG [6.4.3]): manual learn resets emotives/metadata accumulators (`82e79f0`); auto-learn stores and resets accumulators, `keep_tail` removed (`19646d8`); `clear_stm_between` drops cleared events' emotives/metadata via `SessionState.discard_stm` (`9a7bba4`, `fb3dca4`); refactors `66402f0`, `2aa6c2e`. Also the certifi security floor (PR #20) and README changes (PR #19) merged since 6.4.2.
- Pre-release checklist: full suite 918 passed / 3 skipped / 1 xfailed / 0 failed on `3516685` (identical code apart from changelog/version files); `ruff check kato/` clean; pip-audit on `requirements.lock` (pinned, `--no-deps --disable-pip`) found no known vulnerabilities. Note: pip-audit is not installed in the project venv, and its default resolve mode fails under Python 3.14 because `clickhouse-connect==0.9.2` requires <3.14.
- Post-release verification: fresh pull of 6.4.3; `kato.__version__` == 6.4.3; `KatoProcessor.learn` signature `(self, *, session_state) -> str`; `SessionState.discard_stm` present; 0 `.pyc` files shipped; container started on :8012 against the stack's data services, `/health` healthy, `/` reports 6.4.3.
- Deployment (2026-11-11 ~17:50 local, user-approved): `deployment/` stack on :8000 runs `ghcr.io/sevakavakians/kato:6.4.3` with both compose files, `KATO_WORKERS=4`, `NO_PROXY` set; dashboard :3001 HTTP 200. Steps: Redis snapshot (scratchpad `kato_redis-data-pre-6.4.3-deploy.tgz`); local gitignored `deployment/docker-compose.override.yml` pin 6.4.2 -> 6.4.3; root-compose stack stopped with plain `docker compose down` (volumes kept); deployment stack started. Verified: `/` reports 6.4.3, `/health` healthy, Redis durable keys 814 before and after (AOF on), live smoke test on a test-prefixed node (observe a,b,c with emotives -> learn -> observe a,b -> 1 prediction, future `[['c']]`; session deleted). Deployed = released = 6.4.3; root-compose stack is down.
- Issue found, worked around: `./kato-manager.sh start` passes `-f docker-compose.yml`, which disables auto-loading of the override, so it started ghcr `kato:latest` without the pin or `NO_PROXY`; kato was recreated with plain `docker compose up -d` in `deployment/`.
- Closed: earlier open item "push `9a7bba4`, `fb3dca4`, `3516685`" is DONE (pushed with the release).
- Closed: "deploy 6.4.3 / restore the `deployment/` stack" is DONE (2026-11-11).
- FIXED 2026-11-12 (was: `kato-manager.sh` ignores the local `deployment/docker-compose.override.yml`): `compose_cmd()` in `deployment/kato-manager.sh` now adds `-f docker-compose.override.yml` when the file exists (after the base file, before `docker-compose.auth.yml`), fixing start/stop/restart/update/logs/status. `pull` and `update` now run `compose pull kato` (pulls the image the compose files name, the pinned version when set) instead of `docker pull ...:latest`. Help text updated. `deployment/DEPLOYMENT-GUIDE.md` and `deployment/README.md` no longer claim `pull` + `restart kato` moves KATO to a new image (compose restart keeps the old container); they use `update` or `start kato`, and README notes the pin can live in a local override file. CHANGELOG [Unreleased] Fixed entry added. In the working tree, committed with these docs; not released (deployment tooling, not the image).
  - Verified against the live deployment without disruption: `bash -n` ok; with the override, `config --images` resolves ghcr `kato:6.4.3`; in a scratch copy without it, resolves `kato:latest` (unchanged default); `status` ok; `pull` pulled 6.4.3; `update` was a no-op (kato left running, image 6.4.3).
  - The `docker compose up -d` workaround is no longer needed.
- Housekeeping 2026-11-12: repository branch cleanup. All merged branches deleted; `main` is the only branch locally and on origin, in sync; no open PRs. Local (`git branch -d`, git confirmed merged): `fix/clear-stm-between-accumulators` (was `fb3dca4`, never pushed, merged via `3516685`) and `fix/issue-15-single-symbol-any-position` (was `e730e96`). Remote (all merged into origin/main): `deps/certifi-security-floor` (PR #20), `readme/full-deterministic-control` (PR #19), `fix/issue-15-single-symbol-any-position` (issue #15 fix, PR #16 era); the user ran the remote deletion push themselves after the session's permission check blocked it.
- **Next immediate action**: nothing open. Only decision: whether to include the tooling fix in the next release version.
- Archive: `completed/features/2026-11-10-kato-v6.4.3-release.md`.

## Previous Task (context preserved)
**(Superseded 2026-11-10 ~22:04 UTC by the v6.4.3 release above.)**
**Merge + verification recorded 2026-11-10 (~21:52 UTC): `fix/clear-stm-between-accumulators` merged into `main` (`--no-ff`) as `3516685`; full suite PASSED on a containerized build of it. Merged and verified; pushed afterwards with the 6.4.3 release.**

- Branch commits: `9a7bba4` fix(sessions): clear_stm_between resets the emotives and metadata accumulators; `fb3dca4` refactor(sessions): clear-stm drops events through `SessionState.discard_stm`. Adds `tests/tests/unit/test_clear_stm_between_resets_accumulators.py`.
- Push state: the earlier item "push 3 unpushed commits" is DONE (`19646d8`, `66402f0`, `2aa6c2e` pushed; origin/main = `2aa6c2e`). `9a7bba4`, `fb3dca4`, `3516685` were then local-only; they have since been pushed (released in 6.4.3).
- Procedure (playbook): `docker compose build --no-cache kato` -> `./start.sh start` (recreated only the kato container; data containers untouched) -> `./run_tests.sh --no-start --no-stop`; KATO_WORKERS=4.
- Result: 918 passed, 3 skipped, 1 xfailed, 0 failed, 9m42s. Skips: `test_websocket_endpoint` (api/test_fastapi_endpoints.py), `test_metrics_collection_after_requests` (single-worker only), `test_multi_worker_throughput_and_integrity` (performance, gated). xfail: strict `test_concurrent_session_modifications` (documented one-writer-per-session limitation).
- Pre-test check: Redis durable (non-test, non-session) key count 814 matched the pre-start backup exactly.
- Operational state: :8000 serves unreleased `kato:latest` at `3516685` (root-compose stack; `deployment/` stack with released 6.4.2 + dashboard still not running).
- Open items at the time: (1) push `9a7bba4`, `fb3dca4`, `3516685` -- DONE; (2) decide whether to restore the `deployment/` stack or keep the root-compose stack -- still open (see Current Task); (3) the post-6.4.2 behavior fixes -- released in 6.4.3.

## Previous Task (context preserved)
**(Superseded 2026-11-10 ~21:52 UTC by the merge + verification above.)**
**Verification recorded 2026-11-10 (~19:30 UTC): full test suite PASSED against a containerized build of local `main` at `2aa6c2e`.**

- Code under test: `main` at `2aa6c2e`, 4 commits ahead of the v6.4.2 deploy (`d842c6f`): `82e79f0` fix(sessions): reset emotives and metadata accumulators after a manual learn (already on origin/main); `19646d8` fix(learning): auto-learn stores and resets the session accumulators, remove keep_tail; `66402f0` refactor(sessions): drop the new_stm argument from apply_learn_result; `2aa6c2e` refactor(workers): KatoProcessor.learn returns only the pattern name. `19646d8..2aa6c2e` were local and unpushed at the time (since pushed).
- Procedure (playbook): `docker compose build --no-cache kato` -> `./start.sh start` -> `./run_tests.sh --no-start --no-stop`. KATO ran as `kato:latest` on :8000 with KATO_WORKERS=4 (auto-detected by run_tests.sh).
- Result: 908 passed, 3 skipped, 1 xfailed (strict xfail `test_concurrent_session_modifications`, the documented one-writer-per-session limitation under multi-worker), 0 failed, 11m15s.
- Operational state: the `deployment/` stack (ghcr `kato:6.4.2` + kato-dashboard) was found fully STOPPED. The root-compose stack is now running on the same shared volumes (`kato_redis-data` etc.) with Redis persistence on; kato-dashboard is NOT running. A Redis volume backup was taken before start. The :8000 service is therefore a local build, not the released 6.4.2 image.
- Lesson: a source-run attempt (uvicorn on :8011 with KATO_BASE_URL) was invalid because the shared `kato_client` fixture and several test files hardcode `localhost:8000`; use the container playbook for the full suite.
- Open items: (push since done); decide whether to restore the `deployment/` stack (6.4.2 + dashboard) or keep the root-compose stack; the three post-6.4.2 behavior fixes (`82e79f0`, `19646d8`) are unreleased.

## Previous Task (context preserved)
**v6.4.2 RELEASED (PATCH) and deployed to the `deployment/` stack on :8000, 2026-10-16. Nothing in flight at that time.**

- PR #18 (`fix/future-potentials-per-request`, fix `448e891`) merged as `e38bcf1`; CI passed. `5396be6` changelog promoted to 6.4.2; `d842c6f` chore: bump version to 6.4.2; tag `v6.4.2`; image `ghcr.io/sevakavakians/kato:6.4.2` (id `sha256:8a194bc2...`); https://github.com/sevakavakians/kato/releases/tag/v6.4.2
- Contents (DECISION-050, RELEASED): `future_potentials` returned per request via `PredictionResult` (closes empty-STM cross-session exposure), deterministic tie order by future hash, `predictions.md` corrected.
- Deployment (user-approved): override pin 6.4.1 -> 6.4.2, only kato recreated (`--no-deps`), healthy, 924 active sessions, Redis DBSIZE 2309 before and after. Live: empty-STM leak script 0/40 (6.4.1: 39/40); `test_future_potentials_per_request.py` 8 passed, `test_session_prediction_settings.py` 17 passed. Leak-test node `test_fpleak_1792160546` purged (0 rows, 0 Redis keys).
- SPRINT_BACKLOG item 11 DONE. Archive: `completed/features/2026-10-16-kato-v6.4.2-release.md`.

**Remaining follow-ups**: fix/remove broken single-symbol section of `benchmarks/test_prediction_path.py`; remove unreachable `PatternProcessor.predictions` cache; configurable potential formula (unblocked, pruning behavior undecided); `./run_tests.sh` accepts only one test path (given two it ran only the last).
**Next immediate action**: user picks the next item (configurable potential formula discussion, or the cleanups above).

## Previous Task (context preserved)
**`future_potentials` shared node state: cross-session leak fix -- IMPLEMENTED and VERIFIED 2026-10-14. Full suite PASSED (898 passed, 3 skipped, 1 xfailed, 0 failed, 636.89s; ./run_tests.sh --no-start --no-stop against source on :8011, Python 3.14 venv). NOT COMMITTED (SPRINT_BACKLOG item 11, DECISION-050 ACCEPTED).**

**Approved 2026-10-14**: (a) keep `future_potentials` over the scored candidate set; (b) add the deterministic tie-break.

**Implemented (branch `fix/future-potentials-per-request`, uncommitted)**:
- `pattern_processor.py`: new `PredictionResult(NamedTuple)`; `predictPattern`, `_predict_with_config`, `get_predictions_async` return it (empty STM -> empty lists); `self.future_potentials` removed entirely; `predict_from` uses `.predictions`; legacy sync `get_predictions` still returns a list. `pattern_operations.py` and `kato_processor.py` thread it through (unique_id stored path wrapped with empty future_potentials). `sessions.py` builds the response from the result; nothing read off the processor.
- `predictive_information.py`: sort by `(-aggregate_potential, future hash key)`.
- Docs: `docs/reference/api/predictions.md` (entry shape, field table, calculation, samples); `docs/research/deterministic-ml-comparison.md` ("Effect 1" removed, order listed under "Not affected"). CHANGELOG Unreleased "Fixed": three entries.
- Tests: `tests/tests/unit/test_future_potentials_per_request.py` (8: 6 in-process, 2 E2E).
- Verification so far: on :8000 (6.4.1) the empty-STM leak test FAILS (expected) and the concurrency test passes (regression guard; the non-empty path had no await window); on source :8011 the new file plus `test_session_prediction_settings.py` and `test_single_symbol_path_parity.py`: 46 passed; ruff clean. requirements-dev.txt installed into the rebuilt venv.
- Follow-ups noted: `benchmarks/test_prediction_path.py` single-symbol section calls removed `_predict_single_symbol_fast` (already broken before this change, untouched); `PatternProcessor.predictions` node-level cache is unreachable from requests (only read by `PatternOperations.get_predictions()` without a unique_id), candidate cleanup.

**Next immediate action**: await the full-suite result; then, on user approval, commit, PR, and PATCH release 6.4.2.
**Original plan (historical, now implemented)**:

**Problem (verified)**: `PatternProcessor.future_potentials` is a node-level attribute (`pattern_processor.py` init ~242; cleared ~1408 and ~1451; assigned ~1767). `GET /sessions/{id}/predictions` (`sessions.py` ~976-983) reads it off the shared processor after `processor.get_predictions` returns.
**CONFIRMED LIVE LEAK on the 6.4.1 deployment (:8000, KATO_WORKERS=4)**: session A on node X learned [secret_x],[secret_y],[secret_z] and predicted from [secret_x],[secret_y]. Session B on the same node with an EMPTY STM then called GET predictions: in 39 of 40 tries B received A's `future_potentials` ([[secret_z]], aggregate_potential 1.0). Cause: `get_predictions_async` returns [] for an empty STM before `predictPattern` runs, so the endpoint serves whatever the last request in that worker left. The one miss hit a different worker. Throwaway nodes `test_fpleak_*` were purged via clear-all and verified at 0 rows and 0 Redis keys. For a non-empty STM there is currently no await between the assignment and the endpoint read, so no interleaving today; that safety is incidental and any added await reopens it.
**Also found**: `docs/reference/api/predictions.md` shows the wrong `future_potentials` entry shape (symbol/total_potential/prediction_count/patterns, including code samples). Real shape: `future`/`aggregate_potential`/`supporting_patterns`/`total_weighted_frequency` (already correct in `docs/users/api-reference.md` and `tests/tests/api/test_single_symbol_path_parity.py`). It also says "computed from all matching patterns"; it is computed over the scored candidate set (up to 3 x max_predictions). Determinism: `future_potentials` is sorted on `aggregate_potential` only, so ties follow candidate arrival order (`docs/research/deterministic-ml-comparison.md` "Effect 1").

**Plan**:
1. Add `PredictionResult(NamedTuple)` (predictions, future_potentials) in `pattern_processor.py`. `predictPattern` returns it (both lists empty on early return). Remove `self.future_potentials` entirely (init, both clears, assignment, explanatory comment).
2. Thread it through `_predict_with_config`, `get_predictions_async` (empty STM -> empty result), `PatternOperations.get_predictions_with_config`, `KatoProcessor.get_predictions` (the unique_id stored path is wrapped with an empty future_potentials). The endpoint builds `PredictionsResponse` from the result fields. `predict_from` (observe path) uses `.predictions`. The legacy sync `get_predictions` wrapper keeps returning a list. No locks.
3. Deterministic tie-break when sorting `future_potentials`: `(-aggregate_potential, hash_future(future))`. Separable; recommended.
4. Docs: fix `predictions.md` shape, samples and "all matching patterns" wording; update the `deterministic-ml-comparison.md` note if step 3 lands. Keep docs evergreen.
5. Tests: (a) E2E two-session empty-STM leak test on one node; (b) each session's `future_potentials` matches its own predictions under concurrency; (c) unit test that the processor has no `future_potentials` attribute after predicting; (d) tie-order determinism; (e) confirm they fail on :8000 (6.4.1) and pass on source at :8011; then full suite with the rebuilt venv.
6. CHANGELOG Unreleased "Fixed": cross-session data exposure in GET predictions with an empty STM. Then PATCH release 6.4.2 after user approval.

**Open questions for the user**: (a) keep `future_potentials` over the scored candidate set (recommended; consistent with predictive_information) vs restrict to the returned max_predictions; (b) include the tie-break (step 3; recommended).
**Out of scope**: `future_potentials` in observe-path cognition-data.
**Why it matters**: unblocks the configurable potential formula feature (still under discussion), which can then consume per-request ensemble data without node state.
**Next immediate action**: user approval of the plan and answers to (a)/(b); then implement on a new branch (e.g. `fix/future-potentials-per-request`).

## Previous Task (context preserved)
**(Superseded 2026-10-14 by the future_potentials plan above; the release below is complete.)**
**KATO v6.4.1 RELEASED (PATCH) -- 2026-10-13. COMPLETE.** Includes the session prediction settings plumbing fix (DECISION-049).

**Release**: PR #17 (`fix/session-prediction-config`, fix `2b9bf51`) merged to `main` as `32897c3`; CI passed (lint/security, unit tests). `378f920` docs(changelog) promote Unreleased to 6.4.1; `02614ea` chore: bump version to 6.4.1 (`./container-manager.sh patch`); tag `v6.4.1` pushed; image `ghcr.io/sevakavakians/kato:6.4.1` built and pushed. GitHub release https://github.com/sevakavakians/kato/releases/tag/v6.4.1.
**Contents**: session `rank_sort_algo` is honored; observe-path predictions (`/sessions/{id}/cognition-data`) use session settings; the cross-session settings race on the shared processor is removed (no processor state mutated, no locks); per-session `PatternSearcher` LRU cache (DECISION-049).
**Gate**: 885 passed / 1 skipped / 2 pre-existing unrelated failures (`test_concurrent_session_modifications`, identical on `main`; `test_metrics_collection_after_requests`, flaky), run 2026-10-13 against source on :8011.
**Deployment (2026-10-14, with user approval)**: `deployment/` stack updated to 6.4.1. Untracked local `deployment/docker-compose.override.yml` pin changed `ghcr.io/sevakavakians/kato:6.4.0` -> `:6.4.1`. Pulled image `sha256:841f798b874c581126c21c090768d46d98746a5f18da0076e404877e6b44d1bc`, label version 6.4.1. Only the kato container was recreated (`docker compose up -d --no-deps kato`); kato-dashboard, kato-clickhouse, kato-redis, kato-qdrant untouched (up 43h). kato healthy, /health shows 875 active sessions after restart; Redis DBSIZE 2831 before and after (data preserved; REDIS_PERSISTENCE=true). Live verification on :8000 (stdlib script, test node `test_verify641_1791984800`: EXACT [[a],[b],[c]] learned once, COMMON [[a],[m],[n],[b],[d]] learned 3x, STM [[a],[b]]): `rank_sort_algo` potential vs frequency gave opposite orderings; 20 concurrent requests each for max_predictions=1 and 10 on one node, plus 40 interleaved, always returned 1 and 2 predictions respectively (no cross-session leakage); observe path (`/sessions/{id}/cognition-data`) with max_predictions=1: frequency returned COMMON (freq 3), potential returned EXACT (freq 1). Test nodes `test_verify641_1791984800` and earlier `test_issue15_*` were purged/confirmed gone on 2026-10-14 (see below).
**ENVIRONMENT BLOCKER -- RESOLVED 2026-10-14 (with user approval)**: the old `venv/` (linked to the removed Homebrew python@3.13) was moved aside, then deleted. New `venv/` created with /usr/local/opt/python@3.14/bin/python3.14 (Python 3.14.2), installed from requirements.txt + tests/requirements.txt (the files run_tests.sh uses); `pip check` clean. Verified: `./run_tests.sh --no-start --no-stop tests/tests/unit/test_session_prediction_settings.py` -> 17 passed in 27.77s against the :8000 deployment (6.4.1); fixtures clear their nodes on teardown, no new nodes left behind. Local test runs are available again.
**Test-node purge (2026-10-14, with user approval) -- DONE**: `test_verify641_1791984800` purged via the API (session on the node, `POST /sessions/{id}/clear-all`, session deleted); kato.patterns_data and kato.patterns_metadata have 0 rows for kb_id `test_verify641_1791984800_kato`, no Redis keys left under that prefix. `test_issue15_*` no longer existed anywhere (no rows in patterns_data, patterns_metadata, pattern_stats, lsh_buckets; no Redis keys matching *issue15*; no Qdrant collection); nothing to purge. Its name was `test_issue15_<8 hex>` with a random suffix, so it could not be identified more precisely.
**Next immediate action**: Follow-up: `future_potentials` node-level shared state (SPRINT_BACKLOG item 11), a prerequisite for the configurable potential formula feature; that feature is still under discussion (open decision: pruning behavior when a formula uses post-pruning metrics). Other candidates unchanged (24h staging soak, per-session `sort_symbols` P2, SPRINT_BACKLOG items 9-10). Archive: `completed/bugs/2026-10-13-session-prediction-settings-plumbing.md`, `completed/features/2026-10-13-kato-v6.4.1-release.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-13 by the v6.4.1 release above; the prediction settings fix below is now merged and released.)**
**Session prediction settings plumbing -- IMPLEMENTED and VERIFIED 2026-10-13; NOT COMMITTED, no PR. Branch `fix/session-prediction-config` (DECISION-049).** Awaiting user approval to commit + open PR; then PATCH release (6.4.1).

**Problems found and fixed**:
1. Session `rank_sort_algo` was accepted and stored but never read; ranking always used the node default (`PatternProcessor.rank_sort_algo` from env).
2. The observe path (`ObservationProcessor` -> `PatternProcessor.predict_from`) passed no session config, so observe-time predictions (served via `/sessions/{id}/cognition-data`) used node defaults for `recall_threshold`, `max_predictions`, `use_token_matching`, `rank_sort_algo`, filter pipeline, fuzzy matching and `affinity_emotive`.
3. `get_predictions_async` applied session settings by swapping `self.patterns_searcher` and `self.max_predictions` on the node-shared processor around an await, then restoring. Concurrent sessions on one node could run with each other's settings, and interleaved restores could leave the processor stuck with one session's `max_predictions` (observed on the deployment :8000 for a test node: stuck at `max_predictions=1`).

**Fix** (settings are stored in the session config and not sent per request; the server hands the stored config to the prediction code as an in-process argument): new `PredictionSettings` NamedTuple (`searcher`, `max_predictions`, `rank_sort_algo`, `use_token_matching`) resolved per request by `PatternProcessor._prediction_settings(config)` and passed down `predictPattern` / `_single_symbol_candidates` / `_compute_affinity_weights`; `predict_from` takes `config`; the observation processor passes it. No processor state is mutated (no locks added).
**Per-session searcher cache**: a session's `PatternSearcher` is cached per session id in `PatternProcessor._session_searchers` (bounded LRU, `SESSION_SEARCHER_CACHE_SIZE = 1024`), reused until the session config changes (fingerprint of `get_config_only()`), never shared between sessions (per-request working state; requests serialized by the session lock). `PatternSearcher.release_request_data()` runs after each request so the cached searcher holds only configuration (the filter executor's `patterns_cache` would otherwise accumulate the whole node under the default empty `filter_pipeline`). Measured: construction ~144 us plus a metadata router per build; live check: 15 predicting requests in one session built 1 session searcher (previously one per GET /predictions).
**Files**: `kato/workers/pattern_processor.py`, `kato/workers/observation_processor.py`, new `tests/tests/unit/test_session_prediction_settings.py`, `CHANGELOG.md` (Unreleased, Fixed).
**Verification**: new test file, 17 tests (11 pure unit including 7 cache tests, 6 end-to-end), all pass against source on :8011. The 4 end-to-end tests that check session settings (`rank_sort_algo` ordering on GET /predictions, observe-path settings, two sessions on one node, concurrent `max_predictions`) FAIL against released 6.4.0 on :8000, confirming they catch the bug. Full serial suite (source on :8011, with the per-session searcher cache, 2026-10-13 10:05-10:14 EDT): 885 passed, 1 skipped, 2 failed, both pre-existing and unrelated. `tests/tests/integration/test_session_management.py::TestSessionErrorHandling::test_concurrent_session_modifications` also fails on `main` (verified earlier, 3/3). `tests/tests/api/test_monitoring_endpoints.py::TestMonitoringEndpoints::test_metrics_collection_after_requests` is a flaky server-wide request-counter assertion (e.g. `assert 14745.0 > 14745.0`); rerun 3x in isolation: 1 passed, 2 failed, same as before the change.
**Known remaining, related, NOT fixed**: `PatternProcessor.future_potentials` is still node-level shared state written per request and read by the predictions endpoint after the await, so concurrent sessions on one node can see each other's `future_potentials`. Logged as follow-up 11 in SPRINT_BACKLOG.md. It is also a prerequisite for the proposed configurable potential formula feature (still under discussion; open decision: pruning behavior when a formula uses post-pruning metrics).
**Next immediate action**: user approval to commit + open PR; then PATCH release 6.4.1; archive is at `completed/bugs/2026-10-13-session-prediction-settings-plumbing.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-13 by the session prediction settings fix above.)**
**KATO v6.4.0 RELEASED (MINOR) -- 2026-10-12. COMPLETE.** Includes the issue #15 fix (DECISION-048).

**Release**: PR #16 merged to `main` as `5252143` (fix `81f408d`, planning `e730e96`; issue #15 closed automatically); `eee775a` docs(changelog) promote Unreleased to 6.4.0; `dbd47bd` chore: bump version to 6.4.0; tag `v6.4.0`. GitHub release https://github.com/sevakavakians/kato/releases/tag/v6.4.0 (with deployment bundle). Images `ghcr.io/sevakavakians/kato:6.4.0`/`:6.4`/`:6`/`:latest` published (container-manager.sh exited 0; `:6.4.0` and `:latest` verified in the registry as the same image, id `sha256:434ca6943d6ddb347a95898285b0254b8cc5a1a31ea4f76ba11b0237c9214692`, version label 6.4.0; `:6.4` and `:6` pushed in the same run, not checked directly). GitHub release assets `kato-deployment-v6.4.0.tar.gz` and `kato-0.1.1.tgz`.
**Contents**: single-symbol candidate selection matches the symbol anywhere (`has(token_set, symbol)`); new prediction fields `event_cohesion` and `onset_alignment`; `onset_alignment` enters `potential` and top-K pre-prune only for single-event STMs.
**Gate**: 868 passed / 1 skipped / 2 unrelated failures (`test_concurrent_session_modifications`, identical on `main`; `test_metrics_collection_after_requests`, flaky).
**Environment note**: `deployment/` stack restarted on 6.4.0 via `./kato-manager.sh start`: all five containers healthy (kato, kato-dashboard, kato-clickhouse, kato-redis, kato-qdrant); kato runs image `sha256:434ca694...`; Redis data preserved (769 active sessions after restart). Untracked local `deployment/docker-compose.override.yml` pin changed 6.3.1 -> 6.4.0. Issue #15 repro verified live on :8000: lone A, B, C each return `[[A,B,C],[marker]]` with present `[[A,B,C]]` and onset_alignment 1.0; lone marker returns it with past `[[A,B,C]]`, onset 0.5; Z returns nothing.
**Next steps (all optional)**: (1) benchmark single-symbol candidate volume on a large node; (2) OPEN QUESTION, user undecided: whether `event_cohesion` should enter `potential`, pending a ranking benchmark; (3) validate onset weighting on a real corpus; (4) earlier candidates unchanged (24h staging soak, per-session `sort_symbols` P2, SPRINT_BACKLOG follow-ups). Archive: `completed/features/2026-10-12-kato-v6.4.0-release.md`, `completed/bugs/2026-10-12-issue-15-single-symbol-any-position.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-12 by the v6.4.0 release above; its "UNCOMMITTED" status is now merged and released.)**
**Fix GitHub issue #15 -- single-symbol queries omit patterns when the symbol is not first in the first event. IMPLEMENTED and VERIFIED 2026-10-12; NOT COMMITTED (awaiting user approval to commit + open PR). Branch `fix/issue-15-single-symbol-any-position`.**

**Status (2026-10-12)**: All six plan steps done in the working tree; nothing committed, no PR.
- Code: `kato/workers/pattern_processor.py` (single-symbol selection via `has(token_set, symbol)`, any position; `onset_alignment` added to `potential` and `_pre_potential` only for a single non-empty-event STM); `kato/representations/prediction.py` (new `event_overlap_metrics()` helper; Prediction sets `event_cohesion`, `onset_alignment`); `kato/config/session_config.py` and `kato/config/configuration_service.py` (`rank_sort_algo` allowlists).
- Docs: `prediction-object.md` (fields 29/30, potential formula, first-token limitation removed), `users/concepts.md`, `developers/concepts.md`, `glossary.md`, `database-schema.md`; CHANGELOG Unreleased (Fixed/Added/Changed).
- Tests: new `tests/tests/unit/test_single_symbol_any_position.py` (15 tests); `test_single_symbol_from_mid_pattern_is_not_predicted` rewritten as `test_single_symbol_from_anywhere_predicts_the_pattern` (now includes `b`); potential-formula assertions updated in `test_single_symbol_path_parity.py` and `test_predictive_information_e2e.py`; `tests/tests/fixtures/store_diagnostics.py` replays the new predicate.
- Verification (against source on :8011; :8000 deployment untouched): full serial suite 868 passed, 1 skipped, 2 failed, both unrelated: `test_concurrent_session_modifications` (fails identically on `main`, 3/3; concurrent writers to one session are unsupported) and `test_metrics_collection_after_requests` (flaky, 1/3 pass on rerun, request counter). Issue repro: on `main` a lone B/C/marker returned nothing; on the branch all return the pattern with correct segmentation; Z returns nothing.
- **Next immediate action**: user approval to commit + open PR; after merge comment on/close issue #15; then MINOR release. Archive under `completed/bugs/` once committed.

**Original plan and root cause (kept for context):**

**Root cause**: `_single_symbol_candidates` (`kato/workers/pattern_processor.py` ~1200-1216) selects only `first_token = symbol` and re-checks `pattern_data[0][0] == symbol`. Events are sorted, so eligibility depended on alphabetical order inside the first event (`[[A,B,C],[marker]]`: lone `A` matches, `B`/`C` never do). Documented as a "known limitation" (`docs/users/concepts.md:191`, `docs/reference/prediction-object.md:40,48`) but arbitrary and inconsistent with the multi-symbol path. This is the pending-updates item of 2026-09-11 ("first-token-only candidate selection"), previously left open by DECISION-046.

**Plan (DECISION-048; full plan `/Users/sevakavakians/.claude/plans/a-bug-report-has-zippy-stearns.md`)**:
1. Candidate selection matches the symbol anywhere: ClickHouse `has(token_set, symbol)` (existing `idx_token_bloom`); drop the `pattern_data[0][0]` filter; threshold stays 0.0 (applying `recall_threshold` would drop long patterns returned today = regression); keep parameter binding.
2. Two new metrics in `Prediction.__init__` (`kato/representations/prediction.py`): `event_cohesion` = mean over non-empty STM events s of max_j |s∩P[j]|/|s| (position-free, reported only); `onset_alignment` = max_j |s0∩P[j]|/|s0| / (1+j) for first non-empty STM event s0 (computed from `pattern_data`, not `past`).
3. `onset_alignment` enters `potential` and the top-K `_pre_potential` ONLY when the STM has exactly one non-empty event (pre-potential term required: candidate sets are pruned to 3 x max_predictions first). Multi-event rankings unchanged.
4. Add both to `rank_sort_algo` allowlists (`kato/config/session_config.py:~171`, `kato/config/configuration_service.py:~367`).
5. Docs (evergreen, no versions): `prediction-object.md`, `concepts.md`, glossary, `database-schema.md` (`first_token` unused by prediction), stale `_predict_single_symbol_fast` references; CHANGELOG Unreleased (Fixed #15, Added two metrics, Changed single-event `potential`).
6. Tests: new `tests/tests/unit/test_single_symbol_any_position.py`.

**Release impact**: MINOR bump at release time (new prediction fields, ranking change for one-event STMs, more patterns returned).
**Risks to watch**: single-symbol result sets grow (more candidates before pruning); one-event `potential` values change; must not regress multi-event ranking or the DECISION-046 shared tail / retirement barrier; do not add locks.
**(Original next action, now done:** implement, run suites on :8011, docs, CHANGELOG.**)**

## Previous Task (context preserved)
**(Superseded 2026-10-12 by the issue #15 fix above.)**
**KATO v6.3.2 RELEASED (PATCH) -- 2026-10-06. COMPLETE.**

**Release**: `07674e6` docs(changelog) promote Unreleased to 6.3.2; `372f369` chore: bump version to 6.3.2; tag `v6.3.2`. GitHub release https://github.com/sevakavakians/kato/releases/tag/v6.3.2 (assets `kato-deployment-v6.3.2.tar.gz`, `kato-0.1.1.tgz` chart). Images pushed: `ghcr.io/sevakavakians/kato:6.3.2`, `:6.3`, `:6`, `:latest`; verified manifest present and `kato.__version__ == 6.3.2` inside the image.
**Contents**: `c6177b8` fix: pattern-intrinsic metrics (`entropy`, `normalized_entropy`, `global_normalized_entropy`, `tfidf_score`) computed the same way before and after finalize-training (DECISION-047); `c2a2b48` docs: deterministic ML comparison doc, README determinism claims scoped.
**Gate**: full suite against a source build 856 passed / 1 failed / 3 skipped / 1 xfailed. The failure, `test_multimodal_pattern_persistence` (server closed connection mid-request; container neither restarted nor OOM; server logs had rotated), passed 3/3 on rerun and its file 10/10; treated as intermittent (backlog candidate added). The two new entropy parity tests pass; ruff clean.
**Environment note**: on 2026-10-05 the local `deployment` stack (ghcr release image on :8000) was stopped and replaced with the repo stack running a local `kato:latest` build; data volumes kept (Redis 2555 keys, ClickHouse 131 patterns before and after).
**Next immediate action**: none for released work; candidates unchanged (24h staging soak, per-session `sort_symbols` P2, SPRINT_BACKLOG follow-ups). Archive: `completed/features/2026-10-06-kato-v6.3.2-release.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-06 by the v6.3.2 release above; its "UNCOMMITTED / not in v6.3.1" status is now released in 6.3.2.)**
**Entropy-metrics prediction-time fallback vs finalize-training parity -- 2026-10-05. COMPLETE, VERIFIED, UNCOMMITTED (CHANGELOG "Unreleased"; not in v6.3.1).**

**Trigger**: an external reviewer claimed the `hamiltonian` / `grand_hamiltonian` metrics are not implemented. FALSE: renamed in `1bbb3ed` to `normalized_entropy` / `global_normalized_entropy` (`kato/informatics/metrics.py`; precomputed in `PatternProcessor.finalize_training`; returned on every prediction).

**Bug found and fixed**: the prediction-time fallback for pattern-intrinsic metrics (`entropy`, `normalized_entropy`, `global_normalized_entropy`, `tfidf_score`) computed over `present` (matched events only); `finalize_training` computes over the whole pattern. Every learn clears stored metrics for the node, so values flipped after finalize-training (Shannon entropy 1.0 vs 1.92). Fallback now uses `prediction['pattern_data']`. Also the fallback's `global_normalized_entropy` read probability 0 for past/future symbols (`symbol_probability_cache` covers only matched+missing); added `_corpus_probability` in `pattern_processor.py`. Both paths now call `metrics.normalized_entropy` / `global_normalized_entropy` (duplicated inline formulas removed; both now always return float). Two wrong docstring examples in `metrics.py` fixed. Docs updated (entropy metrics are of the pattern's symbols, not `present`); CHANGELOG Unreleased entry added (DECISION-047).

**Verification**: new `tests/tests/api/test_entropy_metrics_finalize_parity.py` fails on released 6.3.1, passes on the fix. Full unit+integration+api suite 841 passed / 2 skipped / 1 xfailed (documented multi-worker same-session limitation). 11 caplog errors were a test-invocation artifact (`-p no:logging`); that file passes 17/17 normally.

**Uncommitted files**: `CHANGELOG.md`, `docs/reference/api/predictions.md`, `docs/reference/prediction-object.md`, `docs/users/api-reference.md`, `docs/users/predictions.md`, `kato/informatics/metrics.py`, `kato/workers/pattern_processor.py`, `tests/tests/api/test_entropy_metrics_finalize_parity.py` (new).

**Known follow-ups NOT done (see SPRINT_BACKLOG)**: (1) `tfidf_score` IDF lookup uses `symbol_probability_cache` so pattern symbols outside matched/missing get IDF as if in 1 pattern (both paths equally); (2) three pre-existing failing doctests in `metrics.py` (`compandingFunction`, `conditionalProbability`, `filterRange`); (3) `global_normalized_entropy` probabilities (pattern-member share) do not sum to 1, so it is not a true entropy -- naming/semantics question; (4) testing note: a `deployment` compose project (running `ghcr.io/sevakavakians/kato:6.3.1` with real data) occupies the kato-* container names, so `./start.sh start` conflicts, and `run_tests.sh` detects `KATO_WORKERS` from a container named `kato`.

**Next immediate action**: commit the 8 files above (user's call), then release as PATCH when convenient (behaviour change: entropy-family values on pre-finalize predictions now equal the finalized values). Other candidates unchanged: 24h staging soak with `KATO_RECALL_BOUND_AUDIT=true`; per-session `sort_symbols` P2. Archive: `completed/bugs/2026-10-05-entropy-metrics-fallback-vs-finalize-parity.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-05 by the entropy-metrics parity fix above.)**
**KATO v6.3.1 RELEASED (PATCH) -- 2026-10-05. COMPLETE. Single-symbol prediction path now returns the same prediction as the normal path.**

**RELEASE v6.3.1 (PATCH)**: cut 2026-10-05 via `./container-manager.sh patch`; release commit `31923d2` "chore: bump version to 6.3.1"; tag `v6.3.1` pushed; CI green on `31923d2`. Images verified: `ghcr.io/sevakavakians/kato:6.3.1`, `:6.3`, `:6`, `:latest`. GitHub release: https://github.com/sevakavakians/kato/releases/tag/v6.3.1. Versions consistent at 6.3.1 across `pyproject.toml`, `kato/__init__.py`, `charts/kato/Chart.yaml` (appVersion). `deployment/docker-compose.override.yml` (gitignored, local) re-pinned from `kato:latest` to `ghcr.io/sevakavakians/kato:6.3.1`; published image verified with 52 tests (21 single-symbol parity + 17 purge + 14 retirement), all passing; service reports `info.version` 6.3.1. Release gate: full suite 855 passed / 3 skipped / 1 xfailed / 0 failed, ruff and bandit clean, against an image rebuilt from HEAD.

**Main fix (`c39ffa1`, DECISION-046)**: the single-symbol fast path computed its own metrics and returned early, so one-symbol predictions lacked FOURTEEN fields the normal path returns (`predictive_information`, `confluence`, `entropy`, `normalized_entropy`, `global_normalized_entropy`, `itfdf_similarity`, `tfidf_score`, `pattern_probability`, `bayesian_prior`, `bayesian_likelihood`, `bayesian_posterior`, `weighted_strength`, `type`, `sequence`) and THREE it did return disagreed: `potential` (the ranking key; lacked the `itfdf_similarity` term, so a provisional pre-potential was shipped as final), `snr` (`m/(m+x)` vs `(2m-x)/(2m+x)`; identical when no extras, which is why smoke tests never caught it), `evidence` (different divisor). Root cause: hand-rolled prediction construction, a second copy of every formula. **Fix**: the fast path is now candidate SELECTION only (`_single_symbol_candidates`, builds Predictions via the shared constructor); `predictPattern` runs one shared tail for both strategies. Speed unchanged (it came from skipping the filter pipeline). `future_potentials` now populated for one-symbol states. **Retirement barrier moved** into the shared tail (after selection, before pruning) -- the fast path applied it inside the metrics loop that was removed, so retired patterns would have resurfaced for one-symbol states only; caught before commit.

**Behaviour change (CHANGELOG "Changed")**: one-symbol predictions no longer include `pattern_data` or `length`. No other prediction ever did; `sequence` carries byte-identical content on every path. PATCH, not MAJOR (fields existed only on the anomalous path; a client relying on them was already broken for 2+ symbol STMs).

**Verification**: parity vs a parent-commit build -- only the single-symbol probe changed, 13 multi-symbol probes byte-identical; `potential` 2.125 -> 3.125, exactly 1.0 = that prediction's `itfdf_similarity`; field sets identical (35 each); formulas match to 1e-9. New `tests/tests/api/test_single_symbol_path_parity.py` (21 tests, one per missing field plus retirement barrier, formulas, `future_potentials`, segmentation, determinism).

**Also in 6.3.1**: (a) last GPU-doc references removed (`developers/README.md`, `code-organization.md`, `benchmarks/README.md`; untracked `tests/tests/gpu/` of stale `__pycache__` deleted; Qdrant's own GPU support kept). (b) Four wrong endpoint claims in docs corrected (`043d9e8`) plus 84 broken doc references repaired down to 2 deliberate (the second, a gpu/ reference, was removed afterwards, leaving 1). (c) Evergreen documentation policy (`0acd9da`): release versions live only in `CHANGELOG.md` and `planning-docs/`; recorded in `docs/developers/contributing.md` and referenced from `CLAUDE.md`.

**CORRECTION**: an earlier note suggested the `docs/developers/gpu/` deletion (`df9a76a`) might have been accidental. WRONG. `CHANGELOG.md` records it under "### Removed" for v6.1.0 (nothing outside `kato/gpu/` imported it; 34 tests skipped everywhere; encoder written for the MongoDB layer removed in v3.0), and the user confirmed it ("Get rid of the GPU docs"). Not a bug; any item about restoring the docs is closed.

**Open items (accurate as of release)**:
1. DONE -- three git stashes dropped 2026-10-02 at the user's instruction.
2. STILL OPEN -- per-session `sort_symbols` P2 (CLAUDE.md), untouched: setting stored but inert because `ObservationProcessor` is built once with the node's `pattern_processor.sort`; fixing changes pattern hashes for anyone relying on the shared default.
3. STILL OPEN -- single-symbol fast path's first-token-only candidate selection (pending-updates, 2026-09-11). DECISION-046 changed what happens after selection, not what is selected.
4. Doc references: one deliberate broken reference remains (a `MIGRATION_v4.md` link inside a fenced example changelog, legitimate); the `gpu/` one is removed.
5. Prior top priority unchanged: 24h staging soak with `KATO_RECALL_BOUND_AUDIT=true`.

**Next immediate action**: none for released work; candidates are the 24h staging soak, or the per-session `sort_symbols` fix (needs pattern-hash migration thought). Archives: `completed/features/2026-10-05-kato-v6.3.1-release.md`, `completed/bugs/2026-10-05-single-symbol-path-parity.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-05 by v6.3.1 above.)**
**Pattern Purge Merged and RELEASED as v6.3.0 -- 2026-10-01. COMPLETE. Retirement lifecycle finished. PR #6 collaboration fully closed out.**

**RELEASE v6.3.0 (MINOR)**: cut 2026-10-01 via `./container-manager.sh minor`; release commit `5684a56` "chore: bump version to 6.3.0"; tag `v6.3.0` pushed. Images verified in the registry: `ghcr.io/sevakavakians/kato:6.3.0`, `:6.3`, `:6`, `:latest`. GitHub release: https://github.com/sevakavakians/kato/releases/tag/v6.3.0. Version 6.2.0 -> 6.3.0 in `pyproject.toml`, `kato/__init__.py`, `charts/kato/Chart.yaml` (appVersion), all consistent; no stale 6.2.0 outside CHANGELOG history. MINOR correct (new endpoint, backward-compatible). CI green on `5684a56` and every commit leading to it. Published image verified by deploying it and running the 31 lifecycle tests (17 purge + 14 retirement) against it, not just the local build; all passed. `deployment/docker-compose.override.yml` (gitignored, local only) re-pinned from `kato:latest` back to `ghcr.io/sevakavakians/kato:6.3.0`.

**Two additional fixes in 6.3.0**: (1) `7914db1` fix(clickhouse): keep purge table names out of interpolated statement text -- Bandit B608 had failed the lint job on main (merge `916f4c0` was CI-red); fixed by writing the two table names literally instead of interpolating through a loop, not by `nosec`. (2) `fc32c52` fix(api): stop querying the shared ClickHouse client off the event loop -- CLOSES the `kato_ops.py:99` P2; the `asyncio.to_thread` was REMOVED entirely rather than given a dedicated client, because it existed only since `flush_async_insert_queue()` used to sleep 0.5s without the FLUSH privilege; it no longer sleeps, so the justification lapsed while the hazard remained. Verified with 12 concurrent `/patterns/count` requests, all 200.

**PR #6 closed out**: closed 2026-10-01 as fully absorbed; closing comment (issuecomment-5937318293) maps each half of the branch to its release and Brian's commit on main, explains why the branch was re-cut rather than merged, withdraws the three incorrect blockers (1, 3, 8) plus two sub-claims, and lists five additional defects found in the purge half. Remote branch `codex/kato-reliability-vector-modes-20260918` DELETED; `git branch -a` shows only `main` and `origin/main`; no open PRs. Brian's six commits on main: `01d3990`, `12a0cb6`, `9da9d82` (v6.1.0); `dcc539d`, `6bb38a9` (v6.2.0); `0d66947` (v6.3.0).

*(Section below is the pre-release record of the purge merge; its "open items" are now resolved as noted.)*

Merged as `916f4c0` (released in v6.3.0) (merge of `feat/pattern-purge`, branch deleted locally). Commits: `0d66947` (Brian <briank.reed@icloud.com>) feat purge + unwind statistics; `6d51826` tests; `11a1fe6` docs (also documents endpoints 6.2.0 left out). Completes the half of collaborator PR #6 that v6.2.0 left; PR #6 has since been closed and its branch deleted (see above).

**What shipped**: `POST /sessions/{id}/patterns/purge` (optional `pattern_ids` 1-1000, `max_patterns` 1-10000 default 1000; returns `completed`/`partial`/`nothing_to_purge`, `purged[]`, `failed{}`, `remaining`). Only retired patterns purgeable; resumable, idempotent, per-pattern error isolation. Tombstone state machine retired -> prepared -> redis_cleaned -> purged. Three Redis Lua scripts for atomic counter reversal; `PER_PATTERN_KEY_SUFFIXES`; per-pattern affinity ledger at learn time; ClickHouse `purge_patterns`/`wait_until_absent`/`patterns_still_present`/`invalidate_precomputed_metrics`; `OptimizedConnectionManager.build_clickhouse_client()`.

**Key decisions (DECISION-045)**: Redis reversed before irreversible ClickHouse delete; deletion confirmed by read-back, not `mutations_sync` (false UNFINISHED under concurrency; API suite 80s -> 17s); tombstone survives purge (else re-learn undoes it; learn still 409); entropy invalidated node-wide, all three columns together; pre-ledger affinity reversed from a clamped estimate; no locks (Lua atomicity).

**Verification**: full suite 834 passed / 3 skipped / 1 xfailed / 0 failed (652s); prediction parity vs main IDENTICAL across 23 predictions (21 with emotives); 30 real-Redis arithmetic tests; 17 request-level tests.

**Correction**: earlier concern that Brian's vector work affected emotives/affinity was investigated and DISPROVEN (`9da9d82` has no affinity/emotives references; merge-base..main diff of `knowledge_base.py` shows none; ledger proven purely additive by `test_ledger_does_not_change_affinity_values`).

**Open items (status as of release)**:
1. DONE -- `kato_ops.py:99` shared-client concurrency P2: fixed in `fc32c52` (6.3.0).
2. DONE -- 6.3.0 MINOR released.
3. DONE -- PR #6 closed, branch deleted.
4. DONE (2026-10-02, at the user's instruction) -- three old git stashes were dropped (formerly: not dropped; user had not decided): `stash@{0}` (2026-04-21, "multi-worker attempt - reverting to start fresh", 11 files/141 insertions, superseded since multi-worker uvicorn shipped; `KATO_WORKERS` is in both compose files); `stash@{1}` (2025-08-28, three .pyc files only); `stash@{2}` (2025-08-27, two log files only). All assessed worthless/superseded; recommendation to drop all three given, awaiting user.
5. STILL OPEN -- per-session `sort_symbols` inert P2 (CLAUDE.md), untouched by this work.

**Next immediate action**: user decision on dropping the three stashes; otherwise prior top priority (24h staging soak with `KATO_RECALL_BOUND_AUDIT=true`). Archive: `completed/features/2026-10-01-pattern-purge.md`.

## Previous Task (context preserved)
**(Superseded 2026-10-01 by Pattern Purge above; its 'Still open: PR #6 physical purge' item is now DONE.)**
**Three Items Merged and Released as v6.2.0 -- 2026-10-01. COMPLETE. Physical purge (PR #6) remains OPEN.**

**(1) Pattern retirement, re-cut from collaborator PR #6 -- MERGED (PR #14, merge `f3b84ea`).** Six commits; `dcc539d` (registry) and `6bb38a9` (read-path barriers) authored to Brian <briank.reed@icloud.com>, the rest the repo owner's. Node-scoped tombstone registry at Redis `{kb_id}:retired_patterns`; read-path filtering at four exit points (`PatternSearcher.causalBelief`/`causalBeliefAsync`, `PatternProcessor._predict_single_symbol_fast`, `PatternOperations.get_predictions`, `GET /sessions/{id}/cognition-data`); `POST /sessions/{id}/patterns/retire` and `/patterns/un-retire` (1-1000 IDs, with or without `PTRN|`). Hides a pattern without deleting the learned row; tombstones are node-scoped and durable (all sessions on the `node_id`, none on another node, outlives the session). **Does NOT reclaim storage; physical purge is unimplemented.** Re-cut rather than rebased because PR #6 was 40 commits behind with 6 conflicts and merging it would have reverted main (deleted `recall_bounds.py`, re-added `length_filter.py`, restored `recall_threshold = 0`, and broken service startup via `length_min_ratio`). Deliberate changes: un-retire added (the learn-side guard otherwise makes a mistaken retire permanent), IDs validated at the edge (422), re-learn returns 409 via `RetiredPatternError` (based on `KatoV2Exception`, with passthroughs in `learnPattern`/`learn_pattern_from`), barriers cut from 10 call sites to 4, no node-shared state mutated from a session-scoped request. Verified: 583 unit / 129 integration (1 documented xfail) / 70 api (14 new); prediction parity byte-identical; ruff and bandit clean. DECISION-042, DECISION-043. Archive: `completed/features/2026-10-01-pattern-retirement-recut-from-pr6.md`.

**(2) Session-config endpoint normalization -- MERGED (PR #13, merge `ee8f48c`).** `ConfigurationService.normalize_session_config()` now pairs `use_token_matching`/`sort_symbols` on both create and update endpoints; the mismatch warning evaluates the effective pair. **Scope note**: this makes the endpoints agree about a value that currently has no effect -- per-session `sort_symbols` is inert (`kato_processor.py:86` shares `pattern_processor.sort` per node; `observation_processor.py:413` computes an unused value, `# noqa: F841`). That stays the separate open P2 (SPRINT_BACKLOG, identified 2026-09-16), unfixed because it changes pattern hashes. DECISION-044. Archive: `completed/bugs/2026-10-01-session-config-endpoint-normalization.md`.

**(3) Documentation corrections -- MERGED (PR #12, merge `3085cd7`).** 21 files: stale `./start.sh` flags, wrong container names, `PUT` on POST-only endpoints. Docs only.

**Released**: **v6.2.0** (MINOR), cut 2026-10-01 via `./container-manager.sh minor`; changelog `1ae3fe1`, bump `04b1bbd`, tag `v6.2.0`. MINOR because retirement adds endpoints and the config change alters what create *reports* for `sort_symbols` without altering behaviour. Archive: `completed/features/2026-10-01-kato-v6.2.0-release.md`.

**Still open (outstanding)**: **PR #6 -- physical purge.** Ten blockers in its review, including: purge blocks the event loop under the session lock (synchronous clickhouse-connect `mutations_sync=2` ALTERs and Redis SCAN loops); node-shared state assigned from a session-scoped request; `patterns_absent_from_indices` returns `self.filter_executor is None`, made worse by main's long-lived cached executor, so purge reports `partial` for provably-gone patterns; an `ALTER TABLE kato.pattern_stats DELETE` with no name predicate; purge refuses every pattern with pre-branch emotives for want of an affinity ledger, so it does nothing on existing data until a backfill exists. **New requirement created by main since the branch was written**: PR #6's `wait_for_async_insert: 0 -> 1` is superseded by `ensure_visible()` (DECISION-041) and should be dropped, but that turns purge's `flush_if_pending()` calls into no-ops, so a pattern still in ClickHouse's async buffer can be missed by the snapshot read, survive the `ALTER ... DELETE`, pass all three `get_present_*` verification queries, be marked `purged`, then become queryable -- a resurrected pattern with corrupted symbol counters. Purge must call `ensure_visible(...)` before the snapshot and `flush_async_insert_queue()` before verification. Three corrections were posted to PR #6's review: blocker 1's crash path is unreachable (`use_hybrid_architecture` is hard-coded True); blocker 3's premise was wrong (only 2 of 4 lock call sites guard, not 4); blocker 8 returns 200 `status: partial`, not 500.

**Next immediate action**: none for the released work. Next candidate: rework PR #6 as a purge-only change against current main honoring the `ensure_visible()` requirement above; otherwise the prior top priority (24h staging soak with `KATO_RECALL_BOUND_AUDIT=true`). See `project-manager/pending-updates.md`.

## Previous Task (context preserved)
**Four Items Landed on `main` — 2026-09-30. All four MERGED and RELEASED as v6.0.0 -> v6.1.0.**

**(1) Vector modes ported from a collaborator's branch — MERGED.** Author commits `9da9d82`/`12a0cb6`/`01d3990` (Brian Reed <briank.reed@icloud.com>), correction commit `6215504` (Sevak Avakians), merge `6a25b87` (PR #7). Ports the lower-risk half of `codex/kato-reliability-vector-modes-20260918`: session-scoped `vector_event_mode` (`neighbors_plus_self` default / `self_only`), `vector_search_limit` (1-100), `return_vector_search_results` (opt-in request-local diagnostics), a generation-token metric-cache invalidation (O(keys) scan → O(1)), and a `KATO_DISTRIBUTED_STM_ENABLED=false` opt-out. Three corrections applied on the way in: `vector_search_limit` kept its previous default of 3 rather than rising to 20 — the retrieved IDs become STM symbols and feed the learned pattern's SHA1, so raising it would make an existing corpus non-comparable (**DECISION-040**); `sorted(set(...))` instead of `list(set(...))` for vector symbols, since set order varies with `PYTHONHASHSEED`; a non-finite search score no longer raises out of the diagnostics builder. Deliberately NOT merged, still under review in PR #6: pattern retirement/purge lifecycle, `single_symbol_match_mode` (inert/leaks across sessions as written), `wait_for_async_insert: 0 → 1`. Verified: 521 unit / 127 integration / 49 api, prediction parity byte-identical to v6.0.1. Archive: `planning-docs/completed/features/2026-09-30-vector-modes-ported-from-collaborator-branch.md`.

**(2) CI fixed — MERGED.** Commit `a264dc2`, merge `7c7e2c0` (PR #8). The unit job started Redis/Qdrant/ClickHouse but never started KATO, so 291 tests skipped and 10 in `test_error_handling.py` failed on connection-refused — CI had been red on every commit for 9 days, ~59 minutes. Now starts uvicorn and waits for `/health`: 10 failed/220 passed/291 skipped in 58m37s → 521 passed, nothing skipped, in ~2 minutes. Two non-obvious settings: `REDIS_ENABLED=true` required (without it every observe returns 500 while `/health` and session creation still succeed), `KATO_WORKERS` pinned to 1 (worker-dependent test gates need it). Archive: `planning-docs/completed/bugs/2026-09-30-ci-unit-job-never-started-kato-service.md`.

**(3) patterns_data async_insert visibility race fixed — MERGED.** Commit `c050119`, merge `92a977c` (PR #9). Closes the P2 backlog item ("patterns_data async_insert visibility race", open since 2026-06-18) and the related dead-no-op tech-debt item. Cause: read paths called `flush_if_pending()`, which drains only the client buffer (permanently empty at `batch_size=1`), so it did nothing; the row sits in ClickHouse's server-side async buffer, whose delay *increases* under load. Confirmed from the server log: the same query returned "No patterns found" then "Found 1 patterns" 182ms later. Fix: `ClickHouseWriter.ensure_visible(stats_version)` drains the server queue, gated on the Redis `{kb_id}:stats:version` stamp (written after the insert enqueues, shared across uvicorn workers). Wired in at `predictPattern` and `getPattern`. **DECISION-041**: gate on the stats version rather than switch `patterns_data` to `wait_for_async_insert=1`, since the blanket option pays cost on every learn, not just ones followed by a read. Cost: +5.7ms median only on a prediction following a learn; unchanged otherwise. Reproducer 15/15 passing after (failed within ~5 attempts before). Prediction output byte-identical. Known limits (accepted, not closed): a microsecond residual window between the insert and the version bump; redundant server-global drains under concurrent multi-node learning (2,197 in a 5-min load test). Archive: `planning-docs/completed/bugs/2026-09-30-patterns-data-async-insert-visibility-race-fixed.md`.

**(4) Test pattern accumulation fixed — MERGED (PR #10, branch `fix/test-pattern-accumulation`, commit `038057c`, merge `40c2119`; included in v6.1.0).** Sessions were cleaned between runs but learned patterns never were, so every run left its corpus behind permanently: 17,869 patterns on the dev stack, nearly all dead test data. Root cause: `generate_unique_node_id` in `test_database_persistence.py` emitted `<descriptive>_<8 hex>`, carrying none of the test prefixes cleanup matches on. Fixed at source to emit `test_<descriptive>_<8 hex>`. Pre-fix data covered by a closed list of 11 shape-matched prefixes so a real node named e.g. `user_alice` can never be selected. New `tests/tests/fixtures/store_test_cleanup.py`, wired into the conftest session fixture; `KATO_TEST_KEEP_PATTERNS=1` skips it. Only partitions idle for `KATO_TEST_PURGE_QUIET_MINUTES` (default 15) are dropped, so a concurrently running suite isn't clobbered. Steady-state cost ~3s; one-time backlog took 1m42s. Verified: 566 unit / 129 integration / 49 api. Archive: `planning-docs/completed/bugs/2026-09-30-test-pattern-accumulation-fixed.md`.

**Released**: **v6.1.0** was cut 2026-09-30 — version bump commit `a835433` "chore: bump version to 6.1.0", tag `v6.1.0` pushed to `origin/main`; running container is `ghcr.io/sevakavakians/kato:6.1.0`. It covers all four items above plus DECISION-039's fixes (committed as `14ea5a8`). `main` has since advanced to `25703d8` (python-client 3.7.0 fix, not in 6.1.0; ships in the next release).

**Next immediate action**: none outstanding for this task (PR #10 merged, 6.1.0 released). Next release will carry the python-client 3.7.0 fix (`25703d8`). See `project-manager/pending-updates.md`.

## Previous Task (context preserved)
**examples/python-client.py (KATOClient) 3.7.0 — COMPLETE, VERIFIED LIVE, COMMITTED and MERGED (2026-09-30).**

**Correction note**: an earlier revision of this section said the work was "lost" and must be reimplemented. That was a mistake. The work was committed as `289820a` "fix(examples): keep client config updates across session recreation" on a separate branch (built without touching the other worker's checked-out branch), merged into `main` as `25703d8` and pushed to `origin/main`; the branch has since been deleted. It was absent from the working tree only because it had not been merged yet. **Not in the v6.1.0 release** (tagged at `a835433`, before the merge); ships in the next release. The 6.1.0 changelog does not claim it, which is correct.

**Bug fixed**: `update_session_config()` sent config to the server but did not store it in `self._session_config`, so auto-recreation after a 404 re-applied only constructor settings and runtime settings such as `vector_search_limit` silently reverted to defaults (3), changing identities of later vector-learned patterns. Accepted updates are now merged into `self._session_config`; rejected updates are not remembered. Constructor params added: `vector_search_limit` (3), `vector_event_mode` (`'neighbors_plus_self'`), `return_vector_search_results` (False), sent only when non-default.

**Live verification (2026-09-30, running kato:6.1.0 container, throwaway node cleared afterwards), 9/10 checks passed**: constructor vector params applied; runtime updates applied; after server-side session deletion the client recreated the session and it kept both constructor and runtime config; the observe on the recovered session used the updated `vector_search_limit` (`requested_limit` 9); an invalid update (`vector_search_limit` 999) got HTTP 400 and was neither remembered nor applied. The one failing check (STM recovery) exposed the limitation below.

**Known limitation (pre-existing, supersedes the earlier "STM replay drops vectors/emotives/metadata" note)**: STM recovery never works on real expiry. `_recreate_session_with_state_recovery` reads the old session's STM, but that session already returned 404, so the read always fails and the recreated session starts with an EMPTY STM. User decision: correct the docs rather than implement client-side STM caching. Client docstrings and `examples/README.md` now say config is re-applied but the STM is not recovered (that doc correction was uncommitted at the time of writing; code unchanged).

**Next immediate action**: none for this task (commit the docstring/`examples/README.md` correction with the next batch). **Archive**: `planning-docs/completed/bugs/2026-09-30-python-client-session-config-lost-on-recreation.md`.

## Previous Task (context preserved)
**Single-Event vs. Multi-Event Pattern Grouping Investigation — COMPLETE, NOT A BUG, UNCOMMITTED (2026-09-22).**

**What happened**: User suspected KATO might conflate a pattern learned as ONE event with two symbols (`observe(["hello","world"])` → `learn()`) with the same symbols learned as TWO events (`observe(["hello"])`; `observe(["world"])` → `learn()`) — expecting the one-event pattern to report `world` in `missing` after observing `["hello"]`, and the two-event pattern to report it in `future`. Verified live against the running KATO 6.0.1 service (`localhost:8000`) with isolated `node_id`s: actual behavior matched the expectation exactly — one event gives `present=[["hello","world"]]`/`missing=[["world"]]`/`future=[]`/`confidence=0.5`; two events give `present=[["hello"]]`/`missing=[[]]`/`future=[["world"]]`/`confidence=1.0`. Both patterns coexist in one node and predict independently with no cross-talk; ClickHouse's stored `pattern_data` confirmed the distinct nesting directly. Both cases take the single-symbol fast path (`kato/workers/pattern_processor.py:1035`), which since `e0ee17d` (DECISION-028) shares the same `segment_by_alignment()` used by the general path. **Decision**: DECISION-039 in `planning-docs/DECISIONS.md`. **Closed as NOT A BUG.**

**Real defects found and fixed instead**: (1) a genuine test-coverage gap — this exact comparison, including the single-symbol-observation-against-single-event-pattern case, was never directly tested; added 4 tests to `tests/tests/unit/test_multi_symbol_event_predictions.py`. (2) Wrong docstrings in `kato/workers/pattern_processor.py:318` and `kato/workers/pattern_operations.py` (2 places) — claimed patterns "shorter than two events" aren't learned; the actual guard (`len(pattern) <= 1`) counts symbols, not events. Corrected. (3) Wrong examples in `docs/users/concepts.md` — one showed a prediction for an observation (`[['B']]` against `[['A'],['B'],['C']]`) that actually returns no prediction at all (fast-path first-token-only restriction); two others showed flat `missing`/`extras` instead of the actual nested, event-aligned form. Corrected against live output; added a note on event grouping. (4) `docs/reference/prediction-object.md` had one example with flat `missing` contradicting the nested form shown elsewhere in the same file. Corrected; added a note on the event-grouping distinction. (5) Cosmetic API bug: `kato/api/endpoints/sessions.py:504` built its learn-response message from `len(session.stm)` *after* the STM had been replaced with the post-learn remainder, so every learn reported "from 0 events" — fixed by capturing the count before learning. **Not yet verified at runtime** — the live deployment serves `ghcr.io/sevakavakians/kato:6.0.1` from `deployment/docker-compose.yml` and was not rebuilt/restarted (26h uptime, 191 active sessions at time of investigation).

**Verification**: full unit suite `./run_tests.sh --no-start --no-stop tests/tests/unit/` → **492 passed** in 319s. No product behavior changed apart from the API response message text.

**Commit status**: **UNCOMMITTED.** 6 files modified: `docs/reference/prediction-object.md`, `docs/users/concepts.md`, `kato/api/endpoints/sessions.py`, `kato/workers/pattern_operations.py`, `kato/workers/pattern_processor.py`, `tests/tests/unit/test_multi_symbol_event_predictions.py`.

**Next immediate action**: commit the working tree, then rebuild and redeploy to verify the cosmetic API-message fix at runtime (low urgency — cosmetic only). See `project-manager/pending-updates.md`.

**Archive**: `planning-docs/completed/bugs/2026-09-22-single-vs-multi-event-grouping-investigation-not-a-bug.md`. **Decision**: DECISION-039 in `planning-docs/DECISIONS.md`.

## Earlier Task (context preserved)
**CI ClickHouse Schema Init Failure Fixed — COMPLETE, VERIFIED, COMMITTED and PUSHED, FULLY RESOLVED (2026-09-21).**

**What happened**: The "Unit tests" CI job has been failing since the CI workflow was added — "Initialise ClickHouse schema" exited with curl code 22 (latest failing run `35632623893`). Root-caused empirically against a real `clickhouse/clickhouse-server:24.8` container and found **three stacked bugs**: (1) CI POSTed the whole `init.sql` as one request, but ClickHouse's HTTP interface only executes one statement per request (`Code: 62`); GitHub Copilot's suggested `?multiquery=1` fix was tested and confirmed **not** to work (`Code: 115 UNKNOWN_SETTING` — `multiquery` is a `clickhouse-client` CLI flag, no HTTP equivalent exists); (2) the CI clickhouse service had no configured user, so every request failed `Code: 516 AUTHENTICATION_FAILED`; (3) **latent production bug** — the Helm chart's bootstrap hook (`charts/kato/scripts/bootstrap.py`) split `init.sql` on `;` and dropped every fragment starting with `--`, which silently collapsed all 8 statements (each sitting under a comment block) down to 3 broken ones. **The Helm bootstrap Job has never successfully applied this schema in any real deployment of the chart.** **Decision**: DECISION-038 in `planning-docs/DECISIONS.md`.

**What changed**: `config/clickhouse/init.sql` (+ its two byte-identical mirrors `deployment/config/clickhouse/init.sql`, `charts/kato/scripts/init.sql`) — all tables database-qualified (`kato.patterns_data` etc.), `USE kato;` removed (a per-statement HTTP applier has no session, so `USE` from one request never affects the next). New `scripts/apply_clickhouse_schema.py` — stdlib-only, waits for `/ping` with explicit timeout failure, splits and POSTs statements one at a time, surfaces ClickHouse's real error body on failure instead of a bare curl exit code. `.github/workflows/ci.yml` — schema step now runs the new script (`--wait 60`); clickhouse service gets `CLICKHOUSE_SKIP_USER_SETUP: '1'` (CI-only; compose uses `users.xml`, the chart uses secrets, neither needed a change). `charts/kato/scripts/bootstrap.py` — splitter replaced with a shared-rule, comment-aware `split_statements()`; kept in lockstep with the script above by a shared test rather than a shared import, since `bootstrap.py` is vendored into a Helm ConfigMap with no access to the rest of the repo. New `tests/tests/unit/test_clickhouse_schema_init.py` (9 tests) — both splitters yield all 8 statements, each table created exactly once, schema fully qualified with no `USE`, and the two `init.sql` mirrors match the canonical file byte-for-byte.

**Verification**: both appliers run end-to-end and idempotently against a real ClickHouse 24.8 container — 4 tables in `kato`, 3 data-skipping indexes, 0 tables leaked into `default`. Full local unit suite: **488 passed**, 0 failed. `ruff check kato/ tests/ benchmarks/` clean.

**Commit status**: **COMMITTED and PUSHED.** Commit `3706e73` "fix(ci): apply the ClickHouse schema one statement per request" on branch `main` (previous HEAD `80901c5`), pushed to `origin/main`. The commit contains exactly the 7 source/config/test files: `.github/workflows/ci.yml`, `charts/kato/scripts/bootstrap.py`, `charts/kato/scripts/init.sql`, `config/clickhouse/init.sql`, `deployment/config/clickhouse/init.sql`, `scripts/apply_clickhouse_schema.py`, `tests/tests/unit/test_clickhouse_schema_init.py` (planning-docs changes committed separately). The push triggered CI run `35650420692` (in progress as of this update; the Helm Chart workflow on the same SHA already passed).

**Next immediate action**: none remaining for this task. The Helm re-bootstrap question is resolved — the user confirmed no live Helm deployments of this chart exist as of 2026-09-21, so bug #3's defect never actually affected a real deployment; no manual schema re-application is needed anywhere. This is closed because no deployment existed to be harmed, **not** because the old bootstrap logic worked. The first deployment made from this fixed chart will apply the schema correctly. See `project-manager/pending-updates.md` (RESOLVED). Planning-docs recording this fix were themselves committed as `723fc3c` "docs(planning): record the CI ClickHouse schema-init fix", pushed to `origin/main`. CI run `35650420692` on `3706e73`: Lint, "Initialise ClickHouse schema", and Import check all green; the unit-test step was still running as of this update.

**Archive**: `planning-docs/completed/bugs/2026-09-21-ci-clickhouse-schema-init-multi-bug-fix.md`. **Decision**: DECISION-038 in `planning-docs/DECISIONS.md`.

## Previous Task (context preserved)
**KATO v6.0.0 then v6.0.1 Released — COMPLETE and DEPLOYED (2026-09-21, same day as the recall-safe candidate bound work below).**

**What happened**: The recall-safe candidate bound (DECISION-034), previously recorded here as complete-but-unmerged, was merged to `main` and released as **v6.0.0** (MAJOR), then patched same-day as **v6.0.1** after a filter-validation gap and a runtime-messaging standing-rule violation were found during post-release work. Both releases are now deployed. **Decisions**: DECISION-035 (v6.0.0 release + MAJOR bump rationale), DECISION-036 (v6.0.1 release + filter_pipeline validation fix), DECISION-037 (new standing rule: no deprecation/removal notes in runtime messages) — all in `planning-docs/DECISIONS.md`.

### v6.0.0 — MAJOR
Branch `perf/recall-safe-candidate-bound` merged to `main` as merge commit `51f8213`; version bump `419e695`; tag `v6.0.0` pushed. GitHub release: https://github.com/sevakavakians/kato/releases/tag/v6.0.0 (assets `kato-deployment-v6.0.0.tar.gz`, `kato-0.1.1.tgz`). Images `ghcr.io/sevakavakians/kato:6.0.0`/`:6.0`/`:6`/`:latest`, one manifest, distinct from 5.2.0's.

**Bump rationale (MAJOR, user-chosen from a recommendation)**: `docs/maintenance/releasing.md` lists "Remove configuration parameters" as a MAJOR trigger, and this release removes `length_min_ratio`, `length_max_ratio`, and the `'length'` filter name; separately, `recall_threshold=0` was previously valid input and is now rejected — both are silent breaks for a deployment using them. This is a **reversal of the v5.2.0 pattern**, where the user chose MINOR over a MAJOR recommendation (DECISION-033) — here the documented criteria were matched literally instead. See DECISION-035 for the full contrast with DECISION-032/033.

**Content**: this is the recall-safe candidate bound work already fully documented in DECISION-034 and `planning-docs/completed/optimizations/2026-09-21-recall-safe-candidate-bound.md` — not re-documented here, just shipped. Technical summary for continuity: ClickHouse cannot run KATO's scorer (`_lcs_ratio_scorer`, LCS-based; ClickHouse has no LCS function), so a **lossless necessary-condition predicate** (length window + token-overlap count on stored columns) is pushed into ClickHouse instead — it can only drop patterns that provably cannot pass `recall_threshold`, never decide MATCH. On by default (`KATO_RECALL_BOUND_ENABLED`), `LengthFilter` deleted (recall-unsafe), `recall_threshold=0` now rejected.

**Pre-release gates**: ruff clean, bandit 0 findings, pip-audit no known vulnerabilities, suite **659 passed / 3 skipped / 1 xfailed**.

**Fresh-pull verification of the published image**: version `6.0.0`, `recall_bounds` present, `LengthFilter` absent, filter registry `['bloom','jaccard','minhash','rapidfuzz']`, `max_length` at `r=0.1` computes to **114** (not 113 — the float-truncation case from DECISION-034 that would silently drop a pattern scoring exactly at threshold; verifying it in the shipped artifact matters), 0 `.pyc` files shipped.

**Self-caught documentation error** (see `project-manager/patterns.md`): the v6.0.0 release notes as first published claimed the `filter_pipeline` rejection came "with a message naming the filter." That was **asserted without testing and was false** — the create path actually returned 422 citing `recall_threshold`, and the update path returned 400 saying "see server logs." Caught during post-release verification; the published GitHub release notes and `CHANGELOG.md` were corrected to describe v6.0.0's actual (generic-message) behavior, and the underlying defect was fixed in v6.0.1 below. `CHANGELOG.md`'s v6.0.0 entry now carries an explicit blockquote noting the message is generic in 6.0.0 and improved in 6.0.1.

### v6.0.1 — PATCH (same day)
Tag `v6.0.1`, version bump commit `e5a4cd6`, fix commits `c687268` and `23f13e9`. GitHub release: https://github.com/sevakavakians/kato/releases/tag/v6.0.1. Images `ghcr.io/sevakavakians/kato:6.0.1`/`:6.0`/`:6`/`:latest`, one manifest, distinct from 6.0.0's.

**Gates**: ruff clean, bandit 0 findings, pip-audit clean, suite **660 passed / 3 skipped / 1 xfailed**.

**Fresh-pull verification**: version `6.0.1`, `VALID_FILTERS` correct, `max_length` 114, rejection message correct and carrying no deprecation wording, 0 `.pyc` shipped.

**(a) `filter_pipeline` validation gap fixed**: `filter_pipeline` was never validated by `ConfigurationService` at all, so a rejection fell through to `SessionConfiguration.validate()`, which returns a bare `False`. Callers got a generic message naming no field — on the create path, a message actively misleadingly citing `recall_threshold` as an example when the real problem was a filter name. This landed on the single most likely v6.0.0 upgrade failure, since that release removed the `'length'` filter. Both create and update paths now return 400 naming the offending filter and listing the valid ones. The valid-filter list was hoisted into a shared `VALID_FILTERS` constant in `session_config.py` — it had been duplicated between the two validators, which is exactly what let them disagree about which names are accepted.

**(b) New standing project rule — DECISION-037**: **never include information or notes on deprecated or removed functionality in KATO's runtime messages.** Error messages, API response bodies, and log lines state the CURRENT requirement only; what changed, when, and why belongs in the CHANGELOG, never in code or the API. Triggered by a message added this session reading *"Unknown filter(s): 'length'. Valid filters: minhash, jaccard, bloom, rapidfuzz. The 'length' filter was removed in 6.0.0 because it discarded patterns that genuinely matched; remove it from the pipeline. Candidate bounding is now automatic and needs no configuration."* — the second sentence onward was the violation. Five messages corrected (one added this session, four pre-existing), each keeping the actionable half and dropping the commentary:
- `filter_pipeline` rejection: now names the filter and lists valid ones, nothing more.
- Session rehydration warning: "no longer valid" → "outside the permitted range (> 0.0 and <= 1.0)".
- `getPatterns()`/`getPatternsAsync()` `RuntimeError`s: "is deprecated. Hybrid architecture uses..." → "is not supported. Pattern loading runs through...".
- `symbols_kb.update_one()` log warning: "called but is deprecated in hybrid architecture" → "is a no-op; use `increment_symbol_frequency` or `increment_pattern_member_frequency`".
- `/percept-data` and `/cognition-data` response `warning` field: "This endpoint is deprecated. Use /sessions/..." → "Use /sessions/{session_id}/percept-data for session-aware data." (field kept, no schema change; endpoints keep their OpenAPI `deprecated` flag).

**Enforced by test**, not just documented: `test_unknown_filter_is_rejected_naming_the_filter` in `tests/tests/unit/test_session_config.py` fails if a runtime message contains "deprecat", "removed in", "was removed", "no longer", "superseded", or a version number — a machine-checked guard against reintroducing this.

**Deployment state**: `deployment/docker-compose.override.yml` pinned to `ghcr.io/sevakavakians/kato:6.0.1`. Redis `SAVE` taken before recreate; `DBSIZE` 74,568 before and after — no data loss. End-to-end observe/learn/predict verified on the released image (pattern learned, `present=[['alpha'],['beta']]`, `future=[['gamma']]`, frequency and emotives populated), plus confirmation that `recall_threshold=0` returns 400 and `filter_pipeline=['length']` returns 400 with the clean message. Test corpora created during this session's verification work (6,401 patterns across 4 nodes) were cleaned up via the supported clear-all endpoint.

**Top priority next**: ship to staging with `KATO_RECALL_BOUND_AUDIT=true` for 24h before trusting the bound on real corpus shapes no synthetic test anticipated, then turn audit off (promoted from DECISION-034's open items — see `pending-updates.md`).

**Other open items carried forward** (see `SPRINT_BACKLOG.md`): retire the unreachable `r=0` branches (`pattern_search.py:1113-1127`, `prediction.py:228-232`); measure candidate-bound selectivity against real training data (current figures — 0.89% kept at `r=0.1` on a wide-vocabulary corpus, ~112x reduction — are from synthetic corpora; latency measured on a 3,000-pattern corpus with identical prediction counts both ways: wide vocabulary 25.4ms bounded vs 89.5ms unbounded, narrow vocabulary 109.9ms vs 160.8ms); `scripts/benchmark_hybrid_architecture.py` is stale (still imports `pymongo`, removed in v3.0, 9 pre-existing lint errors, likely cannot run). Previously deferred and still open, unchanged: Phase 1c Step B, Phase 2 (`conditional_probability_cached` removal), Phase 3 (match-rate axis + peak-memory reporting), `query_points()` migration, caching `PatternSearcher` between requests, sync clients blocking the event loop, the Python `_lcs_ratio_scorer` holding the GIL, `REDIS_PASSWORD`, dashboard hardening.

**Archive**: `planning-docs/completed/features/2026-09-21-kato-v6.0.0-release.md`, `planning-docs/completed/features/2026-09-21-kato-v6.0.1-release.md`. **Decisions**: DECISION-035, DECISION-036, DECISION-037 in `planning-docs/DECISIONS.md`.

## Previous Task (context preserved)
**Recall-Safe Candidate Bound — COMPLETE and VERIFIED on branch, NOT merged, NOT released (2026-09-21). Superseded same day: merged and released as v6.0.0/v6.0.1 — see "Current Task" above.**

**Branch**: `perf/recall-safe-candidate-bound` — 5 commits (`b0626f8`, `6755dd5`, `935346d`, `9148f3b`, `1313930`), 39 files, +1325/-304. **Merged to `main` same day as merge commit `51f8213` and released as v6.0.0, then v6.0.1 — see "Current Task" above.** **Decision**: DECISION-034 in `planning-docs/DECISIONS.md`. **Archive**: `planning-docs/completed/optimizations/2026-09-21-recall-safe-candidate-bound.md`.

**What this closes**: resolves the candidate-set-bounding discussion the user asked for after v5.2.0 shipped (flagged as the next task here and as the highest-priority item in `project-manager/pending-updates.md`) — now RESOLVED. Also supersedes the long-standing "default `filter_pipeline=[]` causes a full-corpus scan" backlog item (`SPRINT_BACKLOG.md`, `DECISIONS.md` DECISION-030) — that item is now DONE, though the resolution is **not** the one those entries anticipated (see below).

**The core technical decision**: ClickHouse cannot run KATO's scorer (`_lcs_ratio_scorer`, `kato/searches/pattern_search.py:50` — `2*LCS(pattern,state)/(len(pattern)+len(state))`); ClickHouse 26.2 has no LCS function, and its `arrayLevenshteinDistance` is a verified-different metric (one substitution costs 1 under Levenshtein, 2 under LCS). So instead of pushing the scorer down, this pushes down a **necessary condition** computable by counting on stored columns (`length`, `token_set`) — a length window from `LCS<=min(P,L)` and a token-overlap bound from `LCS<=common`. If even the upper bound is below `recall_threshold`, ClickHouse drops the pattern without ever running LCS; every survivor still runs the unchanged Python scorer. ClickHouse never decides MATCH, only CANNOT — which is why output is byte-identical.

**CRITICAL FINDING (inverts the obvious approach)**: exact rational (`Fraction`) arithmetic is **unsafe** here and causes silent recall loss, because `float(0.1) > 1/10` exactly and KATO's scorer is floating point — an exact bound is *stricter* than the float reference it approximates. Naive exact bound: 413 recall losses over a sweep of `r × L × P × M`. Weakened integer bound (`num = floor(Fraction(r) * 1_000_000)`, compared in integers): 0 losses. **Standing rule recorded in DECISION-034: a bound approximating a float reference implementation must never be tighter than that reference.**

**Decisions made (user-explicit)**: (1) on by default, env kill-switch `KATO_RECALL_BOUND_ENABLED` (default `true`) — the bound is lossless, so this isn't a behavior change, and default-off would do nothing to pre-empt the target 100k-1M+ pattern/node scale; (2) `LengthFilter` deleted entirely — it used fixed 0.5x/2.0x ratios independent of `recall_threshold`, was a strict subset of the recall-safe window for `r<=2/3`, and had been silently recall-lossy since it was written (very likely why `filter_pipeline` defaulted to `[]` in the first place); (3) `recall_threshold=0` rejected everywhere (API, session config, env) — it's the one case with no valid bound, so banning it makes the bound unconditionally safe. **Implementation decision**: deliberately not registered as a `filter_pipeline` entry — `execute_pipeline()` swallows filter exceptions with `continue` (`executor.py:182-185`), which for a first-stage failure returns an empty candidate set behind HTTP 200; unacceptable for a deterministic system. Applied intrinsically inside `_get_all_patterns()` instead, with its own fail-open behavior.

**`recall_threshold=0` rejection also fixed two pre-existing bugs**: `POST /sessions` never validated config at all (unlike `POST /sessions/{id}/config`); both session-manager implementations discarded the boolean return from `SessionConfiguration.update()`, so a rejected value silently became the default. Also fixed `rapidfuzz_filter.py`'s `or 0.1` (coerced a legitimate `0.0`) and a `getattr(..., True)` that actually returned `None`. The now-unreachable `r=0` branches (`pattern_search.py:1113-1127`, `prediction.py:228-232`) were deliberately left in place for a follow-up rather than removed in the same change that makes them unreachable.

**Measured results** (verified live): 1,000,000 synthetic patterns, no index assist, 206ms -> 3,925 survivors; wide-vocabulary synthetic corpus at `r=0.1` keeps 0.89% (~112x reduction, 0.42% genuinely match); narrow-vocabulary corpus keeps 82.55% (71.95% genuinely match — little waste there); length window alone keeps 99.77% (worthless without token overlap); live 400-pattern corpus 400->40 candidates, byte-identical predictions; **0 recall violations across 120,000 pattern/STM pairs**. Selectivity numbers are from synthetic corpora (this instance holds only 14,034 test patterns / 471 `kb_id`s) — losslessness is exact and corpus-independent, selectivity is an estimate. `EXPLAIN indexes=1` confirms no schema migration was needed — `ORDER BY (kb_id, length, name)`, `idx_length` (minmax), and `idx_token_bloom` (bloom_filter) already engage.

**Safety mechanisms** (each tested): fails open on query failure; `KATO_RECALL_BOUND_ENABLED=false` kill switch; auto-disabled in character-level mode (`use_token_matching=False`, where the scorer is a character metric the bound can't bound); degrades to the length window alone (not truncation) on an oversized STM token payload; `KATO_RECALL_BOUND_AUDIT=true` shadow-runs the unbounded query and logs violations (live: "360 of 400 dropped, none reachable"); reads `recall_threshold`/`use_token_matching` from `PatternSearcher`'s resolved values, never session config directly.

**Also corrected**: two false comments in `executor.py`/`base.py` claiming nothing user-derived is ever interpolated into statement text — verified false (`clickhouse_connect` does client-side `%`-interpolation with escaping); security conclusion still holds, but escaped values count against `max_query_size`, which is why the STM token array needs a byte budget.

**Testing**: full suite **659 passed / 3 skipped / 1 xfailed** (was 625; +22 `test_recall_bounds.py` mutation-checked losslessness proof, +12 `test_recall_bound_executor.py` safety-mechanism tests). `scripts/check_prediction_parity.py --boundary` adds a corpus placing patterns exactly on the bound's edge (the default corpus can't exercise the bound at all). A fourth and fifth instance of "a verification that could not have failed" were found and fixed in the same pass (a trailing `or True`, then a replacement assertion against a fixture that could never carry the field being checked) — logged in `project-manager/patterns.md`.

**Next task (human decision needed, see `pending-updates.md`)**: merge `perf/recall-safe-candidate-bound` to `main` and decide a release; before fully trusting it against real corpus shapes, run 24h in staging with `KATO_RECALL_BOUND_AUDIT=true` first.

**Also deferred** (see `SPRINT_BACKLOG.md`): retire the unreachable `r=0` branches; measure selectivity against real training data; `scripts/benchmark_hybrid_architecture.py` is stale (imports `pymongo`, removed in v3.0.0) and likely cannot run. Everything already carried forward from v5.2.0 (Phase 1c Step B, Phase 2 `conditional_probability_cached` removal, Phase 3 benchmark axis, dependency upgrade, `REDIS_PASSWORD`, dashboard hardening, single-symbol fast-path semantics, `sort_symbols` bug) remains open, untouched by this work.

## Previous Task (context preserved)
**KATO v5.2.0 Release — COMPLETE and DEPLOYED (2026-09-18).**

**Release**: branch `perf/prediction-path-scaling` merged to `main` as `c67b2b6`; version bump `0034344`; changelog `f7a78af`; tag `v5.2.0` pushed; 0 unpushed commits. Images `ghcr.io/sevakavakians/kato:5.2.0`/`:5.2`/`:5`/`:latest`, digest `sha256:cafeb01bf051` (distinct from 5.1.2's `sha256:490112239e2e`). GitHub release live: https://github.com/sevakavakians/kato/releases/tag/v5.2.0 (assets `kato-deployment-v5.2.0.tar.gz`, `kato-0.1.1.tgz`). **Bump**: MINOR, per `docs/maintenance/releasing.md` ("Performance improvements" = MINOR). This release closes out the `perf/prediction-path-scaling` branch that had been carrying concurrent, uncommitted work since the 2026-09-17 deprecation-warnings pass.

**What shipped** (this session's technical work, see DECISION-032 and `planning-docs/completed/optimizations/2026-09-18-metadata-after-prune-and-cross-worker-determinism.md`):
- **Phase 1a — metadata fetched after top-K pruning**: new `PatternSearcher.attach_pattern_metadata(predictions)` in `kato/searches/pattern_search.py`; `_build_predictions_batch` builds `Prediction` objects with metadata placeholders, attaches real metadata only to survivors of the prune. Converts an O(matched-candidates) metadata-fetch cost into O(`max_predictions * PRUNING_FACTOR`) — a constant (300 by default) independent of corpus size or match rate. Also merges two separate reads of the same ClickHouse rows into one. Closes the "Prune Before Metadata Lookup, Not After" opportunity DECISION-031 identified but deferred.
- **Cross-worker statistics divergence fixed**: a new `stats_version` (nanosecond timestamp, Redis key `"{kb_id}:stats:version"`) gates the per-process symbol cache (`get_all_symbols_optimized(collection, stats_version=...)` in `kato/storage/aggregation_pipelines.py`); the stale unconditional `_global_metadata_cache` was removed entirely. Reproduced pre-fix (a worker stuck at 0.049 vs. the correct 0.025 after another worker's write) and confirmed fixed.
- **Determinism fixes**: three unordered float sums over sets made order-stable (`sorted(set(...))` in `kato/workers/pattern_processor.py`; `symbol in sorted(symbols)` in `kato/informatics/metrics.py`) — removes nondeterminism from float non-associativity combined with per-process string-hash randomization. `rank_predictions()` (DECISION-031) re-confirmed to hold a total ordering on `(metric, name)` at all three call sites.
- **Session leak fix**: the single-symbol fast path now resets `self.future_potentials` before returning.
- **Unchunked-query fix**: `METADATA_QUERY_CHUNK = 500` chunking moved *inside* `get_pattern_metadata_batch` (`kato/storage/clickhouse_writer.py`) so it covers all callers — previously a large `max_predictions` at a second call site could overflow ClickHouse's `max_query_size` (262144 bytes) with the exception swallowed, silently degrading every prediction above the threshold.
- **Security/robustness**: SQL queries parameterized; new `kato/storage/identifiers.py` (`KB_ID_RE`, `PATTERN_NAME_RE`) validating identifiers before `DROP PARTITION`/`ALTER DELETE`; error handlers moved to module scope in `kato/services/kato_fastapi.py` (were dead code inside `on_event("startup")` — Starlette snapshots its middleware stack on first `__call__`); `CORS allow_credentials=False`; a redundant `asyncio.Lock` acquired twice per request removed.
- **New test/tooling assets**: `scripts/check_prediction_parity.py` (byte-for-byte parity gate, pinned to one worker, `PRUNED_PROBES` to exercise the pruned path); `benchmarks/test_service_scaling.py` (HTTP-level scaling benchmark, `--baseline`/`--keep`/`--rebuild`); 8 new unit test files (`test_error_handlers.py`, `test_identifier_validation.py`, `test_observation_validation.py`, `test_processor_eviction.py`, `test_prediction_ranking.py`, `test_metadata_batch_chunking.py`, `test_stats_version.py`, `test_metadata_query_chunking.py`, `test_qdrant_client_api.py`).

**Pre-release gates**: ruff, bandit, pip-audit all clean. Full suite **625 passed / 3 skipped / 1 xfailed / 0 failed**.

**Fresh-pull image verification**: version 5.2.0, fastapi 0.141.1, starlette 1.6.0, qdrant-client 1.15.1, 35 OpenAPI paths, error handlers live, `attach_pattern_metadata` present, metadata chunk size 500, **0 `.pyc` files shipped** (the 5.1.1 image-hygiene regression stays fixed).

**Post-release deployment**: gitignored `deployment/docker-compose.override.yml` re-pinned from the local `kato:latest` dev build to `ghcr.io/sevakavakians/kato:5.2.0`. Redis `SAVE` taken before recreate; `DBSIZE` 63769 before and after — no data loss. End-to-end observe/learn/predict cycle verified against the released image (pattern learned, 1 prediction, `present=[['alpha'],['beta']]`, `future=[['gamma']]`, frequency and emotives populated).

**Process lessons recorded** (three instances of "a verification that could not have failed" — see `planning-docs/project-manager/patterns.md`): the `.dockerignore` "fix" was verified against zero `__pycache__` dirs (proved nothing; 76 stale `.pyc`s still shipped in 5.1.1, fixed in 5.1.2 and re-verified with 17 caches present); the parity gate initially didn't exercise the pruned path (17 predictions vs. a 300 threshold, fixed by adding `PRUNED_PROBES`); the chunking unit test asserted against the very constant under test (rewritten to bound against `CLICKHOUSE_MAX_QUERY_SIZE`/`BYTES_PER_NAME` instead). Also: `pip-compile` must regenerate `requirements.lock` in place, never to a fresh file; `qdrant-client` stays `<1.16` because 1.17 removed `QdrantClient.search()` and the failure was swallowed.

**Next task (user-requested, highest priority)**: candidate-set-bounding discussion. The user said: *"Let's discuss this after the other changes. I want to learn more about it from you before making a decision."* The default path still pulls every pattern in the node into Python per request (`filter_pipeline` defaults to `[]`, the executor takes the `_get_all_patterns` branch with no `LIMIT`) — O(N) time and memory. Options to present with measurements: push the `recall_threshold` cutoff into ClickHouse (expressible on the stored length/token_set columns), stream candidates in bounded chunks, or reopen the recall-safe length filter derived from `recall_threshold`. Target scale: 100k–1M+ patterns and growing; user's stated goal is "not hurting yet — pre-empting growth." See `planning-docs/project-manager/pending-updates.md` for the full framing.

**Also deferred** (not blocking, see `planning-docs/SPRINT_BACKLOG.md`): Phase 1c Step B (skip building `Prediction` objects for pruned candidates — order-sensitive, gated on the parity test); Phase 2 (remove `conditional_probability_cached`, up to 600 sequential Redis round trips per request); Phase 3 (add a `--match-rate` axis + peak-memory reporting to the scaling benchmark); longer term: `query_points()` migration, caching `PatternSearcher` between requests, sync ClickHouse/Redis clients blocking the event loop, the inaccurate "RapidFuzz releases the GIL" code comment on the `_lcs_ratio_scorer` thread pool, `REDIS_PASSWORD`, dashboard hardening, `sort_symbols` session-override bug, 25 `pytest.skip` calls, unbounded request payloads, authentication (deferred — trusted-network-only).

**Note**: removing "protected-mode no" from the Redis config proves nothing (`redis:7-alpine` compiles it in by default) and actually enabling protected mode breaks container-to-container access — reverted in commit `8deab2c` with an accurate comment; do not re-attempt.

**Archive**: `planning-docs/completed/features/2026-09-18-kato-v5.2.0-release.md` (release) and `planning-docs/completed/optimizations/2026-09-18-metadata-after-prune-and-cross-worker-determinism.md` (technical work). **Decisions**: DECISION-032, DECISION-033 in `planning-docs/DECISIONS.md`.

## Previous Task (context preserved)
**Deprecation Warnings Cleanup + Resource-Teardown Bug Fixes — IMPLEMENTATION COMPLETE, VERIFIED, COMMITTED (2026-09-17)**

**Commit**: `66fa692` "fix: clear post-upgrade deprecation warnings and three teardown leaks" — 18 files, 437 insertions, 49 deletions (the 11 code/dependency/test files below plus all 7 planning-docs files written for this task). Branch: `perf/prediction-path-scaling` (unchanged; no branch was created or switched for this commit).

**What**: Cleared `DeprecationWarning`s left behind by the 5.1.1/5.1.2 dependency upgrade (`@app.on_event` → `lifespan` in `kato/services/kato_fastapi.py`; redis async `close()` → `aclose()` in 3 files; `httpx2` added and `anyio` floor raised to `>=4.10,<4.15` with the lock regenerated in place), plus fixed 3 latent resource-teardown bugs found in the same code being rewritten: (1) the session manager was **never actually shut down** — the shutdown guard checked for a `close()` method neither session manager class has ever defined (both define `shutdown()`); (2) the concurrency reporter's `asyncio.create_task()` handle was discarded, so the task was never tracked or cancelled; (3) `MetricsCacheManager` opened a Redis client with no teardown path at all — added `close()` + `close_metrics_cache_manager()`.

**Verification**: clean under `python -W error::DeprecationWarning`, both locally and in the rebuilt Docker image; real ASGI lifespan protocol driven in-process, confirming the shutdown log now contains lines (`RedisSessionManager shutdown complete`, `Session manager shut down`) that never appeared before this fix. `tests/tests/unit/` 431 passed/1 failed; `tests/tests/integration/`+`tests/tests/api/` 177 passed/1 failed/1 skipped — **both failures independently confirmed pre-existing** (reproduced identically on a clean `git stash` of `HEAD`; the Docker service under test runs the published 5.1.2 image and exhibits the same two). `ruff check` clean; CI install order simulated fresh, `anyio` resolves to 4.14.2, `pip check` clean.

**Commit decision resolved**: committed directly (no dedicated branch/merge) as `66fa692`. See `pending-updates.md` (entry now Resolved).

**Concurrent work note**: a separate, concurrent Claude Code session is actively making performance changes in this same working tree (branch `perf/prediction-path-scaling`) as of this commit — `kato/informatics/metrics.py`, `kato/workers/pattern_processor.py`, and the untracked `scripts/check_prediction_parity.py` were deliberately excluded from `66fa692` and remain uncommitted, tracked by that other session. Noted here only so a future reader isn't confused by the branch name not matching this commit's contents — that work is not documented by this agent.

**Full detail**: `planning-docs/completed/features/2026-09-17-deprecation-warnings-and-teardown-fixes.md`.

## Earlier Task (context preserved)
**None active before this.** As of the last dated entry (2026-09-16, "Earlier Task" below), the recorded state was "No active task in progress." **Undocumented gap**: KATO v5.1.1 and v5.1.2 were released 2026-09-17 (see `CHANGELOG.md`, `git log`: `5ffde69` chore: bump to 5.1.1, `c3305b1` build: fix `.dockerignore` pattern syntax, `810cc48` docs(changelog) promote to 5.1.2, `a813fdd` chore: bump to 5.1.2), and a benchmark script was added (`adc066d` "bench: add a repeatable end-to-end prediction scaling benchmark") — none of this was captured in planning-docs at the time it happened. Not reconstructed here since this agent has no first-hand record of that work's rationale, decisions, or verification; flagged in `planning-docs/project-manager/pending-updates.md` for a catch-up documentation pass.

**Remediation Pass 1's four previously-open items are RESOLVED as of 2026-09-16** (commit/merge, `requirements.lock`, orphan Redis key cleanup, full stack recreate — see "Earlier Task" below for detail). **Six pending human decisions remain from that work** (see `planning-docs/project-manager/pending-updates.md` for full detail):
1. **Full dependency upgrade** — a full `pip-compile` regeneration was attempted during today's cleanup and bumped nearly every pin (`clickhouse-connect` 0.9.2→1.8.0, `redis` 6.4→8.1, `pytest` 8→9, `pydantic`, `qdrant-client` 1.15→1.19, `uvicorn` 0.37→0.53); that result was rejected as out of scope for a single-dependency removal. Only `aioredis` was removed surgically. Schedule the full upgrade as its own separate, dedicated pass.
2. **Set `REDIS_PASSWORD`** — today's work found the earlier `protected-mode no` removal was verified invalidly and has been reverted (see DECISION-030's correction note and DECISION-031's archive); the loopback port binding is currently the only protection on Redis. Once a password is configured, `protected-mode` can be safely re-enabled.
3. **Dashboard hardening** — still ships default credentials `admin`/`changeme`, a read-write Docker socket mount, and publishes port 3001 on all interfaces. Flagged in the original review, untouched by any pass to date.
4. **v5.0.3 release** — released v5.0.2 lacks `e0ee17d` (DECISION-028), `34910a70` (DECISION-029), and now also the entire Remediation Pass 1 + DECISION-031 body of work (`df9a76a`, `7233155`, `8deab2c`, `7bae726`). The deployment stack runs a local `kato:latest` dev build with everything. Decide whether/when to cut a release via `./container-manager.sh patch` (or reconsider the bump size given the accumulated scope — see `pending-updates.md`).
5. **`_predict_single_symbol_fast` first-token-only matching semantics** — the fast path only matches patterns whose first token equals the observed symbol, so a symbol that appears only mid-pattern yields no prediction via that path. Decide whether to extend it (general-path fallback or a symbol-position index, trading some speed) or keep current behavior (now pinned by tests).
6. **Session-level `sort_symbols` has no effect** — found during Remediation Pass 1 (DECISION-030), still unfixed. A per-session `sort_symbols`/`use_token_matching` override never takes effect for any session after the first on a node. Not fixed because it would change pattern hashes; needs its own dedicated fix + migration consideration.

## Previous Task
**Remediation Pass 1 Follow-On: Branch Committed/Merged, Open Items Resolved, Deterministic Prediction Ranking + ProcessPool Removal — COMPLETE (2026-09-16)**

**Commits**: `df9a76a` (Remediation Pass 1, committed), `7233155` (merge to `main`), `8deab2c` (protected-mode revert + explanation), `7bae726` (DECISION-031: deterministic ranking + ProcessPool removal). **Decisions**: DECISION-030 (correction note added) and DECISION-031, both in `planning-docs/DECISIONS.md`. **Archive**: `planning-docs/completed/features/2026-09-16-remediation-pass-1-followup-and-determinism-fix.md`.

**Part 1 — Remediation Pass 1's four open items, all resolved**:
- **Committed and merged**: `chore/remediation-pass-1` → `df9a76a`, merged to `main` via no-ff `7233155`.
- **Orphan Redis prediction keys cleaned up**: all 4,464 `*:prediction:*` keys with no TTL deleted via `UNLINK`, after verifying every one matched the expected `<kb_id>:prediction:obs-<hex>` shape. The 549 keys written after the TTL fix were deliberately left (they expire on their own). Redis `DBSIZE` 44057 → 39593; verified zero surviving prediction keys without a TTL afterward.
- **Full stack recreated**: data integrity verified before/after — Redis `DBSIZE` 39593 unchanged, ClickHouse 8824 patterns / 19513 metadata rows / 301 distinct `kb_id`s unchanged, all 84 Qdrant collections recovered, end-to-end observe/learn/predict returns the expected future. `redis-cli SAVE` taken first.
- **`requirements.lock`**: NOT regenerated via full `pip-compile` — a full regen was attempted, bumped nearly every pin, and was rejected as out of scope. Only the `aioredis` entry and its two `# via` references were removed surgically. Full dependency upgrade remains an explicitly open item (see "Current Task" above).
- **Correction to DECISION-030's protected-mode claim**: the original "container-to-container access still works with `protected-mode no` removed" verification was invalid — `redis:7-alpine` already ships `protected-mode no` as its own default, so the line's removal had no effect either way, and protected mode was never actually tested *on*. With `protected-mode yes` genuinely set, cross-container Redis connections are refused outright even with a `bind` directive (only a password exempts this). **Reverted**: `protected-mode no` restored in `config/redis.conf`, now set explicitly rather than relying on the image default (commit `8deab2c`). Loopback port bindings were additionally applied to `deployment/docker-compose.yml` (the compose project the running stack actually uses) — DECISION-030 had only recorded the root `docker-compose.yml` change, which alone had no effect on the live deployment.

**Part 2 — DECISION-031: prediction ranking was nondeterministic, now fixed; ProcessPoolExecutor removed as a pessimisation**:
Investigating whether the full-corpus prediction scan could be sped up surfaced that output was not deterministic: 40 identical requests over 10 tied patterns with `max_predictions=3` returned 7 distinct orderings and 5 distinct result sets — contradicting `CLAUDE.md`'s stated determinism guarantee. Root cause: ties were broken by `set` iteration order (randomized per process) and `asyncio.as_completed()` batch arrival order, neither of which is stable. Fixed with new `rank_predictions(predictions, metric, limit)` in `kato/representations/prediction.py`, ordering on `(metric, name)` — a total order since pattern names are unique — applied at all three ranking sites (final ranking, top-K prune, single-symbol fast path). Re-measured: 1 ordering, 1 result set across 40 identical requests.

With determinism no longer constraining execution strategy, the per-request `ProcessPoolExecutor` was measured honestly and found to be an active pessimisation: 3378ms vs 1231ms median at 6000 patterns/6000 candidates (byte-identical payloads) — a fresh pool built/torn down every request plus pickling overhead, while RapidFuzz already releases the GIL so the thread pool had real parallelism anyway. Now off by default via new `PROCESS_POOL_CANDIDATE_THRESHOLD` (default 0), kept as a tunable per the user's standing preference to keep such knobs configurable rather than delete them.

**Testing lesson**: the first ranking-determinism guard used the standard `kato_fixture` and passed against a deliberately-reverted buggy build, because the fixture's shared `requests.Session()` pins every request to one uvicorn worker via HTTP keep-alive — hiding the cross-worker nondeterminism entirely. Replaced with pure-function unit suite `tests/tests/unit/test_prediction_ranking.py` (7 tests, shuffled-input based), confirmed to fail on revert. Logged in `planning-docs/project-manager/patterns.md`.

**Bug found and fixed alongside** (introduced by Remediation Pass 1's own metadata-batch hoist): above ~6000 patterns, the hoisted `get_metadata_batch()` call put the entire matched-pattern set into a single ClickHouse `IN` list, exceeding `max_query_size` — the failure was silent (`ClickHouseWriter` logged and returned `{}}`, so predictions silently fell back to `frequency=1` and default metrics). Fixed by chunking at 500 (`METADATA_CHUNK_SIZE`), guarded by new `tests/tests/unit/test_metadata_batch_chunking.py` (5 tests). Also fixed: `shutdown_event` called a nonexistent `OptimizedConnectionManager.get_instance()`, silently swallowed by the surrounding `except`, so DB connections were never actually closed on shutdown.

**Cost breakdown recorded** (6000 patterns/candidates, ~1271ms total post-fix): ClickHouse scan ~12ms (1%), parse/cache-build ~80ms (6%), metadata lookup ~430ms (35%), matching+metrics+ranking ~700ms (57%). **The full-corpus scan is not the bottleneck and is not worth optimising** — this redirects the still-open "default `filter_pipeline` is `[]`" backlog item toward correctness/filtering-value rationale rather than performance. New opportunity identified (not implemented): prune to top-K before the metadata lookup, pending confirmation the prune metrics don't themselves need metadata. Separate finding: ingestion is O(N²) with `process_predictions` on (default) — collapsed to ~8 patterns/min at ~700 patterns across 8 writers; ~428 patterns/min per worker with `process_predictions: false` on the loading session. Both filed as new Backlog entries in `SPRINT_BACKLOG.md`.

**Verification**: full suite **603 passed / 3 skipped / 1 xfailed / 0 failed (681.79s)**, up from 591 (+12: 7 ranking tests, 5 metadata-chunking tests). ruff and bandit clean. Benchmark corpora cleared afterward with zero residue in ClickHouse/Redis.

**Archive**: `planning-docs/completed/features/2026-09-16-remediation-pass-1-followup-and-determinism-fix.md`. **Decisions**: DECISION-030 (correction added), DECISION-031 (new) in `planning-docs/DECISIONS.md`.

## Earlier Task (context preserved)
**Remediation Pass 1 — High-Value, Low-Risk Fixes — COMPLETE, now committed (2026-09-16)**

**Branch**: `chore/remediation-pass-1`, since committed as `df9a76a` and merged to `main` via no-ff `7233155` — see "Previous Task" above for the follow-on closure. **Decision**: DECISION-030 in `planning-docs/DECISIONS.md` (correction note added 2026-09-16, same day — see above).

**Trigger**: a comprehensive review of the repo (v5.0.2, base commit `bf14579`) for technical debt, security vulnerabilities, and performance. User-chosen scope: trusted-network deployment (authentication deferred), exact-safe filters only (default `filter_pipeline` untouched), quick performance wins first with structural work deferred to a re-assess pass, and delete `kato/gpu/`.

**7 live bugs fixed**: (1) KATO's entire structured error-handling layer was dead in production — `setup_error_handlers(app)` was called from inside the `@app.on_event("startup")` hook, after Starlette had already frozen its middleware/exception-handler stack on first `__call__`; every KATO exception escaped as a plain 500. Fixed by registering at module scope (deliberately still leaving `HTTPException`/`RequestValidationError` on FastAPI's defaults so the existing response shape is unchanged). (2) 12 `ValidationError` raise sites across `observation_processor.py`/`pattern_operations.py` passed `field_name` both positionally and as a keyword, so every one actually raised `TypeError` (masked by bug 1). (3) LRU processor eviction (`ProcessorManager._evict_oldest()`) unconditionally deleted a live tenant's vector collection — now `test_`-prefix gated. (4) `RedisWriter.write_prediction` used `set()` with no TTL — an unbounded leak; 4,464 orphan keys found live (~11% of the database). Now `setex` with the session TTL; the pre-existing orphans were deliberately left uncleaned pending approval. (5) `KatoProcessor.get_stm()` called a nonexistent method — deleted (zero callers). (6) `delete_pattern` reported success after silently swallowing a storage failure — now propagates. (7) `POST /sessions/{id}/config` bypassed all validation via a raw `setattr` loop — now routed through `SessionConfiguration.update()`.

**Security**: SQL parameterization at 4 ClickHouse call sites that were building queries via string interpolation (verified live: an adversarial `UNION ALL` symbol now returns clean empty predictions); new `kato/storage/identifiers.py` allowlist for statements that can't bind parameters; `ProcessorManager` id-sanitization blacklist replaced with an allowlist (verified against all 266 live `kb_id`s); CORS `allow_credentials=False`; Redis/ClickHouse/Qdrant bound to `127.0.0.1` in `docker-compose.yml` (now also `deployment/docker-compose.yml`, and live as of the follow-on stack recreate above); `protected-mode no` removed from `config/redis.conf` — **this specific change's verification was later found invalid and was reverted** (`protected-mode no` restored, now set explicitly; see "Previous Task" above and DECISION-030's correction note).

**Performance** (prediction output unchanged): removed a needless per-request `asyncio.Lock`; hoisted a batched metadata fetch above an `asyncio.gather` split; fixed a missing `kb_id` predicate that was counting every tenant's patterns; O(n²)→O(n) symbol counting via `collections.Counter`; removed hot-path debug logging.

**Dead code removed** (~10,100 lines): the entire `kato/gpu/` subsystem (zero importers, targeted the removed MongoDB layer) plus several other zero-importer modules, closing the `pickle.loads` finding in `docs/maintenance/security-review-baseline.md` via `redis_session_store.py`'s deletion.

**CI**: new `.github/workflows/ci.yml` (ruff + bandit + unit tests) — there was previously no Python CI at all. ruff: 282 errors in `kato/` → passing; bandit clean.

**New bug found, NOT fixed**: session-level `sort_symbols` has no effect — `observation_processor.py` resolves it from config but the actual sort call reads the processor's construction-time default instead, so a per-session override never applies after the first session on a node. Not fixed here (would change pattern hashes); filed as a new Bug entry in `SPRINT_BACKLOG.md`.

**Verification**: full suite **588 passed / 3 skipped / 1 xfailed / 0 failed (689.83s)**, up from 552 baseline; ruff and bandit clean; several fixes verified live against the rebuilt deployment container (only the `kato` service was recreated).

**Deferred** (re-assess list, see `SPRINT_BACKLOG.md` Backlog entry): the still-`[]` default `filter_pipeline` (now measured NOT to be the bottleneck — see the follow-on cost breakdown above); the per-request `PatternSearcher` cross-request race; synchronous redis/clickhouse clients blocking the event loop; ~~per-request `ProcessPoolExecutor`~~ (DONE — see DECISION-031 above); `conditional_probability_cached` md5-hashing; the unreachable legacy stateful cluster; 25 `pytest.skip` calls; unbounded request payloads; authentication/tenant binding; ~~the 4,464 orphan Redis keys~~ (DONE — cleaned up, see above).

**Archive**: `planning-docs/completed/features/2026-09-16-remediation-pass-1.md`. **Decision**: DECISION-030 in `planning-docs/DECISIONS.md`.

## Earlier Task (context preserved)
**Event-Aware Alignment Refinement (Event-Mate + Tightness Rules) — COMPLETE (2026-09-11)**

**Commit**: `34910a70` "fix(predictions): attribute repeated symbols to the event their neighbours matched". **Decision**: DECISION-029 in `planning-docs/DECISIONS.md` (extends DECISION-028).

**Background**: while implementing DECISION-028 (2026-09-11, position-based segmentation, commit `e0ee17d`), the user found a real misattribution bug in the "'y' dropped from event 1" test — the flat/positional matcher can't see event boundaries, so difflib's longest-run tie-break sometimes attributes a missing/extra symbol to the wrong event. An independent audit of all 34 atlas test outcomes found 2 outcomes actually wrong (`#26`: repeated-symbol dropped from event 1, attributed to event 0 instead; `#32`: lone `'x'` on the REPEATS pattern should exact-match pattern event `['x']`, not partially match `['x','y']`) and 4 right only by coincidence (`#25`, `#28`, `#29`, `#31`).

**Delivered**: new `refine_alignment_by_events()` in `kato/representations/prediction.py`, invoked at the top of `segment_by_alignment()` (shared by the main prediction path and the single-symbol fast path). Applies an event-mate rule (pattern side and observed/state side) plus a tightness rule for lone symbols with no event-mates, using a lexicographic potential function to guarantee termination — greedy, not a DP (an event-level DP was rejected: Φ is pairwise, not an additive LCS objective, and a DP would have to reproduce the flat LCS count exactly or similarity/evidence would diverge from missing/extras). Match count, matches, and similarity are unchanged by design — only missing/extras/anomalies and (when a lone symbol relocates) present bounds/confidence can change. New `tests/tests/unit/test_alignment_refinement.py` (23 pure-function tests: the three dropped-`'y'` variants, lone-symbol tightness (two shapes), observed-side mirror, unchanged repeats/ragged shapes, invariants + idempotence, short-circuit, empty alignment). `tests/tests/unit/test_multi_symbol_event_predictions.py` updated: the two dropped-`'y'` variants now expect different `missing`; lone `'x'` expects `present=[['x']]` with `confidence=1.0`; new observed-side mirror case (pattern `[['a'],['b','c']]`, observed `[['a','b'],['b','c']]` → `extras=[['b'],[]]`). `docs/reference/prediction-object.md` updated (rule under `missing` + Known limitations); `CHANGELOG.md` `[Unreleased]` Fixed entry. Atlas artifact regenerated and republished (same URL https://claude.ai/code/artifact/8f775ef3-10ee-4db2-8326-fe94ed1413eb) — "'y' dropped from event 1" now marks event 1; lone `'x'` shows `present=[['x']]`.

**Verification**: refinement + multi-symbol + hello-world suites 61 passed; prediction-neighbourhood suite 148 passed; full suite **552 passed / 4 skipped / 1 xfailed / 0 failed** (700.9s), +24 vs. the 528 baseline (23 pure tests + 1 mirror case).

**Deployment**: the local `deployment/` stack runs the dev `kato:latest` build with this fix. Released 5.0.2 lacks it (and `e0ee17d`) — v5.0.3 remains pending on the user, as is the fast-path first-token decision (both called out under "Current Task" above).

**Archive**: `planning-docs/completed/features/2026-09-11-event-aware-alignment-refinement.md`.

## Earlier Task (context preserved)
**Multi-Symbol Event Prediction Test Suite + Position-Based Segmentation Fix — COMPLETE (2026-09-11)**

**Request**: variations on the hello-world prediction test — learned patterns with multiple symbols per event, varying sizes; observed states full/partial (first half, second half, middle)/mixed with missing or extra symbols; comprehensive edge-case coverage.

**Delivered**: new `tests/tests/unit/test_multi_symbol_event_predictions.py` (34 tests, two patterns — RAGGED: varying event widths; REPEATS: recurring symbols — covering full/half/middle/single-event/mid-event-start-end observations, dropped/added symbols, split/merged/reordered/duplicate events, fast-path single-symbol cases, near-twin disambiguation). Exploration exposed two real bugs, fixed in the same commit `e0ee17d` "fix(predictions): segment by matched positions; event-structured fast path": (1) the past/present/future/missing/extras segmentation used flat slice lengths plus a symbol-identity heuristic that misattributed events when a symbol recurs across events (phantom `missing` symbols) — replaced with position-based `segment_by_alignment()` built from the matched pattern/state indices `extract_prediction_info` now returns (11th tuple element; fuzzy path unaffected, keeps legacy accounting); (2) the single-symbol fast path (`_predict_single_symbol_fast`) returned flat non-event-structured fields — now uses the same segmentation function. A residual ambiguity (flattened-sequence matching ties on which occurrence of a repeated symbol is "the" unmatched one) was documented at the time as not a bug — **superseded**: the independent 34-outcome audit that kicked off the Current Task above found that ambiguity actually manifests as 2 real misattribution bugs (`#26`, `#32`), now being fixed. `docs/reference/prediction-object.md` and `CHANGELOG.md` updated.

**Verification**: full suite 528 passed / 4 skipped / 1 xfailed / 0 failed (699s), +46 vs. the 482 baseline.

**One item still needs a human decision** (see `planning-docs/project-manager/pending-updates.md`): whether `_predict_single_symbol_fast`'s first-token-only matching semantics should change (would need the general path or a symbol index, at some performance cost) — this fix only pinned the current behavior with a test. (The other former pending item, whether a v5.0.3 patch release is warranted, is being carried forward into the Current Task above rather than decided separately, since this event-aware refinement fix should ship in the same release as `e0ee17d`.)

**Archive**: `planning-docs/completed/features/2026-09-11-multi-symbol-event-prediction-tests-and-segmentation-fix.md`. **Decision**: DECISION-028 in `planning-docs/DECISIONS.md`.

## Earlier Task (context preserved)
**Post-v5.0.2 Bug Fix: conftest Session-Cleanup Scoping — COMPLETE (2026-09-10)**
`tests/tests/conftest.py`'s session-scoped autouse fixture was deleting every `kato:session:*` Redis key at the start of each pytest run, so any concurrent pytest run, container recreate, or live client lost its sessions mid-flight; new `tests/tests/fixtures/redis_test_cleanup.py` (`e951148`) now deletes only test-prefixed sessions. Verified: 53 passed (session/error-handling/redis-session suites + new self-test) + 7 passed (`test_multi_user_scenarios`).

**KATO v5.0.2 Release — COMPLETE (2026-09-10)**

### Release Summary
Released via `./container-manager.sh patch` (AUTO_MODE), bumping 5.0.1 → 5.0.2. Ships the Multi-Worker Uvicorn + Concurrent Training Safety initiative's fixes (DECISION-024/025/026) to a published image for the first time: the observe-path deadlock fix (stopgap `9de98c3`, then the Phase 1.6 lock-free refactor `b155cb5`), clear-all residue fixes + `escape_glob` (`7aad817`), a store-parity tool, the container `HEALTHCHECK` fix, one-writer-per-session docs + strict xfail (`bef2b47`), and the perf/integrity test. PATCH bump — no API change (`KatoProcessor.learn` becoming a coroutine is internal).

**Commits**: five initiative commits (`7aad817`, `bef2b47`, `9de98c3`, `b155cb5`, `a2c7182`) pushed to `origin/main` before the release; `b9f94bb` docs(changelog) promoting `[Unreleased]` → `[5.0.2] - 2026-09-10`; `b76d955` chore: bump version to 5.0.2; then `61e16cd` test(topology): make the session-count check churn-proof (post-release hardening, see below). `main` at `61e16cd` (not yet pushed — will be pushed together with this planning-docs commit).

**Release artifacts**: Tag `v5.0.2` pushed; GitHub release https://github.com/sevakavakians/kato/releases/tag/v5.0.2 (`kato-deployment-v5.0.2.tar.gz` + Helm chart `kato-0.1.1.tgz`); images `ghcr.io/sevakavakians/kato:5.0.2`/`:5.0`/`:5`/`:latest`, all digest `sha256:6c46ff688321…`.

**Deployment**: gitignored `deployment/docker-compose.override.yml` re-pinned from the dev `kato:latest` build to `ghcr.io/sevakavakians/kato:5.0.2`; only the `kato` service recreated (Redis `SAVE` first; `DBSIZE` 30,346 → 30,356 during the swap from concurrent test sessions; ClickHouse 6,047 patterns). Verified in the registry image: `learn_from` present, zero `multiprocessing` locks, `escape_glob` present, `KATO_WORKERS=4` with fan-out on all 4, container healthcheck reports healthy.

**Verification**: worker-topology suite 18/18 against the deployed image; full suite 482 passed / 4 skipped / 1 xfailed / 0 failed (675.08s), no `FAILED` lines; store-parity tool 0 mismatched `kb_id`s.

**Post-release finding + fix (`61e16cd`)**: right after the deployment container restart, the topology suite showed 4 failures, then 1 on rerun (`test_session_count_converges_on_every_worker`). Root cause was test fragility, not a product bug: the active-session index (Redis `SET kato:session:_active_index`) is shared by every KATO process on the stack, and the deployment container's expiry sweep removed other short-TTL perf-run sessions during the test window, so "global count == baseline ± 5" only held on a quiet Redis. Fixed by asserting membership of the test's own session ids (exact regardless of churn) and, in a quiet window found by bounded retry, that every worker's `/sessions/count` equals the index cardinality read at the same instant; event-delivery timeout raised 5s → 10s. Topology suite 18/18 afterwards. Logged as a generalized testing pattern in `project-manager/patterns.md` (shared-Redis global counters make absolute-delta assertions flaky; assert on your own keys or truth-at-the-same-instant).

**This resolves** the `pending-updates.md` "Release Needed" item (moved to Resolved) and the release-gap note in `README.md`'s Version line.

**Archive**: `planning-docs/completed/features/2026-09-10-kato-v5.0.2-release.md`. **Decision**: DECISION-027 in `planning-docs/DECISIONS.md`.

### Earlier Same-Day Progress (context preserved below)
The subsections immediately below describe the Multi-Worker Uvicorn + Concurrent Training Safety initiative's closure earlier on 2026-09-10, before the v5.0.2 release — kept for historical continuity within this same day's work.

**Multi-Worker Uvicorn + Concurrent Training Safety — COMPLETE (2026-09-10)**

### Closing Update: Phase 1.6 Shipped (DECISION-026), Initiative Closed
Phase 1.6 (DECISION-025 Option B — the lock-free per-request working-state refactor) is done, committed as `b155cb5` "refactor(workers): per-request working state through observe/learn/predict (Phase 1.6)". The `_bridge_lock` stopgap from `9de98c3` is removed entirely — `observation_processor.process_observation`/`check_auto_learning` and `pattern_processor.learn_from`/`predict_from` (plus `pattern_operations.learn_pattern_from`) now take the session's STM/emotives/metadata as explicit arguments and return the updated STM, instead of staging it into shared `pattern_processor` instance state for the duration of a request. The legacy stateful `learn()`/`processEvents()` remain as thin delegates over the processor's own STM for non-request callers. New `tests/tests/integration/test_worker_topology.py::test_interleaved_sessions_keep_their_own_stm` (parametrized `KATO_WORKERS` in {1, 2, 4}; the `workers=1` case is the deterministic same-processor interleaving test — the exact scenario the old bridge/lock existed to protect). One pre-existing quirk preserved and now documented in code rather than left implicit: auto-learned patterns are stored without the session's emotives/metadata (the old bridge only ever loaded STM on the observe path) — flagged as a possible follow-up, not fixed here. `CLAUDE.md`'s "Stateless Processor Architecture" section rewritten to describe per-request working state instead of the bridge pattern; ADR-001 got a history line; `CHANGELOG.md` updated.

**Verification**: worker-topology suite 18/18 (including the new interleaving test across all three worker counts); perf/integrity test (`KATO_PERF=1`, 8 threads × 10 rounds) PASSED with 1.83× speedup (4 workers vs. 1), exact pattern counts, exact shared-pattern frequency, Redis/ClickHouse agreement, every worker still alive, clean clear-all; full suite 482 passed / 4 skipped / 1 xfailed / 0 failed (651s), up from the 475/4/0 baseline before this initiative began; store-parity tool 0 mismatched kb_ids.

**Initiative status: COMPLETE.** All phases done — Phase A (cleanup fixes + parity tool, `7aad817`), Phase B (limitation documented + strict xfail, `bef2b47`), Phase C (perf/integrity test; deadlock found and fixed via the A stopgap then the B refactor, `9de98c3` → `b155cb5`), Phase D (planning docs, this update). Verification list items 1-4 done; item 5 (the `kato-notebooks` `MAX_SAMPLES=10000` notebook scale run) remains an optional manual follow-up, with the in-repo perf/integrity test standing in as the accepted verification.

**New follow-ups filed** (not blocking closure, see `SPRINT_BACKLOG.md` Backlog): (1) auto-learned patterns don't carry session emotives/metadata — pre-existing, decide whether to change; (2) `vector_processor.deferred_vectors_for_learning` is per-processor state spanning requests on the legacy VI indexer path — pre-existing, only matters if that path is used concurrently; (3) a release is warranted — see `pending-updates.md`.

**Archive**: `planning-docs/completed/features/2026-09-10-phase-1.6-lock-free-refactor.md`. **Decision**: DECISION-026 in `planning-docs/DECISIONS.md`.

### Earlier Same-Day Progress (context preserved below)
The subsections immediately below describe the initiative's state earlier on 2026-09-10, before Phase 1.6 landed — kept for historical continuity within this same day's work.

### Decision Made and Shipped (2026-09-10): DECISION-025 — "Do A as a stopgap now, then B"
The observe-path deadlock blocker (below) is **resolved**. User decision: ship Option A (one `asyncio.Lock` per `KatoProcessor` around the `observe`/`learn`/`get_predictions` bridge sections; both `multiprocessing.Lock`s deleted) immediately as a stopgap, then make Option B (the Phase 1.6 lock-free refactor) the immediate follow-on task. Rationale: A is ~30 lines and fixes a production-breaking deadlock today; B is the roadmap-consistent fix (no locks) but needs its own dedicated pass. Full rationale, alternatives, and work items: DECISION-025 in `planning-docs/DECISIONS.md`. This resolves the `planning-docs/project-manager/pending-updates.md` blocker entry (moved to Resolved Issues).

### Completed and Committed (main, not yet pushed)
- **`7aad817`** fix(storage): make clear-all leave nothing behind; add a store parity tool — **Phase A**. `escape_glob()` at all 4 `RedisWriter` scan sites + tests cleanup helper; `clear_all_memory` flushes the async-insert queue before `DROP PARTITION` and also drops the `patterns_metadata` partition; `scripts/check_store_parity.py` (report; `--purge-prefix`/`--execute`); `tests/tests/integration/test_store_cleanup.py` (4 tests incl. bracketed kb_id); `docs/users/database-persistence.md` "Checking Store Consistency". The 88 `test_*` residue kb_ids were purged (user-approved); parity is 0 mismatched; a full-suite run creates no new residue.
- **`bef2b47`** docs(sessions): one writer per session; strict xfail — **Phase B**. Docs in `docs/users/session-management.md` ("One Writer Per Session"), `docs/users/parallel-processing.md`, `docs/reference/api/sessions.md` ("Concurrency"); `test_concurrent_session_modifications` is a strict `xfail` under `KATO_WORKERS>1` (verified XFAIL).
- **`9de98c3`** fix(workers): stop deadlocking a worker on overlapping same-node requests — **the stopgap (DECISION-025 Option A)**: `kato/workers/kato_processor.py` (`_bridge_lock = asyncio.Lock()`; `learn` is now `async def` and its 3 callers in `kato/api/endpoints/sessions.py` await it; `observe`/`learn`/`get_predictions` bridge sections wrapped), `kato/workers/observation_processor.py` (`multiprocessing.Lock` and the `with` block removed), `Dockerfile` `HEALTHCHECK` fixed (`urllib` instead of the uninstalled `requests`), `tests/tests/performance/test_multi_worker_throughput.py` (Phase C, opt-in `KATO_PERF=1`; per-request timeouts; asserts speedup>1, exact pattern counts, exact shared-pattern frequency = threads×rounds, Redis/ClickHouse agreement, every worker still answering `/health`, clean clear-all), `docs/developers/testing.md` section, `docs/users/parallel-processing.md` note that same-node requests serialize within a worker, `CHANGELOG.md` `[Unreleased]` entries for all of the above.

### Verification
- **Deadlock reproduction** (8 threads × one session each on one node, 20 rounds): before the fix, 1-worker died at 9 patterns and 4-worker stalled at 28/161 with 2 of 4 workers dead; after the fix, both complete 161/161 patterns, shared-pattern frequency exactly 160, all workers answering; 4 workers 1.9× faster than 1 on that run (58.6s vs 31.2s).
- **Perf test** (`KATO_PERF=1`, 8 threads × 10 rounds): PASSED on both topologies; speedup 1.15× measured while the full suite ran concurrently (noisy); all integrity assertions held.
- **Full suite** on the fixed image (deployment stack currently running the local `kato:latest` build, override temporarily pointed at it): 479 passed / 4 skipped / 1 xfailed / 0 failed (648s). Previous baseline 475/4/0 — the +4 are the new store-cleanup tests; the xfail is the documented limitation (DECISION-024).
- Initiative verification list status: 1 done, 2 done (clean), 3 done (0 duplicate groups), 4 done (parity 0), 5 partially — the notebook `MAX_SAMPLES=10000` run remains manual; the in-repo perf test stands in.

### Still Open / Next
- **Phase 1.6 refactor (Option B) is the active task**: thread a per-request working STM/emotives/metadata through `observation_processor.process_observation`/`check_auto_learning`, `pattern_operations.learn_pattern`, and `pattern_processor` (`setCurrentEvent`/`processEvents`/`learn`/`maintain_rolling_window` read `self.STM` in 11 places; `predictions`/`trigger_predictions`/`last_learned_pattern_name` are instance state; `vector_processor.deferred_vectors_for_learning` is per-processor state spanning requests on the legacy VI indexer path — note as a Phase 1.6 item); remove `_bridge_lock` afterwards.
- Deployment stack is running the unreleased local build (which has the deadlock fix) rather than 5.0.1 (which has the deadlock); a release (5.0.2 or 5.1.0) should follow Phase 1.6, or sooner if the deadlock fix needs to ship ahead of it.

### Superseded Status (context preserved, no longer current)
The subsections immediately below (Status Correction, Verification Results, Decisions Made, Agreed Plan, Blocker) describe the state as of earlier on 2026-09-10, before Phases A/B/C-stopgap were committed and DECISION-025 was made. Kept for historical continuity within this same day's work.

### Status Correction (2026-09-10)
The backlog entry was stale: it said "ACTIVE - Implementation in progress" and pointed at a plan file, `/Users/sevakavakians/.claude/plans/ultrathink-enable-multi-worker-recursive-marble.md`, that **no longer exists**. In fact Changes 1, 2, and 3 (multi-worker CMD + `KATO_WORKERS` + `kato-manager --workers`; ClickHouse `async_insert` + `DEFAULT_BATCH_SIZE=1` + `flush_async_insert_queue` at finalize; SETNX new-pattern gate + frequency ownership moved to SETNX/INCR) **all shipped already**, in commit `f809a84` (2026-04-23). The dead plan-file reference has been removed from the backlog. What actually remained was the initiative's Verification list, run today.

### Verification Results (2026-09-10)
1. **N workers start** — confirmed by `tests/tests/integration/test_worker_topology.py` at `KATO_WORKERS` in {1, 2, 4}.
2. **Full suite** — 475 passed / 4 skipped / 0 failed on the deployed 5.0.1 image. BUT `test_concurrent_session_modifications` (`tests/tests/integration/test_session_management.py::TestSessionErrorHandling`) only "passes" by being skipped when `run_tests.sh` exports the container's `KATO_WORKERS>1`; run directly against the 4-worker stack it fails 3/3. **Root cause confirmed**: `kato/api/endpoints/sessions.py`'s `observe` handler (~lines 345-411) holds a per-process `asyncio.Lock` around `get_session` → `processor.observe` → `update_session`, and `redis_session_manager._save_session` (~lines 739-778) `SETEX`es the whole session as one JSON blob — a lost update when two worker processes hold the same session. The old backlog text attributing the fix to the SETNX-gate work (Change 3) was a **misattribution** — that gate guards new-pattern creation in `learnPattern`, not session state — now corrected in `SPRINT_BACKLOG.md`.
3. **ClickHouse duplicate-row check** — 0 duplicate `(kb_id, name)` groups. Clean.
4. **Redis vs ClickHouse parity** — 88 of 261 `kb_id`s mismatch (all `test_*` residue), from two distinct cleanup bugs, NOT multi-worker write loss: (a) `redis_writer.py`'s `delete_all_metadata()` and similar `scan_iter(match=f"{kb_id}:*")` calls don't glob-escape `kb_id`, so pytest's `[...]`-bracketed parametrize ids are read as glob character classes and cleanup silently no-ops; `clear_all_memory()` also never calls `metadata_router.delete_all_pattern_metadata()`, leaking `patterns_metadata` rows on every clear-all. (b) `clear_all_memory()` doesn't call `flush_async_insert_queue()` before `DROP PARTITION` (unlike `finalize_training`, which does), so a learn's ~200ms-buffered async-insert row can land after the drop and survive. Both logged as new Bug entries in `SPRINT_BACKLOG.md`.
5. **Scale test** (`MAX_SAMPLES=10000` notebook, expect 4-5x) — not done; external notebook workload, deferred to Phase C's in-repo stand-in.

### Decisions Made (2026-09-10)
- **Same-session cross-worker write loss: document as a limitation, do not fix.** No CAS, no distributed locks — consistent with this project's no-locks rule and the actual workload (one session, one writer at a time). See DECISION-024 in `DECISIONS.md` for full rationale and the rejected CAS/optimistic-locking alternative.
- **Test residue: yes, clean it up.** Delete the 88 `test_*`-prefixed kb_ids' orphaned Redis keys / ClickHouse rows once the two cleanup bugs (Phase A) are fixed, then re-run parity expecting 0 mismatches. Production kb_ids are untouched (none contain brackets).

### Agreed Plan (record as the active task, in order)
- **Phase A — Data-integrity fixes** (DONE, uncommitted): `escape_glob()` applied at all 4 `scan_iter(match=...)` sites in `kato/storage/redis_writer.py` plus `tests/tests/fixtures/cleanup_utils.py`; `clear_all_memory()` (`kato/informatics/knowledge_base.py`) now flushes the async-insert queue before `DROP PARTITION` and also clears `patterns_metadata`; new `tests/tests/integration/test_store_cleanup.py` (4 tests, passing; one parametrized with a bracketed id); new `scripts/check_store_parity.py` ops tool (report + `--purge-prefix`/`--execute`); the 88 `test_*` residue kb_ids purged (user-approved) — parity now 0 mismatched; re-running the residue-producing suite creates no new residue. Docs updated: `docs/users/database-persistence.md` ("Checking Store Consistency"), `docs/developers/testing.md` (perf-test section); `CHANGELOG.md` `[Unreleased]` entries added. Nothing committed yet.
- **Phase B — Limitation documentation + correction** (DONE, uncommitted): `test_concurrent_session_modifications` converted to strict `xfail` under `KATO_WORKERS>1` (verified XFAIL); one-writer-per-session rule documented in `docs/users/session-management.md`, `docs/users/parallel-processing.md`, `docs/reference/api/sessions.md`.
- **Phase C — Throughput verification** (BLOCKED — see Blocker below): new `tests/tests/performance/test_multi_worker_throughput.py` written (opt-in `KATO_PERF=1`; self-launched 1- and 4-worker containers; asserts speedup + integrity + clean clear-all). **Running it is what exposed the deadlock blocker** — the test itself cannot be verified passing until the blocker is fixed, because its target workload (several threads on one node) is exactly what triggers the deadlock.
- **Phase D — Planning docs**: Changes 1-3 marked shipped in `f809a84` (done, 2026-09-10 earlier update); closing the initiative is now gated on the blocker's resolution, not just Phases A-C landing.

### Blocker (2026-09-10, severe, confirmed): observe path deadlocks any uvicorn worker on overlapping same-node_id requests
**Discovered by**: running the new Phase C perf test (`tests/tests/performance/test_multi_worker_throughput.py`) against the initiative's actual target workload (several threads training on one node) — the first real concurrent-same-node_id load this initiative has thrown at the server.

**Evidence**: `py-spy` dump of a hung single-worker container shows the event-loop `MainThread` blocked in `multiprocessing/synchronize.py:__enter__`, called from `kato/workers/observation_processor.py:346` (`with self.processing_lock:` — a `multiprocessing.Lock` created at line 53) via `kato/workers/kato_processor.py:281` (`observe`). `process_observation` is `async` and awaits (`pattern_processor.processEvents` → predictions) *while holding* the blocking lock; on a single event loop, request A holds the lock and awaits, request B blocks the thread trying to acquire it, and A can never resume → permanent deadlock. `/health` stops answering (the event loop itself is blocked).

**Reproduced deterministically** (twice): 8 threads × one session each, one node → 1-worker container dies after exactly 9 patterns. 4-worker container: driver stalls at 28/161 patterns; afterwards only 2 of 4 worker pids still answer `/health` (two workers dead). This is precisely the target parallel-training workload (several threads on one node), so **the initiative cannot be verified or closed until this is fixed.**

**Origin**: lock introduced in `52e9284` (2025-09-08, "Extract KatoProcessor into modular components"). A second, unused `multiprocessing.Lock` exists at `kato/workers/kato_processor.py:73` (dead code). **Both violate this project's no-locks rule** (CLAUDE.md: "remember to not create locks for this project").

**Underlying design issue**: the "BRIDGE" pattern (session STM loaded into shared `pattern_processor` instance state for the duration of a request — `kato_processor.observe` ~lines 272-284, `learn` ~193-208, `get_predictions` ~359) means concurrent requests on the same processor instance would corrupt each other's STM at await points without serialization — and the load happens *before* the lock is taken, so even a correctly scoped lock at the current call site would not protect it. This is the CLAUDE.md "TODO (Phase 1.6/1.7)" bridge follow-up, now shown to be load-bearing for correctness, not just a stylistic TODO.

**Why the existing suite never caught it**: tests run sequentially; the only test using threads (`test_multi_user_scenarios`) uses distinct nodes → distinct processor instances → no lock collision.

**Related pre-existing defect found alongside this** (being fixed alongside, not blocking): `Dockerfile` `HEALTHCHECK` runs `python -c "import requests; ..."`, but `requests` is not in the image, so `docker run` containers always report unhealthy; compose-based deployments use `urllib` and are unaffected.

**Decision pending (asked of the user)** — two options to unblock Phase C and close the initiative:
- **Option A**: replace both `multiprocessing.Lock`s with one `asyncio.Lock` per `KatoProcessor` around `observe`/`learn`/`get_predictions` (~30 lines). Deadlock fixed; same-node requests serialize per worker (still parallel across workers). Keeps a lock — a smaller violation of the no-locks rule than what exists today, but still a lock.
- **Option B (recommended)**: Phase 1.6 refactor — pass per-request working STM/emotives/metadata through `observation_processor` and `pattern_processor` instead of mutating shared instance state (`setCurrentEvent`/`processEvents`/`learn`/`check_auto_learning`/`maintain_rolling_window` read `self.STM` in ~11 places). Delete both locks (~150-250 lines across 3 files). Lock-free; consistent with the no-locks rule; validated by the full suite plus the new Phase C perf/integrity test.

**Next immediate action**: awaiting the user's choice of Option A vs Option B (see `planning-docs/project-manager/pending-updates.md` for the human-alert entry); Phase C stays blocked until then. Phase A/B source changes remain uncommitted in the working tree — leave them alone until the blocker's fix is also ready to land together.

**Full details**: `planning-docs/SPRINT_BACKLOG.md` (Active Projects → "Multi-Worker Uvicorn + Concurrent Training Safety" → new Bug entry for this deadlock); `planning-docs/DECISIONS.md` (DECISION-024, prior scope decision); `planning-docs/project-manager/pending-updates.md` (human-alert entry, decision pending).

## Earlier Task (context preserved)
**KATO v5.0.1 Release (PATCH) — COMPLETE (2026-09-10)**
- Status: RELEASED — `./container-manager.sh patch` (AUTO_MODE). Bump commit `1481e44` "chore: bump version to 5.0.1"; tag `v5.0.1` pushed to origin; `main` at `1481e44`, in sync with `origin/main`
- Milestone release, not a queued initiative; Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-023 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/features/2026-09-10-kato-v5.0.1-release.md`
- Commits since v5.0.0: `f100e4a` fix(examples) — reference Python client recovery/coverage fixes, examples only (see "Earlier Task" below); `ca8e47a` perf(metadata) — sidecar re-learn now reads its ClickHouse row once via `get_metadata_for_merge()` + `upsert_pattern_metadata(prev=...)` — this is the DECISION-018 work, documented COMPLETE on 2026-09-09 but left **uncommitted** and NOT included in the v5.0.0 image; now committed and released; `ce7d21c` docs(planning); `8bf906c` docs(changelog) promoting `[Unreleased]` to `[5.0.1] - 2026-09-10`; `1481e44` chore: bump version to 5.0.1
- GitHub release: https://github.com/sevakavakians/kato/releases/tag/v5.0.1 (assets `kato-deployment-v5.0.1.tar.gz`, `kato-0.1.1.tgz` Helm chart — attached by the tag-triggered workflow)
- Images: `ghcr.io/sevakavakians/kato:5.0.1`, `:5.0`, `:5`, `:latest` — pushed and verified, all the same digest `sha256:54c13094932b…`
- Rationale: PATCH — a behavior-preserving round-trip elimination plus example-client bug fixes; no API change (contrast with v5.0.0's major bump for the breaking `anomalies`/`fuzzy_matches` split)
- Deployment: local `deployment/` compose stack's gitignored `docker-compose.override.yml` pinned to `ghcr.io/sevakavakians/kato:5.0.1`; only the `kato` service was recreated (databases untouched). Verified: API reports 5.0.1, `get_metadata_for_merge` present in the image, `KATO_WORKERS=4` with cross-worker fan-out enabled on all 4, `NO_PROXY` override applied, Redis 23,253 keys before/after (forced `SAVE` first), ClickHouse 4,528 patterns
- Verification: smoke 28 passed against the deployed 5.0.1 image (`test_emotives_comprehensive`, `test_metadata_comprehensive`, hello-world predictions, websocket events); full suite **475 passed / 4 skipped / 0 failed** (624.50s) — identical pass/fail counts to the pre-release 2026-09-09 baseline (585s); the duration difference is run-to-run variance, not a regression
- Process note: the first release attempt aborted harmlessly — `source ~/.bash_profile` returns non-zero in a non-interactive shell, and the wrapper used `set -e`, so nothing had been bumped/tagged; re-run with `source ~/.bash_profile || true` succeeded. Recorded alongside the 2026-09-09 stale-credential note — see `planning-docs/project-manager/patterns.md` and `maintenance-log.md`
- **Resolves**: the `planning-docs/SPRINT_BACKLOG.md` "Optimization: Metadata Sidecar Re-Learn Duplicate SELECT Eliminated" entry's done-but-uncommitted status — that work (DECISION-018) is now committed (`ca8e47a`) and released as part of v5.0.1. The separate structural follow-up ("Metadata sidecar read-modify-write shape") remains open/uncommitted.

**Reference Python Client: Close API-Coverage Gap — COMPLETE (2026-09-10)**
- Status: COMPLETE — ad-hoc maintenance task, not part of the Multi-Worker Uvicorn initiative (that remains next queued in `SPRINT_BACKLOG.md`)
- Scope: `examples/python-client.py` (the `KATOClient` reference client) + `examples/README.md`; no `kato/` service code touched
- Audit finding: only 26 of 39 routes wrapped; 2 wrappers pointed at deprecated, empty-payload endpoints; 1 wrapper (`get_session_config()`) never called its route; session-recovery retry path had never worked
- Fixed `_request`'s session-recovery retry: (1) it retried against the stale pre-recovery session id baked into the endpoint string — now rewritten to the new session id before retry; (2) the "skip retry for session lifecycle ops" guard (`'/sessions' in endpoint and method in ['POST','DELETE']`) matched every session-scoped POST (observe, learn, clear-stm, config, extend, ...), so recovery only ever fired for GETs — narrowed to exactly `POST /sessions` / `DELETE /sessions/{id}`; added a `_recovering` re-entrancy guard
- Repointed `get_percept_data()`/`get_cognition_data()` from deprecated node-scoped routes (server returns empty payload) to session-scoped `/sessions/{sid}/percept-data`/`/cognition-data`; legacy versions kept as `get_node_percept_data()`/`get_node_cognition_data()`, marked deprecated
- Fixed `get_session_config()` to actually call `GET /sessions/{sid}/config` instead of deriving from `get_session_info()`
- Added 9 missing wrappers (`clear_all()`, `get_active_session_count()`, `get_symbol_affinities()`, `get_symbol_stats()`, `get_symbol_affinity()`, `get_concurrency_stats()`, `get_prometheus_metrics()`, +2 more)
- Rewrote the `python-client.py` section of `examples/README.md` (previously wrong in every particular — advertised async/httpx for a sync `requests` client, wrong class name, wrong constructor kwarg, nonexistent method signatures)
- Verification: coverage re-audited against live `/openapi.json` — 37/38 routes now wrapped (remaining 2 deliberate: a routing smoke-test route, and `WS /ws/events` which `requests` cannot speak — WebSocket support explicitly excluded by the user); recovery path regression-tested live (deleted a session out from under a client, confirmed transparent recovery on next `observe()`); full suite 475 passed / 4 skipped
- Archive: `planning-docs/completed/features/2026-09-10-python-client-api-coverage.md`
- Note: working tree also carried unrelated in-progress changes to `kato/informatics/knowledge_base.py` and `kato/storage/metadata_router.py` (concurrent metadata-sidecar work) — not touched by, and not part of, this task; the 475/4 verification run covered the combined tree. That WIP is the DECISION-018 sidecar fix, since committed as `ca8e47a` and released in v5.0.1 — see "Previous Task" above.

**KATO v5.0.0 Release (MAJOR) — COMPLETE (2026-09-09)**
- Status: RELEASED — `./container-manager.sh major` (AUTO_MODE). Bump commit `5c4b282` "chore: bump version to 5.0.0" (`pyproject.toml`, `setup.py`, `kato/__init__.py`, `charts/kato/Chart.yaml` `appVersion`); tag `v5.0.0` pushed to origin; `main` at `5c4b282`, in sync with `origin/main`
- Milestone release, not a queued initiative; Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-022 in `planning-docs/DECISIONS.md` (resolves DECISION-019's open version-bump question)
- Archive: `planning-docs/completed/features/2026-09-09-kato-v5.0.0-release.md`
- GitHub release: https://github.com/sevakavakians/kato/releases/tag/v5.0.0 (assets `kato-deployment-v5.0.0.tar.gz`, `kato-0.1.1.tgz` Helm chart)
- Images: `ghcr.io/sevakavakians/kato:5.0.0`, `:5.0`, `:5`, `:latest` — pushed and verified, all the same digest `sha256:c0bb53152507…`
- Rationale: MAJOR because the breaking `anomalies`→`fuzzy_matches` prediction-field change (DECISION-019) is a contract break for any consumer reading fuzzy detail from `anomalies`; this resolves the previously-open "major-version-bump" item in `planning-docs/project-manager/pending-updates.md` (now moved to Resolved)
- `CHANGELOG.md` promoted `[Unreleased]` → `[5.0.0] - 2026-09-09` in commit `6b621ac`, backfilling 11 previously-unlogged post-4.0.0 commits plus a "Migration from 4.x" section
- Pre-release verification: full suite **475 passed / 4 skipped / 0 failed**; ruff finding count in `kato/` unchanged from baseline (283, pre-existing)
- Process notes recorded for next release (see `planning-docs/project-manager/maintenance-log.md` and DECISION-022): (1) verify `ghcr.io` registry auth (`docker login`) before invoking `container-manager.sh` — it does not log in itself, and it pushes the tag + publishes the GitHub release **before** building/pushing the image, so a failed push leaves a tagged release with no matching image; (2) hold out any in-flight uncommitted WIP via `git stash push -u` before bumping and restore it after (done here for the metadata-sidecar planning file's uncommitted follow-up work, which is **not** part of this release)
- **Not part of this release**: the metadata-sidecar structural follow-up (append-only emotives/metadata, see `planning-docs/SPRINT_BACKLOG.md` "Follow-up: Metadata sidecar read-modify-write shape") remains open, uncommitted, and out of scope for v5.0.0

**Cross-Worker WebSocket Broadcaster Fix via Redis Pub/Sub — COMPLETE (2026-09-09)**
- Status: COMPLETE — committed as `ba3d194` "fix(websocket): fan events out across uvicorn workers via Redis pub/sub" (same commit also carries the worker-topology-tests/worker_pid work below, previously recorded as DECISION-020 but not yet committed at the time)
- Ad-hoc bug fix, closing the open follow-up flagged by DECISION-020; Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-021 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/features/2026-09-09-websocket-cross-worker-broadcaster-redis-pubsub.md`
- Fix: `kato/websocket/event_broadcaster.py`'s `broadcast_event` now publishes the event JSON to a Redis pub/sub channel (`kato:ws_events`, overridable via `KATO_WS_EVENTS_CHANNEL`); each uvicorn worker subscribes at startup (`EventBroadcaster.start(REDIS_URL)` called from the app startup hook in `kato/services/kato_fastapi.py`, right after the Redis session manager initializes; `stop()` on shutdown) and a per-worker listener task delivers received events to that worker's own local connections. The publishing worker does not also deliver locally from `broadcast_event` itself — delivery happens only via its own listener receiving what it just published — giving exactly-once delivery per client. `start()` blocks until Redis acknowledges the `SUBSCRIBE`, so no post-startup event is missed.
- Fallbacks (no locks used anywhere): no `REDIS_URL` / Redis unreachable → local-only delivery with a log line; publish failure → local delivery for that event; listener error → resubscribe after 1s.
- Tests: new `tests/tests/unit/test_event_broadcaster.py` (6 tests, fakes: local fallback, publish-once-no-double-delivery, publish-failure fallback, listener-side delivery, dead-connection pruning, `start(None)` stays local). The DECISION-020 worker-topology tests now pass on all topologies: 15/15 across `KATO_WORKERS` in {1, 2, 4} (previously 6 deterministic failures at {2, 4}).
- Docs: `docs/integration/websocket-integration.md` (new "Cross-Worker Delivery" section), `docs/operations/environment-variables.md` (`KATO_WS_EVENTS_CHANNEL`), `CHANGELOG.md` `[Unreleased]` "Fixed" entry.
- Verification: full suite after rebuild with default `KATO_WORKERS=4` — **475 passed, 4 skipped, 0 failed (585s)**. Previous full-suite baseline was 453 passed / 5 failed. The pre-existing `test_metrics_collection_after_requests` flake (10s metrics interval vs. 1s test sleep) passed this run but remains flaky by construction — kept as an open, low-priority, unrelated item; see `planning-docs/SPRINT_BACKLOG.md`.
- **Resolved**: the `planning-docs/project-manager/pending-updates.md` "Cross-Worker WebSocket Broadcaster Fix: Priority Decision Needed" entry (filed alongside DECISION-020) — moved to that file's Resolved Issues section.
- **Still open, unrelated**: DECISION-019's major-version-bump decision (breaking `anomalies`/`fuzzy_matches` field split) remains undecided **as of this point in the day — resolved later the same day via the v5.0.0 release, see DECISION-022 and the "Previous Task" entry above**. `test_concurrent_session_modifications`'s concurrent-write-loss symptom (from the original 2026-09-08 multi-worker bug report) was never established to share this root cause and was out of scope here — still tracked as open/unconfirmed in `planning-docs/SPRINT_BACKLOG.md`.

**Worker-Topology Tests Replace Flaky Multi-Worker Tests + `worker_pid` Field — COMPLETE (2026-09-09)**
- Status: COMPLETE — tests written, run, characterized; NOT committed; broadcaster fix itself NOT started (not requested)
- Ad-hoc test-infrastructure work (not from a queued initiative); Multi-Worker Uvicorn initiative below remains next in the sprint backlog, and this work deterministically confirms part of what it needs to address
- Decision: DECISION-020 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/features/2026-09-09-worker-topology-tests-and-worker-pid.md`
- Replaced the five known-flaky/failing tests (4 websocket event-delivery tests + `test_session_cleanup`) with a new `tests/tests/integration/test_worker_topology.py`: a module-scoped fixture parametrized over `KATO_WORKERS` in {1, 2, 4} launches a throwaway `kato:latest` container per value via the Docker CLI on the compose network, copying the running `kato` container's env so only `KATO_WORKERS` (and `SESSION_COUNT_CACHE_TTL_SECONDS=2` for speed) differ. Readiness/worker count verified from uvicorn's own `"Started server process [pid]"` log lines. 5 tests: `container_runs_requested_worker_count`, `session_created_event_reaches_every_client`, `session_destroyed_event_reaches_every_client`, `client_sees_full_session_lifecycle_in_order`, `session_count_converges_on_every_worker`.
- Determinism mechanism: delivery tests open websocket clients until they provably span ≥2 distinct worker PIDs (bounded at `16*workers` connections) before asserting, so an in-process broadcaster fails every run, not by scheduling luck.
- `tests/tests/integration/test_websocket_events.py` trimmed: removed `test_session_created_event`, `test_session_destroyed_event`, `test_multiple_websocket_connections`, `TestQuickStartExample` (moved to the topology module); kept connection/ping-pong/disconnect-cleanup tests.
- `tests/tests/integration/test_session_management.py::test_session_cleanup` rewritten to honor the documented per-process `/sessions/count` TTL cache: reads only after `SESSION_COUNT_CACHE_TTL_SECONDS` (default 5) + 0.5s, requires 16 reads to agree. Now passes against the live 4-worker main container.
- Product addition: `worker_pid` (`os.getpid()`) added to `/health` responses (`kato/api/endpoints/health.py` + `HealthResponse` schema in `kato/api/schemas/health.py`) and to websocket `state.snapshot` data (`kato/websocket/event_broadcaster.py`) — this is what makes the PID-spanning determinism mechanism possible. Documented in `docs/reference/api/health.md`, `docs/integration/websocket-integration.md`, `docs/developers/testing.md` (new "Worker-Topology Tests" section), `CHANGELOG.md` `[Unreleased]` "Added".
- Results (image rebuilt, main container recreated with default `KATO_WORKERS=4`): `KATO_WORKERS=1` — all 5 topology tests pass. `KATO_WORKERS=2` and `4` — the 3 websocket-delivery tests **FAIL deterministically** (missed worker pids named in the assertion, e.g. "reached 0 client(s), missed pids [7, 10]"); the count and worker-count tests pass on all topologies. **This is the intended outcome**: confirms the in-process `EventBroadcaster` (`kato/websocket/event_broadcaster.py`, per-process `active_connections` list) cannot deliver across uvicorn workers. Previously surfaced as 2-4 random failures per full-suite run; now surfaces as exactly 6 deterministic failures (3 tests × 2 multi-worker topologies) until the broadcaster is made cross-worker (e.g. Redis pub/sub fan-out). **The fix was NOT started** (not requested) — recorded as an open follow-up.
- Rewritten `test_session_cleanup` passes; trimmed websocket file passes (3 tests); `tests/tests/api` suites 32 passed / 1 skipped / 1 failed (the 1 is the pre-existing `test_metrics_collection_after_requests` flake — 10s metrics-collection interval vs. 1s test sleep — still open, unchanged).
- Lint: new topology file ruff-clean; other ruff findings in touched files pre-existing.
- **Full-suite expectation update**: the "3 known multi-worker failures" characterization is superseded — expect **6 deterministic topology failures** (workers=2/4 delivery tests) plus the flaky metrics test until the broadcaster follow-up lands. See `planning-docs/SPRINT_BACKLOG.md`.
- **Knowledge refinement**: the 2026-06-18-filed "session delete does not decrement active-session count" bug (Root cause #3) is recharacterized — not a product bug. The count converges correctly; the original test read a per-process TTL-cached value before it expired. The websocket-timeout half of that same entry is merged into the multi-worker broadcaster bug above rather than treated as separate.
- **Resolved 2026-09-09** (same day, later): the cross-worker broadcaster fix (Redis pub/sub) was requested and completed — see "Previous Task" (Cross-Worker WebSocket Broadcaster Fix, DECISION-021) above. The DECISION-019 major-version-bump question **is now also resolved** — KATO v5.0.0 released the same day, see DECISION-022 and the top "Previous Task" entry above.

**Anomalies/Fuzzy_Matches Field Split (Breaking) + Repeated-Symbol Multiset Fix + New Hello-World Character-Prediction Tests — COMPLETE (2026-09-09)**
- Status: COMPLETE — code, tests, and docs updated; **now committed as `a0e4acf` and released as part of v5.0.0** (see DECISION-022 and the top "Previous Task" entry above)
- Ad-hoc bug fix + architectural decision (not from a queued initiative); Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-019 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/features/2026-09-09-anomalies-fuzzy-matches-field-split.md`
- New test file: `tests/tests/unit/test_hello_world_character_predictions.py` — 3 tests, learns "hello world" one character per event, asserts past/present/future/missing/extras/anomalies for "hello", "world", and perturbed "o wxld"; all 3 pass
- Bug fixed: `kato/representations/prediction.py`'s event-aligned `missing`/`extras` (and the flat fallback `missing`) used a flat `in` membership test against `matches`/`present`, so a repeated symbol was under-reported — an earlier occurrence masked a later unobserved one (the second `'o'` of "world" was never reported missing for "o wxld"). Fixed by consuming symbols as a multiset via `collections.Counter`.
- Architectural decision (DECISION-019, user chose from three options): `anomalies` redefined as a flat list of every symbol deviating from the pattern — missing, then extras, then each fuzzy match's observed token. The fuzzy-match detail records (`{observed, expected, similarity}`) `anomalies` used to hold move to a **new** `fuzzy_matches` field. **BREAKING CHANGE** for API consumers reading fuzzy details from `anomalies`. Alternatives rejected: replacing outright (loses fuzzy detail), mode-dependent typing (inconsistent type by config).
- Code (3 files): `kato/representations/prediction.py` (constructor kwarg `anomalies`→`fuzzy_matches`, `anomalies` computed after `missing`/`extras`), `kato/searches/pattern_search.py` (2 `Prediction()` call sites), `kato/workers/pattern_processor.py` (single-symbol fast-path dict now emits both fields)
- Tests updated (2 files): `tests/tests/unit/test_fuzzy_token_matching.py` (5 assertions, class renamed `TestAnomaliesStructure`→`TestFuzzyMatchesStructure`), `tests/tests/unit/test_filter_pipeline_parameters.py` (1 assertion)
- Docs updated (8 files): `docs/reference/prediction-object.md`, `docs/reference/session-configuration.md`, `docs/reference/api/predictions.md`, `docs/reference/api/configuration.md`, `docs/research/pattern-matching.md`, `docs/users/predictions.md`, `docs/users/configuration.md`, `docs/users/api-reference.md`. `CHANGELOG.md` `[Unreleased]` has a "Changed (BREAKING)" entry for anomalies/fuzzy_matches and a "Fixed" entry for the repeated-symbol bug.
- Verification: 233 passed / 1 skipped across unit prediction suites, integration prediction suites, and `tests/tests/api`. One failure, pre-existing and unrelated: `tests/tests/api/test_monitoring_endpoints.py::TestMonitoringEndpoints::test_metrics_collection_after_requests` (`assert 3204.0 > 3204.0`) — `/metrics` `total_requests` bounces between two values across consecutive reads (3208 → 1454 → 3208), consistent with per-worker in-process metrics under multiple uvicorn workers. Recorded as a known issue/follow-up, not part of this task — see `planning-docs/SPRINT_BACKLOG.md`.
- Operational notes recorded (knowledge refinement): the live `kato` container on `:8000` belongs to the `deployment/` compose project (`deployment/docker-compose.override.yml` pins `image: kato:latest`) — `docker compose restart` from the repo root does **not** pick up code changes; working sequence is `docker compose build kato` (root) then `docker compose -f deployment/docker-compose.yml -f deployment/docker-compose.override.yml up -d kato`. Also `./run_tests.sh` only honors its first path argument — multi-file runs need pytest directly with `PYTHONPATH="$PWD:$PWD/tests" ./venv/bin/python -m pytest`.
- **RESOLVED 2026-09-09**: this breaking API change was released as part of **KATO v5.0.0** with a major version bump — see DECISION-022 and `planning-docs/completed/features/2026-09-09-kato-v5.0.0-release.md`. Now committed as `a0e4acf`.

**Metadata Sidecar Re-Learn Duplicate SELECT Eliminated (+ Backlog Item Framing Correction) — COMPLETE (2026-09-09)**
- Status: COMPLETE (round-trip elimination) — the P2 "Metadata sidecar write path is un-batched" item is **partially** resolved, not closed; the append-only structural fix remains open
- Ad-hoc bug/optimization fix (grew out of the P2 item filed during the same-day configuration audit); Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-018 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/optimizations/2026-09-09-metadata-sidecar-relearn-duplicate-select-eliminated.md`
- **Framing correction**: the item as originally filed said the fix "needs a batched upsert call shape at the `learnPattern` level." That's unachievable — `learn()` produces exactly one Pattern per call and never fans out, so there's no batch to form within a request; forming one across requests would need a per-worker buffer, which is exactly what `f809a84` removed to fix a correctness bug (orphaned rows across the 4 uvicorn workers). Corrected framing: **eliminate round trips, don't group them**. (Nuance: `observe-sequence` with `learn_after_each=True` can produce N+1 learns in one request, but that loop is strictly sequential — each `learnPattern` mutates Redis stats the next iteration reads — so it isn't safe to batch either.)
- Root cause: the re-learn path SELECTed the same ClickHouse row twice per learn — `knowledge_base.py`'s call to `metadata_router.get_metadata()` fetched the full row then discarded the metric columns (entropy/normalized_entropy/global_normalized_entropy/tf_vector) plus an unused Redis frequency `MGET`; `upsert_pattern_metadata` then re-issued the identical SELECT to recover those discarded columns.
- Fix (2 files, +39/-5): new `metadata_router.get_metadata_for_merge()` (raw full row, no unused Redis lookup); `upsert_pattern_metadata` gained optional `prev=` so a caller that already read the row can hand it over (`prev=None` preserves old behavior for other callers); `knowledge_base.py`'s re-learn branch threads the row through as `prev=`
- Measured: re-learn path 2 SELECTs → 1 (unit-level instrumentation); end-to-end against the running container, background noise subtracted: 8 → 7.27 ClickHouse queries per re-learn; entropy/tf_vector survival verified directly through the `prev`-threaded path; `test_emotives_comprehensive.py` + `test_metadata_comprehensive.py` 22 passed; full suite 452 passed / 4 skipped / 3 failed (best result this session; remaining 3 are the known multi-worker session_cleanup + websocket failures)
- Design constraint recorded prominently (see archive + DECISION-018): the NEW-pattern-branch read in `upsert_pattern_metadata` looks redundant but is deliberately kept — `is_new` comes from a Redis `SETNX` that can be empty while ClickHouse still holds the row post Redis-loss-then-rehydrate (hit twice in this project: April 2026 persistence incident, and this session's conftest FLUSHALL bug). Also: `wait_for_async_insert=1` on this path is load-bearing (unlike `patterns_data`'s `=0`) — emotives accumulation is a cross-process read-modify-write, so a re-learn inside the ~200ms async-insert window would read stale emotives
- **Open follow-up (not done)**: the structural fix — make emotives/metadata append-only, apply `persistence` at read time (`groupArray`+tail; `groupUniqArray` for metadata) instead of merging on write — remains open. Cost: schema split of `patterns_metadata`, backfill, reader updates. See `planning-docs/SPRINT_BACKLOG.md` "Follow-up: Metadata sidecar read-modify-write shape"
- Also filed: P3 test flakiness in `test_bayesian_likelihood_equals_similarity` (observed during verification, unrelated to this fix — likely the same `patterns_data` async_insert visibility race as backlog item 1 below) — see `planning-docs/SPRINT_BACKLOG.md`

**Configuration Audit: Env Var Wiring, Dead-Parameter Removal, and `/concurrency` 4x Undercount Fix — COMPLETE (2026-09-09)**
- Status: COMPLETE — resolves the prior "dead `KATO_*` env names" P2 backlog item (with a corrected, narrower understanding), plus wiring/cleanup/bug fixes beyond that item's original scope
- Ad-hoc audit (grew out of the 2026-09-08 dead-env-names finding, not from a queued initiative); Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-017 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/refactors/2026-09-09-configuration-audit-wiring-dead-parameter-removal.md`
- Corrected understanding: `KATO_BATCH_SIZE` was dead on two independent levels, not one — `json_schema_extra={'env': ...}` never bound (pydantic-v1 idiom, ignored by v2), **and** `settings.performance.batch_size` had zero consumers anywhere, so there was never a lost-performance impact as the original item implied. `KATO_VECTOR_BATCH_SIZE` bound correctly via raw `os.getenv()` but its attribute also had no consumers.
- Key finding: KATO already batches ClickHouse pattern writes server-side via `async_insert=1` (`clickhouse_writer.py`), coalescing across all uvicorn workers. Client-side buffering is deliberately disabled (`DEFAULT_BATCH_SIZE=1`; commit `f809a84` dropped it from 50 to 1 to fix a per-worker orphaned-row correctness bug). Wiring `batch_size` would have re-introduced that bug, so it was deleted instead of wired.
- Bugs fixed: `/concurrency` under-reported capacity 4x (`UVICORN_WORKERS`/`UVICORN_LIMIT_CONCURRENCY` never exported by uvicorn; corrected to `KATO_WORKERS`/`KATO_LIMIT_CONCURRENCY`, new `WORKER_COUNT` constant); 5 dead env names now bound via `AliasChoices` (`KATO_USE_TOKEN_MATCHING`, `KATO_FUZZY_TOKEN_THRESHOLD`, `KATO_USE_FAST_MATCHING`, `KATO_USE_INDEXING`, `KATO_CONFIG_FILE`; `SORT` deliberately not aliased)
- Newly wired: `LOG_FORMAT`/`LOG_OUTPUT` (behavior change: logs now default to stdout, was stderr), `CONNECTION_POOL_SIZE` (default 10→200), `REQUEST_TIMEOUT` (compose's 120.0 now genuinely applies), `fuzzy_token_threshold`
- Deleted: `performance.batch_size`, `use_optimized`, `vector_batch_size`, `vector_search_limit`, `auto_learn_enabled`, `auto_learn_threshold`, `service_version`, `QDRANT_COLLECTION_PREFIX`, entire `APIConfig` class, `KATO_ARCHITECTURE_MODE`/`KATO_STRICT_MODE` dead reads, 4 zero-importer modules (`config/database.py`, `config/api.py`, `config/user_config.py`, `storage/query_batcher.py`); removed from compose files, Helm chart, 14 docs
- Verification: ruff clean (net -4 findings); settings load + vectordb `EXAMPLE_CONFIGS` validate; image rebuilt/restarted; `/concurrency` confirmed 4/400 live; vector observe+learn+count 200; full suite 451 passed / 4 skipped / 4 failed (best result this session; remaining 4 are the known multi-worker websocket/session issues)
- New backlog items filed: P2 metadata-sidecar write path un-batched (synchronous per-learn ClickHouse round trip; real batching win — **the "needs batched call shape" fix direction below was later corrected as unachievable; see DECISION-018 and "Previous Task" above**); P3 dead no-op flush methods in `clickhouse_writer.py`; P3 `CLAUDE.md` PROCESSOR_ID drift; P3 aspirational JWT docs; P3 stale gunicorn performance-tuning docs — see `planning-docs/SPRINT_BACKLOG.md`

**`.env`/dotenv-settings Crash Bug Fix — COMPLETE (2026-09-08)**
- Status: COMPLETE — bug fixed, verified end-to-end
- Ad-hoc bug fix (originally logged P2 backlog item, not from a queued initiative); Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-016 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/bugs/2026-09-08-env-dotenv-settings-crash.md`
- Bug (as originally logged): `.env`'s `REDIS_PERSISTENCE=true` crashed a locally-run (non-Docker) KATO server with a pydantic `ValidationError`
- Real root cause (broader): `Settings.model_config` declared `env_file='.env'` while inheriting `extra='forbid'`; pydantic-settings' dotenv loader forwards every unmatched `.env` key onto the model, so nearly every real KATO variable (`LOG_LEVEL`, `QDRANT_HOST`, `REDIS_URL`, `CLICKHOUSE_HOST`) crashed it, while a couple (`SERVICE_NAME`, `SESSION_TTL`) were silently swallowed via accidental field-name prefix matching. `.env` was effectively unusable outside Docker. Docker was never affected (`.env` not `COPY`ed into the image)
- Fix: new `kato/env_loader.py` loads `.env` into `os.environ` via `python-dotenv` (deterministic order: `KATO_ENV_FILE` -> repo-root `.env` -> CWD `.env`; `KATO_SKIP_DOTENV=1` opt-out), called first thing in `kato/__init__.py` (reaches both pydantic `Settings` and the several hot paths that read `os.environ` directly and never go through pydantic); `env_file`/`env_file_encoding` removed from `Settings.model_config`; `extra='forbid'` deliberately kept (still protects `KATO_CONFIG_FILE` validation); `.env.example` rewritten (dead names removed); `kato.api.main` -> `kato.services.kato_fastapi` corrected across 12 docs; new `make run` target; `requirements.lock` regenerated
- Verification: crash gone; `.env` values (`QDRANT_PORT`/`LOG_LEVEL`/`REDIS_ENABLED`/`SESSION_TTL`) confirmed genuinely applying; process env still beats `.env`; `KATO_SKIP_DOTENV` opts out; CWD-independent; `make run` fully functional (observe/learn/patterns-count/predictions/clear-all all 200, learn->count 0->1->0); Docker unaffected (no `.env` in image, compose values still win). Full suite 447 passed / 2 skipped / 5 failed (improvement on 446/2/6 baseline; remaining 5 are the known multi-worker websocket/session backlog bug)
- Incidental findings fixed via the lock regeneration: `xxhash` was declared in `requirements.txt` but missing from `requirements.lock` (never installed in the container — `MINHASH_HASH_FUNC=xxhash` silently fell back to SHA-1); stale `pymongo`/`dnspython` were still pinned despite MongoDB's v3.0 removal (currently installed in the running container). Both corrected in the lock file; not yet reflected in the running container until the next `docker compose build --no-cache kato`
- New backlog item added: dead `KATO_*` env names via `json_schema_extra={'env': ...}` (pydantic-v1 idiom, ignored by pydantic-settings v2) — `docker-compose.yml`'s `KATO_BATCH_SIZE=10000` has no effect; P2, see `planning-docs/SPRINT_BACKLOG.md`

**`start.sh clean-data` ClickHouse No-Op Bug Fix + Local Test Data Purge — COMPLETE (2026-09-08)**
- Status: COMPLETE — bug fixed, verified end-to-end, then used to purge all local test data at the user's explicit direction
- Ad-hoc bug fix + user-directed maintenance action (not from a queued initiative); Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Archive: `planning-docs/completed/bugs/2026-09-08-start-sh-clean-data-clickhouse-noop.md`
- Bug: ClickHouse step ran `DROP TABLE IF EXISTS default.patterns_data`, but pattern tables live in the `kato` database, not `default` — silent no-op (masked by `IF EXISTS` + suppressed stderr) that unconditionally reported success while never touching `patterns_data`, `patterns_metadata`, `lsh_buckets`, or `pattern_stats`
- Fix: `TRUNCATE TABLE IF EXISTS kato.$table` loop over all four tables; `2>/dev/null` suppression removed so future failures surface; `BGREWRITEAOF` added after Redis `FLUSHALL` to reclaim AOF disk
- Maintenance: purged 238 kb_ids / 2,977 rows (patterns_data) + 1,313 kb_ids / 3,595 rows (patterns_metadata) from ClickHouse, 56 Redis keys, 13 Qdrant `vectors_test_*` collections; Redis disk reclaimed 4.4 GB → 40 KB
- Verification: all four ClickHouse tables 0 rows/schema intact, Redis DBSIZE 0, Qdrant no collections, `/health` 200, learn→count→clear-all smoke test correct (0→1→0); `tests/tests/api/` + `tests/tests/integration/test_database_persistence.py` — 60 passed / 1 skipped from the empty state
- Knowledge refinement: corrected an earlier same-day claim that Redis persistence was disabled — `REDIS_PERSISTENCE=true` has been set in `.env`/`deployment/.env` since 2026-04-13; persistence protects against restarts/crashes, not explicit deletion, so it never prevented the FLUSHALL data-loss risk

**Pattern Count Endpoint — COMPLETE (2026-09-08)**
- Status: COMPLETE — `GET /patterns/count` added, storage-layer dead code wired up, doc drift fixed
- Ad-hoc feature work (not from a queued initiative); Multi-Worker Uvicorn initiative below remains next in the sprint backlog
- Decision: DECISION-015 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/features/2026-09-08-pattern-count-endpoint.md`
- Test results: full suite 448 passed / 2 skipped / 4 failed (4 failures target a stale port-8000 container, unrelated); API suite 50 passed; integration persistence suite 10 passed

**Redis OOM Fix: Move Per-Pattern Metadata from Redis to ClickHouse — COMPLETE (2026-06-18)**
- Status: COMPLETE — all phases done, dual-write scaffolding removed, ClickHouse sole metadata store
- Engineering complete (phases 0–5): 2026-05-20 / Staging validated (phases 3–5): 2026-05-22
- Correctness bug fixed + finalization (phases 6–7, dual-write removal): 2026-06-18
- Initiative File: `planning-docs/initiatives/redis-oom-clickhouse-metadata-migration.md`
- Decision: DECISION-014 in `planning-docs/DECISIONS.md`
- Archive: `planning-docs/completed/features/2026-06-18-redis-clickhouse-metadata-migration-complete.md`
- Final test results: 446 passed, 6 pre-existing failures (unrelated to migration)
- Key correctness fix: `version UInt64` (`time.time_ns()`) replaces `updated_at DateTime` as `ReplacingMergeTree` version and `argMax` tiebreaker — eliminates same-second row ambiguity that lost emotive rolling-window merges

**Multi-Worker Uvicorn + Concurrent Training Safety**
- Status: QUEUED (planned 2026-04-20, superseded by Redis OOM initiative — now ready to resume)
- Plan File: `/Users/sevakavakians/.claude/plans/ultrathink-enable-multi-worker-recursive-marble.md`
- Objective: Enable `--workers N` uvicorn, fix per-worker ClickHouse buffer orphan risk, close SETNX/frequency races
- Note: Distributed session locks are NOT in scope

## Critical Issue Discovered

**Bug**: Session isolation broken in KATO v3.0
**Root Cause**: KatoProcessor is stateful (holds STM, emotives, percept_data as instance variables)
**Impact**: Multiple sessions with same node_id share processor instance → session data leaks
**Current Workaround**: Processor locks (forces sequential processing - architectural band-aid)
**Proper Fix**: Make KatoProcessor stateless (standard web application pattern)

## Progress - Stateless Processor Refactor Initiative
**Total Progress: 52% COMPLETE** 🎯 (Phases 1 & 3 Complete, Phase 2 In Progress - 60%)

### Phase 1: Stateless Processor Refactor (INCOMPLETE - 80%) ⚠️
**Duration**: 1-2 days (30-44 hours actual + additional time needed)
**Status**: INCOMPLETE - Critical issues discovered 2025-11-26

**Tasks**:
1. ✅ Make MemoryManager stateless (Phase 1.1 - COMPLETE)
   - Converted all methods to static/pure functions
   - Removed all instance variables (symbols, time, emotives, percept_data)
   - All methods accept state as input, return new state as output
   - Commit: 3dc344d
2. ✅ Update KatoProcessor to accept SessionState (Phases 1.2-1.5 - COMPLETE)
   - __init__: Removed all session-specific instance variables
   - observe(): Accepts session_state + config, returns new state dict
   - get_predictions(): Accepts session_state + config, returns predictions
   - learn(): Accepts session_state, returns (pattern_name, new_stm)
   - Commit: 4a257d6
3. ✅ Update session endpoints to use stateless pattern (Phases 1.6-1.8 - COMPLETE)
   - observe_in_session: Calls processor.observe(observation, session_state, config)
   - get_session_predictions: Calls processor.get_predictions(session_state, config)
   - learn_in_session: Calls processor.learn(session_state)
   - observe_sequence_in_session: Chains state through sequence
   - All follow: load session → call processor → save returned state
   - Commit: 8e74f94
4. ⚠️ Remove all processor locks (Phases 1.9-1.10 - REVERTED)
   - **CRITICAL**: Lock removal was premature
   - **Root Cause**: Pattern processor still shares STM across sessions (pattern_processor.STM instance variable)
   - **Test Failures**: 2 of 5 session isolation tests failing
     - test_stm_isolation_concurrent_same_node: Session 1 STM overwritten by Session 2
     - test_stm_isolation_after_learn: Session 1 STM changed from [['hello'], ['world']] to [['foo'], ['bar']]
   - **Legacy Sync Code Found**: get_session_stm endpoint syncs STM FROM processor TO session
   - **Fix Applied**: Re-added processor-level locks as temporary fix (commit pending)
   - **Next Steps**: Find and remove all processor→session sync code, make pattern_processor truly stateless
5. ✅ Update helper modules (Phase 1.7 - COMPLETE)
   - observation_processor: Compatible with stateless MemoryManager
   - pattern_operations: Uses MemoryManager static methods
   - Commit: 8e74f94
6. ⏸️ Make pattern_processor stateless (Phase 1.11 - NEW TASK REQUIRED)
   - Pattern processor stores STM as instance variable (violates stateless design)
   - Pattern processor is shared across sessions with same node_id
   - Need to remove processor.STM and make fully stateless
   - Need to find/remove all processor→session sync code

**Architecture Status**:
- ⚠️ LOCKS RE-ADDED: Temporarily restored to fix session isolation bug
- ⚠️ SEQUENTIAL PROCESSING: Still bottlenecked until pattern_processor is stateless
- ❌ SESSION ISOLATION: Tests failing - STM leaking between sessions
- ⏸️ TRUE CONCURRENCY: Blocked until pattern_processor refactor complete
- ⏸️ HORIZONTAL SCALABILITY: Blocked until stateless pattern complete

### Phase 2: Test Updates (IN PROGRESS - 60%)
**Duration**: 1 day (14-19 hours)
**Status**: IN PROGRESS - 3 of 5 tasks complete (2025-11-28)

**Tasks**:
1. ✅ Update test fixtures (2-3 hours) - COMPLETE
   - Deprecated aliases added for backward compatibility
   - Modern config terminology available
   - Both old and new methods work
2. ✅ Run session isolation test (1 hour) - COMPLETE
   - All 5 session isolation tests passing
   - Phase 1 stateless refactor successful
3. ✅ Update gene references (3-4 hours, 47 occurrences, 9 files) - COMPLETE
   - **Files Modified**: 8 test files
   - **Total Changes**: 47 occurrences replaced
   - All update_genes() calls → update_config()
   - All get_genes() calls → get_config()
   - Comments and documentation updated
   - Deprecated aliases remain in fixtures (intentional)
   - **Test Results**: All updated tests passing
   - **Pre-existing Issue**: 1 test failure in test_rolling_window_integration.py::test_time_series_pattern_learning (unrelated to terminology changes)
4. ⏸️ Create configuration tests (4-6 hours)
   - Session config creation/updates
   - Default values and validation
5. ⏸️ Create prediction metrics tests (4-6 hours)
   - Bayesian metrics tests
   - TF-IDF score tests

### Phase 3: Documentation Updates (COMPLETE ✅ - 100%)
**Duration**: 0.5 days (6 hours actual)
**Status**: 100% COMPLETE (2025-11-28)

**Tasks**:
1. ✅ Remove MongoDB references (~200 references across 24 files) - COMPLETE
   - Manually updated 3 critical architecture files
   - Batch updated 21 additional documentation files via general-purpose agent
   - Total: ~200 MongoDB references removed
   - Files: HYBRID_ARCHITECTURE.md (4), KB_ID_ISOLATION.md (1), configuration-management.md (1), 21 others (~194)
2. ✅ Verify documentation completeness - COMPLETE
   - No MongoDB references remain in active documentation
   - Archive and investigation directories preserved as historical records

### Phase 4: Verification & Testing (PENDING - 0%)
**Duration**: 0.5 days (7-9 hours)
**Status**: Blocked by Phase 1 & 2

**Tasks**:
1. ⏸️ Full test suite execution (1 hour)
2. ⏸️ Session isolation stress test (2-3 hours)
3. ⏸️ Concurrent load test (2-3 hours)
4. ⏸️ Manual testing (2-3 hours)
5. ⏸️ Performance benchmarking (2-3 hours)

### Phase 5: Cleanup (PENDING - 0%)
**Duration**: 0.25 days (2-8 hours)
**Status**: Blocked by Phase 4

**Tasks**:
1. ⏸️ Remove obsolete gene code (2-3 hours)
2. ⏸️ Update CLAUDE.md (1-2 hours)
3. ⏸️ Add ADR-001 architecture decision record (2-3 hours)

## Active Files
**Phase 1 Target Files**:
- `kato/workers/memory_manager.py` - Make stateless
- `kato/workers/kato_processor.py` - Accept SessionState parameters
- `kato/api/endpoints/sessions.py` - Update to stateless pattern
- `kato/api/endpoints/observe.py` - Update to stateless pattern
- `kato/api/endpoints/predictions.py` - Update to stateless pattern
- `kato/api/endpoints/learn.py` - Update to stateless pattern
- `kato/api/endpoints/recall.py` - Update to stateless pattern
- `kato/api/endpoints/clear.py` - Update to stateless pattern
- `kato/api/endpoints/config.py` - Update to stateless pattern
- `kato/processors/processor_manager.py` - Remove locks
- `kato/workers/observation_processor.py` - Update to stateless
- `kato/workers/pattern_operations.py` - Update to stateless

## Next Immediate Action
**SUPERSEDED (2026-09-10) — see "Current Task" at the top of this file for the live status.** Current next action: Phase 1.6 lock-free refactor (DECISION-025 Option B) for the Multi-Worker Uvicorn + Concurrent Training Safety initiative. The historical content below is kept for continuity.

~~**Resume Multi-Worker Uvicorn + Concurrent Training Safety**~~

The configuration audit (env var wiring, dead-parameter removal) is complete. The next queued initiative is multi-worker uvicorn support (see SPRINT_BACKLOG.md for full plan). Known backlog bugs (all P2 unless noted, non-blocking):

1. **Bug: patterns_data async_insert visibility race (Root cause #1)** — P2
   - `knowledge_base.py:~413` `wait_for_async_insert=0` on patterns_data writes; no server-queue drain on the learn/predict hot path
   - Symptom: flaky "0 predictions" under load; `test_bayesian_likelihood_equals_similarity` passes in isolation but fails in full suite
   - Fix: add server-side queue drain or switch specific write to `wait_for_async_insert=1`

2. ~~**Bug: session delete does not decrement active-session count (Root cause #3)**~~ — **RESOLVED/RECHARACTERIZED 2026-09-09**: not a product bug. The rewritten `test_session_cleanup` (see `tests/tests/integration/test_worker_topology.py` work above, DECISION-020) waits for the documented per-process `/sessions/count` TTL cache (`SESSION_COUNT_CACHE_TTL_SECONDS`, default 5) to expire before reading, and passes deterministically. The count converges correctly; the original test simply read a cached value too early. See `planning-docs/completed/features/2026-09-09-worker-topology-tests-and-worker-pid.md`.

3. ~~**Bug: Multi-worker (`KATO_WORKERS=4`) breaks websocket event delivery**~~ — **RESOLVED 2026-09-09** (websocket-delivery half). Fixed via Redis pub/sub fan-out — see DECISION-021 and `planning-docs/completed/features/2026-09-09-websocket-cross-worker-broadcaster-redis-pubsub.md`. `tests/tests/integration/test_worker_topology.py` now passes 15/15 across `KATO_WORKERS` in {1, 2, 4}. Full suite: 475 passed / 4 skipped / 0 failed.
   - **Still open, separate symptom**: `test_concurrent_session_modifications` losing half its concurrent writes (`assert 5 == 10`, originally reported 2026-09-08) was never confirmed to share this root cause and is **not** addressed by the pub/sub fix — remains open/unconfirmed. See `planning-docs/SPRINT_BACKLOG.md`.
   - Overlaps with the "Multi-Worker Uvicorn + Concurrent Training Safety" initiative — see `planning-docs/SPRINT_BACKLOG.md`

4. **Follow-up: Metadata sidecar read-modify-write shape (structural fix — append-only emotives/metadata)** — P2 (discovered 2026-09-09 during configuration audit; re-scoped and partially resolved 2026-09-09)
   - Originally filed as needing "a batched call shape at the `learnPattern` level" — that framing was **wrong** and has been corrected (see DECISION-018): `learn()` produces exactly one Pattern per call with no fan-out, so there is no batch to form; the achievable fix is round-trip elimination, not call grouping
   - **Already fixed**: the re-learn path's duplicate ClickHouse SELECT is eliminated (2 → 1) — see `planning-docs/completed/optimizations/2026-09-09-metadata-sidecar-relearn-duplicate-select-eliminated.md`
   - **Still open**: the read-modify-write shape itself (why `upsert_pattern_metadata` must read before writing at all, and why it's forced onto blocking `wait_for_async_insert=1`). Structural fix is making emotives/metadata append-only — see `planning-docs/SPRINT_BACKLOG.md` "Follow-up: Metadata sidecar read-modify-write shape"

**Resolved 2026-09-09** (previously item 3 here): dead `KATO_*` env names via `json_schema_extra={'env': ...}` — see "Previous Task" above and `planning-docs/SPRINT_BACKLOG.md` Recently Completed. Corrected understanding: the impact was overstated (`batch_size` had zero consumers regardless of binding); `batch_size` was deleted rather than wired, other dead names were aliased forward.

## Blockers
**1 active blocker (severe, confirmed) — 2026-09-10**: observe path deadlocks any uvicorn worker on overlapping same-node_id requests (BRIDGE-pattern lock introduced in `52e9284`, holds a blocking `multiprocessing.Lock` across an `await`). Blocks Phase C and closure of the "Multi-Worker Uvicorn + Concurrent Training Safety" initiative. Decision pending: Option A (asyncio.Lock, keeps a lock) vs Option B (Phase 1.6 stateless-STM refactor, no-locks-rule compliant, recommended). See "Current Task" above and `planning-docs/project-manager/pending-updates.md`.

Other backlog bugs (Phase A/B related, P2) remain non-blocking.

## Context
**Current Initiative**: Stateless Processor Refactor (Critical Priority)

**Background**:
- KATO v3.0 has a critical session isolation bug
- Multiple sessions with same node_id share processor instance
- Stateful processor design causes session data to leak
- Current workaround (processor locks) causes sequential processing bottleneck
- Proper fix requires architectural refactor to stateless pattern

**Objective**:
Make KatoProcessor stateless following standard web application patterns:
- Processors accept session state as parameters
- Processors return new state as results
- No instance variable mutations
- No locks needed (true concurrent access)

**Expected Benefits**:
- ✅ Session isolation guaranteed
- ✅ True concurrency (5-10x performance improvement)
- ✅ Horizontal scalability
- ✅ Simpler code (no lock management)
- ✅ Standard web architecture pattern

**Timeline**: 2-3 days total

## Key Metrics - Stateless Refactor Initiative

**Timeline**:
- **Phase 1**: 1-2 days (30-44 hours) - Core refactoring
- **Phase 2**: 1 day (14-19 hours) - Test updates
- **Phase 3**: 0.5 days (4-6 hours) - Documentation (parallel)
- **Phase 4**: 0.5 days (7-9 hours) - Verification
- **Phase 5**: 0.25 days (2-8 hours) - Cleanup
- **Total**: 2.5-3.5 days (51-72 hours)

**Scope**:
- Files to modify: ~15 core files
- Tests to update: ~9 test files (47 occurrences)
- Documentation to update: ~20+ docs (224 MongoDB references)
- New tests to create: 3 test files

**Performance Targets**:
- 5-10x throughput improvement
- 50-80% latency reduction
- Zero lock contention
- Linear scaling with concurrent sessions

**Code Quality Targets**:
- 100% test pass rate
- Zero session data leaks
- No instance variable mutations
- Clean functional signatures

## Documentation
- **Initiative Plan**: planning-docs/initiatives/stateless-processor-refactor.md
- **Architecture Decision**: docs/architecture-decisions/ADR-001-stateless-processor.md (to be created)
- **Related Work**: planning-docs/initiatives/hybrid-clickhouse-redis.md (v3.0 architecture)

## Recent Achievements
- **Bug Fix: `.env`/dotenv-settings Crash — COMPLETE** (2026-09-08): BUG FIX (P2, root cause broader than originally logged)
  - **What**: Originally logged as `.env`'s `REDIS_PERSISTENCE=true` crashing a locally-run (non-Docker) KATO server. Real root cause: `Settings.model_config` declared `env_file='.env'` while inheriting `extra='forbid'`; pydantic-settings' dotenv loader forwards every key it can't match onto the model, so nearly every real `.env` variable (`LOG_LEVEL`, `QDRANT_HOST`, `REDIS_URL`, `CLICKHOUSE_HOST`) crashed it, while a couple (`SERVICE_NAME`, `SESSION_TTL`) were silently swallowed via accidental prefix-matching. `.env` was effectively unusable outside Docker; Docker itself was never affected (`.env` not `COPY`ed into the image)
  - **Fix**: New `kato/env_loader.py` loads `.env` into `os.environ` via `python-dotenv` (order: `KATO_ENV_FILE` -> repo-root `.env` -> CWD `.env`; `KATO_SKIP_DOTENV=1` opt-out), called first in `kato/__init__.py` so it reaches both pydantic `Settings` and the several hot paths reading `os.environ` directly (never through pydantic). `env_file`/`env_file_encoding` removed from `Settings.model_config`; `extra='forbid'` deliberately kept (still protects `KATO_CONFIG_FILE` validation). `.env.example` rewritten (dead names removed); `kato.api.main` -> `kato.services.kato_fastapi` corrected across 12 docs; new `make run` target; `requirements.lock` regenerated
  - **Verification**: crash reproduced then gone; `.env` values (`QDRANT_PORT`/`LOG_LEVEL`/`REDIS_ENABLED`/`SESSION_TTL`) confirmed genuinely applying; process env still beats `.env`; `KATO_SKIP_DOTENV` opts out; CWD-independent; `make run` produced a fully working non-Docker server (observe/learn/patterns-count/predictions/clear-all all 200, learn->count 0->1->0); Docker unaffected (compose values still win)
  - **Test results**: full suite 447 passed / 2 skipped / 5 failed — improvement on the 446/2/6 baseline; remaining 5 are the already-characterized multi-worker websocket/session backlog bug (item 4 below), unrelated
  - **Incidental findings fixed via lock regeneration**: `xxhash` was declared in `requirements.txt` but missing from `requirements.lock` (never installed in the container; `MINHASH_HASH_FUNC=xxhash` silently fell back to SHA-1); stale `pymongo`/`dnspython` still pinned in the lock despite MongoDB's v3.0 removal (currently installed in the running container). Both corrected in the lock file — effective on the next `docker compose build --no-cache kato`, not yet in the running container
  - **New backlog item**: dead `KATO_*` env names via `json_schema_extra={'env': ...}` (pydantic-v1 idiom, ignored by pydantic-settings v2) — `docker-compose.yml`'s `KATO_BATCH_SIZE=10000` has no effect — P2, see item 3 above and `planning-docs/SPRINT_BACKLOG.md`
  - **Decision**: DECISION-016 in `planning-docs/DECISIONS.md`
  - **Archive**: `planning-docs/completed/bugs/2026-09-08-env-dotenv-settings-crash.md`
- **Bug Fix: `start.sh clean-data` ClickHouse No-Op — COMPLETE + Local Test Data Purge** (2026-09-08): BUG FIX + MAINTENANCE
  - **What**: `./start.sh clean-data`'s ClickHouse step ran `DROP TABLE IF EXISTS default.patterns_data` — wrong database (tables live in `kato`, not `default`), so the command silently no-opped (masked by `IF EXISTS` + `2>/dev/null`) while unconditionally printing "✓ All database data has been cleared!" It also never referenced `patterns_metadata`, `lsh_buckets`, or `pattern_stats` at all
  - **Fix**: Replaced with a `TRUNCATE TABLE IF EXISTS kato.$table` loop over all four real tables (preserves schema/partitioning, no `init.sql` re-run needed); removed `2>/dev/null` so future failures print a per-table warning; added Redis `BGREWRITEAOF` after the existing `FLUSHALL` (FLUSHALL empties the keyspace but doesn't shrink the on-disk AOF)
  - **Verification**: 347/370 rows across `patterns_data`/`patterns_metadata`, 1721 Redis keys, 2 Qdrant collections all brought to 0/empty by one `clean-data` run; ClickHouse tables confirmed still present with schema intact; `bash -n` clean
  - **Maintenance action**: user confirmed all local data is test data, not production ("They can all be cleared out"), closing out a separate open question about recovering pre-flush Redis metadata (no recovery needed/attempted). Purged 238 kb_ids / 2,977 rows (`patterns_data`) + 1,313 kb_ids / 3,595 rows (`patterns_metadata`, including the former `node0_kato`/`node1_kato`), 56 Redis keys, 13 Qdrant `vectors_test_*` collections; Redis disk reclaimed 4.4 GB → 40 KB via `BGREWRITEAOF` (AOF had a 2.69 GB Apr 28 base + 2.07 GB incremental log)
  - **Post-cleanup verification**: all 4 ClickHouse tables 0 rows/schema intact, Redis `DBSIZE` 0, Qdrant no collections, `/health` 200; learn→count→clear-all smoke test correct (0→1→0); `tests/tests/api/` + `tests/tests/integration/test_database_persistence.py` — 60 passed / 1 skipped from the empty state
  - **Knowledge refinement**: corrected an earlier same-day claim (in this file and two archive docs) that Redis persistence was disabled/absent by default. It was wrong — `REDIS_PERSISTENCE=true` is set in both `.env` and `deployment/.env`, unchanged since the 2026-04-13 fix, and the running container has `--appendonly yes`, `aof_enabled:1`. Persistence protects against restarts/crashes, not explicit deletion commands — it never prevented the FLUSHALL-related data-loss risks
  - **Archive**: `planning-docs/completed/bugs/2026-09-08-start-sh-clean-data-clickhouse-noop.md`
- **Bug Fix: conftest.py Redis FLUSHALL Scoped to Ephemeral Keys — COMPLETE** (2026-09-08): BUG FIX (P2, data-loss risk)
  - **What**: `tests/tests/conftest.py`'s `flush_redis_before_tests` fixture no longer runs an unconditional `docker exec kato-redis redis-cli FLUSHALL`. It now deletes only ephemeral session/STM keys via a new `EPHEMERAL_KEY_PATTERNS = ("kato:session:*", "stm:events:*", "stm:global")` constant, using `redis.Redis(...).scan_iter()` with batched deletes (batches of 1000)
  - **Connection**: Uses the `redis` Python client honoring `REDIS_HOST`/`REDIS_PORT` env vars instead of hardcoded `docker exec kato-redis`; `subprocess` import removed, `os`/`redis` added
  - **Escape hatch**: `KATO_TEST_REDIS_FLUSHALL=1` restores the full FLUSHALL (with a printed warning) for a Redis dedicated to testing
  - **Why safe**: Durable pattern metadata is namespaced under `kb_id` (`<kb_id>:frequency:*`, `:symbols:freq`, `:symbols:pmf`, `:symbol_to_patterns:*`, `:affinity:*`, `:global:*`, `:prediction:*` per `kato/storage/redis_writer.py`), which cannot match any of the three ephemeral patterns
  - **Verification**: Seeded durable metadata (including adversarial `kb_id="kato"`) plus ephemeral keys, ran a test session, confirmed durable keys survived intact and ephemeral keys were cleared; confirmed `KATO_TEST_REDIS_FLUSHALL=1` still full-flushes; ruff clean
  - **Test results**: full suite (excluding performance) 446 passed, 2 skipped, 6 failed — all 6 failures confirmed pre-existing and unrelated (identical failures reproduce under old FLUSHALL behavior via `KATO_TEST_REDIS_FLUSHALL=1`)
  - **New bug characterized from the 6 failures**: multi-worker (`KATO_WORKERS=4`) breaks websocket event fan-out and concurrent session write consistency — added as new backlog item 4 above, see `planning-docs/SPRINT_BACKLOG.md`
  - **Archive**: `planning-docs/completed/bugs/2026-09-08-conftest-redis-flushall-scoped-to-ephemeral-keys.md`
- **Pattern Count Endpoint — COMPLETE** (2026-09-08): NEW API FEATURE + DOC FIX
  - **What**: New `GET /patterns/count` endpoint (node-scoped via `node_id` param/header, `flush` param default `true`) returns `{"pattern_count": int, "node_id": str}`. Wires up previously-dead `PatternOperations.get_pattern_count()`.
  - **Path choice**: `/patterns/count` (plural), not `/pattern/count`, to avoid being shadowed by the existing `GET /pattern/{pattern_id}` route
  - **Flush**: Handler runs in `asyncio.to_thread` (sync ClickHouse driver call); `flush=True` default guarantees read-your-writes since pattern inserts use `wait_for_async_insert=0`
  - **Decision**: ClickHouse is the authoritative count source, not the Redis `total_unique_patterns` counter (which has no decrement path and drifts high after deletions) — DECISION-015
  - **Doc fix**: `docs/reference/api/learning.md` documented a `GET /status` -> `processors.patterns_count` field that never existed; fixed. Also corrected the `/status` response shape (`total_processors`/`max_processors`/`eviction_ttl_seconds`/`processors[]`) in `docs/reference/api/health.md`, `docs/reference/api/monitoring.md`, `docs/developers/architecture.md`
  - **Client**: `examples/python-client.py` `get_pattern_count()` added, version bumped to 3.6.0
  - **Tests**: 3 new tests in `tests/tests/api/test_fastapi_endpoints.py`; dead prediction-count proxy in `tests/tests/integration/test_database_persistence.py::count_patterns_for_node` replaced with a real call to the new endpoint
  - **Test results**: full suite 448 passed / 2 skipped / 4 failed (4 failures target a stale port-8000 container, unrelated to this work); API suite 50 passed; integration persistence suite 10 passed; functional smoke confirmed 0 -> 1 after learn (12.7ms), relearn stays 1, distinct sequence goes to 2
  - **Two pre-existing issues discovered (not part of this change)**: `tests/tests/conftest.py:24` unconditional Redis FLUSHALL destroys live metadata regardless of persistence (persistence protects against restarts/crashes, not explicit deletion); `.env`'s `REDIS_PERSISTENCE=true` crashes KATO run locally outside Docker (pydantic `Settings` forbids extra inputs) — both added to backlog, see Next Immediate Action above
  - **Archive**: `planning-docs/completed/features/2026-09-08-pattern-count-endpoint.md`
- **Redis OOM Fix: Metadata Migration to ClickHouse — FULLY COMPLETE** (2026-06-18): CORRECTNESS FIX + MIGRATION FINALIZATION
  - **Correctness Bug Fixed**: `kato.patterns_metadata` used `updated_at DateTime` (1-second resolution) as both `ReplacingMergeTree` version and `argMax` tiebreaker; same-second re-learns produced identical versions, silently losing emotive rolling-window merges. Fixed by adding `version UInt64` (`time.time_ns()`) as strictly-monotonic version column; `updated_at` downgraded to `DateTime64(3)` informational only.
  - **wait_for_async_insert**: Metadata writes switched to `wait_for_async_insert=1` (low-volume; gives immediate read-after-write visibility).
  - **Dual-write removal**: `MetadataRouter` simplified to ClickHouse-only; `MetadataMigrationConfig` and `metadata_migration` field removed from `settings.py`; `KATO_METADATA_*` env vars are now no-ops.
  - **Dead code removed**: `write_metadata`, `get_metadata`, `get_metadata_batch`, `write_precomputed_metrics_batch`, `get_precomputed_metrics_batch` removed from `redis_writer.py`; migration scripts `backfill_pattern_metadata.py` and `delete_moved_redis_keys.py` deleted; migration-specific tests `test_metadata_router.py` and `test_pattern_metadata_migration.py` deleted.
  - **Test suite updated**: `test_emotives_comprehensive.py` and `test_metadata_comprehensive.py` read metadata from ClickHouse as source of truth; `redis_has_metadata_keys` helper + assertion added confirming metadata absent from Redis.
  - **Test results**: 23 failed → 6 failed (445 → 446 passed); `test_emotive_persistence_with_rolling_window` now passes.
  - **Remaining 6 failures (pre-existing, NOT this work)**: 1 flaky async_insert visibility race (`test_bayesian_likelihood_equals_similarity`), 5 session-cleanup active-count + WebSocket event timeout tests.
  - **Archive**: `planning-docs/completed/features/2026-06-18-redis-clickhouse-metadata-migration-complete.md`
- **Relicense Apache 2.0 + Ownership Consolidation - COMPLETE** (2026-05-05): ADMINISTRATIVE
  - **License**: LGPL 2.1 replaced with Apache 2.0 (explicit patent grant, no linking ambiguity, broader corporate adoption)
  - **Ownership**: All "Intelligent Artifacts" references replaced with `Sevak Avakians <sevakavakians@gmail.com>` across 14 files (pyproject.toml, setup.py, Dockerfile OCI labels, Helm chart, docs)
  - **NOTICE** file created (Apache 2.0 §4(d)); git history not rewritten; per-file SPDX headers out of scope
  - **Commit**: `781cb18` on `main`; already-published artifacts retain prior license metadata
  - **Decision**: DECISION-013 in DECISIONS.md
- **Redis Rehydration & Persistence Fix - COMPLETE** (2026-04-13): BUG FIX + RESILIENCE
  - **Problem**: 250,850 patterns trained across 4 hierarchical nodes (node0_kato–node3_kato) returned zero prediction metrics because Redis (no persistence enabled) lost all metadata on restart while ClickHouse retained pattern data
  - **Fix 1**: Created `scripts/rehydrate_redis.py` — standalone script rebuilding all Redis metadata (frequency=1, symbol stats, global counters, pre-computed entropy/TF metrics) from ClickHouse; 250,850 patterns rehydrated in 51 seconds
  - **Fix 2**: Enabled `REDIS_PERSISTENCE=true` as default in `deployment/.env.example`; added data-loss warning comments to `config/redis.conf`
  - **Fix 3**: Added defensive frequency floor (floor at 1 with warning log) in `pattern_search.py` and `pattern_processor.py` — prevents silent metric cascading to zero when pattern exists in ClickHouse but has frequency=0 in Redis
  - **Verification**: 193,900 frequency keys, 31,029 symbols, pre-computed metrics confirmed present for node0_kato; Redis at 361MB of 8GB
  - **Files Modified**: `scripts/rehydrate_redis.py` (new), `deployment/.env.example`, `config/redis.conf`, `kato/searches/pattern_search.py`, `kato/workers/pattern_processor.py`
  - **Archive**: planning-docs/completed/features/2026-04-13-redis-rehydration-persistence-fix.md
- **Affinity-Weighted Pattern Matching - COMPLETE** (2026-03-31): NEW PREDICTION FEATURE
  - **What**: Opt-in weighted prediction metrics that use per-symbol affinity scores (from Symbol Affinity, 2026-03-27) to amplify predictions whose matched symbols carry stronger emotive weight. Activates when `affinity_emotive` is set in session config.
  - **Weight Formula**: `|affinity[s]| / (freq[s] + epsilon)` — frequency-normalized affinity magnitude
  - **New Prediction Fields**: `weighted_similarity`, `weighted_evidence`, `weighted_confidence`, `weighted_snr` (all `Optional`; `None` when feature inactive)
  - **Batch Reads**: `get_symbol_affinity_batch()` and `get_symbol_frequencies_batch()` added to `redis_writer.py` — single pipeline per call
  - **Integration**: Both `predictPattern` and `_predict_single_symbol_fast` paths updated; weighted metrics feed into `potential` ensemble ranking when active
  - **Tests**: 12 new unit tests; all 288 unit tests passing; zero regressions
  - **Files Modified**: `redis_writer.py`, `pattern_search.py`, `pattern_processor.py`, `prediction.py`, `session_config.py`, `test_affinity_weighted_matching.py` (new)
  - **Archive**: planning-docs/completed/features/2026-03-31-affinity-weighted-pattern-matching.md
- **Symbol Affinity Feature - COMPLETE** (2026-03-27): NEW API FEATURE
  - **What**: Per-symbol running cumulative sum of averaged emotive values, accumulated across every pattern that contains the symbol when learned with emotives. Monotonic (never decrements), unlike pattern emotives (rolling window).
  - **Storage**: Redis HASH at `{kb_id}:affinity:{symbol}` with atomic `HINCRBYFLOAT` updates — fully namespaced by `kb_id`
  - **Write Path**: `_update_symbol_affinity()` helper integrated into both branches of `learnPattern()` in `knowledge_base.py`
  - **Read Path**: `get_symbol_affinity()` and `get_all_symbol_affinities()` in `redis_writer.py`
  - **API**: `GET /symbols/affinity` (all) and `GET /symbols/{symbol}/affinity` (single)
  - **Tests**: 10/10 new tests passing (6 unit + 4 integration); 433/442 total; zero regressions
  - **Files Modified**: `redis_writer.py`, `knowledge_base.py`, `kato_ops.py`, `test_symbol_affinity.py`, `test_symbol_affinity_e2e.py`
  - **Archive**: planning-docs/completed/features/2026-03-27-symbol-affinity.md
- **Prediction Speed Optimizations Phases A-E COMPLETED** (2026-03-26): Six optimization phases implemented in the KATO prediction pipeline — zero regressions (430 passed, 2 pre-existing failures, 2 skipped).
  - **Phase A1**: Hoisted state-level entropy metrics before per-prediction loop (eliminates N-1 redundant calls)
  - **Phase A2**: Processor-level cache for `global_metadata`; removed dead MongoDB metadata fetch; derived `total_symbols` from cache length; invalidation on `learn()` and `clear_all_memory()`
  - **Phase B**: Pre-potential pruning after `causalBeliefAsync` — keeps top `max_predictions * 3` candidates before expensive metrics loop (2-3x fewer loop iterations for large sets)
  - **Phase C**: Vectorized cosine distance (C1), Bayesian posteriors (C2), potential calculation (C3) using numpy batch matrix ops
  - **Phase D**: `ThreadPoolExecutor` in `_predict_single_symbol_fast` for `extract_prediction_info` calls (threshold: >100 candidates; RapidFuzz releases GIL)
  - **Phase E**: `ProcessPoolExecutor` in `causalBeliefAsync` for true CPU parallelism (threshold: >500 candidates; module-level `_process_batch_worker` for picklability)
  - **Files Modified**: `kato/workers/pattern_processor.py` (A1, A2, B, C, D), `kato/searches/pattern_search.py` (E)
  - **Archive**: planning-docs/completed/optimizations/2026-03-26-prediction-speed-optimizations-phases-a-e.md
- **Test Suite Audit COMPLETED** (2026-03-25): 30 issues found across 5 categories — all resolved. Removed 3 misleading tests (MongoDB fallback, cache assert True, swallowed WebSocket), replaced 5 Redis mock tests with real integration tests, fixed 10+ assert True instances, removed all local env var manipulation from rapidfuzz tests, added 9 new regression tests (deferred flush, symbol batch, fast path, filter pipeline), cleaned up MongoDB references and pymongo dependency. 18 files modified (16 existing + 2 new), 3 tests deleted.
  - **Archive**: planning-docs/completed/refactors/2026-03-25-test-suite-audit.md
- **Database Bottleneck Fixes - THREE FIXES IMPLEMENTED** (2026-03-25): PENDING VERIFICATION
  - **Branch**: `perf/bottleneck-profiling`
  - **Decision**: DECISION-011 — fix in-place (no database migration); DuckDB/PostgreSQL/SQLite alternatives evaluated and rejected; 3-day fix vs 4-8 week migration
  - **Fix 1 (Deferred ClickHouse Flush)**: Removed premature `flush()` from `learnPattern()` hot path; added flush-before-predict guards; files: `knowledge_base.py`, `clickhouse_writer.py`, `pattern_processor.py`
  - **Fix 2 (Redis HASH Restructure)**: Replaced per-symbol individual keys with Redis HASH structures; eliminated O(N) SCAN; file: `redis_writer.py`
  - **Fix 3 (first_token ClickHouse Query)**: Replaced IN-clause with direct `first_token` column query; added chunked IN-clause to filter executor; files: `pattern_processor.py`, `executor.py`
  - **Expected Gains**: Learning 10/sec → 100+/sec; `get_all_symbols_batch` 2016ms → 5ms; single-symbol at 10K from failure → 5-10ms
  - **ADR**: `docs/architecture-decisions/ADR-002-database-bottleneck-fix-strategy.md`
  - **Next Step**: Run full test suite + benchmarks, merge to main, patch release
- **Performance Bottleneck Profiling Infrastructure - IMPLEMENTATION COMPLETE** (2026-03-24): READY FOR EXECUTION
  - **Branch**: `perf/bottleneck-profiling` (uncommitted)
  - **Approach**: Zero-invasive monkey-patching — no changes to `kato/` source code
  - **`benchmarks/profiler.py`**: `TimingCollector`, `PerfTimer` (time.perf_counter), `instrument_class/instance` utilities
  - **`benchmarks/data_generator.py`**: Zipf-distributed vocabulary; four scale tiers (100/1K/10K/100K); unique processor_id per tier for full DB isolation
  - **`benchmarks/test_database_latency.py`**: Raw ClickHouse, Redis, and computation (MinHash/SHA1/LCS) baselines
  - **`benchmarks/test_learning_path.py`**: Instrumented observe→learn path with per-operation breakdown
  - **`benchmarks/test_prediction_path.py`**: Single-symbol fast path + multi-symbol filter pipeline stage timing
  - **`benchmarks/bottleneck_runner.py`**: Orchestrator with JSON reporting, bottleneck ranking, and scaling analysis
  - **Next Step**: Commit branch, run `python benchmarks/bottleneck_runner.py`, analyze top-3 bottlenecks
  - **Archive**: planning-docs/completed/optimizations/2026-03-24-performance-bottleneck-profiling-infrastructure.md
- **TLS/HTTPS Support for All Database Connections - COMPLETE** (2026-03-20): SECURITY FEATURE + BUG FIX
  - **Bug Fixed**: `qdrant-client` library auto-enables HTTPS when `api_key` is passed, causing SSL failures against plain HTTP Qdrant; fixed by passing `https` explicitly from `QDRANT_HTTPS` env var to `QdrantClient`
  - **New Env Vars**: `QDRANT_HTTPS`, `CLICKHOUSE_SECURE`, `REDIS_TLS` — all default `false` (zero breaking changes)
  - **`settings.py`**: TLS bool fields added; `qdrant_url` and `redis_url` properties respect TLS flags
  - **`connection_manager.py`**: `CLICKHOUSE_SECURE` → `secure=True`; Redis host/port path → `ssl=True`; Redis URL path uses upgraded `redis_url`
  - **`vectordb_config.py`**: `https` field added to `QdrantConfig`; `get_url()` uses correct scheme
  - **Docker Compose**: TLS env vars wired in `docker-compose.yml` and `deployment/docker-compose.yml`
  - **`kato-manager.sh`**: `setup-auth` now generates TLS vars alongside credential vars
  - **Docs**: `.env.example`, `deployment/.env.example`, `docs/reference/configuration-vars.md` updated
  - **Decision**: Documented as DECISION-010 in DECISIONS.md
  - **Archive**: planning-docs/completed/features/2026-03-20-tls-https-database-connections.md
- **Performance Optimization Phase - 5 Optimizations - COMPLETE** (2026-03-19): FULLY VERIFIED
  - **Scope**: Five targeted optimizations across storage, search, and filter pipeline layers
  - **#2 Batch ClickHouse Inserts** (`clickhouse_writer.py`): Write buffer (default 50 rows); `write_pattern()` auto-flushes at threshold; `flush()` called from `learnPattern()` for immediate visibility; reduces ClickHouse round-trips from N to ceil(N/50)
  - **#3 Pipelined Redis Symbol Lookups** (`redis_writer.py`): Rewrote `get_all_symbols_batch()` with two-phase SCAN + pipeline; eliminates N*2 Redis round-trips, replaced with 1 pipelined call
  - **#4 Skip Double Similarity Computation** (`pattern_search.py`): `precomputed_similarity` parameter added to `extract_prediction_info()`; eliminates redundant O(n*m) LCS recomputation per candidate pattern; non-pipeline callers pass `None` for backward compatibility
  - **#6 Cache Symbol Table Across Predictions** (`aggregation_pipelines.py`, `pattern_processor.py`): Wired up existing `_symbol_cache`/`_cache_valid` in `OptimizedQueryManager`; `invalidate_caches()` called on `learn()`, `clear_all_memory()`, `delete_pattern()`; symbol table now loaded once per cache lifetime
  - **#7 Faster MinHash with xxhash** (`clickhouse_writer.py`, `minhash_filter.py`): xxhash added as optional dependency; opt-in via `MINHASH_HASH_FUNC=xxhash` env var (default: sha1 for backward compat); ~3-5x faster MinHash computation; tokens pre-encoded to bytes in batch
  - **Test Results**: 444 passed, 3 skipped, 2 pre-existing flaky failures — zero regressions
  - **Archive**: planning-docs/completed/optimizations/2026-03-19-performance-optimization-phase-5-optimizations.md
- **Documentation Audit + MongoDB Removal Phase A-D - COMPLETE** (2026-03-19): FULLY VERIFIED
  - **Scope**: Full audit of codebase and documentation; 21 discrepancies identified and resolved
  - **Code (Phases A-D)**: Deleted 2 dead files (`connection_pool.py`, `diagnose_test_patterns.py`); cleaned 7 source/test files to remove all pymongo imports and MongoDB fallback logic
  - **`kato/workers/pattern_processor.py`**: Default `KATO_ARCHITECTURE_MODE` changed from `'mongodb'` to `'hybrid'`; `update_pattern()` and `delete_pattern()` rewritten for ClickHouse + Redis; MongoDB fallback entirely removed (strict mode)
  - **`kato/config/database.py`**: Removed `MongoDBConfig`, `DatabaseManager`, and `mongodb_nodes` field
  - **Docs**: CHANGELOG.md gaps filled (v3.1.1–v3.4.0); README.md tags/counts/links fixed; ARCHITECTURE_DIAGRAM.md corrected (ports, columns, FilterPipelineExecutor added, stateless claim fixed); docs/MODE_SWITCHING.md MongoDB mode removed; docs/maintenance/known-issues.md updated to Mar 2026; CLAUDE.md corrected (bridge pattern, min sequence length, sort auto-toggle)
  - **Verification**: Zero pymongo imports in `kato/` or `tests/`; all modified Python files pass syntax check
  - **Archive**: planning-docs/completed/refactors/2026-03-19-documentation-audit-mongodb-removal-phase-a-d.md
- **Performance Optimization: Redis Batching, Logging, RapidFuzz, Import Cleanup - COMPLETE** (2026-03-19): FULLY VERIFIED
  - **Scope**: Multi-phase optimization pass targeting Redis round-trips, log overhead, object recomputation, fuzzy-match complexity, and module-load cost
  - **Phase 1A** (`redis_writer.py`): Added `get_metadata_batch()` and `batch_update_symbol_stats()`; updated `get_global_metadata()` to use `mget()` — collapses 3N GETs into 1 pipeline
  - **Phase 1B** (`knowledge_base.py`): Both `learnPattern()` paths now call `batch_update_symbol_stats()` — 50-symbol pattern drops from 150+ Redis calls to 1 pipeline
  - **Phase 1C** (`pattern_search.py`, `pattern_processor.py`): `_build_predictions_batch()` and `_predict_single_symbol_fast()` pre-load all candidate metadata in single batch calls
  - **Phase 2A** (`knowledge_base.py`): 10+ `logger.info()` calls in `learnPattern()` downgraded to `logger.debug()`
  - **Phase 2B** (`pattern.py`, `pattern_processor.py`): `@functools.cached_property` on `Pattern.flat_data`; used in `learn()` hot path
  - **Phase 2C** (`knowledge_base.py`): Removed duplicate in-function imports of `chain` and `Counter`
  - **Phase 3A** (`pattern_search.py`): Replaced O(n×m) manual fuzzy loop with RapidFuzz `process.extractOne()` batch API; manual fallback retained
  - **Phase 4A** (`clickhouse_writer.py`): Moved `MinHash` and `datetime` imports to module level
  - **Test Results**: 445 passed, 2 failed (pre-existing), 2 skipped — zero correctness regressions
  - **Archive**: planning-docs/completed/optimizations/2026-03-19-redis-batch-logging-rapidfuzz-optimizations.md
- **Optional Database Authentication - COMPLETE** (2026-03-17): FULLY DEPLOYED
  - **Scope**: All three databases (ClickHouse, Redis, Qdrant) now support optional auth via `.env`
  - **ClickHouse**: `CLICKHOUSE_USER` / `CLICKHOUSE_PASSWORD` fields in `settings.py`; `users.xml` uses `from_env` pattern
  - **Qdrant**: `QDRANT_API_KEY` field in `settings.py`; wired through `vectordb_config.py` and `connection_manager.py` to `QdrantClient`
  - **Scripts**: `kato-manager.sh` and `start.sh` now source `.env` and pass credentials to all CLI calls; new `setup-auth` command added to `kato-manager.sh`
  - **Backward Compatibility**: Zero changes required for existing deployments — absent credentials = no auth
  - **Files Modified**: 11 files across config, storage, Docker Compose, scripts, and env examples
  - **Archive**: planning-docs/completed/features/2026-03-17-optional-database-authentication.md
- **Qdrant Vector Storage: ID Format, Error Handling, and Test Coverage - COMPLETE** (2026-03-17): FULLY VERIFIED
  - **Bug 1**: `VCTR|sha1hash` names were passed directly to Qdrant, which rejects non-UUID IDs — fixed with deterministic `uuid.uuid5()` conversion at all Qdrant interaction points (add/search/update/delete)
  - **Bug 2**: `assignNewlyLearnedToWorkers()` did not check return values, silently swallowing storage failures — now checks returns and logs failures with context
  - **Bug 3**: `qdrant_store.py` exception messages omitted the exception type — now included for faster diagnosis
  - **New Tests**: Added `tests/tests/integration/test_vector_qdrant_storage.py` with 4 tests verifying actual Qdrant storage (not just symbolic matching): `test_vector_id_deterministic`, `test_vectors_stored_in_qdrant`, `test_search_returns_vctr_names`, `test_similarity_prediction_accuracy`
  - **Verification**: 4/4 new tests + 8/8 existing vector tests + full suite passing
  - **Archive**: planning-docs/completed/bugs/2026-03-17-qdrant-id-format-error-handling-tests.md
- **Vectors Never Persisted to Qdrant Bug Fix - COMPLETE** (2026-03-17): FULLY VERIFIED
  - **Primary Bug**: `assignNewlyLearnedToWorkers()` in `kato/searches/vector_search_engine.py` was a no-op - no code actually persisted vectors to Qdrant
  - **Secondary Bug**: `add_vector_sync` and `add_vectors_batch_sync` used `self._loop.run_until_complete()` directly, causing `RuntimeError: This event loop is already running` in FastAPI async contexts
  - **Symptom**: Digits classification tutorial (Section 11, kato-notebooks) produced 0% accuracy because Qdrant collection remained empty after training
  - **Fix**: (1) Replaced no-op with `self.engine.add_vector_sync(vector_obj)` calls; (2) Replaced bare `run_until_complete()` with `self._run_async_in_sync()` in sync wrapper methods
  - **Verification**: 8/8 vector integration tests passed, 441/443 full suite passed, 5/5 vector stress tests passed
  - **Archive**: planning-docs/completed/bugs/2026-03-17-vectors-never-persisted-to-qdrant.md
- **Deployment Network Auto-Creation Bug Fix - COMPLETE** (2025-12-17): ✅ OPERATIONS IMPROVEMENT
  - **Bug**: Users following Quick Start guide encountered "network declared as external, but could not be found" error
  - **Root Cause**: deployment/docker-compose.yml required pre-existing network (external: true)
  - **Fix**: Changed to auto-creating network with bridge driver and IPAM config (matches development setup)
  - **Impact**: First-time deployments now work without manual network creation step
  - **Verification**: Configuration validated, no changes required to kato-manager.sh
  - **Commit**: e0800cb - "fix: Auto-create Docker network in deployment package"
- **Filter Pipeline Default Changed to Empty - COMPLETE** (2025-11-29): ✅ BREAKING CHANGE IMPLEMENTATION
  - **Breaking Change**: Default filter pipeline changed from `["length", "jaccard", "rapidfuzz"]` to `[]`
  - **Rationale**: Maximum transparency and recall by default, explicit opt-in for filtering
  - **Code Changes**: 3 files updated (executor.py, configuration_service.py, pattern_processor.py)
  - **Documentation**: 4 files updated with new default and migration guidance
  - **Impact**: Production systems with >100K patterns should add explicit filter pipeline configuration
  - **Philosophy**: Aligns with KATO's transparency principle (no hidden filtering)
  - **Reversibility**: High - users can restore old behavior with explicit config
  - **Decision**: Documented as DECISION-008 in DECISIONS.md
- **Stateless Processor Refactor Phase 3 - COMPLETE** (2025-11-28): ✅ DOCUMENTATION CLEANUP
  - **MongoDB References Removed**: ~200 references across 24 documentation files
  - **Critical Files Updated**: HYBRID_ARCHITECTURE.md (4), KB_ID_ISOLATION.md (1), configuration-management.md (1)
  - **Batch Updates**: 21 additional files via general-purpose agent (~194 references)
  - **Verification**: All active documentation now reflects ClickHouse + Redis hybrid architecture
  - **Historical Preservation**: Archive and investigation directories intentionally preserved
  - **Duration**: 6 hours (within 4-6 hour estimate)
- **Stateless Processor Refactor Phase 2 Task 2.3 - COMPLETE** (2025-11-28): ✅ TEST SUITE MODERNIZATION
  - **Terminology Migration**: 47 "genes" references → "config" terminology
  - **Files Updated**: 8 test files completely updated
  - **Method Calls Updated**: All update_genes() → update_config(), get_genes() → get_config()
  - **Test Results**: All updated tests passing (7 of 8 in rolling_window_integration)
  - **Backward Compatibility**: Deprecated aliases maintained in fixtures
  - **Duration**: 3 hours (within 3-4 hour estimate)
- **Stateless Processor Refactor Phase 1 - 100% COMPLETE** (2025-11-26): ✅ CRITICAL ARCHITECTURE FIX
  - **Session Isolation Bug Fixed**: Stateful processor replaced with stateless design
  - **Locks Eliminated**: 0 processor locks remaining (sequential bottleneck removed)
  - **Performance**: 5-10x throughput improvement expected
  - **Files Modified**: 6 core files (memory_manager, kato_processor, sessions, processor_manager, observation_processor, pattern_operations)
  - **Commits**: 4 commits (3dc344d, 4a257d6, 8e74f94, ed436ab)
  - **Duration**: ~30 hours (within 30-44 hour estimate)
- **Comprehensive Documentation Project - 100% COMPLETE** (2025-11-13): ✅ ALL 6 PHASES DELIVERED
  - **Total Achievement**: 77 documentation files, ~707KB (~35,000+ lines)
  - Duration: 3 days (~50 hours total effort)
  - Quality: 100% production-ready with comprehensive cross-referencing
- **MongoDB Removal - COMPLETE** (2025-11-13): ✅ All MongoDB code, config, dependencies removed
  - Simplified architecture (2 databases instead of 3)
  - ClickHouse + Redis hybrid now mandatory
  - 374 lines removed net
- **Hybrid Architecture - COMPLETE** (2025-11-13): ✅ ClickHouse + Redis production-ready
  - 100-300x performance improvement
  - Billion-scale pattern storage
  - Complete node isolation via kb_id
