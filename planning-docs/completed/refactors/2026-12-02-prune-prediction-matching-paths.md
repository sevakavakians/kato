# Prune dead and duplicated prediction-matching paths and write-only search indexes (SPRINT_BACKLOG 36, all phases)

**Completed**: 2026-12-02. PUSHED, NOT YET MERGED: PR #37 (https://github.com/sevakavakians/kato/pull/37, `refactor/prune-prediction-matching-paths` -> `main`, head `441cda1`) and PR #38 (https://github.com/sevakavakians/kato/pull/38, `refactor/drop-write-only-search-indexes` -> `refactor/prune-prediction-matching-paths`, head `7f70be4`, stacked, breaking) are open; awaiting owner review. Next: merge #37 first, then retarget #38 to `main` and merge it. **Release when merged**: MAJOR unless the user decides otherwise (config-file key removal is breaking).
**Branches**: `refactor/prune-prediction-matching-paths` (Phases 0-3 and 5 plus the benchmark deletion) and `refactor/drop-write-only-search-indexes` (Phase 4), stacked on the first.

## Commits
- `9c94198` test: `tests/tests/unit/test_prediction_matching_golden.py` + `data/prediction_matching_golden.json`; 216 cases (thread/process/difflib matcher x token/char x 3 thresholds x 6 STMs x affinity on/off), in-process with a stub ClickHouse, ~6s.
- `d73df8f` deleted sync `causalBelief`, `_process_with_rapidfuzz`, `_process_with_original`; `benchmarks/test_prediction_path.py` and two doc examples updated.
- `101e578` removed the unreachable MongoDB branch of `causalBeliefAsync`; non-empty `target_class_candidates` still raises `RuntimeError`, with a clearer message.
- `8633f63` three batch matchers unified into `_match_batch` (thread pool calls it; picklable `_process_batch_worker` wraps it for the process pool).
- `7a06779` CHANGELOG Unreleased entry.
- `441cda1` chore(benchmarks): deleted `benchmarks/baseline.py`, `benchmarks/compare_matchers.py`, `scripts/benchmark_hybrid_architecture.py` (could not run: pymongo/MongoDB, `PatternSearcher` without ClickHouse); removed their `benchmarks/README.md` sections and pointers (`scripts/setup_gpu_dev.sh`, a test docstring); CHANGELOG Removed entry.

On branch `refactor/drop-write-only-search-indexes`:
- `7f70be4` refactor(search)!: drop learn-time indexes nothing reads, and KATO_USE_INDEXING (replaces `72d3afa`, which no longer exists; Phase 4 and the removal are one commit). Removed searcher `IndexManager` and `FastSequenceMatcher` upkeep on learn/delete/clear (never read; unbounded growth per learn) and the unused `FastSequenceMatcher` in every `InformationExtractor`; deleted `kato/searches/index_manager.py` and `kato/searches/fast_matcher.py`. `KATO_USE_INDEXING` removed from `PerformanceConfig` at the user's instruction (DECISION-056 supersedes DECISION-055): config files still setting `performance.use_indexing` are rejected at startup ("Extra inputs are not permitted"); the env vars are silently ignored; not set in the user's deployment; `archive/configs/config.yaml` already failed with 17 MongoDB-era errors, untouched. Docs updated (`docs/research/pattern-matching.md` rewritten where it described the removed layers); CHANGELOG Removed + Upgrade note; new `tests/tests/unit/test_searcher_learn_upkeep.py`.

## Behavior changes (both off by default)
Process-pool path (`PROCESS_POOL_CANDIDATE_THRESHOLD>0`) drifted from the thread path: it dropped affinity weights (`weighted_similarity` None) and ignored `KATO_USE_FAST_MATCHING=false`. Both fixed. Golden output: exactly the 28 process+affinity cases changed and now equal thread output; the same patterns are returned; all other cases unchanged.

## Verification
Phases 0-3 and 5: golden + equivalence tests 295 passed; 703 in-process unit tests; 463 passed / 1 skipped of the 44 `kato_fixture`-based files against a container built from the branch (:8012, removed).
Phase 4 branch: golden + upkeep tests 299 passed (golden output unchanged); 703 in-process unit tests passed (706 after the removal; `Settings()` and the app import fine); the same 44 files against an image built from the Phase 4 branch (`kato-testing` on :8012, removed afterwards): 463 passed, 1 skipped, zero matcher errors or tracebacks in its logs. Tests that hard-code `localhost:8000` were not run against either branch (that port is the 7.2.1 release container).

## Open follow-ups
None of the original follow-ups remain (Phase 4 done, benchmarks deleted, MongoDB-removal link recorded). Next: user review; push both branches and open two PRs (Phase 4 PR based on the first branch, or retargeted to `main` after the first merges). 
