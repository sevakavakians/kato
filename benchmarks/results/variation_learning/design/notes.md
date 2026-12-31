# Gated learning and variation patterns: what a design has to know

[The pilot](../pilot/notes.md) and [the nine real data sets](../real/notes.md) asked what a gate at learn
should measure, and what a learn should do when it fires. This run asks five things a design of the feature
needs before it is written:

1. **Does a guard bring back the answers that not storing loses?** A guard names near copies a gate may not
   leave out (`guard.py`).
2. **Does learning that goes on bring them back?** A node in use keeps learning, and an application can store
   a sequence when its prediction was wrong (`online.py`).
3. **What does a learn cost under each name a variation could have:** the name of its own content, or its
   proto's name with the difference (`naming.py`)?
4. **What does a prediction read, match and answer when it goes through the protos** (`search.py`)?
5. **What do a pattern and a variation take in ClickHouse and in Redis** (`layout.py`)?

**KATO has no gate and no variations.** Nothing in `kato/` is changed by this study. Experiments 1 to 4 ran in
process on KATO's own matcher and scores. Experiment 5 wrote the rows KATO's own writer prepares to an
in-process ClickHouse and read back what the engine stored. Every experiment learned at most 1,000 sequences
of each data set. [The harness](../../../variation_learning/README.md) says how. Section 7 lists what that
leaves open. The design these results were measured for is
[ADR-003](../../../../docs/architecture-decisions/ADR-003-gated-learning-and-variations.md).

A figure is in a table below unless the text says where else it comes from. **Reasoning** marks an argument
that was not measured. A point is one query in a hundred. p is an exact two-sided sign test on the queries
that two nodes answer differently. This file is built from the result files beside it: `python -m
benchmarks.variation_learning.report benchmarks/results/variation_learning/design`.

## In short

1. **Neither guard brought back the answers a gate lost.** On the credit table, where not storing costs most,
   `all` answers 143 of 200 queries right and `count:similarity:0.8` answers 134. With the last event
   protected it answers 136, with a wrong prediction storing the sequence 135, and with both 135. No guard
   differs from its gate alone beyond chance, on the two tables or on all 9 data sets (2).
2. **A stricter threshold does as much as a guard.** `evidence_ratio_whole:0.5` with the `wrong` guard keeps
   81% of `all`'s patterns. `evidence_ratio_whole:0.65` with no guard keeps 84%, and against it the guarded
   gate gained 13 answers and lost 19 (p = 0.377). The guard also costs a second prediction for each learn its
   gate would fire on (2).
3. **Learning that goes on wins back part of what a gate loses, and not all of it.** Over 3,517 held-out
   sequences, each asked and then learned: under `similarity:0.8`, storing a sequence whenever its query was
   answered wrongly gained 43 answers and lost 19 against the gate alone (p = 0.003), and is still behind
   `all` (67 gained, 104 lost, p = 0.006). Under `evidence_ratio_whole:0.5` it changed nothing beyond chance,
   and there the gate alone is within chance of `all` (3).
4. **A content name costs one matching pass for each new sequence, and nothing for a repeat.** A name made of
   the proto's name and the difference is known only after matching. It took 1.0 to 3.2 times the matching
   passes on whole sequences and 1.0 to 6.6 times on chunks of 8 events, and stored 59 and 214 sequences twice
   (4).
5. **A gate pass does not have to read the node.** Only a pattern that could reach the threshold has to be
   matched, and two counts a ClickHouse query can take say which. That is 2.7% of the protos over all passes
   on whole sequences, 0% to 49% by data set, where KATO's recall bound for a prediction returns 85% (4.1).
6. **Through the protos, the exact search saves nothing, and the approximate ones trade answers for work.** At
   a `recall_threshold` of 0.1, with families formed through `similarity:0.8`: the search that loses no
   candidate matched 103% of the patterns KATO matches today. Opening the families of the five best protos
   matched 71% with answers within chance (11 gained, 9 lost of 1,600). The protos alone matched 66% and lost
   answers (26 gained, 54 lost, p = 0.002). No path can save more than the variations it leaves unmatched (5).
7. **In ClickHouse, the MinHash signature and the LSH bands are most of a pattern on 6 of the 9 data sets:**
   15% to 74% of its bytes under LZ4. Only the `minhash` stage of the filter pipeline reads them, and a
   session's pipeline is empty unless it is set (6.1).
8. **Where a variation is stored matters less than the codec.** Variations in a table of their own, without
   those columns, leave a node at 80% to 100% of its bytes under LZ4, and as differences at 65% to 100%.
   ZSTD(3) on the table as it is leaves it at 43% to 71% (6.2).
9. **A pattern's name is 38 to 41 bytes under LZ4 and 20 to 23 under ZSTD(3),** whatever else is stored. Under
   ZSTD(3) a variation kept as a difference takes 38 to 51 bytes, its own name included (6.2).
10. **In Redis, a pattern's name is stored once for each distinct symbol it holds.** The names in the
    `symbol_to_patterns` sets alone are 0.4 to 3.5 times the bytes of the node's column data in ClickHouse,
    and up to 88% of them are names of variations (6.3).

## 1. The data and the arms

| Data set | Sequences learned | Patterns in `all` | Queries | Held-out sequences in the stream | Chunks of 8 events |
|---|---|---|---|---|---|
| HDFS server logs | 1,000 | 308 | 200 | 500 | 2,892 |
| msnbc click streams | 1,000 | 654 | 200 | 500 |  |
| WikiText-2 sentences | 1,000 | 1,000 | 200 | 500 | 3,586 |
| BPI 2012 loan applications | 1,000 | 478 | 200 | 500 | 3,002 |
| Sepsis hospital pathways | 840 | 691 | 188 | 188 | 1,764 |
| Bach chorales | 48 | 48 | 12 | 12 | 320 |
| UNIX shell sessions | 1,000 | 787 | 200 | 484 | 3,251 |
| Credit default (table) | 1,000 | 975 | 200 | 500 |  |
| Customer churn (table) | 1,000 | 1,000 | 200 | 333 |  |

- The data sets, the learned and the held-out sequences, the queries and what makes an answer right are those
  of [the real suite](../real/notes.md), section 1. At most 1,000 sequences are learned and at most 200
  queries asked. Nothing is drawn at random.
- `all` stores every sequence, as KATO does. A `count` arm does not store a sequence its gate fires on, and
  learns the chosen pattern once more. A `variation` arm keeps every sequence under its own name, attached to
  the pattern its gate chose, its **proto**.
- A gate is a value and a threshold: `similarity:0.8` fires when the best stored pattern's `similarity` with
  the sequence is 0.8 or more. `evidence_ratio_whole` is the pilot's: the bits of evidence the pattern has for
  the sequence, less a charge for every symbol either of them holds alone, over the bits the sequence would
  have for itself.
- The arms the two suites share leave the same nodes and give the same answers in both. The notes are not
  built unless they do.
- The Bach chorales are 12 queries. They are in the tables for completeness and decide nothing.

## 2. Guards on a gate that does not store

A guard names sequences the gate may not leave out. Both protect one event, the last:

| Guard | What it does | What it costs |
|---|---|---|
| `end` | Only a stored pattern that ends in the sequence's last event can take the sequence. A near copy that ends otherwise is stored | Nothing: it is read from the candidates the gate already has |
| `wrong` | Before the gate may fire, the node is asked with the sequence's events up to the last. When its top answer is not that last event, the sequence is stored | One more prediction for each learn the gate would fire on |

A row of a table is learned as its fields and then its outcome, so on the two tables the last event is what a
query asks for. A query on a sequence asks for the event after five events anywhere in it.

