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
in-process ClickHouse and read back what the engine stored. Every experiment learned at most
{{design.learn_cap}} sequences of each data set. [The harness](../../../variation_learning/README.md) says
how. Section 7 lists what that leaves open. The design these results were measured for is
[ADR-003](../../../../docs/architecture-decisions/ADR-003-gated-learning-and-variations.md).

A figure is in a table below unless the text says where else it comes from. **Reasoning** marks an argument
that was not measured. A point is one query in a hundred. p is an exact two-sided sign test on the queries
that two nodes answer differently. This file is built from the result files beside it:
`python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/design`.

## In short

1. **Neither guard brought back the answers a gate lost.** On the credit table, where not storing costs
   most, `all` answers {{guard.credit.all.right}} of {{guard.credit.queries}} queries right and
   `count:similarity:0.8` answers {{guard.credit.count:similarity:0.8.right}}. With the last event protected
   it answers {{guard.credit.count+end:similarity:0.8.right}}, with a wrong prediction storing the sequence
   {{guard.credit.count+wrong:similarity:0.8.right}}, and with both {{guard.credit.count+end+wrong:similarity:0.8.right}}.
   No guard differs from its gate alone beyond chance, on the two tables or on all {{design.sources}} data
   sets (2).
2. **A stricter threshold does as much as a guard.** `evidence_ratio_whole:0.5` with the `wrong` guard keeps
   {{guard.stricter.0.kept}} of `all`'s patterns. `evidence_ratio_whole:0.65` with no guard keeps
   {{guard.stricter.1.kept}}, and against it the guarded gate gained {{guard.stricter.gained}} answers and
   lost {{guard.stricter.lost}} ({{guard.stricter.pt}}). The guard also costs a second prediction for each
   learn its gate would fire on (2).
3. **Learning that goes on wins back part of what a gate loses, and not all of it.** Over
   {{online.queries}} held-out sequences, each asked and then learned: under `similarity:0.8`, storing a
   sequence whenever its query was answered wrongly gained {{online.similarity:0.8.miss.count.gained}}
   answers and lost {{online.similarity:0.8.miss.count.lost}} against the gate alone
   ({{online.similarity:0.8.miss.count.pt}}), and is still behind `all`
   ({{online.similarity:0.8.miss.all.gained}} gained, {{online.similarity:0.8.miss.all.lost}} lost,
   {{online.similarity:0.8.miss.all.pt}}). Under `evidence_ratio_whole:0.5` it changed nothing beyond chance,
   and there the gate alone is within chance of `all` (3).
4. **A content name costs one matching pass for each new sequence, and nothing for a repeat.** A name made of
   the proto's name and the difference is known only after matching. It took {{naming.sequences.ratio.min}}
   to {{naming.sequences.ratio.max}} times the matching passes on whole sequences and
   {{naming.chunks.ratio.min}} to {{naming.chunks.ratio.max}} times on chunks of {{naming.chunk}} events, and
   stored {{naming.sequences.twice}} and {{naming.chunks.twice}} sequences twice (4).
5. **A gate pass does not have to read the node.** Only a pattern that could reach the threshold has to be
   matched, and two counts a ClickHouse query can take say which. That is {{naming.sequences.reach}} of the
   protos over all passes on whole sequences, {{naming.sequences.reach.min}} to
   {{naming.sequences.reach.max}} by data set, where KATO's recall bound for a prediction returns
   {{naming.sequences.recall}} (4.1).
6. **Through the protos, the exact search saves nothing, and the approximate ones trade answers for work.**
   At a `recall_threshold` of 0.1, with families formed through `similarity:0.8`: the search that loses no
   candidate matched {{search.0.1.similarity:0.8.bound.matched}} of the patterns KATO matches today. Opening
   the families of the five best protos matched {{search.0.1.similarity:0.8.top5.matched}} with answers
   within chance ({{search.0.1.similarity:0.8.top5.gained}} gained, {{search.0.1.similarity:0.8.top5.lost}}
   lost of {{search.queries}}). The protos alone matched {{search.0.1.similarity:0.8.protos.matched}} and
   lost answers ({{search.0.1.similarity:0.8.protos.gained}} gained,
   {{search.0.1.similarity:0.8.protos.lost}} lost, {{search.0.1.similarity:0.8.protos.pt}}). No path can
   save more than the variations it leaves unmatched (5).
