# Retired-pattern API issues (fixed, merged, unreleased)
Completed: 2026-11-30. Branch: `fix/retired-pattern-learn-paths` (deleted after merge). Commit `dca6c75`, PR #34, merged to main as `9d49392`. Decision: DECISION-054. Source: `docs/maintenance/retired-pattern-api-issues.md` ("Resolution").

## Root causes and fixes
- `learn_at_end` on a retired pattern returned 200 "completed" and kept the STM (next sequence joined onto it): an `except Exception` around the final learn swallowed the refusal. Now 409 `RETIRED_PATTERN` for every requested learn (`POST /learn`, `learn_at_end`, `learn_after_each`); the refused observe-sequence saves the session as far as it got first; context carries `observation_index` or `learn_at_end`.
- Auto-learn on a retired pattern raised a 500. Now the observation is applied, STM advances per `stm_mode`, nothing is learned; new fields `auto_learn_refused_pattern` / `auto_learn_refused_patterns`.
- `GET /pattern/{id}` returns `retired: true/false`; unknown IDs 404 (was 200 with status error). Docs say "every prediction path" instead of "every read path".

## Verification
895 unit tests pass; 81 tests in the URL-aware API/integration files pass against source on :8011; 6 new API tests fail on the :8000 release image and pass on the fix; ruff clean. Docs and CHANGELOG (Unreleased, Fixed) updated.

## Files
kato/api/endpoints/kato_ops.py, kato/api/endpoints/sessions.py, kato/api/schemas/observation.py, kato/workers/kato_processor.py, kato/workers/observation_processor.py, kato/workers/pattern_operations.py; tests/tests/api/test_pattern_retirement_endpoints.py, tests/tests/unit/test_learn_resets_accumulators.py; docs/reference/api/observations.md, observe-sequence.md, docs/users/api-reference.md, pattern-retirement.md, docs/maintenance/retired-pattern-api-issues.md; CHANGELOG.md.

## Open
Commit/PR (awaiting user); release (bump not decided); unrelated metrics middleware bug (SPRINT_BACKLOG 34).

## Release
Released in v7.2.0 on 2026-11-30 (tag `v7.2.0`, commit `9e8e3a3`), together with the metrics middleware fix (PR #35, `5a7fbb5`).
