# Gated learning and variation patterns: nine real data sets

[The pilot](../pilot/notes.md) asked two questions on generated data: which number can say that a stored
pattern already explains the STM, and what a learn should do when it does. This run asks what the pilot could
not:

1. **What not storing a near copy costs on real data,** and what keeping it as a variation saves.
2. **What a node should send up** to a node that learns from it, once its patterns come in families: the
   pattern's own name as today, the name of its proto, or the proto's name with the difference.

**KATO has no gate and no variations.** Nothing in `kato/` is changed by this study. Everything ran in process
on KATO's own matcher and scores, on at most 1,000 learned sequences of each data set. [The
harness](../../../variation_learning/README.md) says how. Section 5 lists what that leaves open.

A figure is in a table below unless the text says where else it comes from. **Reasoning** marks an argument
that was not measured. A point is one query in a hundred. p is an exact two-sided sign test on the queries
that two nodes answer differently. This file is built from the result files beside it: `python -m
benchmarks.variation_learning.report benchmarks/results/variation_learning/real`.

## In short

1. **With `similarity` at 0.9, not storing a near copy cost no more answers than chance** on any of the 9 data
   sets: the share right moved by -1.1 to +0.5 points, and 6 answers were gained and 7 lost of 1,600, with up
   to 66% of a node's patterns left out. Gates that left out more cost answers on two data sets: -8.0 points
   on the HDFS logs and -4.5 on the credit table. How much can be left out before answers are lost differs by
   data set, so a threshold has to be checked on the data it is used on (2).
2. **The pilot said every arm that does not store loses answers. Real data does not say so.** The pilot asked
   for the continuation of the very patterns whose copies were left out. A held-out real sequence needs the
   common continuation, which survives in the pattern that was kept and in its count (2).
3. **What a node that does not store near copies holds depends on the order of learning.** Learned backwards,
   as few as 53% of its patterns are the same, and on one data set 25 of 200 top answers differ. A node that
   keeps every sequence is the same in both orders (2.1).
4. **Kept as variations, the answers are `all`'s:** 0 of 3,200 differ. With differences in place of the
   variations a node is 39% to 100% of its JSON bytes, depending on how much of the data is near copies. A
   variation is still a record: the number of patterns does not change (3).
5. **The first learned member is as good a base as any.** Taking the differences from the most learned member
   instead made them larger in 12 of the 16 arms that have variations, and smaller in 0 (3).
6. **Sent up alone, the proto's name loses answers.** Against what a node sends up today, the exact answers
   lost and gained are 51 and 1 of 961 under one gate, and 38 and 4 under the other (4.4).
7. **Sent up with the member's name, or with the stored difference whole or in parts, it changed nothing that
   was measured.** The exact answers are those of the member's name alone, and the queries a family could help
   with, those with a chunk the lower node never learned, were not answered better under both gates (4.4).
8. **It costs more.** The node above holds up to 2.0 times the symbols with two names and up to 5.4 times with
   the difference in items, and a query matches up to 7.7 and 21.0 times the patterns (4.5).
9. **An ensemble of five names costs exact answers under every scheme, and helps where the lower node has not
   seen a chunk:** there its answers were closer in 173 queries and less close in 135 (4.4).
10. **A name does not have to carry the difference.** A node that keeps content names can return the proto's
    name and the stored difference beside them, and the application chooses what goes up. A name made of the
    difference would depend on the order of learning, on the base of the family and on the alignment (4.6).

## 1. The data

| Data set | One sequence is | Sequences learned | Patterns in `all` | Queries | `all`: share right |
|---|---|---|---|---|---|
| HDFS server logs | The log events of one HDFS block | 1,000 | 308 | 200 | 0.895 |
| msnbc click streams | The page categories of one visit | 1,000 | 654 | 200 | 0.630 |
| WikiText-2 sentences | The tokens of one sentence | 1,000 | 1,000 | 200 | 0.090 |
| BPI 2012 loan applications | The steps of one loan application | 1,000 | 478 | 200 | 0.870 |
| Sepsis hospital pathways | The steps of one patient's stay | 840 | 691 | 188 | 0.585 |
| Bach chorales | The chords of one chorale | 48 | 48 | 12 | 0.250 |
| UNIX shell sessions | The commands of one shell session | 1,000 | 787 | 200 | 0.455 |
| Credit default (table) | One cardholder: 23 fields, then default or not | 1,000 | 975 | 200 | 0.715 |
| Customer churn (table) | One telephone customer: 19 fields, then left or stayed | 1,000 | 1,000 | 200 | 0.790 |