7. **In ClickHouse, the MinHash signature and the LSH bands are most of a pattern on
   {{layout.lz4.hashes.most}} of the {{design.sources}} data sets:** {{layout.lz4.hashes.min}} to
   {{layout.lz4.hashes.max}} of its bytes under LZ4. Only the `minhash` stage of the filter pipeline reads
   them, and a session's pipeline is empty unless it is set (6.1).
8. **Where a variation is stored matters less than the codec.** Variations in a table of their own, without
   those columns, leave a node at {{layout.lz4.whole.min}} to {{layout.lz4.whole.max}} of its bytes under
   LZ4, and as differences at {{layout.lz4.differences.min}} to {{layout.lz4.differences.max}}. ZSTD(3) on
   the table as it is leaves it at {{layout.zstd.of_lz4.min}} to {{layout.zstd.of_lz4.max}} (6.2).
9. **A pattern's name is {{layout.lz4.name.min}} to {{layout.lz4.name.max}} bytes under LZ4 and
   {{layout.zstd.name.min}} to {{layout.zstd.name.max}} under ZSTD(3),** whatever else is stored. Under
   ZSTD(3) a variation kept as a difference takes {{layout.zstd.variation.difference.min}} to
   {{layout.zstd.variation.difference.max}} bytes, its own name included (6.2).
10. **In Redis, a pattern's name is stored once for each distinct symbol it holds.** The names in the
    `symbol_to_patterns` sets alone are {{layout.redis.ratio.min}} to {{layout.redis.ratio.max}} times the
    bytes of the node's column data in ClickHouse, and up to {{layout.redis.variations.max}} of them are
    names of variations (6.3).

## 1. The data and the arms

{{table:design_data}}

- The data sets, the learned and the held-out sequences, the queries and what makes an answer right are those
  of [the real suite](../real/notes.md), section 1. At most {{design.learn_cap}} sequences are learned and at
  most {{design.queries}} queries asked. Nothing is drawn at random.
- `all` stores every sequence, as KATO does. A `count` arm does not store a sequence its gate fires on, and
  learns the chosen pattern once more. A `variation` arm keeps every sequence under its own name, attached to
  the pattern its gate chose, its **proto**.
- A gate is a value and a threshold: `similarity:0.8` fires when the best stored pattern's `similarity` with
  the sequence is 0.8 or more. `evidence_ratio_whole` is the pilot's: the bits of evidence the pattern has
  for the sequence, less a charge for every symbol either of them holds alone, over the bits the sequence
  would have for itself.
- The arms the two suites share leave the same nodes and give the same answers in both. The notes are not
  built unless they do.
- The Bach chorales are {{guard.bach.queries}} queries. They are in the tables for completeness and decide
  nothing.

## 2. Guards on a gate that does not store

A guard names sequences the gate may not leave out. Both protect one event, the last:

| Guard | What it does | What it costs |
|---|---|---|
| `end` | Only a stored pattern that ends in the sequence's last event can take the sequence. A near copy that ends otherwise is stored | Nothing: it is read from the candidates the gate already has |
| `wrong` | Before the gate may fire, the node is asked with the sequence's events up to the last. When its top answer is not that last event, the sequence is stored | One more prediction for each learn the gate would fire on |

A row of a table is learned as its fields and then its outcome, so on the two tables the last event is what
a query asks for. A query on a sequence asks for the event after five events anywhere in it.

{{table:guard_pooled}}

A cell holds the patterns kept as a share of `all`'s, then the queries only the arm and only `all` answered
right, then p.