| Gate | Guard | All 9 data sets: patterns kept; gained, lost against `all` (p) | The 2 tables: patterns kept; gained, lost against `all` (p) | The 7 sequence data sets: patterns kept; gained, lost against `all` (p) | The 2 tables: gained, lost against no guard (p) | Sequences a guard stored |
|---|---|---|---|---|---|---|
| `similarity:0.8` | no guard | 69%; 31, 60 (0.003) | 78%; 5, 14 (0.064) | 64%; 26, 46 (0.024) |  | 0 |
| `similarity:0.8` | `end` | 71%; 25, 59 (<0.001) | 79%; 6, 13 (0.167) | 67%; 19, 46 (0.001) | 5, 3 (0.727) | 188 |
| `similarity:0.8` | `wrong` | 77%; 13, 37 (0.001) | 82%; 3, 11 (0.057) | 75%; 10, 26 (0.011) | 8, 7 (1.000) | 615 |
| `similarity:0.8` | both | 78%; 20, 42 (0.007) | 82%; 3, 11 (0.057) | 76%; 17, 31 (0.059) | 8, 7 (1.000) | 692 |
| `evidence_ratio_whole:0.5` | no guard | 75%; 22, 34 (0.141) | 79%; 8, 15 (0.210) | 72%; 14, 19 (0.487) |  | 0 |
| `evidence_ratio_whole:0.5` | `end` | 76%; 20, 34 (0.076) | 80%; 7, 16 (0.093) | 74%; 13, 18 (0.473) | 4, 6 (0.754) | 145 |
| `evidence_ratio_whole:0.5` | `wrong` | 81%; 10, 25 (0.017) | 83%; 3, 13 (0.021) | 80%; 7, 12 (0.359) | 7, 10 (0.629) | 453 |
| `evidence_ratio_whole:0.5` | both | 82%; 13, 28 (0.028) | 83%; 3, 13 (0.021) | 81%; 10, 15 (0.424) | 7, 10 (0.629) | 507 |
| `evidence_ratio_whole:0.65` | no guard | 84%; 7, 16 (0.093) | 89%; 3, 11 (0.057) | 82%; 4, 5 (1.000) |  | 0 |
| `evidence_ratio_whole:0.65` | `end` | 85%; 9, 20 (0.061) | 89%; 2, 13 (0.007) | 84%; 7, 7 (1.000) | 3, 6 (0.508) | 76 |
| `evidence_ratio_whole:0.65` | `wrong` | 87%; 9, 13 (0.523) | 91%; 1, 10 (0.012) | 86%; 8, 3 (0.227) | 4, 5 (1.000) | 233 |
| `evidence_ratio_whole:0.65` | both | 88%; 9, 14 (0.405) | 91%; 1, 10 (0.012) | 87%; 8, 4 (0.388) | 4, 5 (1.000) | 284 |

A cell holds the patterns kept as a share of `all`'s, then the queries only the arm and only `all` answered
right, then p.

By data set, with the gate `similarity:0.8`:

| Data set | `all`: right | no guard: patterns kept; points (p) | `end`: patterns kept; points (p) | `wrong`: patterns kept; points (p) | both: patterns kept; points (p) |
|---|---|---|---|---|---|
| HDFS | 179 of 200 | 12%; -8.0 (0.011) | 14%; -8.0 (0.011) | 16%; -7.5 (0.001) | 17%; -9.5 (0.001) |
| msnbc | 126 of 200 | 65%; +0.5 (1.000) | 70%; -0.5 (1.000) | 79%; +1.0 (0.625) | 79%; +0.5 (1.000) |
| WikiText-2 | 18 of 200 | 99%; +0.0 (1.000) | 99%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| BPI 2012 | 174 of 200 | 21%; -1.0 (0.625) | 25%; -1.0 (0.625) | 36%; +0.0 (1.000) | 39%; +0.0 (1.000) |
| Sepsis | 110 of 188 | 30%; -1.6 (0.690) | 36%; -4.3 (0.134) | 61%; -2.1 (0.289) | 65%; +2.1 (0.424) |
| Bach | 3 of 12 | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| UNIX | 91 of 200 | 92%; +0.0 (1.000) | 93%; +0.0 (1.000) | 97%; +0.5 (1.000) | 97%; +0.0 (1.000) |
| Credit | 143 of 200 | 66%; -4.5 (0.049) | 67%; -3.5 (0.143) | 72%; -4.0 (0.039) | 72%; -4.0 (0.039) |
| Churn | 158 of 200 | 90%; +0.0 (1.000) | 91%; +0.0 (1.000) | 91%; +0.0 (1.000) | 91%; +0.0 (1.000) |

With `evidence_ratio_whole:0.5`:

| Data set | `all`: right | no guard: patterns kept; points (p) | `end`: patterns kept; points (p) | `wrong`: patterns kept; points (p) | both: patterns kept; points (p) |
|---|---|---|---|---|---|
| HDFS | 179 of 200 | 22%; -4.0 (0.057) | 24%; -3.5 (0.092) | 25%; -3.5 (0.092) | 26%; -3.5 (0.092) |
| msnbc | 126 of 200 | 81%; +0.0 (1.000) | 83%; +0.0 (1.000) | 86%; +0.0 (1.000) | 86%; +0.0 (1.000) |
| WikiText-2 | 18 of 200 | 99%; +0.0 (1.000) | 99%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| BPI 2012 | 174 of 200 | 30%; +0.5 (1.000) | 33%; +0.5 (1.000) | 43%; +0.0 (1.000) | 45%; +0.0 (1.000) |
| Sepsis | 110 of 188 | 50%; +0.5 (1.000) | 55%; +0.0 (1.000) | 73%; +0.5 (1.000) | 76%; +1.1 (0.754) |
| Bach | 3 of 12 | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| UNIX | 91 of 200 | 94%; +0.5 (1.000) | 96%; +0.5 (1.000) | 98%; +0.5 (1.000) | 98%; +0.0 (1.000) |
| Credit | 143 of 200 | 60%; -3.0 (0.286) | 62%; -4.0 (0.134) | 68%; -4.5 (0.035) | 68%; -4.5 (0.035) |
| Churn | 158 of 200 | 98%; -0.5 (1.000) | 98%; -0.5 (1.000) | 98%; -0.5 (1.000) | 98%; -0.5 (1.000) |

With `evidence_ratio_whole:0.65`:

| Data set | `all`: right | no guard: patterns kept; points (p) | `end`: patterns kept; points (p) | `wrong`: patterns kept; points (p) | both: patterns kept; points (p) |
|---|---|---|---|---|---|
| HDFS | 179 of 200 | 36%; +0.0 (1.000) | 38%; -0.5 (1.000) | 39%; +0.0 (1.000) | 41%; +0.0 (1.000) |
| msnbc | 126 of 200 | 92%; -0.5 (1.000) | 93%; -0.5 (1.000) | 93%; -0.5 (1.000) | 94%; -0.5 (1.000) |
| WikiText-2 | 18 of 200 | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| BPI 2012 | 174 of 200 | 50%; +0.0 (1.000) | 53%; +0.0 (1.000) | 56%; +0.0 (1.000) | 59%; +0.0 (1.000) |
| Sepsis | 110 of 188 | 72%; +0.0 (1.000) | 75%; +1.1 (0.754) | 84%; +3.2 (0.070) | 86%; +2.7 (0.180) |
| Bach | 3 of 12 | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| UNIX | 91 of 200 | 97%; +0.0 (1.000) | 98%; +0.0 (1.000) | 99%; +0.0 (1.000) | 99%; +0.0 (1.000) |
| Credit | 143 of 200 | 77%; -4.0 (0.057) | 78%; -5.5 (0.007) | 81%; -4.5 (0.012) | 81%; -4.5 (0.012) |
| Churn | 158 of 200 | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |

A cell holds the patterns kept as a share of `all`'s, then the change in the share right in points, then p.

- **On the credit table no guarded arm answers as many queries right as `all`.** Under `similarity:0.8` the
  gate alone gained 4 answers and lost 13 (p = 0.049). With `end` it gained 5 and lost 12, and with `wrong` it
  gained 2 and lost 10 (p = 0.039). Under `evidence_ratio_whole:0.65` the gate alone gained 3 and lost 11 (p =
  0.057), with `end` it gained 2 and lost 13 (p = 0.007), and with `wrong` it gained 1 and lost 10 (p =
  0.012).
- **No guard differs from its gate alone beyond chance.** Not on the two tables, where both guards protect the
  very event a query asks for, and not over all 9 data sets. The last column but one of the first table holds
  the comparison on the tables.
- **A guard stores more.** `wrong` stored 615 sequences that `similarity:0.8` alone would have left out, of
  3,021 it fired on, and the node keeps 77% of `all`'s patterns where the gate alone keeps 69%. `end` stored
  188.