- Seven are the sequence data sets of the [ranking benchmark](../../../ranking/README.md), read by that
  benchmark's code from its pinned downloads, with its split into learned and held-out sequences. Two are
  tables from [kato-tutorials](https://github.com/sevakavakians/kato-tutorials).
- At most 1,000 sequences are learned, taken at even steps through a data set, and at most 200 queries are
  asked. Nothing is drawn at random.
- **A query on a sequence** is five events in a row from a held-out sequence. It is right when the top entry
  of `future_potentials` is the event that followed.
- **A row of a table** is learned as one pattern of two events: every field of the row as a symbol, then the
  outcome. A number becomes the quartile it falls in among the learned rows. Every tenth row is held out. A
  query is a held-out row's fields, and it is right when the top entry is that row's outcome.
- **There is no ground truth for a gate.** The pilot's generator knew which sequences were copies of one
  another. Real data does not say. This run measures answers and sizes, and not whether a gate chose well.
- The Bach chorales are 48 learned sequences and 12 queries. They are in the tables for completeness and
  decide nothing.

## 2. Not storing a near copy

The arms are the pilot's. `all` stores every sequence, as KATO does. A `count` arm does not store an STM its
gate fires on, and learns the chosen pattern once more. `drop` does not store it and counts nothing.

| Data set | `count:similarity:0.8` | `count:similarity:0.9` | `count:evidence_ratio_whole:0.5` | `count:evidence_ratio_whole:0.65` | `count:good_odds:32` | `drop:similarity:0.9` |
|---|---|---|---|---|---|---|
| HDFS | 12%; -8.0 (0.011) | 34%; +0.0 (1.000) | 22%; -4.0 (0.057) | 36%; +0.0 (1.000) | 29%; +0.0 (1.000) | 34%; -1.5 (0.453) |
| msnbc | 65%; +0.5 (1.000) | 92%; +0.0 (1.000) | 81%; +0.0 (1.000) | 92%; -0.5 (1.000) | 98%; -1.5 (0.250) | 92%; +0.0 (1.000) |
| WikiText-2 | 99%; +0.0 (1.000) | 100%; +0.0 (1.000) | 99%; +0.0 (1.000) | 100%; +0.0 (1.000) | 99%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| BPI 2012 | 21%; -1.0 (0.625) | 59%; +0.5 (1.000) | 30%; +0.5 (1.000) | 50%; +0.0 (1.000) | 8%; -2.5 (0.180) | 59%; +0.5 (1.000) |
| Sepsis | 30%; -1.6 (0.690) | 70%; -1.1 (0.625) | 50%; +0.5 (1.000) | 72%; +0.0 (1.000) | 96%; +1.1 (0.500) | 70%; +0.5 (1.000) |
| Bach | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) | 100%; +0.0 (1.000) |
| UNIX | 92%; +0.0 (1.000) | 99%; +0.0 (1.000) | 94%; +0.5 (1.000) | 97%; +0.0 (1.000) | 99%; +0.0 (1.000) | 99%; +0.0 (1.000) |
| Credit | 66%; -4.5 (0.049) | 87%; +0.0 (1.000) | 60%; -3.0 (0.286) | 77%; -4.0 (0.057) | 29%; +2.5 (0.442) | 87%; -2.0 (0.289) |
| Churn | 90%; +0.0 (1.000) | 100%; +0.0 (1.000) | 98%; -0.5 (1.000) | 100%; +0.0 (1.000) | 74%; -1.0 (0.727) | 100%; +0.0 (1.000) |
| **All, query by query** | gained 31, lost 60: -1.8 (0.003) | gained 6, lost 7: -0.1 (1.000) | gained 22, lost 34: -0.8 (0.141) | gained 7, lost 16: -0.6 (0.093) | gained 24, lost 27: -0.2 (0.780) | gained 9, lost 14: -0.3 (0.405) |

A cell holds the patterns the node is left with as a share of `all`'s, then the change in the share right in
points, then p.

- **`count:similarity:0.9` moved the share right by no more than chance on every data set:** by -1.1 to +0.5
  points. Query by query over the 9 data sets it gained 6 answers and lost 7 of 1,600 (p = 1.000). It left out
  66% of the patterns of the HDFS logs, 41% of the loan applications', 8% of the click streams' and 1% of the
  shell sessions'. How much a gate leaves out is a property of the data.
- **The gates that left out more cost answers on two data sets.** On the HDFS logs `count:similarity:0.8` is
  -8.0 points (p = 0.011) with 88% left out, and `count:evidence_ratio_whole:0.5` is -4.0 (p = 0.057) with 78%
  left out. On the credit table `count:similarity:0.8` is -4.5 (p = 0.049) with 34% left out, and
  `count:evidence_ratio_whole:0.65` is -4.0 (p = 0.057) with 23% left out. On the other 7 data sets no arm
  differs from `all` with p below 0.05.
- **How much can be left out before answers are lost differs by data set.** The share right on the HDFS logs
  did not change with 66% of the patterns left out. On the credit table it did not change with 13% left out,
  and changed by -4.0 points with 23% left out. A threshold that is safe on one data set is not thereby safe
  on another.
- **A number of bits is not one threshold.** `count:good_odds:32` keeps 8% of the loan applications' patterns
  and 98% of the click streams'. The pilot said why: what an STM can earn in bits grows with its length.
- **`drop` against `count` at the same gate (`similarity:0.9`):** `drop` gained 9 and lost 14 against `all` (p
  = 0.405), where `count` gained 6 and lost 7.
- **This is not what the pilot showed.** There, every arm that did not store answered fewer queries right than
  `all`. **Reasoning:** a query of the pilot was cut from a clean library pattern whose noisy copies the node
  had learned, so every copy that was left out was evidence about the very pattern asked for. A held-out
  sequence of real data is one the node never saw. What it needs is the common continuation, and that survives
  in the pattern that was kept and in its count.

### 2.1 The same sequences in another order

Each arm of `order.py` learned every data set twice: in the order its sequences come, and in the reverse
order.

| Data set | `count:similarity:0.9`: patterns forwards; backwards; in both | Top answers that differ | `count:evidence_ratio_whole:0.65`: patterns forwards; backwards; in both | Top answers that differ | `variation:similarity:0.8`: protos forwards; backwards; in both |
|---|---|---|---|---|---|
| HDFS | 106; 101; 55 | 1 of 200 | 111; 112; 59 | 3 of 200 | 38; 32; 13 |
| msnbc | 604; 606; 576 | 3 of 200 | 603; 597; 562 | 4 of 200 | 422; 444; 323 |
| WikiText-2 | 997; 997; 995 | 0 of 200 | 997; 997; 995 | 0 of 200 | 993; 994; 991 |
| BPI 2012 | 282; 280; 198 | 4 of 200 | 237; 243; 157 | 0 of 200 | 102; 102; 35 |
| Sepsis | 484; 483; 392 | 10 of 188 | 498; 496; 405 | 9 of 188 | 207; 205; 127 |
| Bach | 48; 48; 48 | 0 of 12 | 48; 48; 48 | 0 of 12 | 48; 48; 48 |
| UNIX | 780; 780; 774 | 0 of 200 | 767; 766; 748 | 0 of 200 | 721; 716; 681 |
| Credit | 847; 844; 783 | 8 of 200 | 749; 748; 655 | 25 of 200 | 644; 643; 538 |
| Churn | 999; 999; 998 | 0 of 200 | 999; 999; 998 | 0 of 200 | 905; 907; 822 |

- **A node that keeps every sequence does not depend on the order.** `all` and `variation` leave the same
  patterns with the same frequencies both times, and give the same answers, on every data set.
- **A node that does not store near copies does.** A gate left something out in 16 of the 18 cases above, and
  the two nodes differ in every one of them. In the least alike pair, 53% of the smaller node's patterns are
  in the other node too.