By data set, with the gate `similarity:0.8`:

{{table:guard:similarity:0.8}}

With `evidence_ratio_whole:0.5`:

{{table:guard:evidence_ratio_whole:0.5}}

With `evidence_ratio_whole:0.65`:

{{table:guard:evidence_ratio_whole:0.65}}

A cell holds the patterns kept as a share of `all`'s, then the change in the share right in points, then p.

- **On the credit table no guarded arm answers as many queries right as `all`.** Under `similarity:0.8` the
  gate alone gained {{guard.credit.count:similarity:0.8.gained}} answers and lost
  {{guard.credit.count:similarity:0.8.lost}} ({{guard.credit.count:similarity:0.8.pt}}). With `end` it gained
  {{guard.credit.count+end:similarity:0.8.gained}} and lost {{guard.credit.count+end:similarity:0.8.lost}},
  and with `wrong` it gained {{guard.credit.count+wrong:similarity:0.8.gained}} and lost
  {{guard.credit.count+wrong:similarity:0.8.lost}} ({{guard.credit.count+wrong:similarity:0.8.pt}}). Under
  `evidence_ratio_whole:0.65` the gate alone gained {{guard.credit.count:evidence_ratio_whole:0.65.gained}}
  and lost {{guard.credit.count:evidence_ratio_whole:0.65.lost}}
  ({{guard.credit.count:evidence_ratio_whole:0.65.pt}}), with `end` it gained
  {{guard.credit.count+end:evidence_ratio_whole:0.65.gained}} and lost
  {{guard.credit.count+end:evidence_ratio_whole:0.65.lost}}
  ({{guard.credit.count+end:evidence_ratio_whole:0.65.pt}}), and with `wrong` it gained
  {{guard.credit.count+wrong:evidence_ratio_whole:0.65.gained}} and lost
  {{guard.credit.count+wrong:evidence_ratio_whole:0.65.lost}}
  ({{guard.credit.count+wrong:evidence_ratio_whole:0.65.pt}}).
- **No guard differs from its gate alone beyond chance.** Not on the two tables, where both guards protect
  the very event a query asks for, and not over all {{design.sources}} data sets. The last column but one of
  the first table holds the comparison on the tables.
- **A guard stores more.** `wrong` stored {{guard.stored.count+wrong:similarity:0.8}} sequences that
  `similarity:0.8` alone would have left out, of {{guard.fires.count:similarity:0.8}} it fired on, and the
  node keeps {{guard.all.count+wrong:similarity:0.8.kept}} of `all`'s patterns where the gate alone keeps
  {{guard.all.count:similarity:0.8.kept}}. `end` stored {{guard.stored.count+end:similarity:0.8}}.
- **A stricter threshold does as much.** `evidence_ratio_whole:0.5` with `wrong` keeps
  {{guard.stricter.0.kept}} of `all`'s patterns, and `evidence_ratio_whole:0.65` without a guard keeps
  {{guard.stricter.1.kept}}. Query by query, the guarded gate gained {{guard.stricter.gained}} answers
  against the stricter one and lost {{guard.stricter.lost}} ({{guard.stricter.pt}}).
- **Reasoning.** With `end`, a counter is raised only for a pattern that ends in the same outcome, and that
  did not help. So what `count` loses on the credit table is not the outcomes of the rows it leaves out. It
  is their fields: a held-out row is matched against fewer stored rows, so the patterns that vote on its
  outcome are fewer and less like it. A guard on the last event does not see that.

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

{{table:online}}

{{table:online_pooled}}

- **The stream is worth learning.** `all` gained {{online.all.frozen.gained}} answers and lost
  {{online.all.frozen.lost}} against the node that stopped learning ({{online.all.frozen.pt}}), over
  {{online.queries}} queries.
