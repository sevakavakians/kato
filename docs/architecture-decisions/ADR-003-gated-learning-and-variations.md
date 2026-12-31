# ADR-003: Gated Learning and Variations

**Status**: Proposed. Nothing in `kato/` implements it. This is a design for review.
**Date**: 2026-12-31
**Deciders**: KATO Development Team
**Context**: The study in `benchmarks/variation_learning`, on generated data and on nine public data sets

---

## Context and Problem Statement

Every learn stores its STM as a pattern. A pattern's name is the SHA-1 of its events, so only an exact repeat
is recognized: it raises a frequency. A sequence that differs from a stored one in a single symbol is a new
pattern, with a new row in ClickHouse and new entries in Redis. On data whose sequences are near copies of one
another, a node grows with every learn and a prediction has that many more patterns to match.

Two things are proposed. Both are set per session, and a session that sets neither learns as it does now.

1. **A gate at learn.** Before a sequence the node does not hold is stored, the node is asked whether a
   pattern it holds already explains it. The answer is a number, compared with a threshold of the session.
2. **What a learn does when the gate fires.** Either the sequence is not stored and the pattern that explains
   it is counted once more (`count`), or the sequence is stored and tied to that pattern, its **proto**, as a
   **variation** of it (`variation`).

Three decisions were taken before this document and are not reopened here:

- A variation keeps the name KATO gives its own content, the SHA-1 of its events.
- Both actions exist, and a session chooses one.
- What a node holds may depend on the order in which it learned.

## Decision Drivers

- **A session that does not ask for the feature runs today's code.** What it stores and how it is answered
  do not change. The sessions of a node share its patterns, as they do now, so it meets what a session with a
  gate stored as patterns like any other.
- **Determinism.** The same learns in the same order leave the same node, and the same node gives the same
  answers.
- **Traceability.** Every number a prediction returns can be traced to what the node stores. Where a
  sequence is counted and not stored, the count says so.
- **No regression** in what a learn or a prediction costs for a session without a gate.
- **Evidence.** A choice that can be measured is measured before it is made, on the study's harness and then
  on a running KATO.

## What Was Measured

The harness runs KATO's own matcher and scores in process. Its three runs are the
[pilot](../../benchmarks/results/variation_learning/pilot/notes.md), the
[nine real data sets](../../benchmarks/results/variation_learning/real/notes.md) and the
[design run](../../benchmarks/results/variation_learning/design/notes.md). Every figure below is from one of
them, at most 1,000 learned sequences to a data set. **Reasoning** marks an argument that was not measured.

| Question | Result | Where |
|---|---|---|
| Which number should the gate compare? | `evidence_ratio_whole` lost fewer answers than `similarity` while keeping more patterns: at 0.5 it kept 75% of the patterns and lost 34 answers against 22 gained (p = 0.141). `similarity` at 0.8 kept 69% and lost 60 against 31 gained (p = 0.003) | Design run, 2 |
| What does not storing cost? | It depends on the data and the threshold. `similarity` at 0.9 cost no more than chance on any data set. Gates that left out more cost answers on two data sets | Real, 2 |
| Does a guard on the last event bring the answers back? | No. No guard differs from its gate alone beyond chance, and a stricter threshold does as much | Design run, 2 |
| Does storing a sequence when its prediction was wrong bring them back? | In part. Under `similarity:0.8` it gained 43 answers and lost 19 against the gate alone (p = 0.003), and stays behind a node that stores everything (67 gained, 104 lost, p = 0.006) | Design run, 3 |
| Does a node that keeps variations answer differently? | No. Matched as patterns, 0 of 3,200 top answers differ from a node that stores everything | Real, 3 |
| Does the order of learning matter? | With `count`, what is stored differs. With `variation`, the patterns and their frequencies are the same in both orders, and only which member is the proto differs | Real, 2.1 |
| What does a variation's name cost at learn? | A content name: one matching pass for each new sequence. A name made of the proto's name and the difference: 1.0 to 6.6 times the passes, and sequences stored twice | Design run, 4 |
| How much of the node does a gate pass read? | 2.7% of the patterns it could choose over all passes, 0% to 49% by data set | Design run, 4.1 |
| Do predictions get cheaper through the protos? | The search that loses nothing matched 103% of what KATO matches today. Opening the five best families matched 71% with answers within chance at a `recall_threshold` of 0.1. The protos alone matched 66% and lost answers | Design run, 5 |
| What does storing a variation as a difference save? | With variations in a table of their own a node is 80% to 100% of its bytes under LZ4, and with differences 65% to 100%. ZSTD(3) on the table as it is leaves it at 43% to 71% | Design run, 6.2 |
| Where are a pattern's bytes? | MinHash and LSH columns: 15% to 74% under LZ4. The name: 38 to 41 bytes. In Redis, the name once for each distinct symbol | Design run, 6 |
| What should a node send to a node above it? | A pattern's own name, as today. The proto's name alone loses answers, and adding it changed nothing that was measured | Real, 4 |