- **A stricter threshold does as much.** `evidence_ratio_whole:0.5` with `wrong` keeps 81% of `all`'s
  patterns, and `evidence_ratio_whole:0.65` without a guard keeps 84%. Query by query, the guarded gate gained
  13 answers against the stricter one and lost 19 (p = 0.377).
- **Reasoning.** With `end`, a counter is raised only for a pattern that ends in the same outcome, and that
  did not help. So what `count` loses on the credit table is not the outcomes of the rows it leaves out. It is
  their fields: a held-out row is matched against fewer stored rows, so the patterns that vote on its outcome
  are fewer and less like it. A guard on the last event does not see that.

## 3. Learning that goes on while the node answers

A node first learns as in section 2. Then it meets held-out sequences one at a time, in the order they come.
For each one it is first asked that sequence's query, and then it learns the sequence. So every query is
answered by a node that has not seen its sequence, and what the node learned from the sequences before it can
help.

| Arm | During the stream |
|---|---|
| `all` | Learns every sequence: KATO as it learns today |
| `all/frozen` | Learns nothing: what the stream is worth to a node that does |
| `count:<gate>` | Learns through the gate |
| `count:<gate>/miss` | As `count`, but a sequence whose query was answered wrongly is stored whatever the gate says |

| Data set | Sequences in the stream | `all`: right; patterns at the end | `all/frozen`: right | `count:similarity:0.8`: right; patterns | with `/miss`: right; patterns; stored on a miss | `count:evidence_ratio_whole:0.5`: right; patterns | with `/miss`: right; patterns; stored on a miss |
|---|---|---|---|---|---|---|---|
| HDFS | 500 | 441; 412 | 442 | 395; 10% | 411; 25%; 62 | 431; 19% | 430; 32%; 55 |
| msnbc | 500 | 333; 1,084 | 322 | 336; 64% | 336; 67%; 164 | 329; 80% | 330; 82%; 170 |
| WikiText-2 | 500 | 49; 1,500 | 45 | 49; 100% | 49; 100%; 451 | 49; 100% | 49; 100%; 451 |
| BPI 2012 | 500 | 426; 736 | 424 | 415; 18% | 419; 25%; 63 | 422; 26% | 423; 32%; 59 |
| Sepsis | 188 | 109; 846 | 110 | 108; 28% | 109; 35%; 76 | 111; 48% | 110; 54%; 74 |
| Bach | 12 | 3; 60 | 3 | 3; 100% | 3; 100%; 9 | 3; 100% | 3; 100%; 9 |
| UNIX | 484 | 214; 1,264 | 206 | 220; 92% | 221; 94%; 262 | 221; 95% | 220; 96%; 262 |
| Credit | 500 | 367; 1,459 | 368 | 353; 63% | 356; 66%; 144 | 356; 57% | 359; 61%; 141 |
| Churn | 333 | 272; 1,333 | 272 | 274; 89% | 273; 89%; 60 | 271; 96% | 271; 97%; 62 |

| Over the 9 data sets, query by query: gained, lost (p) | `similarity:0.8` | `evidence_ratio_whole:0.5` |
|---|---|---|
| `all` against `all/frozen` | 59, 37 (0.032) |  |
| `count` against `all` | 75, 136 (<0.001) | 52, 73 (0.073) |
| `count/miss` against `count` | 43, 19 (0.003) | 19, 17 (0.868) |
| `count/miss` against `all` | 67, 104 (0.006) | 47, 66 (0.090) |

- **The stream is worth learning.** `all` gained 59 answers and lost 37 against the node that stopped learning
  (p = 0.032), over 3,517 queries.
- **Storing on a wrong answer helps the gate that loses most.** Under `similarity:0.8` the gate alone gained
  75 answers against `all` and lost 136 (p < 0.001). With `/miss` it gained 43 and lost 19 against the gate
  alone (p = 0.003).
- **It does not close the gap.** Against `all`, `count:similarity:0.8/miss` gained 67 and lost 104 (p =
  0.006).
- **Under `evidence_ratio_whole:0.5` there was little to win back.** The gate alone gained 52 and lost 73
  against `all` (p = 0.073), and `/miss` gained 19 and lost 17 against the gate alone (p = 0.868).
- **It stores more, and less than `all`.** At the end of the stream the nodes hold 68% of `all`'s patterns
  under `similarity:0.8` and 71% with `/miss`, which stored 1,291 sequences on a wrong answer. Under
  `evidence_ratio_whole:0.5` they hold 74% and 77%.
- **What this measures.** `/miss` needs the right answer at the time of the learn. Here it is the event the
  held-out sequence holds. An application has it when what happened next reaches it.

## 4. The name of a variation, and what a learn costs

A node keeps every sequence, as a proto or as a variation of one. What a variation is called decides what the
next learn of the same sequence costs.

| Name | What it is | When it is known |
|---|---|---|
| `content` | The name KATO gives every pattern today: the SHA-1 of its own events | Before anything is matched: a sequence the node holds is found by one lookup |
| `difference` | The proto's name followed by the difference from the proto | After the sequence has been matched against the protos |

Both namings learn the same sequences in the same order through the same gate, each in a node of its own. A
**matching pass** is a learn that had to match the sequence against the protos.

Whole sequences:

| Data set | Gate | Learns | Matching passes: content name; proto's name and difference | Records at the end: content; difference | Sequences two records hold | Learns that stored a held sequence again: under another proto; whole |
|---|---|---|---|---|---|---|
| HDFS | `similarity:0.8` | 1,000 | 308; 989 (3.2x) | 308; 311 | 3 | 3; 0 |
| HDFS | `evidence_ratio_whole:0.65` | 1,000 | 308; 676 (2.2x) | 308; 320 | 12 | 12; 0 |
| msnbc | `similarity:0.8` | 1,000 | 654; 841 (1.3x) | 654; 669 | 13 | 15; 0 |
| msnbc | `evidence_ratio_whole:0.65` | 1,000 | 654; 685 (1.0x) | 654; 657 | 3 | 2; 1 |
| WikiText-2 | `similarity:0.8` | 1,000 | 1,000; 1,000 (1.0x) | 1,000; 1,000 | 0 | 0; 0 |
| WikiText-2 | `evidence_ratio_whole:0.65` | 1,000 | 1,000; 1,000 (1.0x) | 1,000; 1,000 | 0 | 0; 0 |
| BPI 2012 | `similarity:0.8` | 1,000 | 478; 605 (1.3x) | 478; 483 | 5 | 5; 0 |
| BPI 2012 | `evidence_ratio_whole:0.65` | 1,000 | 478; 553 (1.2x) | 478; 484 | 6 | 6; 0 |
| Sepsis | `similarity:0.8` | 840 | 691; 778 (1.1x) | 691; 698 | 7 | 7; 0 |
| Sepsis | `evidence_ratio_whole:0.65` | 840 | 691; 716 (1.0x) | 691; 693 | 2 | 2; 0 |
| Bach | `similarity:0.8` | 48 | 48; 48 (1.0x) | 48; 48 | 0 | 0; 0 |
| Bach | `evidence_ratio_whole:0.65` | 48 | 48; 48 (1.0x) | 48; 48 | 0 | 0; 0 |
| UNIX | `similarity:0.8` | 1,000 | 787; 842 (1.1x) | 787; 789 | 2 | 2; 0 |
| UNIX | `evidence_ratio_whole:0.65` | 1,000 | 787; 819 (1.0x) | 787; 790 | 2 | 3; 0 |
| Credit | `similarity:0.8` | 1,000 | 975; 998 (1.0x) | 975; 976 | 1 | 1; 0 |
| Credit | `evidence_ratio_whole:0.65` | 1,000 | 975; 996 (1.0x) | 975; 978 | 3 | 3; 0 |
| Churn | `similarity:0.8` | 1,000 | 1,000; 1,000 (1.0x) | 1,000; 1,000 | 0 | 0; 0 |
| Churn | `evidence_ratio_whole:0.65` | 1,000 | 1,000; 1,000 (1.0x) | 1,000; 1,000 | 0 | 0; 0 |

The same sequences cut into chunks of 8 events, which repeat far more often:

| Data set | Gate | Learns | Matching passes: content name; proto's name and difference | Records at the end: content; difference | Sequences two records hold | Learns that stored a held sequence again: under another proto; whole |
|---|---|---|---|---|---|---|
| HDFS | `similarity:0.75` | 2,892 | 283; 1,857 (6.6x) | 283; 306 | 22 | 23; 0 |
| HDFS | `evidence_ratio_whole:0.5` | 2,892 | 283; 1,519 (5.4x) | 283; 314 | 27 | 24; 7 |
| WikiText-2 | `similarity:0.75` | 3,586 | 3,545; 3,568 (1.0x) | 3,545; 3,546 | 1 | 1; 0 |
| WikiText-2 | `evidence_ratio_whole:0.5` | 3,586 | 3,545; 3,568 (1.0x) | 3,545; 3,546 | 1 | 1; 0 |
| BPI 2012 | `similarity:0.75` | 3,002 | 531; 1,962 (3.7x) | 531; 563 | 31 | 32; 0 |
| BPI 2012 | `evidence_ratio_whole:0.5` | 3,002 | 531; 1,588 (3.0x) | 531; 565 | 33 | 33; 1 |
| Sepsis | `similarity:0.75` | 1,764 | 860; 1,621 (1.9x) | 860; 896 | 34 | 36; 0 |
| Sepsis | `evidence_ratio_whole:0.5` | 1,764 | 860; 1,425 (1.7x) | 860; 884 | 21 | 24; 0 |
| Bach | `similarity:0.75` | 320 | 317; 317 (1.0x) | 317; 317 | 0 | 0; 0 |
| Bach | `evidence_ratio_whole:0.5` | 320 | 317; 317 (1.0x) | 317; 317 | 0 | 0; 0 |
| UNIX | `similarity:0.75` | 3,251 | 2,786; 3,037 (1.1x) | 2,786; 2,820 | 30 | 34; 0 |
| UNIX | `evidence_ratio_whole:0.5` | 3,251 | 2,786; 2,910 (1.0x) | 2,786; 2,805 | 14 | 15; 4 |

- **A content name costs one pass for each distinct sequence.** A repeat is found by its name. Over the 9 data
  sets, 7,888 learns of whole sequences took 5,941 passes.
- **The other name costs a pass for every repeat of a variation.** The same learns took 7,101 passes under
  `similarity:0.8` (1.20 times) and 6,493 under `evidence_ratio_whole:0.65`. On chunks: 8,322 passes against
  12,362 (1.49 times) under `similarity:0.75`. By data set the factor is 1.0 to 3.2 on whole sequences and 1.0
  to 6.6 on chunks.
- **And it can store a sequence twice.** The name is the sequence's only as long as the gate sends it to the
  same proto. As the node grows, a later learn of the same events can be sent to another proto, or to none.
  That stored 59 whole sequences twice, at most 13 on one data set, and 214 chunks, at most 34.
- **A content name holds no sequence twice,** and both namings hold every sequence that was learned.

### 4.1 The gate's reach

A matching pass does not have to match every pattern. A gate value of one pattern does not depend on the other
candidates, so a pattern that cannot reach the threshold can be left out without changing what the gate
decides. Two counts say whether it can: how many symbols the pattern holds, and how many of them the sequence
holds too.

- For `similarity` the test is KATO's own recall bound, at the gate's threshold in place of the session's
  `recall_threshold`.
- For `evidence_ratio_whole`: with M matches, the value times the sequence's own bits is the bits of the
  matches, less the charge times (symbols of the sequence + symbols of the pattern - 2 M). M is at most the
  number of the pattern's symbols the sequence holds, and the bits of M matches are at most those of the
  sequence's M symbols with the most bits.

Both read counts a ClickHouse query can take, as the recall bound does. Every arm of this run was learned with
its gate asked within its reach only. A test learns streams both ways and compares the nodes.

Whole sequences:

| Data set | Gate | Matching passes | Protos in the node, on average over the passes | Rows KATO's recall bound returns for a prediction | Rows within the gate's reach |
|---|---|---|---|---|---|
| HDFS | `similarity:0.8` | 308 | 19 | 19 (100%) | 9.5 (49.3%) |
| HDFS | `evidence_ratio_whole:0.65` | 308 | 54 | 54 (100%) | 18.9 (35.0%) |
| msnbc | `similarity:0.8` | 654 | 222 | 99 (45%) | 5.2 (2.3%) |
| msnbc | `evidence_ratio_whole:0.65` | 654 | 306 | 132 (43%) | 3.3 (1.1%) |
| WikiText-2 | `similarity:0.8` | 1,000 | 498 | 422 (85%) | 0.0 (0.0%) |
| WikiText-2 | `evidence_ratio_whole:0.65` | 1,000 | 499 | 423 (85%) | 0.0 (0.0%) |
| BPI 2012 | `similarity:0.8` | 478 | 65 | 63 (97%) | 14.4 (22.1%) |
| BPI 2012 | `evidence_ratio_whole:0.65` | 478 | 135 | 133 (98%) | 21.5 (15.9%) |
| Sepsis | `similarity:0.8` | 691 | 118 | 118 (100%) | 45.8 (38.8%) |
| Sepsis | `evidence_ratio_whole:0.65` | 691 | 267 | 267 (100%) | 56.6 (21.2%) |
| Bach | `similarity:0.8` | 48 | 24 | 20 (83%) | 2.4 (10.0%) |
| Bach | `evidence_ratio_whole:0.65` | 48 | 24 | 20 (83%) | 1.5 (6.2%) |
| UNIX | `similarity:0.8` | 787 | 360 | 244 (68%) | 3.6 (1.0%) |
| UNIX | `evidence_ratio_whole:0.65` | 787 | 385 | 257 (67%) | 2.4 (0.6%) |
| Credit | `similarity:0.8` | 975 | 339 | 317 (93%) | 0.6 (0.2%) |
| Credit | `evidence_ratio_whole:0.65` | 975 | 390 | 363 (93%) | 0.4 (0.1%) |
| Churn | `similarity:0.8` | 1,000 | 467 | 464 (99%) | 0.1 (0.0%) |
| Churn | `evidence_ratio_whole:0.65` | 1,000 | 499 | 497 (99%) | 0.0 (0.0%) |

Chunks of 8 events:

| Data set | Gate | Matching passes | Protos in the node, on average over the passes | Rows KATO's recall bound returns for a prediction | Rows within the gate's reach |
|---|---|---|---|---|---|
| HDFS | `similarity:0.75` | 283 | 32 | 23 (72%) | 6.8 (21.1%) |
| HDFS | `evidence_ratio_whole:0.5` | 283 | 70 | 52 (75%) | 9.8 (14.1%) |
| WikiText-2 | `similarity:0.75` | 3,545 | 1,745 | 784 (45%) | 0.5 (0.0%) |
| WikiText-2 | `evidence_ratio_whole:0.5` | 3,545 | 1,759 | 791 (45%) | 0.6 (0.0%) |
| BPI 2012 | `similarity:0.75` | 531 | 71 | 34 (48%) | 4.4 (6.2%) |
| BPI 2012 | `evidence_ratio_whole:0.5` | 531 | 123 | 62 (50%) | 6.0 (4.8%) |
| Sepsis | `similarity:0.75` | 860 | 78 | 73 (93%) | 23.0 (29.3%) |
| Sepsis | `evidence_ratio_whole:0.5` | 860 | 277 | 270 (97%) | 80.1 (28.9%) |
| Bach | `similarity:0.75` | 317 | 127 | 82 (65%) | 6.3 (5.0%) |
| Bach | `evidence_ratio_whole:0.5` | 317 | 150 | 98 (65%) | 3.4 (2.3%) |
| UNIX | `similarity:0.75` | 2,786 | 806 | 662 (82%) | 21.5 (2.7%) |
| UNIX | `evidence_ratio_whole:0.5` | 2,786 | 1,223 | 1,031 (84%) | 40.2 (3.3%) |

- **The reach is a small part of the node.** Over all passes on whole sequences it is 2.7% of the protos, and
  1.5% on chunks. By data set and gate it is 0% to 49% on whole sequences.
- **The recall bound of a prediction is not a substitute.** At a `recall_threshold` of 0.1 it returns 85% of
  the protos over all passes, 43% to 100% by data set.