- **The answers differ less than the nodes.** 67 of 3,176 top answers differ between the two orders, at most
  25 of 200 on one data set.
- **With variations only the grouping depends on the order.** Where a gate fired, as few as 34% of the protos
  are the same in both orders.
- **Reasoning.** What the order changes most is the record: which sequences the node can show that it learned.
  Two sessions that learn into one node at the same time are a special case of this. Which of two near copies
  arrives first is then a matter of timing, and so is the node a `count` leaves.

## 3. Keeping it as a variation

A `variation` arm keeps every sequence under its own name and with its own frequency. A sequence its gate
fires on is attached to the pattern the gate chose, its **proto**, and could be stored as its difference from
it.

| Data set | Gate | Protos + variations | Largest family | Node with deltas as a share of the node stored whole: JSON bytes; symbols | Delta bytes by base, LCS: first learned / most learned / medoid | Answers that differ from `all` |
|---|---|---|---|---|---|---|
| HDFS server logs | `similarity:0.8` | 38 + 270 | 61 | 39.3%; 21.9% | 14,854 / 17,667 / 15,158 | 0 of 200 |
| HDFS server logs | `evidence_ratio_whole:0.65` | 111 + 197 | 15 | 48.2%; 38.7% | 6,784 / 7,745 / 6,785 | 0 of 200 |
| msnbc click streams | `similarity:0.8` | 422 + 232 | 10 | 85.6%; 79.1% | 4,974 / 5,976 / 4,910 | 0 of 200 |
| msnbc click streams | `evidence_ratio_whole:0.65` | 602 + 52 | 4 | 94.8%; 93.6% | 715 / 828 / 715 | 0 of 200 |
| WikiText-2 sentences | `similarity:0.8` | 993 + 7 | 4 | 99.8%; 99.7% | 177 / 177 / 164 | 0 of 200 |
| WikiText-2 sentences | `evidence_ratio_whole:0.65` | 997 + 3 | 2 | 99.9%; 99.9% | 43 / 43 / 43 | 0 of 200 |
| BPI 2012 loan applications | `similarity:0.8` | 102 + 376 | 27 | 42.2%; 38.6% | 75,959 / 84,353 / 80,589 | 0 of 200 |
| BPI 2012 loan applications | `evidence_ratio_whole:0.65` | 237 + 241 | 7 | 64.0%; 62.0% | 21,787 / 26,612 / 24,414 | 0 of 200 |
| Sepsis hospital pathways | `similarity:0.8` | 207 + 484 | 52 | 56.2%; 48.8% | 31,636 / 35,496 / 31,813 | 0 of 188 |
| Sepsis hospital pathways | `evidence_ratio_whole:0.65` | 499 + 192 | 8 | 80.2%; 79.4% | 5,038 / 5,855 / 5,163 | 0 of 188 |
| Bach chorales | `similarity:0.8` | 48 + 0 | 0 | 100.0%; 100.0% | 0 / 0 / 0 | 0 of 12 |
| Bach chorales | `evidence_ratio_whole:0.65` | 48 + 0 | 0 | 100.0%; 100.0% | 0 / 0 / 0 | 0 of 12 |
| UNIX shell sessions | `similarity:0.8` | 721 + 66 | 3 | 99.1%; 98.7% | 1,428 / 1,570 / 1,400 | 0 of 200 |
| UNIX shell sessions | `evidence_ratio_whole:0.65` | 767 + 20 | 2 | 99.8%; 99.7% | 216 / 298 / 216 | 0 of 200 |
| Credit default (table) | `similarity:0.8` | 644 + 331 | 34 | 73.1%; 70.6% | 22,561 / 23,254 / 21,673 | 0 of 200 |
| Credit default (table) | `evidence_ratio_whole:0.65` | 749 + 226 | 24 | 80.6%; 79.3% | 12,248 / 12,518 / 11,996 | 0 of 200 |
| Customer churn (table) | `similarity:0.8` | 905 + 95 | 3 | 93.0%; 92.3% | 7,980 / 7,980 / 7,980 | 0 of 200 |
| Customer churn (table) | `evidence_ratio_whole:0.65` | 999 + 1 | 1 | 99.9%; 99.9% | 48 / 48 / 48 | 0 of 200 |

| Data set | Patterns in the node | Rows KATO's recall bound returns today | Candidates the matcher keeps | Rows a family bound returns | Proto-gated: top answers changed at 0.1 | At 0.3 |
|---|---|---|---|---|---|---|
| HDFS server logs | 308 | 294 (95%) | 293 (95%) | 298 | 0 of 200 | 10 of 200 |
| msnbc click streams | 654 | 268 (41%) | 257 (39%) | 314 | 0 of 200 | 3 of 200 |
| WikiText-2 sentences | 1,000 | 438 (44%) | 197 (20%) | 438 | 0 of 200 | 0 of 200 |
| BPI 2012 loan applications | 478 | 375 (78%) | 358 (75%) | 405 | 0 of 200 | 9 of 200 |
| Sepsis hospital pathways | 691 | 687 (99%) | 684 (99%) | 687 | 0 of 188 | 3 of 188 |
| Bach chorales | 48 | 31 (65%) | 11 (23%) | 31 | 0 of 12 | 0 of 12 |
| UNIX shell sessions | 787 | 533 (68%) | 427 (54%) | 536 | 1 of 200 | 2 of 200 |
| Credit default (table) | 975 | 862 (88%) | 862 (88%) | 915 | 0 of 200 | 0 of 200 |
| Customer churn (table) | 1,000 | 983 (98%) | 983 (98%) | 984 | 0 of 200 | 0 of 200 |

The second table is for `variation:similarity:0.8` at a `recall_threshold` of 0.1, except its last column. A
**family bound** is the pilot's: one row for each proto, opened to its variations when the proto's bound
passes. **Proto-gated** matches the protos first and opens a family only when its proto is a candidate.

- **The answers are `all`'s.** 0 of 3,200 top answers differ, over 18 arms, and every arm holds `all`'s
  patterns. 2,793 variations were rebuilt from their proto and their difference, under both alignments.
- **A variation is still a record.** Storing differences changes what a record costs, not how many there are.
  Only not storing changes the number (section 2).