## Decision

### 1. Session settings

How a session learns is set per session (`kato/config/session_config.py`). The gate is a way of learning. It
does not change what a stored pattern means, and a pattern's name stays the SHA-1 of its events, so the
sessions of a node do not have to agree on it.

| Key | Values | Meaning |
|---|---|---|
| `learn_gate_threshold` | A number above 0 and at most 1, or null | Null: no gate, the session learns as today. Otherwise a learn of a sequence the node does not hold asks the gate, which fires when the best stored pattern's value is at or above the threshold |
| `learn_gate_metric` | `evidence_ratio_whole`, `similarity` | The value compared. Null: `evidence_ratio_whole` |
| `learn_gate_action` | `count`, `variation` | What a learn does when the gate fires. It has no default: a session that sets a threshold has to say which (open decision 2) |
| `open_families` | A whole number of 0 or more, or null | Predictions only. Null: every pattern is matched, as today. A number: the protos are matched first and only the families of that many highest-ranked protos are opened (phase 3) |

- The keys join `CONFIG_KEYS` and the one rule set that validates a session's configuration
  (`config_value_errors`). A threshold with no action, an action with no threshold and an unknown metric are
  refused with a 400 that names the key.
- **A gate is refused together with `stm_mode` `ROLLING`.** A session that learns each window of a sliding
  STM learns near copies by construction, and no experiment learned that way. The refusal can be lifted when
  it is measured.
- There is no guard setting. Two guards were measured and neither helped.
- **`evidence_ratio_whole`** is the bits of evidence the pattern has for the sequence, less a charge for
  every symbol either of the two holds alone, over the bits the sequence would have for itself. It is built
  from what a prediction already computes (`kato/informatics/prediction_metrics.py`). It is 1 for an exact
  copy. A rare symbol that differs costs more than a common one, which is what `similarity` cannot say.

### 2. The learn path

```mermaid
flowchart TD
    A[learn: STM of two symbols or more] --> B{name retired?}
    B -- yes --> B1[409, as today]
    B -- no --> C{name known?}
    C -- yes --> C1[frequency + 1, as today]
    C -- no --> D{session has a gate, and the learn does not bypass it?}
    D -- no --> N[store as a new pattern, as today]
    D -- yes --> E[gate pass: read the patterns within reach, match, score]
    E --> F{best value at or above the threshold?}
    F -- no --> N
    F -- yes, count --> G[target: frequency + 1, counted + 1. Sequence not stored]
    F -- yes, variation --> H[store as a new pattern, and write its link to the proto]
```

- **A sequence the node holds never reaches the gate.** Its name is known before anything is matched, so one
  lookup settles it, whether it is a proto, a variation or a plain pattern. This is what the content name
  buys. The lookup is a read. The claim a learn makes on the frequency key stays where it is, so two sessions
  that learn the same new sequence at once are still told apart by it.
- **Where it goes.** The gate needs the matcher and the node's statistics, so it belongs in
  `PatternProcessor.learn_from`, before `SuperKnowledgeBase.learnPattern` makes its claim on the frequency
  key. `KatoProcessor.learn` and the auto-learn in `ObservationProcessor.check_auto_learning` both pass the
  session's gate settings down as arguments. Nothing is kept on a processor.
