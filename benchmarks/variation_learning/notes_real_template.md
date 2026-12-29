# Gated learning and variation patterns: nine real data sets

[The pilot](../pilot/notes.md) asked two questions on generated data: which number can say that a stored
pattern already explains the STM, and what a learn should do when it does. This run asks what the pilot
could not:

1. **What not storing a near copy costs on real data,** and what keeping it as a variation saves.
2. **What a node should send up** to a node that learns from it, once its patterns come in families: the
   pattern's own name as today, the name of its proto, or the proto's name with the difference.

**KATO has no gate and no variations.** Nothing in `kato/` is changed by this study. Everything ran in process
on KATO's own matcher and scores, on at most {{real.learn_cap}} learned sequences of each data set.
[The harness](../../../variation_learning/README.md) says how. Section 5 lists what that leaves open.

A figure is in a table below unless the text says where else it comes from. **Reasoning** marks an argument
that was not measured. A point is one query in a hundred. p is an exact two-sided sign test on the queries
that two nodes answer differently. This file is built from the result files beside it:
`python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/real`.

## In short

1. **With `similarity` at 0.9, not storing a near copy cost no more answers than chance** on any of the
   {{real.sources}} data sets: the share right moved by {{real.arm.count:similarity:0.9.points.min}} to
   {{real.arm.count:similarity:0.9.points.max}} points, and {{real.arm.count:similarity:0.9.gained}} answers
   were gained and {{real.arm.count:similarity:0.9.lost}} lost of
   {{real.arm.count:similarity:0.9.queries}}, with up to {{real.arm.count:similarity:0.9.left.max}} of a
   node's patterns left out. Gates that left out more cost
   answers on two data sets: {{real.points.hdfs.count:similarity:0.8}} points on the HDFS logs and
   {{real.points.credit.count:similarity:0.8}} on the credit table. How much can be left out before answers
   are lost differs by data set, so a threshold has to be checked on the data it is used on (2).
2. **The pilot said every arm that does not store loses answers. Real data does not say so.** The pilot asked
   for the continuation of the very patterns whose copies were left out. A held-out real sequence needs the
   common continuation, which survives in the pattern that was kept and in its count (2).
3. **What a node that does not store near copies holds depends on the order of learning.** Learned
   backwards, as few as {{order.shared.min}} of its patterns are the same, and on one data set
   {{order.answers.most}} top answers differ. A node that keeps every sequence is the same in both orders
   (2.1).
4. **Kept as variations, the answers are `all`'s:** {{real.variation.differing}} of
   {{real.variation.answers}} differ. With differences in place of the variations a node is
   {{real.variation.json.min}} to {{real.variation.json.max}} of its JSON bytes, depending on how much of the
   data is near copies. A variation is still a record: the number of patterns does not change (3).
5. **The first learned member is as good a base as any.** Taking the differences from the most learned member
   instead made them larger in {{real.bases.most_learned.larger}} of the {{real.bases.arms}} arms that have
   variations, and smaller in {{real.bases.most_learned.smaller}} (3).
6. **Sent up alone, the proto's name loses answers.** Against what a node sends up today, the exact answers
   lost and gained are {{hier.all.1.family.top1.lost}} and {{hier.all.1.family.top1.gained}} of
   {{hier.queries.1}} under one gate, and {{hier.all.2.family.top1.lost}} and
   {{hier.all.2.family.top1.gained}} under the other (4.4).
7. **Sent up with the member's name, or with the stored difference whole or in parts, it changed nothing
   that was measured.** The exact answers are those of the member's name alone, and the queries a family
   could help with, those with a chunk the lower node never learned, were not answered better under both
   gates (4.4).
8. **It costs more.** The node above holds up to {{hier.symbols.1.family+member.max}} times the symbols with
   two names and up to {{hier.symbols.1.family+items.max}} times with the difference in items, and a query
   matches up to {{hier.candidates.1.family+member.max}} and {{hier.candidates.1.family+items.max}} times the
   patterns (4.5).
9. **An ensemble of five names costs exact answers under every scheme, and helps where the lower node has
   not seen a chunk:** there its answers were closer in {{hier.new.1.member.top5.closer}} queries and less
   close in {{hier.new.1.member.top5.less_close}} (4.4).