- **Reasoning.** A gate's threshold is far above a session's `recall_threshold`, so its bound is far tighter.
  It also does not depend on the session's `recall_threshold`, which a learn through a gate would otherwise
  inherit.

## 5. A prediction through the protos

Stored as a difference in its proto's record, a variation is no row of its own: a prediction reaches it
through its proto or not at all. Each **path** is one way to do that, and all of them answer the same queries
on the same node.

| Path | What is read and matched |
|---|---|
| `flat` | Every pattern is a row, read and matched: KATO today |
| `bound` | The protos are read. A variation is rebuilt and matched when its proto's longest common subsequence with the STM, plus the symbols its difference adds, could reach the recall threshold. No candidate is lost, which is checked on every query |
| `gated` | The protos are read and matched. The variations of every proto that is a candidate are rebuilt and matched |
| `top5`, `top1` | As `gated` for the five, or the one, highest-ranked protos only. Every other family is its proto, with the frequency of the whole family |
| `protos` | Only protos are matched, each with the frequency of its whole family |
| `protos+futures` | As `protos`, and each proto's share of the next event is divided among the next events of its family's members by their frequencies |

**Matched** is the patterns the matcher was given for a query: rows read, and variations rebuilt.

At a `recall_threshold` of 0.1, over the 9 data sets:

| Path | `similarity:0.8`: right | Answers that differ from `flat`'s; gained, lost (p) | Patterns matched; predictions in the ensemble, `flat` = 100% | `evidence_ratio_whole:0.65`: right | Answers that differ from `flat`'s; gained, lost (p) | Patterns matched; predictions in the ensemble, `flat` = 100% |
|---|---|---|---|---|---|---|
| `flat` | 1,002 of 1,600 | 0; 0, 0 (1.000) | 100%; 100% | 1,002 of 1,600 | 0; 0, 0 (1.000) | 100%; 100% |
| `bound` | 1,002 of 1,600 | 0; 0, 0 (1.000) | 103%; 100% | 1,002 of 1,600 | 0; 0, 0 (1.000) | 101%; 100% |
| `gated` | 1,003 of 1,600 | 1; 1, 0 (1.000) | 99%; 99% | 1,002 of 1,600 | 0; 0, 0 (1.000) | 100%; 100% |
| `top5` | 1,004 of 1,600 | 30; 11, 9 (0.824) | 71%; 69% | 1,001 of 1,600 | 7; 3, 4 (1.000) | 84%; 82% |
| `top1` | 1,000 of 1,600 | 44; 16, 18 (0.864) | 67%; 65% | 995 of 1,600 | 15; 4, 11 (0.118) | 83%; 81% |
| `protos` | 974 of 1,600 | 94; 26, 54 (0.002) | 66%; 63% | 993 of 1,600 | 27; 7, 16 (0.093) | 82%; 81% |
| `protos+futures` | 979 of 1,600 | 65; 14, 37 (0.002) | 66%; 63% | 997 of 1,600 | 15; 5, 10 (0.302) | 82%; 81% |

At 0.3:

| Path | `similarity:0.8`: right | Answers that differ from `flat`'s; gained, lost (p) | Patterns matched; predictions in the ensemble, `flat` = 100% | `evidence_ratio_whole:0.65`: right | Answers that differ from `flat`'s; gained, lost (p) | Patterns matched; predictions in the ensemble, `flat` = 100% |
|---|---|---|---|---|---|---|
| `flat` | 944 of 1,600 | 0; 0, 0 (1.000) | 100%; 100% | 944 of 1,600 | 0; 0, 0 (1.000) | 100%; 100% |
| `bound` | 944 of 1,600 | 0; 0, 0 (1.000) | 110%; 100% | 944 of 1,600 | 0; 0, 0 (1.000) | 103%; 100% |
| `gated` | 935 of 1,600 | 27; 4, 13 (0.049) | 91%; 94% | 939 of 1,600 | 12; 1, 6 (0.125) | 96%; 97% |
| `top5` | 933 of 1,600 | 64; 16, 27 (0.126) | 66%; 65% | 936 of 1,600 | 27; 3, 11 (0.057) | 81%; 80% |
| `top1` | 919 of 1,600 | 89; 19, 44 (0.002) | 60%; 59% | 936 of 1,600 | 43; 11, 19 (0.200) | 79%; 78% |
| `protos` | 889 of 1,600 | 159; 32, 87 (<0.001) | 57%; 55% | 935 of 1,600 | 55; 15, 24 (0.200) | 78%; 77% |
| `protos+futures` | 905 of 1,600 | 112; 19, 58 (<0.001) | 57%; 55% | 933 of 1,600 | 42; 9, 20 (0.061) | 78%; 77% |

By data set, at 0.1. A cell holds the queries answered right, the answers that differ from `flat`'s, and the
patterns matched as a share of `flat`'s:

| Data set | Families formed through | Protos + variations | `flat`: right; patterns matched for a query | `bound`: right; answers that differ; matched | `gated`: right; answers that differ; matched | `top5`: right; answers that differ; matched | `top1`: right; answers that differ; matched | `protos`: right; answers that differ; matched | `protos+futures`: right; answers that differ; matched |
|---|---|---|---|---|---|---|---|---|---|
| HDFS | `similarity:0.8` | 38 + 270 | 179; 294 | 179; 0; 101% | 179; 0; 100% | 179; 0; 53% | 179; 2; 27% | 163; 27; 11% | 172; 8; 11% |
| HDFS | `evidence_ratio_whole:0.65` | 111 + 197 | 179; 294 | 179; 0; 100% | 179; 0; 100% | 180; 1; 47% | 179; 0; 39% | 179; 2; 35% | 179; 0; 35% |
| msnbc | `similarity:0.8` | 422 + 232 | 126; 268 | 126; 0; 115% | 126; 0; 97% | 125; 5; 72% | 125; 5; 71% | 127; 6; 70% | 125; 4; 70% |
| msnbc | `evidence_ratio_whole:0.65` | 602 + 52 | 126; 268 | 126; 0; 102% | 126; 0; 100% | 125; 1; 96% | 125; 1; 95% | 125; 1; 95% | 125; 1; 95% |
| WikiText-2 | `similarity:0.8` | 993 + 7 | 18; 438 | 18; 0; 100% | 18; 0; 100% | 18; 0; 99% | 18; 0; 99% | 18; 0; 99% | 18; 0; 99% |
| WikiText-2 | `evidence_ratio_whole:0.65` | 997 + 3 | 18; 438 | 18; 0; 100% | 18; 0; 100% | 18; 0; 100% | 18; 0; 100% | 18; 0; 100% | 18; 0; 100% |
| BPI 2012 | `similarity:0.8` | 102 + 376 | 174; 375 | 174; 0; 107% | 174; 0; 97% | 173; 1; 33% | 173; 1; 23% | 173; 3; 20% | 168; 8; 20% |
| BPI 2012 | `evidence_ratio_whole:0.65` | 237 + 241 | 174; 375 | 174; 0; 101% | 174; 0; 97% | 175; 1; 52% | 174; 0; 49% | 174; 0; 48% | 174; 0; 48% |
| Sepsis | `similarity:0.8` | 207 + 484 | 110; 687 | 110; 0; 100% | 110; 0; 100% | 114; 20; 36% | 112; 22; 32% | 107; 32; 30% | 103; 24; 30% |
| Sepsis | `evidence_ratio_whole:0.65` | 499 + 192 | 110; 687 | 110; 0; 100% | 110; 0; 100% | 110; 2; 73% | 110; 2; 72% | 111; 9; 72% | 109; 3; 72% |
| Bach | `similarity:0.8` | 48 + 0 | 3; 31 | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% |
| Bach | `evidence_ratio_whole:0.65` | 48 + 0 | 3; 31 | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% | 3; 0; 100% |
| UNIX | `similarity:0.8` | 721 + 66 | 91; 533 | 91; 0; 100% | 92; 1; 100% | 92; 1; 93% | 92; 3; 93% | 91; 7; 93% | 92; 4; 93% |
| UNIX | `evidence_ratio_whole:0.65` | 767 + 20 | 91; 533 | 91; 0; 100% | 91; 0; 100% | 91; 0; 99% | 91; 0; 99% | 91; 0; 99% | 91; 0; 99% |
| Credit | `similarity:0.8` | 644 + 331 | 143; 862 | 143; 0; 106% | 143; 0; 100% | 141; 2; 69% | 140; 9; 68% | 134; 17; 67% | 141; 14; 67% |
| Credit | `evidence_ratio_whole:0.65` | 749 + 226 | 143; 862 | 143; 0; 104% | 143; 0; 100% | 141; 2; 79% | 137; 12; 78% | 134; 15; 78% | 140; 11; 78% |
| Churn | `similarity:0.8` | 905 + 95 | 158; 983 | 158; 0; 100% | 158; 0; 100% | 159; 1; 91% | 158; 2; 90% | 158; 2; 90% | 157; 3; 90% |
| Churn | `evidence_ratio_whole:0.65` | 999 + 1 | 158; 983 | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% |