- **A session without a gate runs today's code and no more.** The branch is taken on the session's
  configuration before any new read.

### 3. The gate pass

1. **Candidates.** One ClickHouse query for the patterns that could reach the threshold. The test reads two
   counts, as the recall bound of a prediction does: how many symbols a pattern holds, and how many of them
   the sequence holds too. For `similarity` it is the recall bound itself at the gate's threshold. For
   `evidence_ratio_whole` it is derived in section 4.1 of the design run's notes and implemented in the
   harness (`benchmarks/variation_learning/gates.py`, `reach`). It does not use the session's
   `recall_threshold`.
2. **Which patterns can be a target.** Under `count`, every pattern that is not retired. Under `variation`,
   every pattern that is not retired and is not itself a variation: families are one level deep. Which of
   the candidates are variations is one lookup in the link table of section 5. In a node where most patterns
   are variations, most of what the first query returns is then set aside. Whether the query should leave
   them out itself, and how, is to be settled on a running node.
3. **Matching and scoring.** The candidates are matched with KATO's matcher and scored as a prediction is.
   The symbol statistics are read for the symbols of the sequence and of the candidates only, not as the
   whole symbol table.
4. **The choice.** The candidate with the highest value. Equal values go to the higher `good_odds`, then to
   the name that sorts last, which is how KATO ranks. It fires when the value is at or above the threshold.
5. **Reading its own writes.** A pattern's row reaches ClickHouse through an asynchronous insert. A gate pass
   has to see the patterns learned just before it, or what a node stores would depend on timing. It waits for
   them as a prediction does (`ClickHouseWriter.ensure_visible`).

### 4. `count`

- The target is learned once more, exactly as a repeat of the target is today: its frequency, the counts of
  its own symbols, and the emotives and metadata of the learn merged into its record. Every invariant the
  purge relies on holds, because Redis cannot tell this learn from a repeat.
- **A second counter says how often that happened.** `counted` is the number of learns of other sequences
  that were counted toward the pattern. A pattern's `frequency` is then its own learns plus `counted`, and a
  prediction returns both. Without it, a frequency could not be traced to what the node stores.
- The counter is one Redis key for a pattern that has counted anything, beside its frequency key, and is
  removed with the pattern (`PER_PATTERN_KEY_SUFFIXES`).
- **Vectors.** A learn indexes the vectors its STM names before the pattern is stored
  (`PatternOperations.learn_pattern_from`). Under a gate the vectors have to wait for the gate's answer: a
  sequence that is not stored must leave no vector that no pattern names.
- **A node above.** Where one node's pattern names are another node's symbols, a counted sequence is known
  above by its target's name. The real suite measured that: sent up alone, the proto's name lost exact
  answers against the pattern's own name (Real, 4.4).
- **What is lost.** The sequence. Its events cannot be returned, and which near copies were counted cannot
  be listed. What remains of them is two counters in Redis, and a rebuild of Redis from ClickHouse sets every
  frequency to 1 (`scripts/rehydrate_redis.py`). After one, only a backup of Redis says they were ever
  learned.

### 5. `variation`

- **A variation is stored as every pattern is:** a row of `patterns_data` under its own name, with its own
  frequency key and its own symbol counts. Every read path that exists finds it: predictions, pattern
  lookup, retire and purge, rehydration from ClickHouse.
- **And it has a link.** One row of a new table, `kato.pattern_variations`: the node, the proto's name, the
  variation's name and when it was written. Ordered by node, proto and name, so that a family is read with
  one range read, with a bloom filter index on the variation's name for the lookup the other way. It is
  partitioned by node as the node's other tables are, and cleared with them. A pattern's row is never
  rewritten: what can change later, a family, is in the link alone.
- **A session that does not use the feature is not touched.** Its predictions match a variation as the
  pattern it is. On the nine data sets, 0 of 3,200 top answers differ from a node that stores everything.