- **What it saves depends on how much of the data is near copies.** With the differences in place of the
  variations, under `similarity:0.8` the node is 39% of its JSON bytes on the HDFS logs, 42% on the loan
  applications and 99% on the shell sessions. Over all arms: 39% to 100%.
- **The first learned member is as good a base as any.** Of the 16 arms that have variations, the differences
  are larger in 12 and smaller in 0 when they are taken from the most learned member (+0% to +38%), and larger
  in 6 and smaller in 5 when they are taken from the medoid (-7% to +12%). **Reasoning:** a member joined its
  family for being close to the first learned one, so a family is centred on that member by construction. The
  pilot's families were noisy copies of a clean pattern that was rarely the first to arrive, and there the
  medoid was the smaller base.
- **The matcher's alignment against a longest common subsequence:** its differences are smaller in 7 of those
  arms and larger in 1.
- **What a prediction reads.** At 0.1 the matcher keeps 20% to 99% of the node as candidates. A family bound
  returns more rows than KATO's bound returns today on 8 of the 9 data sets. Matching the protos first changed
  no more than 1 of a data set's top answers at 0.1, and no more than 10 at 0.3.

## 4. What a node sends up

### 4.1 The experiment

Where one node's pattern names are another node's symbols, the node above learns one symbol for each pattern
the node below learned. With families the node below has more to say about a pattern than its name: which
proto it belongs to, and how it differs from that proto. The question is whether saying so helps the node
above.

Two nodes. Every learned sequence is cut into chunks of 8 events. The **lower node** learns each chunk through
a gate and keeps every chunk, as a proto or as a variation of one. The **upper node** learns, for each
sequence, one pattern of one event for each chunk, at most 8 chunks to a pattern. What that event holds is the
**scheme**:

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
hold a second reading, with the entries added up by proto first. It is not used here. Two measures compare the
answer with the chunk that followed. **Exact:** it is that chunk. **Closeness:** twice the longest common
subsequence of the two chunks over their lengths together, 1 for equal chunks and 0 for no answer.

`member` under `top1` is what a hierarchy of KATO nodes does today, and every other cell is compared with it
query by query.

### 4.2 The lower node

| Data set | Gate | Chunks learned | Distinct chunks | Protos + variations | Chunks learned that are variations | In a variation's difference: splices; items; changes | Queries; whose next chunk the lower node holds; with a context chunk it does not hold |
|---|---|---|---|---|---|---|---|
| BPI 2012 loan applications | `similarity:0.75` | 3,002 | 531 | 108 + 423 | 62% | 1.9; 4.7; 2.8 | 200; 176; 12 |
| HDFS server logs | `similarity:0.75` | 2,892 | 283 | 55 + 228 | 62% | 2.0; 4.8; 2.8 | 200; 185; 16 |
| UNIX shell sessions | `similarity:0.75` | 3,251 | 2,786 | 1,614 + 1,172 | 44% | 2.1; 5.5; 3.4 | 200; 26; 189 |
| Sepsis hospital pathways | `similarity:0.75` | 1,764 | 860 | 117 + 743 | 85% | 2.1; 5.1; 2.7 | 149; 72; 44 |
| WikiText-2 sentences | `similarity:0.75` | 3,586 | 3,545 | 3,478 + 67 | 3% | 1.4; 3.2; 2.1 | 200; 4; 200 |
| Bach chorales | `similarity:0.75` | 320 | 317 | 252 + 65 | 20% | 2.4; 5.9; 3.4 | 12; 0; 12 |
| BPI 2012 loan applications | `evidence_ratio_whole:0.5` | 3,002 | 531 | 209 + 322 | 46% | 1.6; 3.3; 1.9 | 200; 176; 12 |
| HDFS server logs | `evidence_ratio_whole:0.5` | 2,892 | 283 | 141 + 142 | 72% | 1.6; 3.3; 2.1 | 200; 185; 16 |
| UNIX shell sessions | `evidence_ratio_whole:0.5` | 3,251 | 2,786 | 2,452 + 334 | 14% | 1.6; 3.5; 2.0 | 200; 26; 189 |
| Sepsis hospital pathways | `evidence_ratio_whole:0.5` | 1,764 | 860 | 539 + 321 | 50% | 1.5; 3.0; 1.7 | 149; 72; 44 |
| WikiText-2 sentences | `evidence_ratio_whole:0.5` | 3,586 | 3,545 | 3,515 + 30 | 1% | 1.4; 3.3; 2.0 | 200; 4; 200 |
| Bach chorales | `evidence_ratio_whole:0.5` | 320 | 317 | 302 + 15 | 5% | 1.6; 3.2; 1.9 | 12; 0; 12 |

- **Families form where the data repeats.** Under `similarity:0.75`, 62% of the chunks learned from the loan
  applications are variations, 62% of those from the HDFS logs and 3% of those from WikiText-2: of its 3,545
  distinct chunks of eight tokens, 67 are a near copy of another.
- **A difference is small.** A variation differs from its proto by 1.4 to 2.4 splices on average, and by 3.2
  to 5.9 items.
- **How many of the queries are new to the lower node differs by data set:** 6% of the loan applications'
  queries have a context chunk it does not hold, and 94% of the shell sessions'. Those are the queries a
  family could help with.
- **`member` does not depend on the gate.** Every chunk is kept whatever the gate, so what a node sends up
  today gives the same answers in both halves of every table below.
- **Every variation is rebuilt from its proto and its event alone,** under each of the three schemes that
  carry the difference: 11,586 rebuilds.

### 4.3 Answers

Each cell: exact answers; mean closeness. The number of queries is beside the data set's name.

Lower node learned through `similarity:0.75`:

| Scheme | Mode | BPI 2012 (200) | HDFS (200) | UNIX (200) | Sepsis (149) | WikiText-2 (200) | Bach (12) |
|---|---|---|---|---|---|---|---|
| `member` | `top1` | 52; 0.719 | 110; 0.894 | 0; 0.477 | 3; 0.575 | 0; 0.317 | 0; 0.517 |
| `member` | `top5` | 35; 0.633 | 100; 0.863 | 2; 0.495 | 3; 0.559 | 0; 0.370 | 0; 0.494 |
| `family` | `top1` | 25; 0.623 | 90; 0.852 | 0; 0.483 | 0; 0.615 | 0; 0.316 | 0; 0.495 |
| `family` | `top5` | 22; 0.584 | 90; 0.835 | 2; 0.513 | 2; 0.637 | 0; 0.372 | 0; 0.500 |
| `family` | `recognized` | 25; 0.625 | 90; 0.851 | 0; 0.479 | 0; 0.618 | 0; 0.316 | 0; 0.495 |
| `family+member` | `top1` | 49; 0.710 | 111; 0.894 | 0; 0.480 | 3; 0.569 | 0; 0.317 | 0; 0.506 |
| `family+member` | `top5` | 32; 0.640 | 104; 0.871 | 1; 0.495 | 5; 0.540 | 0; 0.378 | 0; 0.528 |
| `family+member` | `recognized` | 50; 0.704 | 110; 0.883 | 0; 0.476 | 3; 0.578 | 0; 0.317 | 0; 0.506 |
| `family+difference` | `top1` | 48; 0.710 | 110; 0.894 | 0; 0.488 | 3; 0.571 | 0; 0.317 | 0; 0.506 |
| `family+difference` | `top5` | 33; 0.654 | 100; 0.858 | 1; 0.512 | 3; 0.559 | 0; 0.378 | 0; 0.500 |
| `family+difference` | `recognized` | 49; 0.713 | 109; 0.882 | 0; 0.481 | 3; 0.582 | 0; 0.317 | 0; 0.506 |
| `family+splices` | `top1` | 51; 0.709 | 111; 0.892 | 0; 0.485 | 3; 0.575 | 0; 0.332 | 0; 0.517 |
| `family+splices` | `top5` | 23; 0.603 | 97; 0.858 | 1; 0.507 | 2; 0.529 | 0; 0.377 | 0; 0.505 |
| `family+splices` | `recognized` | 51; 0.707 | 110; 0.883 | 0; 0.463 | 3; 0.579 | 0; 0.332 | 0; 0.494 |
| `family+items` | `top1` | 52; 0.713 | 111; 0.891 | 0; 0.480 | 3; 0.571 | 0; 0.337 | 0; 0.472 |
| `family+items` | `top5` | 16; 0.590 | 93; 0.854 | 0; 0.507 | 2; 0.510 | 0; 0.365 | 0; 0.494 |
| `family+items` | `recognized` | 52; 0.708 | 111; 0.880 | 0; 0.466 | 3; 0.569 | 0; 0.337 | 0; 0.450 |
| `family+changes` | `top1` | 44; 0.698 | 108; 0.895 | 0; 0.490 | 0; 0.552 | 0; 0.321 | 0; 0.517 |
| `family+changes` | `top5` | 22; 0.612 | 96; 0.849 | 1; 0.507 | 2; 0.543 | 0; 0.375 | 0; 0.489 |
| `family+changes` | `recognized` | 43; 0.694 | 110; 0.895 | 0; 0.477 | 0; 0.566 | 0; 0.321 | 0; 0.517 |
| `family+member+changes` | `top1` | 51; 0.713 | 111; 0.893 | 0; 0.490 | 3; 0.557 | 0; 0.321 | 0; 0.472 |
| `family+member+changes` | `top5` | 28; 0.615 | 99; 0.858 | 0; 0.501 | 4; 0.510 | 0; 0.363 | 0; 0.489 |
| `family+member+changes` | `recognized` | 52; 0.713 | 110; 0.887 | 0; 0.474 | 3; 0.545 | 0; 0.321 | 0; 0.472 |

Lower node learned through `evidence_ratio_whole:0.5`:

| Scheme | Mode | BPI 2012 (200) | HDFS (200) | UNIX (200) | Sepsis (149) | WikiText-2 (200) | Bach (12) |
|---|---|---|---|---|---|---|---|
| `member` | `top1` | 52; 0.719 | 110; 0.894 | 0; 0.477 | 3; 0.575 | 0; 0.317 | 0; 0.517 |
| `member` | `top5` | 35; 0.633 | 100; 0.863 | 2; 0.495 | 3; 0.559 | 0; 0.370 | 0; 0.494 |
| `family` | `top1` | 33; 0.660 | 95; 0.873 | 0; 0.480 | 3; 0.627 | 0; 0.317 | 0; 0.517 |
| `family` | `top5` | 25; 0.611 | 94; 0.860 | 2; 0.506 | 4; 0.617 | 0; 0.373 | 0; 0.494 |
| `family` | `recognized` | 31; 0.654 | 96; 0.874 | 0; 0.471 | 3; 0.628 | 0; 0.317 | 0; 0.517 |
| `family+member` | `top1` | 49; 0.712 | 110; 0.894 | 0; 0.480 | 3; 0.567 | 0; 0.317 | 0; 0.506 |
| `family+member` | `top5` | 30; 0.624 | 102; 0.871 | 1; 0.513 | 2; 0.519 | 0; 0.374 | 0; 0.500 |
| `family+member` | `recognized` | 50; 0.705 | 110; 0.888 | 0; 0.470 | 3; 0.564 | 0; 0.317 | 0; 0.506 |
| `family+difference` | `top1` | 50; 0.712 | 110; 0.894 | 0; 0.483 | 3; 0.565 | 0; 0.317 | 0; 0.506 |
| `family+difference` | `top5` | 32; 0.623 | 101; 0.868 | 1; 0.511 | 3; 0.551 | 0; 0.374 | 0; 0.500 |
| `family+difference` | `recognized` | 50; 0.704 | 111; 0.892 | 0; 0.479 | 3; 0.569 | 0; 0.317 | 0; 0.506 |
| `family+splices` | `top1` | 50; 0.712 | 110; 0.894 | 0; 0.479 | 3; 0.565 | 0; 0.317 | 0; 0.506 |
| `family+splices` | `top5` | 25; 0.609 | 104; 0.869 | 1; 0.519 | 3; 0.526 | 0; 0.374 | 0; 0.517 |
| `family+splices` | `recognized` | 51; 0.709 | 108; 0.886 | 0; 0.481 | 3; 0.567 | 0; 0.317 | 0; 0.506 |
| `family+items` | `top1` | 51; 0.710 | 110; 0.893 | 0; 0.485 | 3; 0.574 | 0; 0.317 | 0; 0.506 |
| `family+items` | `top5` | 25; 0.601 | 108; 0.868 | 1; 0.520 | 2; 0.518 | 0; 0.371 | 0; 0.517 |
| `family+items` | `recognized` | 52; 0.705 | 108; 0.884 | 0; 0.476 | 3; 0.578 | 0; 0.317 | 0; 0.506 |
| `family+changes` | `top1` | 45; 0.698 | 104; 0.889 | 0; 0.485 | 1; 0.569 | 0; 0.319 | 0; 0.506 |
| `family+changes` | `top5` | 38; 0.650 | 92; 0.853 | 1; 0.522 | 4; 0.548 | 0; 0.374 | 0; 0.517 |
| `family+changes` | `recognized` | 44; 0.689 | 104; 0.885 | 0; 0.484 | 1; 0.570 | 0; 0.319 | 0; 0.506 |
| `family+member+changes` | `top1` | 50; 0.709 | 110; 0.894 | 0; 0.488 | 3; 0.552 | 0; 0.319 | 0; 0.506 |
| `family+member+changes` | `top5` | 40; 0.649 | 101; 0.874 | 1; 0.521 | 3; 0.513 | 0; 0.369 | 0; 0.517 |
| `family+member+changes` | `recognized` | 51; 0.702 | 109; 0.886 | 0; 0.486 | 3; 0.554 | 0; 0.319 | 0; 0.506 |