At 0.3:

| Data set | Families formed through | Protos + variations | `flat`: right; patterns matched for a query | `bound`: right; answers that differ; matched | `gated`: right; answers that differ; matched | `top5`: right; answers that differ; matched | `top1`: right; answers that differ; matched | `protos`: right; answers that differ; matched | `protos+futures`: right; answers that differ; matched |
|---|---|---|---|---|---|---|---|---|---|
| HDFS | `similarity:0.8` | 38 + 270 | 179; 250 | 179; 0; 110% | 174; 10; 70% | 174; 10; 49% | 170; 12; 26% | 153; 38; 9% | 168; 15; 9% |
| HDFS | `evidence_ratio_whole:0.65` | 111 + 197 | 179; 250 | 179; 0; 103% | 177; 5; 80% | 177; 5; 47% | 176; 6; 38% | 175; 7; 34% | 175; 7; 34% |
| msnbc | `similarity:0.8` | 422 + 232 | 126; 167 | 126; 0; 106% | 125; 3; 88% | 125; 8; 72% | 122; 10; 69% | 126; 13; 68% | 122; 9; 68% |
| msnbc | `evidence_ratio_whole:0.65` | 602 + 52 | 126; 167 | 126; 0; 99% | 125; 1; 98% | 125; 2; 96% | 125; 2; 95% | 125; 2; 94% | 125; 2; 94% |
| WikiText-2 | `similarity:0.8` | 993 + 7 | 5; 38 | 5; 0; 100% | 5; 0; 99% | 5; 0; 99% | 5; 0; 99% | 5; 0; 99% | 5; 0; 99% |
| WikiText-2 | `evidence_ratio_whole:0.65` | 997 + 3 | 5; 38 | 5; 0; 100% | 5; 0; 100% | 5; 0; 100% | 5; 0; 100% | 5; 0; 100% | 5; 0; 100% |
| BPI 2012 | `similarity:0.8` | 102 + 376 | 155; 89 | 155; 0; 197% | 152; 9; 83% | 152; 9; 57% | 147; 12; 25% | 146; 16; 12% | 143; 18; 12% |
| BPI 2012 | `evidence_ratio_whole:0.65` | 237 + 241 | 155; 89 | 155; 0; 130% | 153; 6; 71% | 153; 6; 42% | 154; 8; 30% | 154; 8; 27% | 151; 8; 27% |
| Sepsis | `similarity:0.8` | 207 + 484 | 110; 625 | 110; 0; 102% | 110; 3; 86% | 111; 26; 33% | 109; 34; 28% | 100; 53; 25% | 103; 40; 25% |
| Sepsis | `evidence_ratio_whole:0.65` | 499 + 192 | 110; 625 | 110; 0; 100% | 110; 0; 96% | 109; 10; 71% | 113; 13; 70% | 116; 20; 70% | 112; 11; 70% |
| Bach | `similarity:0.8` | 48 + 0 | 0; 0 | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% |
| Bach | `evidence_ratio_whole:0.65` | 48 + 0 | 0; 0 | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% | 0; 0; 100% |
| UNIX | `similarity:0.8` | 721 + 66 | 68; 273 | 68; 0; 100% | 68; 2; 97% | 66; 8; 92% | 68; 10; 91% | 67; 20; 91% | 66; 13; 91% |
| UNIX | `evidence_ratio_whole:0.65` | 767 + 20 | 68; 273 | 68; 0; 100% | 68; 0; 100% | 68; 2; 99% | 68; 2; 99% | 68; 3; 99% | 67; 3; 99% |
| Credit | `similarity:0.8` | 644 + 331 | 143; 366 | 143; 0; 120% | 143; 0; 100% | 141; 2; 68% | 140; 9; 65% | 134; 17; 64% | 141; 14; 64% |
| Credit | `evidence_ratio_whole:0.65` | 749 + 226 | 143; 366 | 143; 0; 110% | 143; 0; 100% | 141; 2; 77% | 137; 12; 76% | 134; 15; 75% | 140; 11; 75% |
| Churn | `similarity:0.8` | 905 + 95 | 158; 568 | 158; 0; 104% | 158; 0; 100% | 159; 1; 90% | 158; 2; 90% | 158; 2; 90% | 157; 3; 90% |
| Churn | `evidence_ratio_whole:0.65` | 999 + 1 | 158; 568 | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% | 158; 0; 100% |

- **The search that loses no candidate saves nothing.** `bound` gives `flat`'s answers on every query, and
  matched 103% of what `flat` matched at 0.1 and 110% at 0.3. It reads every proto, where `flat` reads only
  the rows KATO's recall bound returns, and its bound on a variation is looser than a bound on the variation's
  own symbols.
- **Opening every candidate's family saves next to nothing at 0.1 and loses answers at 0.3.** At 0.1 `gated`
  matched 99% of `flat`'s patterns. At 0.3 it matched 91% and gained 4 answers against 13 lost (p = 0.049): a
  variation can pass the threshold when its proto does not.
- **The five best families at 0.1 are the one trade that cost no answers.** `top5` matched 71% of `flat`'s
  patterns with families formed through `similarity:0.8` (33% to 100% by data set), and 84% through
  `evidence_ratio_whole:0.65`. 30 of 1,600 answers differ from `flat`'s: 11 gained and 9 lost (p = 0.824). At
  0.3 it gained 16 and lost 27 (p = 0.126).
- **The best family alone, and the protos alone, lose answers.** At 0.3 `top1` gained 19 and lost 44 (p =
  0.002). `protos` gained 26 and lost 54 at 0.1 (p = 0.002), and 32 and 87 at 0.3.
- **Dividing a proto's share among its members' next events does not mend that.** `protos+futures` gained 14
  and lost 37 at 0.1 (p = 0.002). It matches what `protos` matches.
- **The saving has a ceiling.** A path can at most leave the variations unmatched. `protos` leaves all of
  them: at 0.1 it matched 66% of `flat`'s patterns over the 9 data sets, 11% to 100% by data set. On the HDFS
  logs, where most patterns are variations, that is about a tenth. On WikiText-2, the UNIX sessions and the
  churn table it is nine tenths or more.
- **These are counts.** What share of a prediction's time the matching takes in a running KATO was not
  measured.

## 6. What a pattern takes in ClickHouse and in Redis

The rows of a node were written to MergeTree tables of an in-process ClickHouse, version 26.12.1.1 (the `chdb`
package, 4.6.0), each table merged into one part, and the engine's system tables read for what each column
takes. `patterns_data` was made by the statements of `config/clickhouse/init.sql` themselves and filled with
the rows KATO's own writer prepares. The figures are bytes of column data. Marks and indexes are in the result
files.

Each table was written under three settings of its codecs:

| Setting | What it is |
|---|---|
| `LZ4` | No codec on a column, and no choice of codecs by the engine: its default for a part it writes below 100 MiB |
| `ZSTD(3)` | `CODEC(ZSTD(3))` on every column: the engine's default for a part of 100 MiB or more |
| `adaptive` | No codec on a column, and a merge chooses a codec for each block of a column: this engine's default for a merged part |