- **The sequence survives a loss of Redis,** as every pattern does: its row is in ClickHouse.
- **A family's proto stays the member the node learned first.** Replacing it by a more frequent member was
  measured for differences: taken from the most learned member they were larger in 12 of the 16 arms that
  have variations, and smaller in none (Real, 3). Here a proto is the pattern a gate chose, and where
  `open_families` enters a family. Changing it would rewrite link rows and nothing else, so it can be added
  later, for instance to `finalize_training`, if `open_families` is shown to gain from it.
- **Why not a table of differences.** It saves less than was expected: a node is 65% to 100% of its bytes
  under LZ4 with differences and 80% to 100% with whole rows in a second table, and under ZSTD(3) the second
  table is sometimes larger. It would also put variations where today's read paths do not look, so every
  session of the node would depend on one session's choice. Because a variation's name is its content's, it
  can be moved to another layout later without any name changing.

### 6. What a learn returns, and the way around the gate

- `LearnResult` gains a `gate` object when the session has a gate: whether it was asked, the metric, the
  threshold, the best value, the target's name, and what was done (`stored`, `counted`, `variation`).
  `pattern_name` is the name the learn raised a frequency for: the sequence's own, or under `count` the
  target's.
- The learn receipt that makes a retry safe holds the same object, so a replayed learn returns what the
  first attempt did.
- **Bypass.** `POST /sessions/{session_id}/learn` takes an optional body, `{"gate": false}`. The sequence is
  then stored whatever the session's gate would say. It is how an application stores a sequence it has reason
  to keep, such as one whose prediction turned out wrong. An auto-learn has no bypass.

### 7. What a prediction returns

- A variation is a prediction like any other: its own name, events, frequency and metrics.
- Each prediction gains `proto`: the name of its proto, or null. It is read from the link table for the
  names of the ensemble, after ranking.
- Each prediction gains `counted` when it is above zero.
- `future_potentials` needs no change: it already adds up the predictions that share a next event, so the
  members of a family that go different ways are already told apart.
- **Phase 3, `open_families`.** The protos and plain patterns are matched first. The families of the given
  number of highest-ranked protos are then read from the link table and matched. Every other family is its
  proto, scored with the frequency of the whole family. It is an approximation and is named as one in the
  response.

### 8. Retire, purge and rehydration

- **A variation** is retired, restored and purged as any pattern. Its purge also deletes its link row.
- **A proto with variations** is retired as any pattern. While it is retired its variations are matched as
  plain patterns. Its purge deletes the link rows of its family, and its variations are then plain patterns.
  No member is promoted in its place.
- **A retired pattern is not a gate target.** A near copy of it is stored as a new pattern.
- **Rehydration.** The link table is in ClickHouse and needs none. The `counted` keys are in Redis only, as
  frequencies are. A rebuild of Redis from ClickHouse sets every frequency to 1 today and cannot restore
  either. A backup of Redis restores both.

### 9. Determinism

- **One writer.** The same learns in the same order leave the same node under both actions.
- **Several sessions learning into one node at once.** Which of two near copies arrives first is then a
  matter of timing. Under `variation` that changes which is the proto and nothing else: the patterns, their
  frequencies and the answers of a session that matches every pattern are the same. Under `count` it changes
  what the node stores. A node learned under `count` by concurrent sessions cannot be reproduced by running
  the same sessions again.
- **`open_families`** depends on which member is the proto, so under concurrent learning its answers can
  differ from run to run. A session that needs the same answers from a rebuilt node leaves it null.

## Considered Options

### Where a variation is stored

| Option | Measured | Decision |
|---|---|---|
| A row of `patterns_data`, with a link | Bytes as today. Every read path works. Answers are those of a node that stores everything | Proposed |
| A second table of whole rows, without the token set, the MinHash signature and the LSH bands | 80% to 100% of the node's bytes under LZ4, 82% to 103% under ZSTD(3) | Not now |
| A second table of differences from the proto | 65% to 100% under LZ4, 69% to 101% under ZSTD(3). One variation is 70 to 89 bytes under LZ4 against 75 to 131 whole | Not now |

### What a variation is called

| Option | Measured | Decision |
|---|---|---|
| The SHA-1 of its events | One matching pass for each new sequence. No sequence stored twice | Taken |
| The proto's name and the difference | 1.0 to 6.6 times the matching passes. 59 whole sequences and 214 chunks stored twice | Rejected |

