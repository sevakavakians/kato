# Gated learning and variation patterns: a study harness

A learn stores the short-term memory as a pattern, whatever the node already
holds. Where each learned sequence differs a little from the last, nearly every
learn is a new pattern and the node grows with its data.

This harness asks what would change if a learn looked first:

1. **A gate.** Which number, read from a prediction of the STM against the node,
   says that a stored pattern already explains the STM?
2. **What the learn does when the gate fires.** It can leave the STM out, or keep
   it as a **variation**: its difference from the stored pattern, under its own
   name and with its own frequency.

**KATO has no gate and no variations.** This is a study of a possible feature.
Nothing in `kato/` is changed by it, and nothing here is part of a release. The
design it was made for is
[ADR-003](../../docs/architecture-decisions/ADR-003-gated-learning-and-variations.md),
which is a proposal.

Three runs are kept, each with the notes built from its result files:

- **The pilot**, on generated data, where the generator knows which sequences are copies of one another:
  [results/variation_learning/pilot/notes.md](../results/variation_learning/pilot/notes.md).
- **The real suite**, on nine public data sets:
  [results/variation_learning/real/notes.md](../results/variation_learning/real/notes.md). It adds a third
  question: what should a node send up to the node that learns from it?
- **The design suite**, on the same nine data sets:
  [results/variation_learning/design/notes.md](../results/variation_learning/design/notes.md). It asks what
  a design of the feature has to know: whether a guard or later learning brings back what a gate loses, what
  a learn costs under each name a variation could have, what a prediction matches through the protos, and
  what a pattern takes in ClickHouse and in Redis.

## Running it

Everything runs in process, from the repository root, in the Python environment
of the tests (`requirements.lock`). No service is asked and nothing is
downloaded.

```bash
python -m benchmarks.variation_learning.run        # every experiment, then run.json
python -m benchmarks.variation_learning.report     # notes.md, built from the result files
```

The whole run takes about three quarters of an hour on two cores. A result file
that is already there is kept, so a stopped run goes on where it stopped;
`--fresh` runs everything again. Each experiment also runs alone:

```bash
python -m benchmarks.variation_learning.cases OUT.json
python -m benchmarks.variation_learning.separation OUT.json.gz --patterns 600 --noise 5
python -m benchmarks.variation_learning.feedback OUT.json --patterns 300 --seed 20270101 \
    --arms all,count:similarity:0.9,variation:evidence_ratio_whole:0.65
```

The real suite reads data that is not in this repository:

```bash
python -m benchmarks.variation_learning.run --suite real --data DATA --tutorials TUTORIALS   # about three hours
python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/real

python -m benchmarks.variation_learning.feedback OUT.json --source hdfs --data DATA --learn 1000
python -m benchmarks.variation_learning.order OUT.json --source hdfs --data DATA --learn 1000
python -m benchmarks.variation_learning.hierarchy OUT.json --source hdfs --data DATA --learn 1000 \
    --gate similarity:0.75
```

The design suite reads the same data:

```bash
python -m benchmarks.variation_learning.run --suite design --data DATA --tutorials TUTORIALS   # about one hour
python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/design

python -m benchmarks.variation_learning.guard OUT.json --source credit --data DATA --tutorials TUTORIALS
python -m benchmarks.variation_learning.online OUT.json --source hdfs --data DATA
python -m benchmarks.variation_learning.naming OUT.json --source hdfs --data DATA
python -m benchmarks.variation_learning.search OUT.json --source hdfs --data DATA
python -m benchmarks.variation_learning.layout OUT.json --source hdfs --data DATA    # needs chdb, see below
```

