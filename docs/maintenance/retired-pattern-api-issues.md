# Retired patterns: learning one again, and reading one by name

Two open issues in KATO's pattern-retirement feature, written so that a developer who was not there can pick them up.

| | |
|---|---|
| Found | 24 Nov 2026, while running the [HPCRD_for_KATO](https://github.com/sevakavakians/HPCRD_for_KATO) experiment through a KATO service |
| Re-checked | 26 Nov 2026, against a running service on `main` at `f32bac0` (v7.1.0-34). The code under `kato/` is identical at `fef28b1`. |
| Service used | One uvicorn worker started from the checkout; ClickHouse 26.10.4.207, Redis 7.4.12, Qdrant v1.17.1 |
| Status | Fixed on branch `fix/retired-pattern-learn-paths`. See "Resolution". |
| Line numbers | All are at `f32bac0`. |

## The two issues in one table

| # | What happens today | What KATO's documents say | Severity (an estimate, for the maintainer to set) |
|---|---|---|---|
| 1 | KATO refuses to learn a retired pattern again, as designed. How the caller hears about it depends on the endpoint: `POST /learn` answers **409**; `observe-sequence` with `learn_at_end` answers **200, as if the learn had happened**; auto-learn answers **500**. | "Learning a sequence whose pattern is retired returns `409` with code `RETIRED_PATTERN`." (`docs/users/api-reference.md`, line 310) | High |
| 2 | `GET /pattern/{id}` returns a retired pattern like any other. Nothing in the answer says it is retired. | "every read path filters the pattern out" (`docs/users/pattern-retirement.md`, line 7, and the retire endpoint's docstring) | Low |

Issue 1 needs code. Issue 2 first needs a decision on which side is right, the behaviour or the documents.

## Resolution

Decided 30 Nov 2026:

| Decision | Chosen |
|---|---|
| Issue 1, decision 1: one contract | A learn the caller asked for (`/learn`, `learn_at_end`, `learn_after_each`) answers `409 RETIRED_PATTERN`. |
| Issue 1, decision 2: what a refused batch leaves | The session is saved as far as it got, then the 409 is raised: the state a refused `/learn` leaves. `learn_after_each` stops at the refused observation and names it in `context.observation_index`; `learn_at_end` sets `context.learn_at_end`. |
| Issue 1, decision 3: the `except Exception` | Removed. Any failure of the final learn is an error response. |
| Issue 1, added: auto-learn | Not an error. The observation is applied, the STM moves on as `stm_mode` says, nothing is learned, and `auto_learn_refused_pattern` (`auto_learn_refused_patterns` on `observe-sequence`) names the pattern. The 409 alone would have left a CLEAR stream stuck and a ROLLING stream learning a false window. `RetiredPatternError` is also re-raised unwrapped in `process_observation`, in case it ever escapes. |
| Issue 2 | Option A: `GET /pattern/{id}` returns `retired: true/false`; the documents say "every prediction path". The 404 branch is repaired, so an unknown ID is a 404. |

Tests: six new API tests in `tests/tests/api/test_pattern_retirement_endpoints.py` (they fail on the release image, pass on the fix) and three new unit tests in `tests/tests/unit/test_learn_resets_accumulators.py`. The reproduction script below, run on the fix, shows 409 in sections 2 and 3 (section 3's STM is now `[['p', 'q']]`), 200 in section 4, and `retired: true` and a 404 in section 5. Section 2 still ends in `[a] [b] [c] [x] [y]` because the script ignores the 409 and sends its next sequence on top of the kept STM, as a caller that ignores a refused `/learn` would.

## Background

**Retirement** (KATO 6.2.0 onward) hides a learned pattern without deleting it. `POST /sessions/{id}/patterns/retire` writes a tombstone for the pattern's hash into a registry that Redis keeps per node. The pattern's rows stay where they are, predictions leave the pattern out, and `un-retire` removes the tombstone. Purge, the irreversible step, works only on a retired pattern. `docs/users/pattern-retirement.md` is the user's description of all of it.

**Why learning a retired pattern is refused.** A pattern's name is the SHA1 of its content, so observing the same sequence again gives the same name. If that learn were allowed, a retired pattern would come back by accident. So `SuperKnowledgeBase.learnPattern` asks the registry first and raises `RetiredPatternError`. The exception handler maps that error to HTTP 409 with the code `RETIRED_PATTERN` and a message that says to un-retire first. The comments around the check state the intent: a 409 the caller can act on, never a 500, never a silent resurrection.

**Where things are.**

| What | Where |
|---|---|
| The registry of tombstones | `kato/storage/redis_writer.py`: `retire_patterns` (347), `un_retire_patterns` (370), `get_retired_pattern_ids` (426) |
| The refusal | `kato/informatics/knowledge_base.py`, `learnPattern` (407-416), re-raised unchanged at 548-554 |
| The error and its HTTP status | `kato/exceptions/__init__.py`, `RetiredPatternError` (367); `kato/exceptions/handlers.py`, the status map (101-117) |
| Retire and un-retire endpoints | `kato/api/endpoints/sessions.py` (554-641) |
| The ways to learn | `kato/api/endpoints/sessions.py`: `/learn` (483-520), `/observe` (361-458), `/observe-sequence` (742-951). Auto-learn: `kato/workers/observation_processor.py`, `check_auto_learning` (291-351) |
| Reading a pattern by id | `kato/api/endpoints/kato_ops.py` (29-63), which calls `get_pattern` in `kato/workers/pattern_operations.py` (145-192) |
| Filtering of predictions | `kato/workers/pattern_processor.py`, `filter_retired_predictions` (1244); `kato/searches/pattern_search.py`, `_filter_retired_predictions` (969) |
| Existing API tests | `tests/tests/api/test_pattern_retirement_endpoints.py`, 14 tests. The 409 from `/learn` is `test_relearning_a_retired_pattern_is_a_conflict` (183). |

**How it was found.** HPCRD_for_KATO edits a rule by learning its new version and retiring the old one. Now and then an old version's content comes back, and the same hash has to be learned again. Its REST client taught sequences through `observe-sequence` with `learn_at_end`, and for those sequences it got back a 200 with no pattern name.

## Issue 1: a refused learn is reported three different ways

There are four ways to make KATO learn. All four end in the same `learnPattern`, so all four are refused when the pattern is retired. They differ in what the caller is told. Each row was reproduced on the service; the script and its output are under "Reproduction".

| Way to learn | HTTP | What the caller gets | What is left behind |
|---|---|---|---|
| `POST /sessions/{id}/learn` | 409 | `RETIRED_PATTERN`, with the un-retire hint | The STM is kept, so un-retire and retry works. **This is the designed behaviour. It is documented and tested.** |
| `observe-sequence` with `learn_at_end` | **200** | `status: "completed"`, `final_learned_pattern: null`. No error anywhere in the response. | The STM still holds the whole sequence. |
| `observe-sequence` with `learn_after_each` | 409 | `RETIRED_PATTERN` | The batch stops in the middle. What was learned before the refusal stays learned, the rest is never processed, and the session is stored as it was before the call. |
| Auto-learn (`max_pattern_length` reached), through `observe` or `observe-sequence` | **500** | `INTERNAL_ERROR`, "An unexpected error occurred" | The observation that triggered the learn is not applied. |

### 1a. `observe-sequence` with `learn_at_end` reports success for a learn that did not happen

```python
# kato/api/endpoints/sessions.py, 907-916
final_learned_pattern = None
if data.learn_at_end and current_state.stm:
    try:
        final_learned_pattern = await processor.learn(session_state=current_state)
        current_state.apply_learn_result()
        auto_learned_patterns.append(final_learned_pattern)
        logger.info(f"Learned final pattern: {final_learned_pattern}")
    except Exception as learn_error:
        logger.warning(f"Failed to learn final pattern: {learn_error}")
```

The `except Exception` catches the `RetiredPatternError` and writes a warning to the server's log. The endpoint then returns 200. `apply_learn_result()` was skipped, so the STM is not emptied, and that STM is saved to the session.

What follows from it:

1. **The caller cannot tell.** `final_learned_pattern: null` is documented as "`learn_at_end` is false or the STM held fewer than two symbols" (`docs/reference/api/observe-sequence.md`, 62-64). The only trace is a WARNING on the server.
2. **The next sequence is learned wrong.** The events that were not learned stay in the STM. The caller was told "completed", so it sends its next sequence, and that lands on top of them. In the reproduction, `[x] [y]` sent after the refused `[a] [b] [c]` is learned as `[a] [b] [c] [x] [y]`. The same document says that any learning operation always clears the STM (line 227).
3. **It is not only retirement.** That `except Exception` hides every failure of the final learn. A storage error would be reported as `completed` in the same way. This follows from the code; only the retired case was reproduced.

### 1b. Auto-learn answers 500, and a stream cannot move on

With `max_pattern_length` set, the observation that fills the STM triggers a learn inside `process_observation`. `check_auto_learning` (line 342) calls `learn_pattern_from`, which lets `RetiredPatternError` through, as intended. The handler that encloses it then wraps the error:

```python
# kato/workers/observation_processor.py, 531-540
except (ValidationError, ObservationError):
    # Re-raise known exceptions
    raise
except Exception as e:
    # Wrap unknown exceptions
    raise ObservationError(
        f"Failed to process observation: {str(e)}",
        observation_id=data.get('unique_id'),
        observation_data=data
    )
```

`ObservationError` is not in the status map, so the generic handler answers 500 with `INTERNAL_ERROR` (`kato/exceptions/handlers.py`, 235). The code `RETIRED_PATTERN` and the un-retire hint are lost. It is the outcome that the comments in `pattern_operations.py` (78-82) and `knowledge_base.py` (548-554) were written to prevent, one frame further up.

What follows from it:

1. **A condition the caller created, and can undo, is reported as a server fault**, with nothing that says what to do.
2. **The observation is not applied**, because the session is not saved when the request fails.
   - With `stm_mode` CLEAR, sending the same observation again fails again, every time, until the caller clears the STM or un-retires the pattern. Nothing tells it to.
   - With `stm_mode` ROLLING, a caller that skips the failed observation and carries on learns a window that never occurred. Checked on the service with `max_pattern_length=3`, the stream `z a b c d`, and `[a] [b] [c]` retired: `c` is answered with 500, then `d` with 200, and the pattern learned is `[a] [b] [d]`.

So today auto-learn and retirement do not go together on a stream in which a retired sequence can come again.

### 1c. `observe-sequence` with `learn_after_each`: the right status, half a batch

The learn at line 889 is not wrapped, so the 409 reaches the caller. Two things are still loose:

1. **The batch is half applied.** In the reproduction `[m n]` was learned before `[p q]` was refused, and `[r s]` was never processed. The session that is stored is the one from before the call.
2. **The response does not say which observation was refused.** The vector-dimension error in the same loop already reports `observation_index` (line 870). This one could too.

This may be acceptable as it is. It is listed so that the endpoint's three learning paths are decided together.

### What needs deciding

1. **One contract for every path.** The documents already state one: a refused learn is a 409 `RETIRED_PATTERN`. For the batch endpoint the alternative is to keep the 200 and report the refusal in the body, with a new field and a status other than `completed`. The 409 is simpler and matches `/learn`.
2. **What a batch leaves behind when a learn in it is refused.** Either the session is saved as far as it got, and then the caller is where a refused `/learn` leaves it: the sequence is in the STM, and un-retire followed by `POST /learn` finishes the job. Or the session is left as it was before the call, as `learn_after_each` does today. Then the caller re-sends the batch, and anything that was learned earlier in the batch is learned a second time.
3. **Whether the `except Exception` at line 915 should hide any failure at all.** A learn that failed and a learn that happened should not look the same.

### Suggested change

The smallest change that meets the documented contract:

1. `kato/api/endpoints/sessions.py`, 909-916: do not swallow the error. Let `RetiredPatternError` reach the handler (and, by decision 3, every other exception).
2. `kato/workers/observation_processor.py`, 531: add `RetiredPatternError` to the exceptions that are re-raised unchanged, so auto-learn answers 409 as well.
3. Apply decision 2 in `observe-sequence`, and add `observation_index` to the error's context on both of its learning paths.
4. Correct the documents listed below.

None of this touches matching, ordering, timing or concurrency. It changes which error reaches the handler, so it adds no source of nondeterminism.

### Tests to add

In `tests/tests/api/test_pattern_retirement_endpoints.py`, with the helpers already there:

1. `observe-sequence` with `learn_at_end` on a retired pattern is a 409 `RETIRED_PATTERN` (or whatever decision 1 says), and a sequence sent afterwards is learned as itself, not joined to the refused one.
2. Auto-learn on a retired pattern is a 409, not a 500: through `observe` and through `observe-sequence`, with `stm_mode` CLEAR and ROLLING.
3. `learn_after_each` with a retired pattern in the middle of the batch: the status, the index of the refused observation, and the state decision 2 calls for.
4. After un-retire, each path learns the pattern: the same name, the frequency one higher.

```bash
./start.sh start
./run_tests.sh --no-start --no-stop tests/tests/api/test_pattern_retirement_endpoints.py
```

### Documents to correct with the code

1. `docs/users/pattern-retirement.md`, "Re-learning a retired pattern" (67-86). It names `/learn` only. It should say what every way of learning does.
2. `docs/users/api-reference.md` (310-311).
3. `docs/reference/api/observe-sequence.md`: what `final_learned_pattern: null` means (62-64), "Learning Clears STM" (227), and the "Error Handling" section (229).
4. `CHANGELOG.md`.

## Issue 2: a retired pattern can still be read by name

**Observed.** `GET /pattern/{id}?node_id=...` on a retired pattern answers 200 with the pattern: its name, its data, its frequency. Nothing in the answer says that it is retired.

**Documented.**

1. `docs/users/pattern-retirement.md`, line 7: "every read path filters the pattern out".
2. The same file, "Where it takes effect" (56-65): "Everywhere a pattern can surface", then a table of four rows. All four are prediction paths. `GET /pattern/{id}` is not in the table.
3. The retire endpoint's docstring, `kato/api/endpoints/sessions.py` (561-562): "every read path filters them out".
4. The module docstring of the API tests: the tombstone "reaches *every* path a pattern can surface on".

**Why.** `get_pattern` (`kato/workers/pattern_operations.py`, 145-192) reads the stored row through `superkb.getPattern` and never asks the registry.

**Is it a bug?** Not necessarily, and that is the decision to make. There is a good case for the read as it is. Retirement exists so that a removal can be checked before it is final: retire, confirm the effect on predictions, then purge. Whoever decides between purge and un-retire has to be able to look at the pattern. An audit has the same need: a pattern that an earlier prediction named should stay readable after it is retired. What is wrong either way is that the documents say one thing and the code does another, and that the answer does not say the pattern is retired.

**Two ways to settle it.**

| | What changes | For | Against |
|---|---|---|---|
| A. Keep the read and say so (recommended) | Add a `retired` field to the answer, from one call to `get_retired_pattern_ids([name])`. In the documents, "every read path" becomes "every prediction path", and `GET /pattern/{id}` joins the table as "returned, marked as retired". | A retired pattern stays inspectable before a purge and for an audit. No caller breaks. | One Redis lookup more on each read, the cost that file's "Cost" section already describes for the other paths. |
| B. Filter it | Answer 404 for a retired pattern, perhaps with `?include_retired=true` for the audit case. | The documents are true as written. | The default way to look at a pattern before purging it is gone. Callers that read by name change behaviour. |

**Related, on the same endpoint.** A hash the node never learned is answered with HTTP 200 and `{"status": "error", "message": "Pattern ... not found"}`. The endpoint has a 404 branch (`kato/api/endpoints/kato_ops.py`, 55-56), but `get_pattern` returns a non-empty dict for "not found", so `if not pattern` is never true. Whoever settles A or B should settle this with it. Not checked: what the endpoint answers for a pattern that was purged.

**Tests to add.** By the decision: `GET /pattern/{id}` of a retired pattern is a 200 with `retired: true`, and `retired: false` after un-retire (A), or a 404 (B). If the 404 branch is repaired, an unknown hash is a 404.

**Documents to correct.** `docs/users/pattern-retirement.md` (line 7, and 56-65); the docstring in `kato/api/endpoints/sessions.py` (559-562); the module docstring of `tests/tests/api/test_pattern_retirement_endpoints.py`; the `GET /pattern/{pattern_id}` entry in `docs/users/api-reference.md` (377).

## Reproduction

Needs a running KATO (`./start.sh start`) and `requests`, which `tests/requirements.txt` already lists. Save the script as `repro_retired_pattern_paths.py` and run it. It works on a throw-away node whose id begins with `test_`.

```python
"""What a KATO service answers when a retired pattern is learned again, path by path, and when
it is read by name. Run against a running service:

    KATO_BASE_URL=http://localhost:8000 python repro_retired_pattern_paths.py

It works on a throw-away node whose id starts with test_ and changes nothing else.
"""
import json
import os
import uuid

import requests

BASE = os.environ.get("KATO_BASE_URL", "http://localhost:8000")
NODE = f"test_retired_repro_{uuid.uuid4().hex[:8]}"


def call(method, path, body=None, **params):
    response = requests.request(method, BASE + path, json=body, params=params or None, timeout=60)
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, response.text


def new_session(config=None):
    code, data = call("POST", "/sessions", {"node_id": NODE, "config": config or {}, "metadata": {}, "ttl_seconds": 300})
    assert code == 200, (code, data)
    return data["session_id"]


def events(*symbols):
    """One event per argument; an argument with spaces is one event of several symbols."""
    return [{"strings": s.split()} for s in symbols]


def brief(data, keys):
    if not isinstance(data, dict):
        return data
    if "error" in data and isinstance(data["error"], dict):
        return {"error": {k: data["error"].get(k) for k in ("type", "code", "recoverable", "message")}}
    return {k: data.get(k) for k in keys if k in data}


def show(label, code, data, keys=()):
    print(f"{label}\n    HTTP {code}  {json.dumps(brief(data, keys), sort_keys=True)}")


def stm(session):
    return call("GET", f"/sessions/{session}/stm")[1].get("stm")


def read(name):
    """GET /pattern/{id}. The answer is {"pattern": {"status": ..., "pattern": {...}}, "node_id": ...}."""
    code, data = call("GET", f"/pattern/{name}", node_id=NODE)
    return code, (data.get("pattern") if isinstance(data, dict) else data)


def predicted(session, symbol):
    """Names of the patterns predicted from one symbol, on a cleared STM."""
    call("POST", f"/sessions/{session}/clear-stm", {})
    call("POST", f"/sessions/{session}/observe", {"strings": [symbol]})
    names = [p["name"] for p in call("GET", f"/sessions/{session}/predictions")[1].get("predictions", [])]
    call("POST", f"/sessions/{session}/clear-stm", {})
    return names


SEQUENCE = ("strings", "final_learned_pattern", "final_stm_length", "initial_stm_length", "observations_processed",
            "auto_learned_patterns", "status")

print(f"service {BASE}, node {NODE}\n")

# -- set-up: learn two patterns and retire them ---------------------------------------------
s = new_session()
code, data = call("POST", f"/sessions/{s}/observe-sequence", {"observations": events("a", "b", "c"), "learn_at_end": True})
abc = data["final_learned_pattern"]
code, data = call("POST", f"/sessions/{s}/observe-sequence", {"observations": events("p q"), "learn_at_end": True})
pq = data["final_learned_pattern"]
print(f"learned [a] [b] [c] as {abc}\nlearned [p q]       as {pq}")
print(f"is [a] [b] [c] among the predictions from 'a'? {abc[5:] in predicted(s, 'a')}")
show("retire both", *call("POST", f"/sessions/{s}/patterns/retire", {"pattern_ids": [abc, pq]}), keys=("retired", "already_retired"))
print(f"is [a] [b] [c] among the predictions from 'a'? {abc[5:] in predicted(s, 'a')}")

# -- 1. the documented path: /learn -----------------------------------------------------------
print("\n1. observe a, b, c one by one, then POST /learn")
for symbol in "abc":
    call("POST", f"/sessions/{s}/observe", {"strings": [symbol]})
show("   POST /sessions/{id}/learn", *call("POST", f"/sessions/{s}/learn", {}))
print(f"   STM afterwards: {stm(s)}")
call("POST", f"/sessions/{s}/clear-stm", {})

# -- 2. observe-sequence with learn_at_end ----------------------------------------------------
print("\n2. observe-sequence [a] [b] [c] with learn_at_end")
show("   POST /sessions/{id}/observe-sequence",
     *call("POST", f"/sessions/{s}/observe-sequence", {"observations": events("a", "b", "c"), "learn_at_end": True}), keys=SEQUENCE)
print(f"   STM afterwards: {stm(s)}")
print("   the caller, told 'completed', sends its next sequence: [x] [y] with learn_at_end")
code, data = call("POST", f"/sessions/{s}/observe-sequence", {"observations": events("x", "y"), "learn_at_end": True})
show("   POST /sessions/{id}/observe-sequence", code, data, keys=SEQUENCE)
code, got = read(data["final_learned_pattern"])
print(f"   the pattern it learned: {got['pattern']['pattern_data']}")
call("POST", f"/sessions/{s}/clear-stm", {})

# -- 3. observe-sequence with learn_after_each ------------------------------------------------
print("\n3. observe-sequence [m n] [p q] [r s] with learn_after_each, in a new session")
s3 = new_session()
show("   POST /sessions/{id}/observe-sequence",
     *call("POST", f"/sessions/{s3}/observe-sequence", {"observations": events("m n", "p q", "r s"), "learn_after_each": True}),
     keys=SEQUENCE)
print(f"   STM afterwards: {stm(s3)}")
print(f"   patterns the node now predicts from 'm': {len(predicted(s3, 'm'))}, from 'r': {len(predicted(s3, 'r'))}")

# -- 4. auto-learn: max_pattern_length reached ------------------------------------------------
print("\n4. a session with max_pattern_length=3: observe a, b, c one by one")
s4 = new_session({"max_pattern_length": 3})
for symbol in "abc":
    show(f"   POST /sessions/{{id}}/observe {symbol}", *call("POST", f"/sessions/{s4}/observe", {"strings": [symbol]}),
         keys=("status", "stm_length", "auto_learned_pattern"))
print(f"   STM afterwards: {stm(s4)}")
show("   POST /sessions/{id}/observe c, again", *call("POST", f"/sessions/{s4}/observe", {"strings": ["c"]}),
     keys=("status", "stm_length", "auto_learned_pattern"))
call("POST", f"/sessions/{s4}/clear-stm", {})
print("   the same through observe-sequence [a] [b] [c], no learn flag")
show("   POST /sessions/{id}/observe-sequence",
     *call("POST", f"/sessions/{s4}/observe-sequence", {"observations": events("a", "b", "c")}), keys=SEQUENCE)
print(f"   STM afterwards: {stm(s4)}")

# -- 5. reading a retired pattern ---------------------------------------------------------------
print("\n5. reading the retired pattern")
code, got = read(abc)
print(f"   GET /pattern/{{id}} of the retired pattern\n    HTTP {code}  {json.dumps(got, sort_keys=True)}")
code, got = read("PTRN|" + "0" * 40)
print(f"   GET /pattern/{{id}} of a hash this node never learned, for contrast\n    HTTP {code}  {json.dumps(got, sort_keys=True)}")
print(f"   is it among the predictions from 'a'? {abc[5:] in predicted(s, 'a')}")
code, data = call("GET", "/patterns/count", node_id=NODE)
print(f"   GET /patterns/count\n    HTTP {code}  {json.dumps(data, sort_keys=True)}")

# -- 6. un-retire, and the same sequence again ------------------------------------------------
print("\n6. un-retire, then observe-sequence [a] [b] [c] with learn_at_end")
show("   POST /sessions/{id}/patterns/un-retire", *call("POST", f"/sessions/{s}/patterns/un-retire", {"pattern_ids": [abc]}),
     keys=("un_retired", "not_retired"))
code, data = call("POST", f"/sessions/{s}/observe-sequence", {"observations": events("a", "b", "c"), "learn_at_end": True})
show("   POST /sessions/{id}/observe-sequence", code, data, keys=SEQUENCE)
print(f"   same name as before: {data.get('final_learned_pattern') == abc}; "
      f"frequency now {read(abc)[1]['pattern']['frequency']}")

for session in (s, s3, s4):
    call("DELETE", f"/sessions/{session}")
```

Its output on `main` at `f32bac0`, 26 Nov 2026:

```text
service http://127.0.0.1:8000, node test_retired_repro_7c0c036d

learned [a] [b] [c] as PTRN|b98534b32c1d7489d4ce1a48724aa65aeecbdba9
learned [p q]       as PTRN|4a9c76f95de41cd46b8b35e5d2fd1e314da69367
is [a] [b] [c] among the predictions from 'a'? True
retire both
    HTTP 200  {"already_retired": [], "retired": ["b98534b32c1d7489d4ce1a48724aa65aeecbdba9", "4a9c76f95de41cd46b8b35e5d2fd1e314da69367"]}
is [a] [b] [c] among the predictions from 'a'? False

1. observe a, b, c one by one, then POST /learn
   POST /sessions/{id}/learn
    HTTP 409  {"error": {"code": "RETIRED_PATTERN", "message": "Pattern b98534b32c1d7489d4ce1a48724aa65aeecbdba9 is retired on this node and cannot be learned again. Un-retire it first if it should exist.", "recoverable": true, "type": "RetiredPatternError"}}
   STM afterwards: [['a'], ['b'], ['c']]

2. observe-sequence [a] [b] [c] with learn_at_end
   POST /sessions/{id}/observe-sequence
    HTTP 200  {"auto_learned_patterns": [], "final_learned_pattern": null, "final_stm_length": 3, "initial_stm_length": 0, "observations_processed": 3, "status": "completed"}
   STM afterwards: [['a'], ['b'], ['c']]
   the caller, told 'completed', sends its next sequence: [x] [y] with learn_at_end
   POST /sessions/{id}/observe-sequence
    HTTP 200  {"auto_learned_patterns": ["PTRN|ec8f5746e6dc2425b53fad5802e101000d29376b"], "final_learned_pattern": "PTRN|ec8f5746e6dc2425b53fad5802e101000d29376b", "final_stm_length": 0, "initial_stm_length": 3, "observations_processed": 2, "status": "completed"}
   the pattern it learned: [['a'], ['b'], ['c'], ['x'], ['y']]

3. observe-sequence [m n] [p q] [r s] with learn_after_each, in a new session
   POST /sessions/{id}/observe-sequence
    HTTP 409  {"error": {"code": "RETIRED_PATTERN", "message": "Pattern 4a9c76f95de41cd46b8b35e5d2fd1e314da69367 is retired on this node and cannot be learned again. Un-retire it first if it should exist.", "recoverable": true, "type": "RetiredPatternError"}}
   STM afterwards: []
   patterns the node now predicts from 'm': 1, from 'r': 0

4. a session with max_pattern_length=3: observe a, b, c one by one
   POST /sessions/{id}/observe a
    HTTP 200  {"auto_learned_pattern": null, "status": "okay", "stm_length": 1}
   POST /sessions/{id}/observe b
    HTTP 200  {"auto_learned_pattern": null, "status": "okay", "stm_length": 2}
   POST /sessions/{id}/observe c
    HTTP 500  {"error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred", "recoverable": null, "type": null}}
   STM afterwards: [['a'], ['b']]
   POST /sessions/{id}/observe c, again
    HTTP 500  {"error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred", "recoverable": null, "type": null}}
   the same through observe-sequence [a] [b] [c], no learn flag
   POST /sessions/{id}/observe-sequence
    HTTP 500  {"error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred", "recoverable": null, "type": null}}
   STM afterwards: []

5. reading the retired pattern
   GET /pattern/{id} of the retired pattern
    HTTP 200  {"pattern": {"emotives": [], "frequency": 1, "length": 3, "metadata": {}, "name": "PTRN|b98534b32c1d7489d4ce1a48724aa65aeecbdba9", "pattern_data": [["a"], ["b"], ["c"]]}, "status": "okay"}
   GET /pattern/{id} of a hash this node never learned, for contrast
    HTTP 200  {"message": "Pattern PTRN|0000000000000000000000000000000000000000 not found", "status": "error"}
   is it among the predictions from 'a'? False
   GET /patterns/count
    HTTP 200  {"node_id": "test_retired_repro_7c0c036d_kato", "pattern_count": 4}

6. un-retire, then observe-sequence [a] [b] [c] with learn_at_end
   POST /sessions/{id}/patterns/un-retire
    HTTP 200  {"not_retired": [], "un_retired": ["b98534b32c1d7489d4ce1a48724aa65aeecbdba9"]}
   POST /sessions/{id}/observe-sequence
    HTTP 200  {"auto_learned_patterns": ["PTRN|b98534b32c1d7489d4ce1a48724aa65aeecbdba9"], "final_learned_pattern": "PTRN|b98534b32c1d7489d4ce1a48724aa65aeecbdba9", "final_stm_length": 0, "initial_stm_length": 0, "observations_processed": 3, "status": "completed"}
   same name as before: True; frequency now 2
```

How to read it:

| Section of the output | Shows |
|---|---|
| 1 | The designed behaviour: 409, the STM kept. |
| 2 | Issue 1a. A 200 with no pattern name, the STM not emptied, and the next sequence learned as `[a] [b] [c] [x] [y]`. |
| 3 | Issue 1c. A 409 in the middle of a batch: `[m n]` is learned, `[r s]` is not, the stored STM is empty. |
| 4 | Issue 1b. A 500 from `observe` and from `observe-sequence` once the STM reaches `max_pattern_length`. |
| 5 | Issue 2. The retired pattern is read by name, while predictions leave it out. Also the 200 for an unknown hash. |
| 6 | Un-retire brings the pattern back: the same name, frequency 2. |

The server's log for the same run has, for 1a:

```text
WARNING kato.api.sessions - Failed to learn final pattern: RETIRED_PATTERN: Pattern b98534b3... is retired on this node and cannot be learned again. Un-retire it first if it should exist.
```

and for 1b:

```text
ERROR kato.exceptions.handlers - Unexpected error in /sessions/session-.../observe: OBSERVATION_ERROR: Failed to process observation: RETIRED_PATTERN: Pattern b98534b3... is retired on this node and cannot be learned again. Un-retire it first if it should exist.
```

## Seen along the way

Not part of the two issues. Noted so it is not lost.

1. **Failed requests are not counted in the metrics.** *Fixed after this document, in its own change. Only responses from the catch-all handler (500s) were affected; errors with a typed handler were always counted.* Every error response also logs `WARNING kato.fastapi - Failed to record error metrics: MetricsCollector.record_request() got an unexpected keyword argument 'endpoint'`. The middleware (`kato/services/kato_fastapi.py`, 205-219) calls `record_request(endpoint=..., error=...)`. The collector's signature is `record_request(method, path, status_code, duration, session_id=None)` (`kato/monitoring/metrics.py`, 584).
2. **`GET /pattern/{id}` never answers 404.** Described under issue 2.

## Until it is fixed: what a client can do

1. After `observe-sequence` with `learn_at_end`, look at `final_learned_pattern`. If it is `null` while `final_stm_length` is not 0, the learn did not happen. `POST /sessions/{id}/learn` then gives the reason (a 409 names the pattern), and `clear-stm` empties the STM.
2. Un-retire a pattern before teaching its sequence again.
3. Keep auto-learn and retirement apart on a stream in which a retired sequence can recur.

The REST client of HPCRD_for_KATO does the first two: `hpcrd/kato_api_node.py` (`learn`) and `hpcrd/templates.py` (`keep`).

## Done when

- [x] The three decisions under issue 1 and the A-or-B decision under issue 2 are recorded.
- [x] Every way of learning a retired pattern gives the caller the same, actionable answer (auto-learn by decision: a 200 that names the refused pattern).
- [x] The answer of `GET /pattern/{id}` for a retired pattern matches the documents, whichever way that is settled.
- [x] The new tests pass together with the 14 that exist.
- [x] The reproduction script shows the new behaviour in its sections 2, 3, 4 and 5.
- [x] The documents listed under each issue, and `CHANGELOG.md`, are corrected.
- [x] `docs/maintenance/known-issues.md` needs no entry: both issues are fixed in the same change. `planning-docs/` is updated through the project-manager agent, as `CLAUDE.md` asks; this file does not touch it.