- **Storing on a wrong answer helps the gate that loses most.** Under `similarity:0.8` the gate alone gained
  {{online.similarity:0.8.count.all.gained}} answers against `all` and lost
  {{online.similarity:0.8.count.all.lost}} ({{online.similarity:0.8.count.all.pt}}). With `/miss` it gained
  {{online.similarity:0.8.miss.count.gained}} and lost {{online.similarity:0.8.miss.count.lost}} against the
  gate alone ({{online.similarity:0.8.miss.count.pt}}).
- **It does not close the gap.** Against `all`, `count:similarity:0.8/miss` gained
  {{online.similarity:0.8.miss.all.gained}} and lost {{online.similarity:0.8.miss.all.lost}}
  ({{online.similarity:0.8.miss.all.pt}}).
- **Under `evidence_ratio_whole:0.5` there was little to win back.** The gate alone gained
  {{online.evidence_ratio_whole:0.5.count.all.gained}} and lost
  {{online.evidence_ratio_whole:0.5.count.all.lost}} against `all`
  ({{online.evidence_ratio_whole:0.5.count.all.pt}}), and `/miss` gained
  {{online.evidence_ratio_whole:0.5.miss.count.gained}} and lost
  {{online.evidence_ratio_whole:0.5.miss.count.lost}} against the gate alone
  ({{online.evidence_ratio_whole:0.5.miss.count.pt}}).
- **It stores more, and less than `all`.** At the end of the stream the nodes hold
  {{online.similarity:0.8.count.patterns}} of `all`'s patterns under `similarity:0.8` and
  {{online.similarity:0.8.miss.patterns}} with `/miss`, which stored
  {{online.similarity:0.8.stored_on_a_miss}} sequences on a wrong answer. Under `evidence_ratio_whole:0.5`
  they hold {{online.evidence_ratio_whole:0.5.count.patterns}} and
  {{online.evidence_ratio_whole:0.5.miss.patterns}}.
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

{{table:naming:sequences}}

The same sequences cut into chunks of {{naming.chunk}} events, which repeat far more often:

{{table:naming:chunks}}

- **A content name costs one pass for each distinct sequence.** A repeat is found by its name. Over the
  {{design.sources}} data sets, {{naming.sequences.similarity:0.8.learns}} learns of whole sequences took
  {{naming.sequences.similarity:0.8.content}} passes.
- **The other name costs a pass for every repeat of a variation.** The same learns took
  {{naming.sequences.similarity:0.8.difference}} passes under `similarity:0.8`
  ({{naming.sequences.similarity:0.8.ratio}} times) and
  {{naming.sequences.evidence_ratio_whole:0.65.difference}} under `evidence_ratio_whole:0.65`. On chunks:
  {{naming.chunks.similarity:0.75.content}} passes against {{naming.chunks.similarity:0.75.difference}}
  ({{naming.chunks.similarity:0.75.ratio}} times) under `similarity:0.75`. By data set the factor is
  {{naming.sequences.ratio.min}} to {{naming.sequences.ratio.max}} on whole sequences and
  {{naming.chunks.ratio.min}} to {{naming.chunks.ratio.max}} on chunks.
- **And it can store a sequence twice.** The name is the sequence's only as long as the gate sends it to the
  same proto. As the node grows, a later learn of the same events can be sent to another proto, or to none.
  That stored {{naming.sequences.twice}} whole sequences twice, at most {{naming.sequences.twice.most}} on
  one data set, and {{naming.chunks.twice}} chunks, at most {{naming.chunks.twice.most}}.
- **A content name holds no sequence twice,** and both namings hold every sequence that was learned.

### 4.1 The gate's reach

A matching pass does not have to match every pattern. A gate value of one pattern does not depend on the
other candidates, so a pattern that cannot reach the threshold can be left out without changing what the gate
decides. Two counts say whether it can: how many symbols the pattern holds, and how many of them the sequence
holds too.

- For `similarity` the test is KATO's own recall bound, at the gate's threshold in place of the session's
  `recall_threshold`.