`DATA` is a folder with one folder for each of the ranking benchmark's seven
data sets. That benchmark's code downloads each file there on first use, about
195 MB in all, and checks it against its pin
([ranking/README.md](../ranking/README.md) has the sources and licences).
`TUTORIALS` is a checkout of
[kato-tutorials](https://github.com/sevakavakians/kato-tutorials), which holds
the two tables.

## The node

`node.py` is a node that calls KATO's own code. Matching is
`InformationExtractor.extract_prediction_info`, the prediction object is
`Prediction`, and every score is `score_ensemble`. Only the stores are replaced:
dicts instead of ClickHouse and Redis, holding the counters a learn keeps.

A study has to build a node thousands of times and take it apart, which a
service cannot offer at that rate. The price is that nothing here measures a
request: no ClickHouse query, no Redis read, no serialisation. Bytes on disk
are measured by one experiment only, `layout.py`, in an engine of its own.
The unit tests hold this node to the worked examples of
[docs/research/bayesian-framework-for-kato.md](../../docs/research/bayesian-framework-for-kato.md).

## The data

`stream.py` takes the ranking benchmark's generator
([ranking/README.md](../ranking/README.md)): a library of distinct sequences of
2 to 100 events built from shared motifs, with Zipf-distributed symbols and
pattern frequencies. That benchmark learns each occurrence as it is. Here every
learned occurrence goes through the generator's noise channel first: with a
probability of 5%, a symbol is dropped, gains a random symbol before it, or is
replaced by a random symbol. Most occurrences of a library pattern then differ
from each other in a symbol or two, so nearly every learn is a new pattern.

The generator knows which library pattern each occurrence came from. A stored
pattern is a **true variant** of another when both came from the same one. That
is the ground truth of every figure about the gate.

`real.py` reads nine public data sets as sequences a node can learn: the
ranking benchmark's seven (server logs, click streams, text, a loan process,
hospital pathways, chorales, shell sessions) and two tables from kato-tutorials
(credit default, customer churn). A row of a table is one pattern of two events:
every field as a symbol, then the outcome. Real data has no generator to say
which sequences are copies, so it can be asked what a gate does to a node's
answers and to its size, and not whether the gate chose well.

## The gate values

`gates.py`. Each is read from fields a prediction already has and from the
node's symbol counts. None is a field of the prediction object.

| Name | What it is |
|---|---|
| `evidence_ratio` | `bayesian_likelihood` divided by the weight of evidence the STM would earn against a pattern identical to itself |
| `evidence_ratio_whole` | The same, with the symbols of the pattern in `past` and `future` charged as missing |
| `odds_ratio` | `good_odds` divided by the same quantity: the prior added |
| `similarity` | The prediction's own `similarity`: the control |
| `information_similarity` | `similarity` with each symbol counted by its bits: twice the bits matched over the bits of the STM plus the bits of the whole pattern |
| `information_coverage` | Bits of the matched symbols over bits of the STM's symbols |
| `information_dice` | Twice the bits matched over the bits of the STM plus the bits of `present` |
| `bayesian_posterior` | Of the candidate with the highest `good_odds` |
| `one_minus_chance` | 1 - `chance_posterior` of the request |
| `good_odds` | Of the candidate with the highest `good_odds`, in bits |

A threshold is a number up to 1 for every value but `good_odds`, whose
threshold is a number of bits.

Among the candidates, the gate takes the one with the highest value, then the
highest `good_odds`, then the name that sorts last, and fires when that value
reaches the threshold. That is a total order, so the choice does not depend on
the order the candidates arrive in.

## The experiments

**`cases.py`: controlled cases.** One learned pattern of 20 symbols, and known
differences from it presented as the STM: a replaced, dropped or inserted
symbol, a different ending, half of the pattern, the pattern shifted. It shows
how each value reads a difference whose size is known.

**`separation.py`: true variants against different patterns.** A noisy stream is
learned in order. Before each new sequence is learned it is presented as the
STM, and each gate value picks its best candidate. A threshold then has a
precision (the share of the sequences it fires on whose candidate is a true
variant) and a recall (the share of the sequences with a true variant stored
that it sends to one).

**`feedback.py`: a node that learns through a gate.** The same stream, learned by
each arm, then the same next-event queries asked of each arm's node.