### 4.4 Against what a node sends up today

Each cell against `member` under `top1`, query by query, over the 6 data sets together. **Gained, lost:** the
queries only that cell, or only `member`, answers with the exact chunk. **Closer, less close:** the queries
whose answer is closer to the chunk that followed, or less close.

Lower node learned through `similarity:0.75`:

| Scheme | Mode | All 961 queries: exact gained, lost (p) | Closer, less close (p) | Mean closeness, change | The 473 with a context chunk the lower node does not hold: exact gained, lost (p) | Closer, less close (p) | Mean closeness, change |
|---|---|---|---|---|---|---|---|
| `member` | `top5` | 11, 36 (<0.001) | 231, 296 (0.005) | -0.012 | 4, 2 (0.688) | 173, 135 (0.035) | +0.035 |
| `family` | `top1` | 1, 51 (<0.001) | 142, 224 (<0.001) | -0.022 | 0, 3 (0.250) | 61, 61 (1.000) | -0.002 |
| `family` | `top5` | 7, 56 (<0.001) | 262, 336 (0.003) | -0.012 | 3, 4 (1.000) | 179, 146 (0.076) | +0.033 |
| `family` | `recognized` | 1, 51 (<0.001) | 156, 239 (<0.001) | -0.022 | 0, 3 (0.250) | 74, 77 (0.871) | -0.003 |
| `family+member` | `top1` | 1, 3 (0.625) | 46, 47 (1.000) | -0.002 | 1, 1 (1.000) | 23, 10 (0.035) | +0.003 |
| `family+member` | `top5` | 10, 33 (0.001) | 224, 283 (0.010) | -0.010 | 3, 3 (1.000) | 171, 130 (0.021) | +0.035 |
| `family+member` | `recognized` | 3, 5 (0.727) | 84, 103 (0.188) | -0.005 | 1, 2 (1.000) | 59, 60 (1.000) | -0.000 |
| `family+difference` | `top1` | 1, 5 (0.219) | 59, 56 (0.852) | -0.000 | 1, 1 (1.000) | 30, 14 (0.023) | +0.004 |
| `family+difference` | `top5` | 6, 34 (<0.001) | 236, 273 (0.110) | -0.004 | 3, 3 (1.000) | 177, 133 (0.014) | +0.041 |
| `family+difference` | `recognized` | 3, 7 (0.344) | 91, 112 (0.160) | -0.002 | 1, 3 (0.625) | 62, 65 (0.859) | +0.002 |
| `family+splices` | `top1` | 2, 2 (1.000) | 63, 57 (0.648) | +0.002 | 2, 1 (1.000) | 37, 18 (0.014) | +0.010 |
| `family+splices` | `top5` | 6, 48 (<0.001) | 211, 303 (<0.001) | -0.020 | 1, 3 (0.625) | 167, 126 (0.019) | +0.034 |
| `family+splices` | `recognized` | 3, 4 (1.000) | 96, 122 (0.090) | -0.004 | 1, 2 (1.000) | 70, 77 (0.621) | +0.000 |
| `family+items` | `top1` | 3, 2 (1.000) | 77, 71 (0.681) | +0.002 | 2, 1 (1.000) | 51, 32 (0.048) | +0.013 |
| `family+items` | `top5` | 4, 58 (<0.001) | 213, 331 (<0.001) | -0.030 | 1, 3 (0.625) | 169, 137 (0.076) | +0.026 |
| `family+items` | `recognized` | 4, 3 (1.000) | 118, 128 (0.566) | -0.005 | 1, 1 (1.000) | 89, 85 (0.820) | +0.001 |
| `family+changes` | `top1` | 4, 17 (0.007) | 102, 128 (0.099) | -0.004 | 1, 3 (0.625) | 53, 44 (0.417) | +0.005 |
| `family+changes` | `top5` | 7, 51 (<0.001) | 218, 333 (<0.001) | -0.019 | 4, 5 (1.000) | 163, 139 (0.186) | +0.033 |
| `family+changes` | `recognized` | 6, 18 (0.023) | 134, 165 (0.083) | -0.006 | 2, 3 (1.000) | 83, 78 (0.753) | +0.003 |
| `family+member+changes` | `top1` | 1, 1 (1.000) | 76, 79 (0.872) | -0.001 | 1, 1 (1.000) | 51, 35 (0.105) | +0.008 |
| `family+member+changes` | `top5` | 9, 43 (<0.001) | 205, 321 (<0.001) | -0.025 | 4, 3 (1.000) | 164, 139 (0.168) | +0.029 |
| `family+member+changes` | `recognized` | 2, 2 (1.000) | 100, 132 (0.042) | -0.008 | 0, 2 (0.500) | 74, 83 (0.523) | -0.004 |