### What protects a near copy that should be kept

| Option | Measured | Decision |
|---|---|---|
| A guard on the last event | No guard differs from its gate alone beyond chance | Rejected |
| A stricter threshold | As much as a guard, at about the same number of patterns | The session's own setting |
| The bypass of section 6 | Wins back part of what a gate loses under one gate, and nothing beyond chance under the other | Proposed |

### How a prediction reaches a variation

| Option | Measured at a `recall_threshold` of 0.1 | Decision |
|---|---|---|
| Match every pattern | The reference | The default |
| A bound through the protos that loses no candidate | 103% of the patterns matched | Rejected |
| Open the families of the best five protos | 71% of the patterns matched, 11 answers gained and 9 lost of 1,600 | Proposed as `open_families`, phase 3 |
| Protos only | 66% matched, 26 gained and 54 lost (p = 0.002) | `open_families` of 0, for a session that accepts it |

## Phases

1. **The gate and `count`.** The settings, the gate pass, the second counter, the learn response and the
   bypass. No change to a table.
2. **`variation`.** The link table and the `proto` field.
3. **`open_families`.** After the time a prediction spends matching has been measured on a running KATO.

## Tests

- **Unit.** The gate's value for a fixture equals the harness's. The test of reach never leaves out a
  pattern that reaches the threshold, on generated streams. The new keys are validated by the one rule set.
- **Live stack.** A learn under each action, the bypass, a replayed learn, a gate with two sessions learning
  at once, retire and purge of a proto and of a variation, rehydration.
- **Equivalence.** For a session without a gate, the responses and the writes to every store are those of
  the build before the change (`tests/livestack/equivalence.py`), with nothing on the list of allowed
  differences.
- **Against the harness.** A data set learned through KATO under an action leaves the patterns and the
  frequencies the harness's arm of the same name leaves. The study then checks the implementation.
- **Determinism.** The same stream learned twice by one session leaves the same stores.

## To Measure on a Running KATO

None of this could be measured in the harness, which asks no service.

- What a gate pass adds to a learn, in milliseconds, and how it grows with the node.
- What waiting for the asynchronous inserts costs when every learn through a gate waits.
- What Redis holds for a pattern, with `MEMORY USAGE`, and what the `counted` keys add.
- What a column of `patterns_data` takes in a node of millions of patterns on the deployed server
  (`system.parts_columns`). The design run measured an in-process engine at a thousand rows.
- What share of a prediction's time the matching takes, which is what `open_families` can save.
- A gate with `stm_mode` `ROLLING`.

## Outside This Decision

The design run measured three things that concern every pattern, with or without this feature. Each is a
proposal of its own and none is part of this one.

- **The codec.** ZSTD(3) leaves a node at 43% to 71% of its column bytes under LZ4. A pattern's name is 38
  to 41 bytes under LZ4 and 20 to 23 under ZSTD(3).
- **The MinHash signature and the LSH bands.** They are 15% to 74% of a pattern's bytes under LZ4, and only
  the `minhash` stage of the filter pipeline reads them. A node whose sessions do not use that stage stores
  them for nothing.
- **The `symbol_to_patterns` sets.** A pattern's name is stored in Redis once for each distinct symbol it
  holds. Those names alone are 0.4 to 3.5 times the bytes of the node's column data in ClickHouse. The sets
  are read by the purge and by no prediction.

## Open Decisions

| # | Decision | Options | Proposed |
|---|---|---|---|
| 1 | Where a variation is stored | A row of `patterns_data` with a link; a second table of whole rows; a second table of differences | A row with a link |
| 2 | Whether `learn_gate_action` has a default | No default; `count`; `variation` | No default |
| 3 | Which metric a gate uses when none is set | `evidence_ratio_whole`; `similarity` | `evidence_ratio_whole` |
| 4 | Which action is built first | `count`; `variation`; both together | `count` |
| 5 | A gate with `stm_mode` `ROLLING` | Refused until measured; allowed | Refused until measured |