- For `evidence_ratio_whole`: with M matches, the value times the sequence's own bits is the bits of the
  matches, less the charge times (symbols of the sequence + symbols of the pattern - 2 M). M is at most the
  number of the pattern's symbols the sequence holds, and the bits of M matches are at most those of the
  sequence's M symbols with the most bits.

Both read counts a ClickHouse query can take, as the recall bound does. Every arm of this run was learned
with its gate asked within its reach only. A test learns streams both ways and compares the nodes.

Whole sequences:

{{table:reach:sequences}}

Chunks of {{naming.chunk}} events:

{{table:reach:chunks}}

- **The reach is a small part of the node.** Over all passes on whole sequences it is
  {{naming.sequences.reach}} of the protos, and {{naming.chunks.reach}} on chunks. By data set and gate it is
  {{naming.sequences.reach.min}} to {{naming.sequences.reach.max}} on whole sequences.
- **The recall bound of a prediction is not a substitute.** At a `recall_threshold` of {{design.recall}} it
  returns {{naming.sequences.recall}} of the protos over all passes, {{naming.sequences.recall.min}} to
  {{naming.sequences.recall.max}} by data set.
- **Reasoning.** A gate's threshold is far above a session's `recall_threshold`, so its bound is far
  tighter. It also does not depend on the session's `recall_threshold`, which a learn through a gate would
  otherwise inherit.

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

At a `recall_threshold` of 0.1, over the {{design.sources}} data sets:

{{table:search_pooled:0.1}}

At 0.3:

{{table:search_pooled:0.3}}

By data set, at 0.1. A cell holds the queries answered right, the answers that differ from `flat`'s, and the
patterns matched as a share of `flat`'s:

{{table:search:0.1}}

At 0.3:

{{table:search:0.3}}

- **The search that loses no candidate saves nothing.** `bound` gives `flat`'s answers on every query, and
  matched {{search.0.1.similarity:0.8.bound.matched}} of what `flat` matched at 0.1 and
  {{search.0.3.similarity:0.8.bound.matched}} at 0.3. It reads every proto, where `flat` reads only the rows
  KATO's recall bound returns, and its bound on a variation is looser than a bound on the variation's own
  symbols.
- **Opening every candidate's family saves next to nothing at 0.1 and loses answers at 0.3.** At 0.1 `gated`
  matched {{search.0.1.similarity:0.8.gated.matched}} of `flat`'s patterns. At 0.3 it matched
  {{search.0.3.similarity:0.8.gated.matched}} and gained {{search.0.3.similarity:0.8.gated.gained}} answers
  against {{search.0.3.similarity:0.8.gated.lost}} lost ({{search.0.3.similarity:0.8.gated.pt}}): a variation
  can pass the threshold when its proto does not.
- **The five best families at 0.1 are the one trade that cost no answers.** `top5` matched
  {{search.0.1.similarity:0.8.top5.matched}} of `flat`'s patterns with families formed through
  `similarity:0.8` ({{search.0.1.similarity:0.8.top5.matched.min}} to
  {{search.0.1.similarity:0.8.top5.matched.max}} by data set), and
  {{search.0.1.evidence_ratio_whole:0.65.top5.matched}} through `evidence_ratio_whole:0.65`.
  {{search.0.1.similarity:0.8.top5.differs}} of {{search.queries}} answers differ from `flat`'s:
  {{search.0.1.similarity:0.8.top5.gained}} gained and {{search.0.1.similarity:0.8.top5.lost}} lost
  ({{search.0.1.similarity:0.8.top5.pt}}). At 0.3 it gained {{search.0.3.similarity:0.8.top5.gained}} and
  lost {{search.0.3.similarity:0.8.top5.lost}} ({{search.0.3.similarity:0.8.top5.pt}}).