| Arm | When the gate fires |
|---|---|
| `all` | No gate: every sequence is its own pattern, as KATO learns |
| `oracle` | No gate: the clean library pattern of each occurrence is learned instead |
| `count:<value>:<threshold>` | The STM is not stored; the chosen pattern is learned once more |
| `drop:<value>:<threshold>` | The STM is not stored and nothing is counted |
| `cleanfirst_count:...` | As `count`, on a stream whose first occurrence of each library pattern is the clean one |
| `variation:<value>:<threshold>` | The STM is kept as a variation of the chosen pattern |

A `count` arm can carry **guards**, written after the mode: `count+end:...`,
`count+wrong:...`, `count+end+wrong:...` (`guard.py` says what each protects).

`learn_stream(..., bounded=True)` asks the gate only about the patterns that
could reach its threshold (`gates.reach`), which changes what a gate pass
matches and not what it decides. A test learns streams both ways and compares
the nodes. The design suite learns every arm that way.

In a `variation` arm the gate is asked against **protos** only: the patterns
that are not themselves variations. A proto and its variations are a **family**.
A variation keeps its own name, its own frequency and its share of the node's
counts, so the node holds what `all` holds. What changes is how its content
could be stored, and that is what those arms measure: the size of every
variation as a delta, which member of a family the deltas are best taken from,
what a prediction would have to read and match, and whether the ensemble's sums
can be taken family by family.

**`hierarchy.py`: what a node sends up.** Two nodes. Every learned sequence is
cut into chunks of eight events. The lower node learns each chunk and keeps it
as a proto or as a variation of one. The upper node learns one event for each
chunk, and what that event holds is the scheme under test:

| Scheme | The event the upper node learns for a chunk |
|---|---|
| `member` | The chunk's own name: what a node returns today |
| `family` | The name of the chunk's proto |
| `family+member` | The proto's name and, for a variation, its own name |
| `family+difference` | The proto's name and, for a variation, its stored difference as one symbol |
| `family+splices` | The proto's name and one symbol for each splice of the difference |
| `family+items` | The proto's name and one symbol for each item the difference drops or adds, with its position |
| `family+changes` | The proto's name and one symbol for each symbol the difference drops or adds, without a position |
| `family+member+changes` | `family+member` and the symbols of `family+changes` |

The upper node is then shown the first chunks of a held-out sequence and asked
for the next one, and its answer is read back to a chunk through the lower
node. `family` and `family+changes` do not say which chunk was learned. Every
other scheme does, and the three that carry the difference rebuild the chunk
from the proto and the event alone. Each scheme is compared with `member`, what
a node sends up today, query by query.

**`order.py`: the same sequences in two orders.** Each arm learns a data set
forwards and backwards. A node that keeps every sequence holds the same
patterns and frequencies both times. An arm that does not store a near copy
keeps whichever member of a family it met first, and the result says how far
its two nodes and their answers differ.

**`guard.py`: guards on a gate that does not store.** A guard names near copies
a `count` arm has to store after all. `end` lets only a stored pattern that
ends in the sequence's last event take the sequence. `wrong` stores the
sequence when the node, asked with all of it but its last event, does not
answer that event.

**`online.py`: learning that goes on.** A node learns a data set and then meets
held-out sequences one at a time: asked that sequence's query first, then
learning it. `count:<gate>/miss` stores a sequence whose query was answered
wrongly whatever the gate says, and `all/frozen` learns nothing more.

**`naming.py`: the name of a variation.** The same sequences learned twice, in
two nodes: one names a variation by its own content, as KATO names every
pattern, the other by its proto's name and its difference. The counts say how
many learns had to match the sequence against the protos, how many sequences
two records hold, and how many protos a gate pass has to read.

**`search.py`: a prediction through the protos.** On a node of families, seven
ways to reach a variation answer the same queries: every pattern matched, as
today; a bound through the protos that loses no candidate; the families of
every candidate proto, of the best five, of the best one; the protos alone; and
the protos with their share of the next event divided among their members.

**`layout.py`: what a pattern takes.** The rows KATO's own writer prepares are
written to MergeTree tables of an in-process ClickHouse and the engine is asked
what each column takes, under three codec settings. `patterns_data` is made by
the statements of `config/clickhouse/init.sql`. Variations are also written to
a second table, whole and as differences. The engine is the `chdb` package,
which is not one of KATO's requirements and which nothing else here needs:

