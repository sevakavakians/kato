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
Nothing in `kato/` is changed by it, and nothing here is part of a release.

The reading of the pilot run is in
[results/variation_learning/pilot/notes.md](../results/variation_learning/pilot/notes.md).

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

## The node

`node.py` is a node that calls KATO's own code. Matching is
`InformationExtractor.extract_prediction_info`, the prediction object is
`Prediction`, and every score is `score_ensemble`. Only the stores are replaced:
dicts instead of ClickHouse and Redis, holding the counters a learn keeps.

A study has to build a node thousands of times and take it apart, which a
service cannot offer at that rate. The price is that nothing here measures a
request: no ClickHouse query, no Redis read, no serialisation, no bytes on disk.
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

In a `variation` arm the gate is asked against **protos** only: the patterns
that are not themselves variations. A proto and its variations are a **family**.
A variation keeps its own name, its own frequency and its share of the node's
counts, so the node holds what `all` holds. What changes is how its content
could be stored, and that is what those arms measure: the size of every
variation as a delta, which member of a family the deltas are best taken from,
what a prediction would have to read and match, and whether the ensemble's sums
can be taken family by family.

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

A result holds counts and no times. The data is integer arithmetic on a
SplitMix64 stream and KATO uses no random numbers, so the same arguments give
the same result. The tests run a small experiment under two values of
`PYTHONHASHSEED` and compare the output.

`notes.md` is `notes_template.md` with every `{{name}}` filled from a result
file. No table and no figure of the notes is typed in. A statement the notes
make in words about the results is in `report.claims`, and the notes are not
built while one of them does not hold. A unit test builds the notes again and
compares them with the stored file byte for byte.

## Tests

`tests/tests/unit/test_variation_learning_study.py`, in process:

```bash
python -m pytest tests/tests/unit/test_variation_learning_study.py -q
```

## What the harness cannot tell

- **It is not KATO with a gate.** It measures what a gate and a variation store
  would do to a node's content and answers, with KATO's matcher and scores. The
  cost of a gated learn in a running service is not measured.
- **Generated data.** One symbol per event, and noise that treats every symbol
  alike. Whether a value that weights symbols by information beats `similarity`
  needs data with symbols that vary without carrying information.
- **Pattern content only.** Sizes are bytes of compact JSON. ClickHouse's
  compressed bytes and Redis memory are something else.