- **The best family alone, and the protos alone, lose answers.** At 0.3 `top1` gained
  {{search.0.3.similarity:0.8.top1.gained}} and lost {{search.0.3.similarity:0.8.top1.lost}}
  ({{search.0.3.similarity:0.8.top1.pt}}). `protos` gained {{search.0.1.similarity:0.8.protos.gained}} and
  lost {{search.0.1.similarity:0.8.protos.lost}} at 0.1 ({{search.0.1.similarity:0.8.protos.pt}}), and
  {{search.0.3.similarity:0.8.protos.gained}} and {{search.0.3.similarity:0.8.protos.lost}} at 0.3.
- **Dividing a proto's share among its members' next events does not mend that.** `protos+futures` gained
  {{search.0.1.similarity:0.8.protos+futures.gained}} and lost
  {{search.0.1.similarity:0.8.protos+futures.lost}} at 0.1
  ({{search.0.1.similarity:0.8.protos+futures.pt}}). It matches what `protos` matches.
- **The saving has a ceiling.** A path can at most leave the variations unmatched. `protos` leaves all of
  them: at 0.1 it matched {{search.0.1.similarity:0.8.protos.matched}} of `flat`'s patterns over the
  {{design.sources}} data sets, {{search.protos.matched.min}} to {{search.protos.matched.max}} by data set.
  On the HDFS logs, where most patterns are variations, that is about a tenth. On WikiText-2, the UNIX
  sessions and the churn table it is nine tenths or more.
- **These are counts.** What share of a prediction's time the matching takes in a running KATO was not
  measured.

## 6. What a pattern takes in ClickHouse and in Redis

The rows of a node were written to MergeTree tables of an in-process ClickHouse, version
{{layout.engine.clickhouse}} (the `chdb` package, {{layout.engine.chdb}}), each table merged into one part,
and the engine's system tables read for what each column takes. `patterns_data` was made by the statements of
`config/clickhouse/init.sql` themselves and filled with the rows KATO's own writer prepares. The figures are
bytes of column data. Marks and indexes are in the result files.

Each table was written under three settings of its codecs:

| Setting | What it is |
|---|---|
| `LZ4` | No codec on a column, and no choice of codecs by the engine: its default for a part it writes below 100 MiB |
| `ZSTD(3)` | `CODEC(ZSTD(3))` on every column: the engine's default for a part of 100 MiB or more |
| `adaptive` | No codec on a column, and a merge chooses a codec for each block of a column: this engine's default for a merged part |