Lower node learned through `evidence_ratio_whole:0.5`:

| Scheme | Mode | All 961 queries: exact gained, lost (p) | Closer, less close (p) | Mean closeness, change | The 473 with a context chunk the lower node does not hold: exact gained, lost (p) | Closer, less close (p) | Mean closeness, change |
|---|---|---|---|---|---|---|---|
| `member` | `top5` | 11, 36 (<0.001) | 231, 296 (0.005) | -0.012 | 4, 2 (0.688) | 173, 135 (0.035) | +0.035 |
| `family` | `top1` | 4, 38 (<0.001) | 98, 148 (0.002) | -0.008 | 0, 1 (1.000) | 30, 28 (0.896) | +0.002 |
| `family` | `top5` | 10, 50 (<0.001) | 250, 315 (0.007) | -0.006 | 4, 2 (0.688) | 176, 134 (0.020) | +0.038 |
| `family` | `recognized` | 5, 40 (<0.001) | 105, 171 (<0.001) | -0.011 | 0, 2 (0.500) | 36, 46 (0.320) | -0.002 |
| `family+member` | `top1` | 0, 3 (0.250) | 31, 45 (0.135) | -0.003 | 0, 1 (1.000) | 13, 18 (0.473) | +0.000 |
| `family+member` | `top5` | 6, 36 (<0.001) | 234, 290 (0.016) | -0.014 | 2, 2 (1.000) | 180, 128 (0.004) | +0.037 |
| `family+member` | `recognized` | 2, 4 (0.688) | 38, 73 (0.001) | -0.008 | 0, 2 (0.500) | 18, 41 (0.004) | -0.010 |
| `family+difference` | `top1` | 0, 2 (0.500) | 40, 47 (0.520) | -0.002 | 0, 0 (1.000) | 15, 14 (1.000) | +0.002 |
| `family+difference` | `top5` | 7, 35 (<0.001) | 238, 283 (0.054) | -0.011 | 2, 2 (1.000) | 178, 124 (0.002) | +0.039 |
| `family+difference` | `recognized` | 3, 4 (1.000) | 51, 71 (0.085) | -0.005 | 1, 2 (1.000) | 25, 32 (0.427) | -0.002 |
| `family+splices` | `top1` | 0, 2 (0.500) | 40, 56 (0.125) | -0.003 | 0, 1 (1.000) | 19, 24 (0.542) | -0.000 |
| `family+splices` | `top5` | 8, 40 (<0.001) | 234, 289 (0.018) | -0.015 | 3, 2 (1.000) | 177, 120 (0.001) | +0.040 |
| `family+splices` | `recognized` | 2, 5 (0.453) | 57, 83 (0.034) | -0.004 | 0, 3 (0.250) | 35, 45 (0.314) | -0.000 |
| `family+items` | `top1` | 0, 1 (1.000) | 52, 60 (0.509) | -0.001 | 0, 0 (1.000) | 27, 25 (0.890) | +0.002 |
| `family+items` | `top5` | 9, 38 (<0.001) | 225, 300 (0.001) | -0.019 | 4, 2 (0.688) | 174, 127 (0.008) | +0.037 |
| `family+items` | `recognized` | 3, 5 (0.727) | 66, 94 (0.032) | -0.005 | 1, 3 (0.625) | 41, 51 (0.348) | -0.002 |
| `family+changes` | `top1` | 1, 16 (<0.001) | 72, 98 (0.055) | -0.004 | 0, 1 (1.000) | 31, 26 (0.597) | +0.004 |
| `family+changes` | `top5` | 12, 42 (<0.001) | 235, 291 (0.016) | -0.006 | 4, 3 (1.000) | 177, 122 (0.002) | +0.047 |
| `family+changes` | `recognized` | 2, 18 (<0.001) | 81, 122 (0.005) | -0.007 | 0, 2 (0.500) | 40, 42 (0.912) | +0.001 |
| `family+member+changes` | `top1` | 0, 2 (0.500) | 53, 73 (0.090) | -0.003 | 0, 1 (1.000) | 29, 30 (1.000) | +0.002 |
| `family+member+changes` | `top5` | 9, 29 (0.002) | 228, 268 (0.080) | -0.008 | 2, 1 (1.000) | 177, 126 (0.004) | +0.038 |
| `family+member+changes` | `recognized` | 2, 4 (0.688) | 64, 98 (0.009) | -0.006 | 0, 2 (0.500) | 39, 46 (0.515) | +0.000 |

A difference is taken as found when it holds under both gates (section 5, item 4). The figures below are
gained and lost, or closer and less close, under `similarity:0.75` and then under `evidence_ratio_whole:0.5`.

- **The proto's name alone loses answers.** Under `top1`, `family` gained and lost 1 and 51 (p < 0.001), and 4
  and 38 (p < 0.001). One symbol for a whole family does not say which member came.
- **With the member's name or the stored difference beside it, the answers are `member`'s.** Under `top1`:
  `family+member` 1 and 3 (p = 0.625), and 0 and 3 (p = 0.250); `family+difference` 1 and 5 (p = 0.219), and 0
  and 2 (p = 0.500); `family+splices` 2 and 2 (p = 1.000), and 0 and 2 (p = 0.500); `family+items` 3 and 2 (p
  = 1.000), and 0 and 1 (p = 1.000).
- **In parts and without positions, the difference loses answers.** `family+changes` under `top1`: 4 and 17 (p
  = 0.007), and 1 and 16 (p < 0.001). With the member's name beside the same symbols, `family+member+changes`,
  the answers are `member`'s again: 1 and 1 (p = 1.000), and 0 and 2 (p = 0.500).
- **A family did not help where it could help most.** Among the queries with a context chunk the lower node
  does not hold, the answers of `family+member` under `top1` were closer and less close in 23 and 10 (p =
  0.035), and in 13 and 18 (p = 0.473); those of `family+difference` in 30 and 14 (p = 0.023), and in 15 and
  14 (p = 1.000); those of `family+splices` in 37 and 18 (p = 0.014), and in 19 and 24 (p = 0.542). What shows
  under the first gate does not show under the second, and it is small: the mean closeness of those answers
  changes by +0.004 and +0.002.