```bash
pip install chdb
```

## Deltas

`delta.py`. A pattern is laid out as a flat list of items: its symbols in order,
with `None` between two events. A delta is a list of splices,
`[position, removed, inserted]`, on the items of the pattern that is stored
whole. It runs from that pattern to the variation, the only direction a reader
that holds the whole pattern can use.

Two alignments give the splices: KATO's own `SequenceMatcher`, whose opcodes
without the `equal` entries are the delta, and a longest common subsequence
from RapidFuzz. Both are exact. Every delta the harness makes is applied again
and the result is checked against the name of the sequence that was learned.

## Result files

`run.py` writes into `benchmarks/results/variation_learning/pilot/`:

| File | Holds |
|---|---|
| `cases.json` | The controlled cases |
| `separation.json.gz` | One record for each new sequence of the stream |
| `feedback_<seed>.json` | Every arm on one stream, for one library seed |
| `run.json` | The settings, the KATO code the run was made with, and a SHA-256 of each result file |
| `notes.md` | The reading of the run, built by `report.py` |

and, for the real suite, into `benchmarks/results/variation_learning/real/`:

| File | Holds |
|---|---|
| `feedback_<data set>.json` | Every arm on one data set |
| `order_<data set>.json` | One data set learned in two orders |
| `hierarchy_<data set>_<gate>.json` | The two-node experiment on one data set, with the lower node learning through one gate |
| `run.json` | As above, and the SHA-256 of every data file that was read |
| `notes.md` | The reading of the run, built by `report.py` from `notes_real_template.md` |

and, for the design suite, into `benchmarks/results/variation_learning/design/`:

| File | Holds |
|---|---|
| `guard_<data set>.json` | Each gate alone and under each guard, with every query's answer |
| `online_<data set>.json` | Each arm over the stream of held-out sequences, query by query |
| `naming_<data set>.json` | Both namings, on whole sequences and on chunks, with what a gate pass reads |
| `search_<data set>.json` | Every path at two recall thresholds, with every query's answer |
| `layout_<data set>.json` | The bytes of each column of each table under each codec setting, and the engine that wrote them |
| `run.json` | As above, with the SHA-256 of the schema file the tables were made from |
| `notes.md` | The reading of the run, built by `report_design.py` from `notes_design_template.md` |

A result holds counts and no times. The data is integer arithmetic on a
SplitMix64 stream and KATO uses no random numbers, so the same arguments give
the same result. A layout result holds bytes, which are those of the engine it
names. The tests run a small experiment under two values of
`PYTHONHASHSEED` and compare the output.

`notes.md` is a suite's template with every `{{name}}` filled from a result
file. No table and no figure of the notes is typed in. A statement the notes
make in words about the results is among the suite's claims (`report.claims`,
`report.real_claims`, `report_design.claims`), and the notes are not built
while one of them does not hold. The design suite's claims also hold it to the
real suite: the arms the two share have to leave the same nodes. A unit test
builds each suite's notes again and compares them with the stored file byte for
byte.

## Tests

`tests/tests/unit/test_variation_learning_study.py`, in process:

```bash
python -m pytest tests/tests/unit/test_variation_learning_study.py -q
```

One test asks the in-process ClickHouse and is skipped where `chdb` is not
installed. The tests of the stored results and of the notes do not need it.

## What the harness cannot tell

- **It is not KATO with a gate.** It measures what a gate and a variation store
  would do to a node's content and answers, with KATO's matcher and scores. The
  cost of a gated learn in a running service is not measured.
- **No ground truth on real data.** Only the generator knows which sequences
  are copies of one another. On real data the harness measures answers and
  sizes.
- **Small nodes.** At most a few thousand patterns, because the harness matches
  in process and a gated learn costs a prediction.
- **Sizes.** The pilot and the real suite give bytes of compact JSON.
  `layout.py` gives what an in-process ClickHouse stores for a thousand rows,
  which is not a deployed server with a node of millions. Redis memory is
  counted in set members and not measured.