[ClickHouse's codec reference](https://clickhouse.com/docs/reference/statements/create/table/codec) describes
the default by a part's size, and
[its guide to adaptive codec selection](https://clickhouse.com/docs/guides/clickhouse/data-modelling/compression/adaptive-codec-selection)
the third setting. The two times of a row are stand-ins, one second apart in the order the node first stored
its patterns: a result holds no time of a run.

### 6.1 A pattern today

Under `LZ4`:

{{table:layout_today:lz4}}

Under `ZSTD(3)`:

{{table:layout_today:zstd}}

{{table:layout_codecs}}

- **A pattern takes {{layout.lz4.pattern.min}} to {{layout.lz4.pattern.max}} bytes under `LZ4`** and
  {{layout.zstd.pattern.min}} to {{layout.zstd.pattern.max}} under `ZSTD(3)`.
- **The MinHash signature and the LSH bands are {{layout.lz4.hashes.min}} to {{layout.lz4.hashes.max}} of
  it under `LZ4`** and {{layout.zstd.hashes.min}} to {{layout.zstd.hashes.max}} under `ZSTD(3)`: half or
  more on {{layout.lz4.hashes.most}} of the {{design.sources}} data sets. Hash values compress only where
  they repeat. In `kato/` only the `minhash` stage of the filter pipeline reads the two columns
  (`kato/filters/minhash_filter.py`), and a session's `filter_pipeline` is empty unless it is set.
- **Under `LZ4`, where they are not the largest part, the events are:** on the HDFS logs, the loan
  applications and the sepsis pathways.
- **A name is {{layout.lz4.name.min}} to {{layout.lz4.name.max}} bytes under `LZ4`** and
  {{layout.zstd.name.min}} to {{layout.zstd.name.max}} under `ZSTD(3)`: {{layout.lz4.names.min}} to
  {{layout.lz4.names.max}} of a pattern, and {{layout.zstd.names.min}} to {{layout.zstd.names.max}}. It is
  {{layout.name_bytes}} hexadecimal digits, which `LZ4` cannot shorten and an entropy coder halves.
- **The codec alone:** under `ZSTD(3)` a node is {{layout.zstd.of_lz4.min}} to {{layout.zstd.of_lz4.max}} of
  its bytes under `LZ4`, and under `adaptive` {{layout.adaptive.of_lz4.min}} to
  {{layout.adaptive.of_lz4.max}}.

### 6.2 A variation

A node keeps every sequence, as a proto or as a variation of one (the `variation` arms). Four ways to lay it
out:

| Layout | The protos | The variations |
|---|---|---|
| `today` | Rows of `patterns_data` | Rows of `patterns_data` |
| `whole` | Rows of `patterns_data` | Rows of a second table: the proto's name, the variation's own name, its events, its length and when it was stored. Ordered by proto and then name, so a family's members lie together |
| `whole_with_token_set` | As `whole` | As `whole`, with the token set and its count, which a bound on the variations themselves would read |
| `differences` | As `whole` | As `whole`, with the difference from the proto, as JSON, in place of the events |

{{table:layout}}

A share is of `today` under the same codec. The bytes of one variation are a mean, given for the
{{layout.measured}} family sets of {{layout.enough}} variations or more: below that, the fixed bytes of a
table's streams decide it. As a pattern today, it is what the variations add to `patterns_data`: the table
of every pattern, less the table of the protos alone.

- **Under `LZ4` a node with its variations in a second table is {{layout.lz4.whole.min}} to
  {{layout.lz4.whole.max}} of `today`,** and with differences {{layout.lz4.differences.min}} to
  {{layout.lz4.differences.max}}. Under `ZSTD(3)`: {{layout.zstd.whole.min}} to {{layout.zstd.whole.max}},
  and {{layout.zstd.differences.min}} to {{layout.zstd.differences.max}}. The largest savings are where most
  patterns are variations and the events are most of a pattern.
- **One variation** takes {{layout.lz4.variation.today.min}} to {{layout.lz4.variation.today.max}} bytes as
  a pattern today under `LZ4`, {{layout.lz4.variation.whole.min}} to {{layout.lz4.variation.whole.max}} in a
  table of its own, and {{layout.lz4.variation.difference.min}} to
  {{layout.lz4.variation.difference.max}} as a difference. Under `ZSTD(3)`:
  {{layout.zstd.variation.today.min}} to {{layout.zstd.variation.today.max}},
  {{layout.zstd.variation.whole.min}} to {{layout.zstd.variation.whole.max}}, and
  {{layout.zstd.variation.difference.min}} to {{layout.zstd.variation.difference.max}}.
- **The difference saves up to {{layout.lz4.variation.fewer}} bytes of a variation under `LZ4` and up to
  {{layout.zstd.variation.fewer}} under `ZSTD(3)`.** On the click streams it saves nothing. The members of a
  family lie together in the second table, and a codec finds what they share without being told.
- **On the three data sets whose events take more bytes than their hashes,** a variation under `LZ4` is
  {{layout.lz4.hdfs.today}}, {{layout.lz4.hdfs.whole}} and {{layout.lz4.hdfs.difference}} bytes on the HDFS
  logs (as a pattern today, whole, as a difference), {{layout.lz4.bpi2012.today}},
  {{layout.lz4.bpi2012.whole}} and {{layout.lz4.bpi2012.difference}} on the loan applications, and
  {{layout.lz4.sepsis.today}}, {{layout.lz4.sepsis.whole}} and {{layout.lz4.sepsis.difference}} on the
  sepsis pathways. Under `ZSTD(3)`: {{layout.zstd.hdfs.today}}, {{layout.zstd.hdfs.whole}} and
  {{layout.zstd.hdfs.difference}}; {{layout.zstd.bpi2012.today}}, {{layout.zstd.bpi2012.whole}} and
  {{layout.zstd.bpi2012.difference}}; {{layout.zstd.sepsis.today}}, {{layout.zstd.sepsis.whole}} and
  {{layout.zstd.sepsis.difference}}.
- **A second table is not always smaller under `ZSTD(3)`.** Where a near copy holds its proto's symbols,
  its hash columns repeat the proto's and compress to little in `patterns_data`: on the HDFS logs a proto's
  take {{layout.zstd.hdfs.hashes.proto}} bytes and a variation's add {{layout.zstd.hdfs.hashes.variation}}
  ({{layout.lz4.hdfs.hashes.proto}} and {{layout.lz4.hdfs.hashes.variation}} under `LZ4`). **Reasoning:**
  leaving them out then saves less than the proto's name and the second table's other columns cost.
- **Its own name is {{layout.zstd.variation.name.min}} to {{layout.zstd.variation.name.max}} of a
  variation's bytes under `ZSTD(3)`,** and {{layout.lz4.variation.name.min}} to
  {{layout.lz4.variation.name.max}} under `LZ4`, however the rest is stored.
- **The token set would add {{layout.lz4.variation.token_set.min}} to
  {{layout.lz4.variation.token_set.max}} bytes to a variation under `LZ4`,** and
  {{layout.zstd.variation.token_set.min}} to {{layout.zstd.variation.token_set.max}} under `ZSTD(3)`.

### 6.3 Redis

A learn writes to Redis, for a pattern: its frequency key, and one member of a `symbol_to_patterns` set for
each distinct symbol the pattern holds (`redis_writer._queue_symbol_stats`). The member is the pattern's
name.

{{table:layout_redis}}

- **The names in those sets, at {{layout.name_bytes}} bytes each, are {{layout.redis.ratio.min}} to
  {{layout.redis.ratio.max}} times the node's column data in ClickHouse under `LZ4`.** Redis holds them in
  memory, and its own bytes for a set and a member come on top. They were not measured: no Redis was asked.
- **{{layout.redis.variations.min}} to {{layout.redis.variations.max}} of the members are names of
  variations.** A node that keeps a variation as a pattern of its own writes them all. In `kato/` the sets
  are read by the purge of a retired pattern and by its search for symbols no pattern holds any more
  (`kato/storage/redis_writer.py`). No prediction reads them.

## 7. What this leaves open

- **Scale.** Every node here learned at most {{design.learn_cap}} sequences. How a gate's reach, a path's
  saving and a column's share change in a node of millions of patterns was not measured. A table of a
  thousand rows has fixed bytes for each stream that a large part does not notice, and a codec finds more to
  share in a large part.
- **The engine.** The bytes are those of ClickHouse {{layout.engine.clickhouse}} in process, which keeps a
  string's length in a stream of its own (`string_serialization_version = {{layout.engine.strings}}`). A
  deployed server of another version can store the same rows otherwise. `layout.py` names the system tables
  and columns the figures were read from, so that they can be read on a server.
- **Times.** Every result is a count. What a gate pass adds to a learn, and what a path saves a prediction,
  in milliseconds on a running KATO, was not measured.
- **Redis.** Its memory for a pattern was counted in members, not measured in bytes.
- **Other guards.** Both guards protect the last event. A guard that looks at the rest of a sequence was not
  tried.
- **How many families to open.** Five and one were tried. The number is a parameter.
- **How families form.** A family's proto is the first of its members the node learned, as in the real
  suite. What the paths of section 5 give with another proto was not measured.
- **Vectors, emotives and metadata.** The data has none.
- **Sliding windows.** A session that learns each window of a sliding STM stores near copies by
  construction. No arm learned that way.