- **What a learn would return is no better than the nearest stored chunk.** Under `recognized`, a chunk the
  lower node never learned is sent up as the proto the gate chose with the chunk's own difference. Against
  `member`, `family+difference` was then closer and less close in 91 and 112 (p = 0.160), and in 51 and 71 (p
  = 0.085); `family+member` in 84 and 103 (p = 0.188), and in 38 and 73 (p = 0.001).
- **An ensemble costs exact answers, and helps where the lower node has not seen a chunk.** `member` under
  `top5` gained and lost 11 and 36 exact answers (p < 0.001), and every scheme under `top5` lost more than it
  gained. Among the queries with a context chunk the lower node does not hold, the answers of `member` under
  `top5` were closer and less close in 173 and 135 (p = 0.035), and every other scheme under `top5` leans the
  same way under both gates. **Reasoning:** the names of five stored chunks recall more patterns above than
  the name of one. That costs where the one name was right, and it helps where there was no right name to
  send.

### 4.5 What it costs

| Scheme | `similarity:0.75`: symbols in the upper node, `member` = 1 | `similarity:0.75`: candidates for a query, `member` = 1 | `similarity:0.75`: stored chunks one event stands for | `evidence_ratio_whole:0.5`: symbols in the upper node, `member` = 1 | `evidence_ratio_whole:0.5`: candidates for a query, `member` = 1 | `evidence_ratio_whole:0.5`: stored chunks one event stands for |
|---|---|---|---|---|---|---|
| `family` | 0.4 to 1.0 | 0.9 to 3.7 | 1.0 to 7.4 | 0.7 to 1.0 | 1.1 to 2.7 | 1.0 to 2.5 |
| `family+member` | 1.0 to 2.0 | 1.2 to 7.7 | 1.0 to 1.0 | 1.0 to 1.6 | 1.1 to 3.8 | 1.0 to 1.0 |
| `family+difference` | 1.0 to 2.0 | 1.3 to 7.7 | 1.0 to 1.0 | 1.0 to 1.6 | 1.1 to 3.9 | 1.0 to 1.0 |
| `family+splices` | 1.0 to 2.9 | 1.4 to 13.7 | 1.0 to 1.0 | 1.0 to 1.9 | 1.1 to 7.5 | 1.0 to 1.0 |
| `family+items` | 1.1 to 5.4 | 1.5 to 21.0 | 1.0 to 1.0 | 1.0 to 2.9 | 1.0 to 10.8 | 1.0 to 1.0 |
| `family+changes` | 1.0 to 3.3 | 1.3 to 26.8 | 1.0 to 1.2 | 1.0 to 2.1 | 1.1 to 10.9 | 1.0 to 1.1 |
| `family+member+changes` | 1.1 to 4.4 | 1.3 to 24.1 | 1.0 to 1.0 | 1.0 to 2.7 | 1.1 to 11.7 | 1.0 to 1.0 |

- **Every scheme that says more costs more.** Under `similarity:0.75`, the upper node holds 1.0 to 2.0 times
  `member`'s symbols with `family+member` or `family+difference`, 1.0 to 2.9 times with `family+splices` and
  1.1 to 5.4 times with `family+items`.
- **A query then matches more patterns above.** The upper node's matcher keeps 1.2 to 7.7 times `member`'s
  candidates with `family+member`, and 1.5 to 21.0 times with `family+items`. **Reasoning:** a proto's name is
  in every pattern above that holds any member of its family, so an event that carries it recalls them all.
  That is what a family signal is for, and it is also its price.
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
   name cannot say that. On these data sets the answers did not change beyond chance (4.4), and the cost rose
   (4.5).
3. **The event can be built without the name.** A node whose patterns keep their content names can return,
   beside a pattern's name, the name of its proto and its stored difference. What goes up is then a choice of
   the application, and every scheme of this section was built that way.
4. **A name made of the proto's name and a difference depends on three things a content name does not.** A
   content name is the same for the same sequence in every node and in every order of learning. The other name
   changes with:
   - **the proto the sequence met.** That depends on the order of learning: as few as 34% of the protos are
     the same when a data set is learned backwards (2.1). With two sessions learning into one node it depends
     on timing, and the same sequence could have different names in two runs of the same data;
   - **the base of its family.** If a family is later given another base, every name of the family changes,
     and so does every pattern above that learned one;
   - **the alignment.** Two patterns have more than one difference: the matcher's and a longest common
     subsequence's are of unequal size in 8 of the 16 arms that have variations (3). A change to the alignment
     would change names.
5. **Reading back is exact either way.** A content name is read back through the node, which rebuilds the
   variation from its proto. A name that carries the difference can be read back from the proto alone.
6. **The check on stored names would have to be widened** for a name that is not forty hexadecimal characters
   ([the pilot](../pilot/notes.md), section 4.4). That is a matter of the present code, not of the design.

## 5. What this does not show

1. **No ground truth for a gate.** Section 1.
2. **Small nodes.** At most 1,000 learned sequences. The largest node holds 1,000 patterns and the largest
   lower node 3,545 chunks. A family signal may matter more, or less, in a node of millions.
3. **One query shape for each experiment.** Five events and the next one in section 2. The first chunks and
   the next one in section 4.
4. **Many comparisons.** Section 4.4 holds 176 sign tests. About one in twenty would fall under 0.05 by chance
   alone. A difference is taken as found when it holds under both gates.
5. **One chunk size (8 events), two gates, two nodes.** No third node. The node above always learned one event
   for a chunk: it was shown an ensemble only when asked, never when learning.
6. **In process.** KATO's matcher and scores, not a running service. No ClickHouse or Redis bytes, no request
   times, and the upper node's candidates are counted, not timed.
7. **Not run:** a gate inside KATO; emotives and metadata; vectors; a changed base in a live node.

## 6. Files

`run.json` beside this file holds the settings, the KATO code the run was made with, a SHA-256 of each result
file and of each data file that was read. To run everything again and rebuild this file:

```bash
python -m benchmarks.variation_learning.run --suite real --data DATA --tutorials TUTORIALS --fresh
python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/real
```

`DATA` and `TUTORIALS` are described in [the harness](../../../variation_learning/README.md).