[ClickHouse's codec reference](https://clickhouse.com/docs/reference/statements/create/table/codec) describes
the default by a part's size, and [its guide to adaptive codec
selection](https://clickhouse.com/docs/guides/clickhouse/data-modelling/compression/adaptive-codec-selection)
the third setting. The two times of a row are stand-ins, one second apart in the order the node first stored
its patterns: a result holds no time of a run.

### 6.1 A pattern today

Under `LZ4`:

| Data set | Patterns | Bytes uncompressed | Bytes stored | For one pattern | Events: share | Token set: share | MinHash and LSH: share | Names: share | Times: share | Other: share |
|---|---|---|---|---|---|---|---|---|---|---|
| HDFS | 308 | 368,590 | 44,461 | 144 | 35% | 13% | 17% | 27% | 6% | 2% |
| msnbc | 654 | 580,017 | 179,292 | 274 | 4% | 3% | 74% | 14% | 3% | 2% |
| WikiText-2 | 1,000 | 1,509,072 | 865,863 | 866 | 18% | 16% | 60% | 4% | 1% | 1% |
| BPI 2012 | 478 | 1,409,981 | 102,990 | 215 | 43% | 17% | 15% | 18% | 4% | 3% |
| Sepsis | 691 | 921,605 | 104,713 | 152 | 38% | 9% | 19% | 25% | 5% | 3% |
| Bach | 48 | 88,210 | 32,382 | 675 | 22% | 9% | 59% | 6% | 1% | 2% |
| UNIX | 787 | 1,072,818 | 484,975 | 616 | 13% | 7% | 71% | 6% | 1% | 2% |
| Credit | 975 | 1,585,594 | 465,696 | 478 | 12% | 12% | 65% | 8% | 2% | 1% |
| Churn | 1,000 | 1,571,342 | 532,826 | 533 | 11% | 11% | 68% | 7% | 2% | 1% |

Under `ZSTD(3)`:

| Data set | Patterns | Bytes uncompressed | Bytes stored | For one pattern | Events: share | Token set: share | MinHash and LSH: share | Names: share | Times: share | Other: share |
|---|---|---|---|---|---|---|---|---|---|---|
| HDFS | 308 | 368,590 | 19,110 | 62 | 21% | 7% | 27% | 34% | 8% | 4% |
| msnbc | 654 | 580,017 | 89,253 | 136 | 4% | 2% | 73% | 15% | 3% | 2% |
| WikiText-2 | 1,000 | 1,509,072 | 590,309 | 590 | 11% | 10% | 75% | 3% | 1% | 1% |
| BPI 2012 | 478 | 1,409,981 | 56,801 | 119 | 43% | 15% | 18% | 17% | 4% | 3% |
| Sepsis | 691 | 921,605 | 50,850 | 74 | 29% | 10% | 23% | 28% | 6% | 3% |
| Bach | 48 | 88,210 | 22,834 | 476 | 13% | 6% | 72% | 5% | 1% | 3% |
| UNIX | 787 | 1,072,818 | 301,151 | 383 | 9% | 4% | 79% | 5% | 1% | 1% |
| Credit | 975 | 1,585,594 | 250,027 | 256 | 8% | 8% | 74% | 8% | 2% | 0% |
| Churn | 1,000 | 1,571,342 | 313,096 | 313 | 7% | 7% | 77% | 6% | 1% | 0% |

| Data set | One pattern: `LZ4` | `ZSTD(3)` | `adaptive` | Its name: `LZ4` | `ZSTD(3)` | `adaptive` |
|---|---|---|---|---|---|---|
| HDFS | 144 | 62 | 94 | 39.1 | 21.2 | 39.1 |
| msnbc | 274 | 136 | 265 | 38.3 | 20.2 | 38.3 |
| WikiText-2 | 866 | 590 | 754 | 37.9 | 20.2 | 37.8 |
| BPI 2012 | 215 | 119 | 175 | 39.0 | 20.2 | 39.0 |
| Sepsis | 152 | 74 | 123 | 38.2 | 20.3 | 38.1 |
| Bach | 675 | 476 | 601 | 41.5 | 22.6 | 41.4 |
| UNIX | 616 | 383 | 557 | 38.1 | 20.3 | 38.1 |
| Credit | 478 | 256 | 462 | 37.9 | 20.1 | 37.8 |
| Churn | 533 | 313 | 524 | 37.9 | 20.1 | 37.8 |

- **A pattern takes 144 to 866 bytes under `LZ4`** and 62 to 590 under `ZSTD(3)`.
- **The MinHash signature and the LSH bands are 15% to 74% of it under `LZ4`** and 18% to 79% under `ZSTD(3)`:
  half or more on 6 of the 9 data sets. Hash values compress only where they repeat. In `kato/` only the
  `minhash` stage of the filter pipeline reads the two columns (`kato/filters/minhash_filter.py`), and a
  session's `filter_pipeline` is empty unless it is set.
- **Under `LZ4`, where they are not the largest part, the events are:** on the HDFS logs, the loan
  applications and the sepsis pathways.
- **A name is 38 to 41 bytes under `LZ4`** and 20 to 23 under `ZSTD(3)`: 4% to 27% of a pattern, and 3% to
  34%. It is 40 hexadecimal digits, which `LZ4` cannot shorten and an entropy coder halves.
- **The codec alone:** under `ZSTD(3)` a node is 43% to 71% of its bytes under `LZ4`, and under `adaptive` 65%
  to 98%.

### 6.2 A variation

A node keeps every sequence, as a proto or as a variation of one (the `variation` arms). Four ways to lay it
out:

| Layout | The protos | The variations |
|---|---|---|
| `today` | Rows of `patterns_data` | Rows of `patterns_data` |
| `whole` | Rows of `patterns_data` | Rows of a second table: the proto's name, the variation's own name, its events, its length and when it was stored. Ordered by proto and then name, so a family's members lie together |
| `whole_with_token_set` | As `whole` | As `whole`, with the token set and its count, which a bound on the variations themselves would read |
| `differences` | As `whole` | As `whole`, with the difference from the proto, as JSON, in place of the events |

| Data set | Families formed through | Protos + variations | `LZ4`: `today`, bytes | `whole` / `whole_with_token_set` / `differences`, as shares of `today` | One variation: as a pattern today / whole / its token set / as a difference | `ZSTD(3)`: `today`, bytes | `whole` / `whole_with_token_set` / `differences`, as shares of `today` | One variation: as a pattern today / whole / its token set / as a difference |
|---|---|---|---|---|---|---|---|---|
| HDFS | `similarity:0.8` | 38 + 270 | 44,461 | 85% / 97% / 65% | 127 / 102 / 19 / 70 | 19,110 | 92% / 99% / 88% | 46 / 41 / 5 / 38 |
| HDFS | `evidence_ratio_whole:0.65` | 111 + 197 | 44,461 | 94% / 103% / 78% | 123 / 109 / 20 / 73 | 19,110 | 103% / 108% / 97% | 43 / 45 / 5 / 40 |
| msnbc | `similarity:0.8` | 422 + 232 | 179,292 | 87% / 88% / 87% | 178 / 75 / 8 / 76 | 89,253 | 95% / 96% / 95% | 60 / 40 / 4 / 41 |
| msnbc | `evidence_ratio_whole:0.65` | 602 + 52 | 179,292 | 98% / 98% / 98% |  | 89,253 | 101% / 101% / 101% |  |
| WikiText-2 | `similarity:0.8` | 993 + 7 | 865,863 | 100% / 100% / 100% |  | 590,309 | 100% / 100% / 100% |  |
| WikiText-2 | `evidence_ratio_whole:0.65` | 997 + 3 | 865,863 | 100% / 100% / 100% |  | 590,309 | 100% / 100% / 100% |  |
| BPI 2012 | `similarity:0.8` | 102 + 376 | 102,990 | 81% / 90% / 65% | 183 / 131 / 24 / 87 | 56,801 | 83% / 93% / 69% | 97 / 70 / 16 / 51 |
| BPI 2012 | `evidence_ratio_whole:0.65` | 237 + 241 | 102,990 | 92% / 99% / 82% | 165 / 131 / 28 / 89 | 56,801 | 93% / 101% / 84% | 86 / 71 / 17 / 49 |
| Sepsis | `similarity:0.8` | 207 + 484 | 104,713 | 90% / 96% / 78% | 123 / 101 / 15 / 76 | 50,850 | 90% / 98% / 84% | 57 / 46 / 8 / 40 |
| Sepsis | `evidence_ratio_whole:0.65` | 499 + 192 | 104,713 | 100% / 102% / 94% | 114 / 112 / 15 / 82 | 50,850 | 101% / 104% / 97% | 53 / 55 / 9 / 45 |
| Bach | `similarity:0.8` | 48 + 0 | 32,382 | 100% / 100% / 100% |  | 22,834 | 100% / 100% / 100% |  |
| Bach | `evidence_ratio_whole:0.65` | 48 + 0 | 32,382 | 100% / 100% / 100% |  | 22,834 | 100% / 100% / 100% |  |
| UNIX | `similarity:0.8` | 721 + 66 | 484,975 | 97% / 97% / 96% |  | 301,151 | 98% / 99% / 98% |  |
| UNIX | `evidence_ratio_whole:0.65` | 767 + 20 | 484,975 | 99% / 99% / 99% |  | 301,151 | 100% / 100% / 100% |  |
| Credit | `similarity:0.8` | 644 + 331 | 465,696 | 80% / 82% / 79% | 379 / 92 / 35 / 79 | 250,027 | 82% / 84% / 81% | 183 / 48 / 16 / 43 |
| Credit | `evidence_ratio_whole:0.65` | 749 + 226 | 465,696 | 87% / 89% / 86% | 363 / 99 / 38 / 79 | 250,027 | 91% / 92% / 90% | 149 / 50 / 16 / 44 |
| Churn | `similarity:0.8` | 905 + 95 | 532,826 | 94% / 95% / 93% |  | 313,096 | 94% / 95% / 94% |  |
| Churn | `evidence_ratio_whole:0.65` | 999 + 1 | 532,826 | 100% / 100% / 100% |  | 313,096 | 100% / 100% / 100% |  |

A share is of `today` under the same codec. The bytes of one variation are a mean, given for the 9 family sets
of 150 variations or more: below that, the fixed bytes of a table's streams decide it. As a pattern today, it
is what the variations add to `patterns_data`: the table of every pattern, less the table of the protos alone.

- **Under `LZ4` a node with its variations in a second table is 80% to 100% of `today`,** and with differences
  65% to 100%. Under `ZSTD(3)`: 82% to 103%, and 69% to 101%. The largest savings are where most patterns are
  variations and the events are most of a pattern.
- **One variation** takes 114 to 379 bytes as a pattern today under `LZ4`, 75 to 131 in a table of its own,
  and 70 to 89 as a difference. Under `ZSTD(3)`: 43 to 183, 40 to 71, and 38 to 51.
- **The difference saves up to 45 bytes of a variation under `LZ4` and up to 22 under `ZSTD(3)`.** On the
  click streams it saves nothing. The members of a family lie together in the second table, and a codec finds
  what they share without being told.
- **On the three data sets whose events take more bytes than their hashes,** a variation under `LZ4` is 127,
  102 and 70 bytes on the HDFS logs (as a pattern today, whole, as a difference), 183, 131 and 87 on the loan
  applications, and 123, 101 and 76 on the sepsis pathways. Under `ZSTD(3)`: 46, 41 and 38; 97, 70 and 51; 57,
  46 and 40.
- **A second table is not always smaller under `ZSTD(3)`.** Where a near copy holds its proto's symbols, its
  hash columns repeat the proto's and compress to little in `patterns_data`: on the HDFS logs a proto's take
  92 bytes and a variation's add 6 (117 and 11 under `LZ4`). **Reasoning:** leaving them out then saves less
  than the proto's name and the second table's other columns cost.
- **Its own name is 20 to 21 of a variation's bytes under `ZSTD(3)`,** and 39 to 40 under `LZ4`, however the
  rest is stored.
- **The token set would add 8 to 38 bytes to a variation under `LZ4`,** and 4 to 17 under `ZSTD(3)`.

### 6.3 Redis

A learn writes to Redis, for a pattern: its frequency key, and one member of a `symbol_to_patterns` set for
each distinct symbol the pattern holds (`redis_writer._queue_symbol_stats`). The member is the pattern's name.

| Data set | Families formed through | Members of the `symbol_to_patterns` sets | Of them, a variation's name (share) | Bytes of the names in the sets, 40 each | The node's column data in ClickHouse: `LZ4` | `ZSTD(3)` |
|---|---|---|---|---|---|---|
| HDFS | `similarity:0.8` | 2,569 | 2,269 (88%) | 102,760 | 44,461 | 19,110 |
| HDFS | `evidence_ratio_whole:0.65` | 2,569 | 1,658 (65%) | 102,760 | 44,461 | 19,110 |
| msnbc | `similarity:0.8` | 1,725 | 446 (26%) | 69,000 | 179,292 | 89,253 |
| msnbc | `evidence_ratio_whole:0.65` | 1,725 | 78 (5%) | 69,000 | 179,292 | 89,253 |
| WikiText-2 | `similarity:0.8` | 21,891 | 51 (0%) | 875,640 | 865,863 | 590,309 |
| WikiText-2 | `evidence_ratio_whole:0.65` | 21,891 | 21 (0%) | 875,640 | 865,863 | 590,309 |
| BPI 2012 | `similarity:0.8` | 8,926 | 6,797 (76%) | 357,040 | 102,990 | 56,801 |
| BPI 2012 | `evidence_ratio_whole:0.65` | 8,926 | 4,061 (45%) | 357,040 | 102,990 | 56,801 |
| Sepsis | `similarity:0.8` | 6,716 | 4,694 (70%) | 268,640 | 104,713 | 50,850 |
| Sepsis | `evidence_ratio_whole:0.65` | 6,716 | 1,869 (28%) | 268,640 | 104,713 | 50,850 |
| Bach | `similarity:0.8` | 677 | 0 (0%) | 27,080 | 32,382 | 22,834 |
| Bach | `evidence_ratio_whole:0.65` | 677 | 0 (0%) | 27,080 | 32,382 | 22,834 |
| UNIX | `similarity:0.8` | 6,662 | 234 (4%) | 266,480 | 484,975 | 301,151 |
| UNIX | `evidence_ratio_whole:0.65` | 6,662 | 59 (1%) | 266,480 | 484,975 | 301,151 |
| Credit | `similarity:0.8` | 23,400 | 7,944 (34%) | 936,000 | 465,696 | 250,027 |
| Credit | `evidence_ratio_whole:0.65` | 23,400 | 5,424 (23%) | 936,000 | 465,696 | 250,027 |
| Churn | `similarity:0.8` | 20,000 | 1,900 (10%) | 800,000 | 532,826 | 313,096 |
| Churn | `evidence_ratio_whole:0.65` | 20,000 | 20 (0%) | 800,000 | 532,826 | 313,096 |

- **The names in those sets, at 40 bytes each, are 0.4 to 3.5 times the node's column data in ClickHouse under
  `LZ4`.** Redis holds them in memory, and its own bytes for a set and a member come on top. They were not
  measured: no Redis was asked.
- **0% to 88% of the members are names of variations.** A node that keeps a variation as a pattern of its own
  writes them all. In `kato/` the sets are read by the purge of a retired pattern and by its search for
  symbols no pattern holds any more (`kato/storage/redis_writer.py`). No prediction reads them.

## 7. What this leaves open

- **Scale.** Every node here learned at most 1,000 sequences. How a gate's reach, a path's saving and a
  column's share change in a node of millions of patterns was not measured. A table of a thousand rows has
  fixed bytes for each stream that a large part does not notice, and a codec finds more to share in a large
  part.
- **The engine.** The bytes are those of ClickHouse 26.12.1.1 in process, which keeps a string's length in a
  stream of its own (`string_serialization_version = with_size_stream`). A deployed server of another version
  can store the same rows otherwise. `layout.py` names the system tables and columns the figures were read
  from, so that they can be read on a server.
- **Times.** Every result is a count. What a gate pass adds to a learn, and what a path saves a prediction, in
  milliseconds on a running KATO, was not measured.
- **Redis.** Its memory for a pattern was counted in members, not measured in bytes.
- **Other guards.** Both guards protect the last event. A guard that looks at the rest of a sequence was not
  tried.
- **How many families to open.** Five and one were tried. The number is a parameter.
- **How families form.** A family's proto is the first of its members the node learned, as in the real suite.
  What the paths of section 5 give with another proto was not measured.
- **Vectors, emotives and metadata.** The data has none.
- **Sliding windows.** A session that learns each window of a sliding STM stores near copies by construction.
  No arm learned that way.