10. **A name does not have to carry the difference.** A node that keeps content names can return the proto's
    name and the stored difference beside them, and the application chooses what goes up. A name made of the
    difference would depend on the order of learning, on the base of the family and on the alignment (4.6).

## 1. The data

{{table:real_data}}

- Seven are the sequence data sets of the [ranking benchmark](../../../ranking/README.md), read by that
  benchmark's code from its pinned downloads, with its split into learned and held-out sequences. Two are
  tables from [kato-tutorials](https://github.com/sevakavakians/kato-tutorials).
- At most {{real.learn_cap}} sequences are learned, taken at even steps through a data set, and at most
  {{real.queries}} queries are asked. Nothing is drawn at random.
- **A query on a sequence** is five events in a row from a held-out sequence. It is right when the top entry
  of `future_potentials` is the event that followed.
- **A row of a table** is learned as one pattern of two events: every field of the row as a symbol, then the
  outcome. A number becomes the quartile it falls in among the learned rows. Every tenth row is held out. A
  query is a held-out row's fields, and it is right when the top entry is that row's outcome.
- **There is no ground truth for a gate.** The pilot's generator knew which sequences were copies of one
  another. Real data does not say. This run measures answers and sizes, and not whether a gate chose well.
- The Bach chorales are {{real.learns.bach}} learned sequences and {{real.queries.bach}} queries. They are in
  the tables for completeness and decide nothing.

## 2. Not storing a near copy

The arms are the pilot's. `all` stores every sequence, as KATO does. A `count` arm does not store an STM its
gate fires on, and learns the chosen pattern once more. `drop` does not store it and counts nothing.

{{table:real_answers}}

A cell holds the patterns the node is left with as a share of `all`'s, then the change in the share right in
points, then p.

- **`count:similarity:0.9` moved the share right by no more than chance on every data set:** by
  {{real.arm.count:similarity:0.9.points.min}} to {{real.arm.count:similarity:0.9.points.max}} points. Query
  by query over the {{real.sources}} data sets it gained {{real.arm.count:similarity:0.9.gained}} answers and
  lost
  {{real.arm.count:similarity:0.9.lost}} of {{real.arm.count:similarity:0.9.queries}} ({{real.arm.count:similarity:0.9.pt}}). It left out {{real.left.hdfs.count:similarity:0.9}} of the patterns of
  the HDFS logs, {{real.left.bpi2012.count:similarity:0.9}} of the loan applications',
  {{real.left.msnbc.count:similarity:0.9}} of the click streams' and
  {{real.left.unix.count:similarity:0.9}} of the shell sessions'. How much a gate leaves out is a property of
  the data.
- **The gates that left out more cost answers on two data sets.** On the HDFS logs `count:similarity:0.8` is
  {{real.points.hdfs.count:similarity:0.8}} points ({{real.pt.hdfs.count:similarity:0.8}}) with
  {{real.left.hdfs.count:similarity:0.8}} left out, and `count:evidence_ratio_whole:0.5` is
  {{real.points.hdfs.count:evidence_ratio_whole:0.5}} ({{real.pt.hdfs.count:evidence_ratio_whole:0.5}})
  with {{real.left.hdfs.count:evidence_ratio_whole:0.5}} left out. On the credit table
  `count:similarity:0.8` is {{real.points.credit.count:similarity:0.8}} ({{real.pt.credit.count:similarity:0.8}}) with {{real.left.credit.count:similarity:0.8}} left out, and
  `count:evidence_ratio_whole:0.65` is {{real.points.credit.count:evidence_ratio_whole:0.65}} ({{real.pt.credit.count:evidence_ratio_whole:0.65}}) with
  {{real.left.credit.count:evidence_ratio_whole:0.65}} left out. On the other {{real.sources.other}} data
  sets no arm differs from `all` with p below 0.05.
- **How much can be left out before answers are lost differs by data set.** The share right on the HDFS logs
  did not change with {{real.left.hdfs.count:similarity:0.9}} of the patterns left out. On the credit table it
  did not change with {{real.left.credit.count:similarity:0.9}} left out, and changed by
  {{real.points.credit.count:evidence_ratio_whole:0.65}} points with
  {{real.left.credit.count:evidence_ratio_whole:0.65}} left out. A threshold that is safe on one data set is
  not thereby safe on another.
- **A number of bits is not one threshold.** `count:good_odds:32` keeps
  {{real.kept.bpi2012.count:good_odds:32}} of the loan applications' patterns and
  {{real.kept.msnbc.count:good_odds:32}} of the click streams'. The pilot said why: what an STM can earn in
  bits grows with its length.
- **`drop` against `count` at the same gate (`similarity:0.9`):** `drop` gained
  {{real.arm.drop:similarity:0.9.gained}} and lost {{real.arm.drop:similarity:0.9.lost}} against `all` ({{real.arm.drop:similarity:0.9.pt}}), where `count` gained {{real.arm.count:similarity:0.9.gained}} and lost
  {{real.arm.count:similarity:0.9.lost}}.
- **This is not what the pilot showed.** There, every arm that did not store answered fewer queries right
  than `all`. **Reasoning:** a query of the pilot was cut from a clean library pattern whose noisy copies the
  node had learned, so every copy that was left out was evidence about the very pattern asked for. A held-out
  sequence of real data is one the node never saw. What it needs is the common continuation, and that
  survives in the pattern that was kept and in its count.

### 2.1 The same sequences in another order

Each arm of `order.py` learned every data set twice: in the order its sequences come, and in the reverse
order.

{{table:real_order}}

- **A node that keeps every sequence does not depend on the order.** `all` and `variation` leave the same
  patterns with the same frequencies both times, and give the same answers, on every data set.
- **A node that does not store near copies does.** A gate left something out in {{order.counting.fired}} of
  the {{order.counting.pairs}} cases above, and the two nodes differ in every one of them. In the least alike
  pair, {{order.shared.min}} of the smaller node's patterns are in the other node too.
- **The answers differ less than the nodes.** {{order.answers.total}} of {{order.answers.asked}} top answers
  differ between the two orders, at most {{order.answers.most}} on one data set.
- **With variations only the grouping depends on the order.** Where a gate fired, as few as
  {{order.protos.shared.min}} of the protos are the same in both orders.
- **Reasoning.** What the order changes most is the record: which sequences the node can show that it
  learned. Two sessions that learn into one node at the same time are a special case of this. Which of two
  near copies arrives first is then a matter of timing, and so is the node a `count` leaves.

## 3. Keeping it as a variation

A `variation` arm keeps every sequence under its own name and with its own frequency. A sequence its gate
fires on is attached to the pattern the gate chose, its **proto**, and could be stored as its difference from
it.

{{table:real_sizes}}

{{table:real_selection}}

The second table is for `{{real.main_variation}}` at a `recall_threshold` of 0.1, except its last column. A
**family bound** is the pilot's: one row for each proto, opened to its variations when the proto's bound
passes. **Proto-gated** matches the protos first and opens a family only when its proto is a candidate.

- **The answers are `all`'s.** {{real.variation.differing}} of {{real.variation.answers}} top answers differ,
  over {{real.variation.arms}} arms, and every arm holds `all`'s patterns. {{real.variation.rebuilt}}
  variations were rebuilt from their proto and their difference, under both alignments.
- **A variation is still a record.** Storing differences changes what a record costs, not how many there
  are. Only not storing changes the number (section 2).
- **What it saves depends on how much of the data is near copies.** With the differences in place of the
  variations, under `similarity:0.8` the node is {{real.json.hdfs.similarity:0.8}} of its JSON bytes on the
  HDFS logs, {{real.json.bpi2012.similarity:0.8}} on the loan applications and
  {{real.json.unix.similarity:0.8}} on the shell sessions. Over all arms: {{real.variation.json.min}} to
  {{real.variation.json.max}}.
- **The first learned member is as good a base as any.** Of the {{real.bases.arms}} arms that have
  variations, the differences are larger in {{real.bases.most_learned.larger}} and smaller in
  {{real.bases.most_learned.smaller}} when they are taken from the most learned member
  ({{real.bases.most_learned.min}} to {{real.bases.most_learned.max}}), and larger in
  {{real.bases.medoid.larger}} and smaller in {{real.bases.medoid.smaller}} when they are taken from the
  medoid ({{real.bases.medoid.min}} to {{real.bases.medoid.max}}). **Reasoning:** a member joined its family
  for being close to the first learned one, so a family is centred on that member by construction. The
  pilot's families were noisy copies of a clean pattern that was rarely the first to arrive, and there the
  medoid was the smaller base.
- **The matcher's alignment against a longest common subsequence:** its differences are smaller in
  {{real.blocks.smaller}} of those arms and larger in {{real.blocks.larger}}.
- **What a prediction reads.** At 0.1 the matcher keeps {{real.candidates.share.min}} to
  {{real.candidates.share.max}} of the node as candidates. A family bound returns more rows than KATO's
  bound returns today on {{real.family_bound.more}} of the {{real.sources}} data sets. Matching the protos
  first changed no more than {{real.gated.changed.max}} of a data set's top answers at 0.1, and no more than
  {{real.gated.changed.far.max}} at 0.3.

## 4. What a node sends up

### 4.1 The experiment

Where one node's pattern names are another node's symbols, the node above learns one symbol for each pattern
the node below learned. With families the node below has more to say about a pattern than its name: which
proto it belongs to, and how it differs from that proto. The question is whether saying so helps the node
above.

Two nodes. Every learned sequence is cut into chunks of {{hier.chunk}} events. The **lower node** learns each
chunk through a gate and keeps every chunk, as a proto or as a variation of one. The **upper node** learns,
for each sequence, one pattern of one event for each chunk, at most {{hier.group}} chunks to a pattern. What
that event holds is the **scheme**:

| Scheme | The event for a chunk | From the event alone |
|---|---|---|
| `member` | The chunk's own name: what a node returns today | The chunk, by looking its name up |
| `family` | The name of the chunk's proto | The family only |
| `family+member` | The proto's name and, for a variation, its own name | The chunk, by looking its name up |
| `family+difference` | The proto's name and, for a variation, its stored difference as one symbol | The chunk, rebuilt from the proto |
| `family+splices` | The proto's name and one symbol for each splice of the difference | The chunk, rebuilt from the proto |
| `family+items` | The proto's name and one symbol for each item the difference drops or adds, with its position | The chunk, rebuilt from the proto |
| `family+changes` | The proto's name and one symbol for each symbol the difference drops or adds, without a position | The family and what changed, not where |
| `family+member+changes` | `family+member` and the symbols of `family+changes` | The chunk, by looking its name up |

A held-out sequence is cut the same way. Its first chunks become events and the upper node is asked for the
next chunk. A held-out chunk may be one the lower node never learned. How it becomes an event is the **mode**:

| Mode | The event for a held-out chunk |
|---|---|
| `top1` | The event of the stored chunk the lower node ranks first for it |
| `top5` | The events of its first five, as one event: an ensemble |
| `recognized` | What a learn would return: the chunk's own event if it is stored; else the proto the gate sends it to, with the chunk's own difference from that proto; else as `top1` |

The answer is the top entry of the upper node's `future_potentials`: an event it learned. It is read back as
the stored chunk that gives that event, the most learned one when several chunks do. The result files also
hold a second reading, with the entries added up by proto first. It is not used here. Two measures compare
the answer with the chunk that followed. **Exact:** it is that chunk. **Closeness:** twice the longest common
subsequence of the two chunks over their lengths together, 1 for equal chunks and 0 for no answer.

`member` under `top1` is what a hierarchy of KATO nodes does today, and every other cell is compared with it
query by query.

### 4.2 The lower node

{{table:hierarchy_lower}}

- **Families form where the data repeats.** Under `{{hier.gate.1}}`, {{hier.1.bpi2012.variation_share}} of the
  chunks learned from the loan applications are variations, {{hier.1.hdfs.variation_share}} of those from the
  HDFS logs and {{hier.1.wikitext.variation_share}} of those from WikiText-2: of its
  {{hier.1.wikitext.chunks}} distinct chunks of eight tokens, {{hier.1.wikitext.variations}} are a near copy
  of another.
- **A difference is small.** A variation differs from its proto by {{hier.1.splices.min}} to
  {{hier.1.splices.max}} splices on average, and by {{hier.1.items.min}} to {{hier.1.items.max}} items.
- **How many of the queries are new to the lower node differs by data set:** {{hier.1.bpi2012.new}} of the
  loan applications' queries have a context chunk it does not hold, and {{hier.1.unix.new}} of the shell
  sessions'. Those are the queries a family could help with.
- **`member` does not depend on the gate.** Every chunk is kept whatever the gate, so what a node sends up
  today gives the same answers in both halves of every table below.
- **Every variation is rebuilt from its proto and its event alone,** under each of the three schemes that
  carry the difference: {{hier.rebuilt}} rebuilds.

### 4.3 Answers

Each cell: exact answers; mean closeness. The number of queries is beside the data set's name.

Lower node learned through `{{hier.gate.1}}`:

{{table:hierarchy_answers:1}}

Lower node learned through `{{hier.gate.2}}`:

{{table:hierarchy_answers:2}}

### 4.4 Against what a node sends up today

Each cell against `member` under `top1`, query by query, over the {{hier.sources}} data sets together.
**Gained, lost:** the queries only that cell, or only `member`, answers with the exact chunk. **Closer, less
close:** the queries whose answer is closer to the chunk that followed, or less close.

Lower node learned through `{{hier.gate.1}}`:

{{table:hierarchy_paired:1}}

Lower node learned through `{{hier.gate.2}}`:

{{table:hierarchy_paired:2}}

A difference is taken as found when it holds under both gates (section 5, item 4). The figures below are
gained and lost, or closer and less close, under `{{hier.gate.1}}` and then under `{{hier.gate.2}}`.

- **The proto's name alone loses answers.** Under `top1`, `family` gained and lost {{hier.all.1.family.top1.gained}} and {{hier.all.1.family.top1.lost}} ({{hier.all.1.family.top1.pt}}),
  and {{hier.all.2.family.top1.gained}} and {{hier.all.2.family.top1.lost}} ({{hier.all.2.family.top1.pt}}). One symbol for a whole family does not say which member came.
- **With the member's name or the stored difference beside it, the answers are `member`'s.** Under `top1`:
  `family+member` {{hier.all.1.family+member.top1.gained}} and {{hier.all.1.family+member.top1.lost}} ({{hier.all.1.family+member.top1.pt}}), and {{hier.all.2.family+member.top1.gained}} and {{hier.all.2.family+member.top1.lost}} ({{hier.all.2.family+member.top1.pt}});
  `family+difference` {{hier.all.1.family+difference.top1.gained}} and {{hier.all.1.family+difference.top1.lost}} ({{hier.all.1.family+difference.top1.pt}}), and
  {{hier.all.2.family+difference.top1.gained}} and {{hier.all.2.family+difference.top1.lost}} ({{hier.all.2.family+difference.top1.pt}}); `family+splices` {{hier.all.1.family+splices.top1.gained}} and {{hier.all.1.family+splices.top1.lost}} ({{hier.all.1.family+splices.top1.pt}}), and
  {{hier.all.2.family+splices.top1.gained}} and {{hier.all.2.family+splices.top1.lost}} ({{hier.all.2.family+splices.top1.pt}}); `family+items` {{hier.all.1.family+items.top1.gained}} and {{hier.all.1.family+items.top1.lost}} ({{hier.all.1.family+items.top1.pt}}), and
  {{hier.all.2.family+items.top1.gained}} and {{hier.all.2.family+items.top1.lost}} ({{hier.all.2.family+items.top1.pt}}).
- **In parts and without positions, the difference loses answers.** `family+changes` under `top1`:
  {{hier.all.1.family+changes.top1.gained}} and {{hier.all.1.family+changes.top1.lost}} ({{hier.all.1.family+changes.top1.pt}}), and {{hier.all.2.family+changes.top1.gained}} and {{hier.all.2.family+changes.top1.lost}} ({{hier.all.2.family+changes.top1.pt}}). With the member's
  name beside the same symbols, `family+member+changes`, the answers are `member`'s again:
  {{hier.all.1.family+member+changes.top1.gained}} and {{hier.all.1.family+member+changes.top1.lost}} ({{hier.all.1.family+member+changes.top1.pt}}), and {{hier.all.2.family+member+changes.top1.gained}} and {{hier.all.2.family+member+changes.top1.lost}} ({{hier.all.2.family+member+changes.top1.pt}}).
- **A family did not help where it could help most.** Among the queries with a context chunk the lower node
  does not hold, the answers of `family+member` under `top1` were closer and less close in
  {{hier.new.1.family+member.top1.closer}} and {{hier.new.1.family+member.top1.less_close}} ({{hier.new.1.family+member.top1.pt_closeness}}), and in {{hier.new.2.family+member.top1.closer}} and {{hier.new.2.family+member.top1.less_close}} ({{hier.new.2.family+member.top1.pt_closeness}}); those of
  `family+difference` in {{hier.new.1.family+difference.top1.closer}} and {{hier.new.1.family+difference.top1.less_close}} ({{hier.new.1.family+difference.top1.pt_closeness}}), and in
  {{hier.new.2.family+difference.top1.closer}} and {{hier.new.2.family+difference.top1.less_close}} ({{hier.new.2.family+difference.top1.pt_closeness}}); those of `family+splices` in
  {{hier.new.1.family+splices.top1.closer}} and {{hier.new.1.family+splices.top1.less_close}} ({{hier.new.1.family+splices.top1.pt_closeness}}), and in {{hier.new.2.family+splices.top1.closer}} and {{hier.new.2.family+splices.top1.less_close}} ({{hier.new.2.family+splices.top1.pt_closeness}}). What shows under
  the first gate does not show under the second, and it is small: the mean closeness of those answers
  changes by {{hier.new.1.family+difference.top1.change}} and
  {{hier.new.2.family+difference.top1.change}}.
- **What a learn would return is no better than the nearest stored chunk.** Under `recognized`, a chunk the
  lower node never learned is sent up as the proto the gate chose with the chunk's own difference. Against
  `member`, `family+difference` was then closer and less close in {{hier.all.1.family+difference.recognized.closer}} and {{hier.all.1.family+difference.recognized.less_close}} ({{hier.all.1.family+difference.recognized.pt_closeness}}),
  and in {{hier.all.2.family+difference.recognized.closer}} and {{hier.all.2.family+difference.recognized.less_close}} ({{hier.all.2.family+difference.recognized.pt_closeness}}); `family+member` in
  {{hier.all.1.family+member.recognized.closer}} and {{hier.all.1.family+member.recognized.less_close}} ({{hier.all.1.family+member.recognized.pt_closeness}}), and in {{hier.all.2.family+member.recognized.closer}} and {{hier.all.2.family+member.recognized.less_close}} ({{hier.all.2.family+member.recognized.pt_closeness}}).
- **An ensemble costs exact answers, and helps where the lower node has not seen a chunk.** `member` under
  `top5` gained and lost {{hier.all.1.member.top5.gained}} and {{hier.all.1.member.top5.lost}} exact answers
  ({{hier.all.1.member.top5.pt}}), and every scheme under `top5` lost more than it gained. Among the queries
  with a context chunk the lower node does not hold, the answers of `member` under `top5` were closer and
  less close in {{hier.new.1.member.top5.closer}} and {{hier.new.1.member.top5.less_close}}
  ({{hier.new.1.member.top5.pt_closeness}}), and every other scheme under `top5` leans the same way under
  both gates. **Reasoning:** the names of five stored chunks recall more patterns above than the name of
  one. That costs where the one name was right, and it helps where there was no right name to send.

### 4.5 What it costs

{{table:hierarchy_cost}}

- **Every scheme that says more costs more.** Under `{{hier.gate.1}}`, the upper node holds
  {{hier.symbols.1.family+member.min}} to {{hier.symbols.1.family+member.max}} times `member`'s symbols with
  `family+member` or `family+difference`, {{hier.symbols.1.family+splices.min}} to
  {{hier.symbols.1.family+splices.max}} times with `family+splices` and {{hier.symbols.1.family+items.min}} to
  {{hier.symbols.1.family+items.max}} times with `family+items`.
- **A query then matches more patterns above.** The upper node's matcher keeps
  {{hier.candidates.1.family+member.min}} to {{hier.candidates.1.family+member.max}} times `member`'s
  candidates with `family+member`, and {{hier.candidates.1.family+items.min}} to
  {{hier.candidates.1.family+items.max}} times with `family+items`. **Reasoning:** a proto's name is in every
  pattern above that holds any member of its family, so an event that carries it recalls them all. That is
  what a family signal is for, and it is also its price.
- **A long symbol is still one symbol.** `family+difference` holds as many symbols as `family+member`. Its
  second symbol is the text of a difference where the other is a name of forty characters.

### 4.6 A name made of the proto's name and a difference

One proposal for the name of a variation is the proto's name followed by the stored difference, cut into the
symbols of one event by the node above. Sections 4.3 to 4.5 measured what such an event does for the node
above. This section is about the name. It is **reasoning**, apart from the figures it points to.

1. **As one symbol, a difference says what the member's own name says.** Within a family a stored difference
   and a member determine each other, so `family+difference` and `family+member` tell the node above the same
   thing. They can part only where two protos have the same difference. Their answers are the same within a
   few queries (4.4).
2. **In parts, a difference adds one thing: two variations that share a splice share a symbol.** A member's
   name cannot say that. On these data sets the answers did not change beyond chance (4.4), and the cost
   rose (4.5).
3. **The event can be built without the name.** A node whose patterns keep their content names can return,
   beside a pattern's name, the name of its proto and its stored difference. What goes up is then a choice of
   the application, and every scheme of this section was built that way.
4. **A name made of the proto's name and a difference depends on three things a content name does not.** A
   content name is the same for the same sequence in every node and in every order of learning. The other
   name changes with:
   - **the proto the sequence met.** That depends on the order of learning: as few as
     {{order.protos.shared.min}} of the protos are the same when a data set is learned backwards (2.1). With
     two sessions learning into one node it depends on timing, and the same sequence could have different
     names in two runs of the same data;
   - **the base of its family.** If a family is later given another base, every name of the family changes,
     and so does every pattern above that learned one;
   - **the alignment.** Two patterns have more than one difference: the matcher's and a longest common
     subsequence's are of unequal size in {{real.blocks.unequal}} of the {{real.bases.arms}} arms that have
     variations (3). A change to the alignment would change names.
5. **Reading back is exact either way.** A content name is read back through the node, which rebuilds the
   variation from its proto. A name that carries the difference can be read back from the proto alone.
6. **The check on stored names would have to be widened** for a name that is not forty hexadecimal
   characters ([the pilot](../pilot/notes.md), section 4.4). That is a matter of the present code, not of the
   design.

## 5. What this does not show

1. **No ground truth for a gate.** Section 1.
2. **Small nodes.** At most {{real.learn_cap}} learned sequences. The largest node holds
   {{real.patterns.max}} patterns and the largest lower node {{hier.chunks.max}} chunks. A family signal may
   matter more, or less, in a node of millions.
3. **One query shape for each experiment.** Five events and the next one in section 2. The first chunks and
   the next one in section 4.
4. **Many comparisons.** Section 4.4 holds {{hier.comparisons}} sign tests. About one in twenty would fall
   under 0.05 by chance alone. A difference is taken as found when it holds under both gates.
5. **One chunk size ({{hier.chunk}} events), two gates, two nodes.** No third node. The node above always
   learned one event for a chunk: it was shown an ensemble only when asked, never when learning.
6. **In process.** KATO's matcher and scores, not a running service. No ClickHouse or Redis bytes, no
   request times, and the upper node's candidates are counted, not timed.
7. **Not run:** a gate inside KATO; emotives and metadata; vectors; a changed base in a live node.

## 6. Files

`run.json` beside this file holds the settings, the KATO code the run was made with, a SHA-256 of each result
file and of each data file that was read. To run everything again and rebuild this file:

```bash
python -m benchmarks.variation_learning.run --suite real --data DATA --tutorials TUTORIALS --fresh
python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/real
```

`DATA` and `TUTORIALS` are described in [the harness](../../../variation_learning/README.md).
