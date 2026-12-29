# Gated learning and variation patterns: what the pilot says

A learn stores the short-term memory as a pattern. Where each learned sequence differs a little from the last,
nearly every learn is a new pattern and the node grows with its data. This pilot looks at a learn that first
asks the node what it already holds:

1. **A gate.** One number, read from a prediction of the STM against the node, that says a stored pattern
   already explains the STM. A threshold on it could be a setting of a session.
2. **What the learn does when the gate fires.** It can leave the STM out, or keep it as a **variation**: its
   difference from the stored pattern, under its own name and with its own frequency.

**KATO has no gate and no variations.** Nothing in `kato/` is changed by this study. Everything ran in process
on KATO's own matcher and scores, on generated data, on nodes of a few hundred to 1,534 patterns. [The
harness](../../../variation_learning/README.md) says how. Section 7 lists what that leaves open.

A figure is in a table below unless the text says where else it comes from. **Reasoning** marks an argument
that was not measured. A point is one query in a hundred. This file is built from the result files beside it:
`python -m benchmarks.variation_learning.report`.

## In short

1. **A probability is the wrong scale for the threshold.** `bayesian_posterior` and `chance_posterior` are
   built from `2^good_odds`, and `good_odds` moves by tens of bits between a close pattern and a distant one.
   On a pattern of 20 symbols both read 1.000 with 6 symbols replaced, 0.995 with 7 and 0.068 with 8. On a
   stream of 1,534 new sequences, "1 - `chance_posterior` at least 0.8" fired on 81% and sent 170 sequences to
   a different pattern. It sends 99 in 100 to a true variant only from 1 - 3e-10.
2. **`good_odds` in bits works for a long STM and cannot work for a short one.** At a threshold of 31.3 bits
   it finds 99.8% of the true variants of STMs of more than 10 symbols and 14% of the shorter ones. An STM of
   a few symbols cannot earn that many bits, however well it matches.
3. **As a share, the same evidence does not depend on the STM's length:** the weight of evidence divided by
   what the STM would earn against a pattern identical to itself. This **evidence ratio** is 1 for an exact
   copy, and one minus it is what the difference costs in the model's bits, as a share of the STM stored
   whole. It has to charge the part of the pattern the STM never reached: without that charge, any stretch of
   a longer pattern scores 1, and the value never sends 95 in 100 to a true variant.
4. **On this data `similarity` is the better share, and weighting symbols by information did not help.** With
   99 in 100 sent to a true variant, `similarity` finds 95.3% of the true variants, the evidence ratio 91.2%,
   and `similarity` with each symbol counted by its bits 85.4%. Section 2.5 says why this data is a weak test
   of the weighting.
5. **Every value is at its weakest for an STM of up to 10 symbols.** At those thresholds, `similarity` and the
   evidence ratio send no longer STM to a different pattern: all their wrong choices are short STMs. Those
   hold 4% of the symbols of the new sequences, so leaving them out of the gate costs little.
6. **Not storing the STM cost answers.** Every arm that left it out answered fewer next-event queries right
   than the node that learns everything, on both seeds: 0.8 to 8.0 points fewer, for 50% to 80% fewer
   patterns. 6 of the 24 differences are within chance. **On real data there was no cost beyond chance with
   `similarity` at 0.9, and a cost on two data sets of nine with gates that left out more:** [the real-data
   notes](../real/notes.md), section 2.
7. **Keeping the STM as a variation cost none.** The node then holds what it holds today and answers as it
   does today. Stored as differences from one whole pattern, its content came to 33% to 38% of its JSON bytes
   at thresholds of 0.5 and 0.65, with 25% to 37% of the patterns still stored whole.
8. **The difference runs from the stored pattern to the variation,** as splices on its flat symbols. KATO's
   own `SequenceMatcher.get_opcodes()` gives them. All 5,190 variations of the pilot were rebuilt to the name
   of the sequence that was learned.
9. **A variation's name should be the SHA-1 of its own content,** as for every pattern today. Then a node
   above learns the same names it would have learned without the feature, and nothing has to be renamed when a
   family is regrouped.
10. **The structure does not make a prediction faster by itself.** The matcher runs once for each candidate,
    and the candidates are the same patterns: 46% to 49% of the node at a `recall_threshold` of 0.1.
11. **If a family's base is changed, take its medoid.** Differences taken from it were 9% to 27% smaller than
    from the first learned member on one seed and 22% to 47% on the other. **On real data the first learned
    member was as good a base as any:** [the real-data notes](../real/notes.md), section 3.

## 1. Three sequences, two differences

| Name | What it is | Where it would live |
|---|---|---|
| **Proto** | The first learned member of a family | A whole row, indexed, as every pattern today |
| **Variation** | A learned sequence the gate sent to a proto | A difference from the proto, with its own frequency |
| **STM** | What is observed now | The session |

| Difference | Direction | When | In KATO |
|---|---|---|---|
| Stored | Proto to variation | Written once, at learn | New |
| Observed | Pattern to STM | Computed for every prediction | `missing`, `extras`, `anomalies` |

**Reasoning.** The stored difference can only run one way. To match a variation against the STM and to read
its `future`, a prediction has to rebuild it, and what it holds is the proto. So the record must turn the
proto into the variation: which items of the proto to drop, and which to put where. A difference that turns
the variation into the proto is of no use without the variation.

## 2. Which value can carry the threshold

### 2.1 One quantity at three scales

From `kato/informatics/prediction_metrics.py`:

```
bayesian_likelihood  W = sum over matches of log2(0.95 / q(s))  -  4.32 x (missing + extras)     bits
good_odds            G = log2(frequency / F) + W                                                   bits
bayesian_posterior     = 2^G / (1 + sum of 2^G over the candidates)
chance_posterior       = 1   / (1 + sum of 2^G over the candidates)
```

- `chance_posterior` is the probability that **no** learned pattern explains the STM better than chance, taken
  over every candidate at once. It is not the probability that one given pattern explains the STM.
- "1 - `chance_posterior` at least 0.8" says the same as "the sum of `2^G` is at least 4". One candidate with
  a `good_odds` of 2 bits is enough.
- `bayesian_posterior` is a share among the candidates. It falls when a second pattern explains the STM as
  well as the first, which is what a growing family of near copies produces.

### 2.2 Controlled cases

P is a learned pattern of 20 single-symbol events in a node of 432 patterns (2,400 learns). In that node a
matched symbol earns 2.7 to 15.7 bits, and a missing or extra symbol costs 4.32. A block of P's symbols is
replaced by symbols the node has rarely or never learned, and the result is presented as the STM.

| Symbols of P replaced | `similarity` | `good_odds` (bits) | `bayesian_posterior` of the top pattern | 1 - `chance_posterior` | Evidence ratio |
|---|---|---|---|---|---|
| 0 of 20 | 1.00 | 110.5 | 1.000000 | 1.000000 | 1.000 |
| 1 of 20 | 0.95 | 94.4 | 1.000000 | 1.000000 | 0.809 |
| 2 of 20 | 0.90 | 81.9 | 1.000000 | 1.000000 | 0.670 |
| 3 of 20 | 0.85 | 68.1 | 1.000000 | 1.000000 | 0.533 |
| 4 of 20 | 0.80 | 52.8 | 1.000000 | 1.000000 | 0.404 |
| 5 of 20 | 0.75 | 37.7 | 1.000000 | 1.000000 | 0.288 |
| 6 of 20 | 0.70 | 22.4 | 1.000000 | 1.000000 | 0.183 |
| 7 of 20 | 0.65 | 7.6 | 0.994882 | 0.994882 | 0.092 |
| 8 of 20 | 0.60 | -3.8 | 0.067808 | 0.067808 | 0.027 |
| 9 of 20 | 0.55 | -17.3 | 0.000006 | 0.000006 | -0.041 |
| 10 of 20 | 0.50 | -28.6 | 0.000000 | 0.000000 | -0.092 |

- **The two posterior values are a switch.** `good_odds` falls from 111 bits to 22 while both stay at 1.000.
  They read 0.995 at 8 bits, 0.068 at -4 and 0.000 at -17. A threshold of 0.8 on either sits between 7 and 8
  replaced symbols.
- **They are shared.** With a twin of P in the node (one other symbol differs, the same frequency) and an STM
  both explain equally, P and the twin each get a `bayesian_posterior` of 0.5000. Both have an evidence ratio
  of 1.000.
- **The evidence ratio is a scale, and a steep one:** 0.81 at one replaced symbol in 20, 0.67 at two. The
  replacing symbols here are the most expensive kind.

Other kinds of difference, same P:

| The STM a learn would store | `similarity` | Matches / missing / extras | `bayesian_posterior` of the top pattern | Evidence ratio | Evidence ratio, whole pattern |
|---|---|---|---|---|---|
| 1 symbol replaced by one the node has never learned (15.7 bits) | 0.950 | 19 / 1 / 1 | 1.000000 | 0.811 | 0.811 |
| 1 symbol replaced by one of the node's most frequent symbols (4.1 bits) | 0.950 | 19 / 1 / 1 | 1.000000 | 0.892 | 0.892 |
| 2 symbols replaced by rare ones | 0.900 | 18 / 2 / 2 | 1.000000 | 0.681 | 0.681 |
| 1 symbol dropped | 0.974 | 19 / 1 / 0 | 1.000000 | 0.962 | 0.962 |
| 1 rare symbol inserted | 0.976 | 20 / 0 / 1 | 1.000000 | 0.852 | 0.852 |
| The last symbol replaced by a rare one (a different ending) | 0.950 | 19 / 0 / 1 | 1.000000 | 0.843 | 0.809 |
| The first half of P only | 0.667 | 10 / 0 / 0 | 1.000000 | 1.000 | 0.409 |
| The second half of P only | 0.667 | 10 / 0 / 0 | 1.000000 | 1.000 | 0.067 |
| P shifted by 3: its first 3 dropped, 3 rare symbols appended | 0.850 | 17 / 0 / 3 | 1.000000 | 0.581 | 0.482 |
| P followed by 10 rare symbols | 0.800 | 20 / 0 / 10 | 1.000000 | 0.284 | 0.284 |

- **A stretch of P is "fully explained"** by the evidence ratio as `bayesian_likelihood` has it: 1.000 for
  either half. The model takes the unobserved past and future as given. With those symbols charged at 4.32
  bits each, the halves score 0.409 and 0.067.
- **A different ending is the cheapest replacement without the charge** (0.843 against 0.811 for the same
  replacement in the middle): the pattern's own last symbol falls into `future` and is not counted missing.
  With the charge it costs what the others cost (0.809). The ending is what a next-event query asks for.
- **A rarer foreign symbol costs more.** Replaced by one of the node's most frequent symbols (4.1 bits), a
  symbol lowers the ratio to 0.892. Replaced by one the node has never learned (15.7 bits), to 0.811.
  `similarity` reads both as 0.950.

### 2.3 The evidence ratio

```
W_self          = sum over the STM's symbols of log2(0.95 / q(s))     what the STM earns against itself
evidence ratio  = W / W_self
whole pattern   = (W - 4.32 x symbols of the pattern in past and future) / W_self
```

The difference between the two weights is exact, and a unit test holds every candidate of a small node to it:

```
W_self - W  =  4.32 x missing  +  sum over extras of (4.32 + log2(0.95 / q(s)))
```

**Reasoning.** The right-hand side is what it costs, in the model's bits, to turn the pattern's `present` into
the STM: 4.32 bits to drop a symbol, 4.32 bits plus the symbol's own bits to add one. So one minus the
evidence ratio is the size of the difference as a share of the size of the STM stored whole, and a threshold
has an operational meaning: at 0.8, a variation costs at most a fifth of an independent pattern. This is also
the sense in which the ratio measures information gained. What a learn would add to the node, beyond the
pattern it already holds, is the difference.

"Evidence ratio" is a working name. Neither form is a field of the prediction object. Both are computed from
what a prediction already has: `bayesian_likelihood`, `past`, `future` and the node's symbol counts.

### 2.4 True variants against different patterns

A stream of 2,395 noisy occurrences of a 600-pattern library was learned in order, as KATO learns today. 1,534
of them were new sequences, and 1,104 of those had a **true variant** stored: a pattern that came from the
same library pattern. Before a new sequence was learned it was presented as the STM at a `recall_threshold` of
0.1, and each value picked its best candidate.

Each cell: the share of the new sequences the value fires on; the share of those it sends to a true variant
(precision); the share of the 1,104 it finds (recall); the sequences it sends to a different pattern.

| Gate value | 0.50 | 0.65 | 0.80 | 0.90 | 0.95 |
|---|---|---|---|---|---|
| Evidence ratio, whole pattern | 71%; 97.9%; 96.6%; 23 | 67%; 98.8%; 91.7%; 12 | 52%; 99.9%; 72.6%; 1 | 23%; 100.0%; 32.5%; 0 | 9%; 100.0%; 12.1%; 0 |
| `similarity` | 84%; 86.0%; 99.8%; 180 | 76%; 93.9%; 99.3%; 71 | 73%; 96.9%; 97.7%; 35 | 63%; 99.9%; 87.2%; 1 | 37%; 100.0%; 51.4%; 0 |
| `similarity` with symbols counted by their bits | 80%; 89.5%; 99.5%; 129 | 74%; 95.9%; 98.6%; 47 | 70%; 97.9%; 95.4%; 23 | 57%; 99.4%; 78.2%; 5 | 29%; 100.0%; 40.9%; 0 |
| `good_odds` over the STM's own evidence | 69%; 94.7%; 91.5%; 56 | 61%; 97.1%; 82.9%; 27 | 40%; 99.2%; 54.6%; 5 | 11%; 100.0%; 14.9%; 0 | 1%; 100.0%; 0.9%; 0 |
| Evidence ratio, `present` only | 76%; 90.5%; 95.5%; 111 | 72%; 91.6%; 91.1%; 92 | 58%; 91.4%; 73.3%; 76 | 29%; 84.6%; 33.9%; 68 | 14%; 69.2%; 13.9%; 68 |
| `bayesian_posterior` of the top pattern | 70%; 93.9%; 91.6%; 66 | 66%; 93.9%; 86.1%; 62 | 60%; 94.3%; 78.4%; 52 | 54%; 94.4%; 71.5%; 47 | 48%; 94.1%; 62.5%; 43 |
| 1 - `chance_posterior` | 83%; 84.9%; 97.6%; 192 | 82%; 85.4%; 97.3%; 184 | 81%; 86.3%; 97.1%; 170 | 80%; 87.0%; 97.0%; 160 | 80%; 87.6%; 96.9%; 151 |
| Matched information, both sides | 88%; 79.7%; 97.4%; 273 | 82%; 85.8%; 97.3%; 178 | 76%; 89.8%; 95.2%; 119 | 63%; 91.9%; 79.9%; 78 | 36%; 87.6%; 43.4%; 68 |
| Matched information, share of the STM | 87%; 78.7%; 95.2%; 285 | 82%; 83.4%; 94.5%; 208 | 74%; 86.3%; 89.2%; 157 | 60%; 84.7%; 70.2%; 140 | 37%; 75.9%; 39.0%; 137 |

The scales differ, so equal thresholds are not equal demands. The next table gives each value the lowest
threshold at which it sends 99, or 95, in 100 to a true variant, and says how many true variants it then
finds. The last two rows are in bits and have no place in the table above.

| Gate value | True variants found at a precision of 99% (threshold) | At a precision of 95% (threshold) |
|---|---|---|
| Evidence ratio, whole pattern | 91.2% (from 0.663) | 99.0% (from 0.131) |
| `similarity` | 95.3% (from 0.842) | 98.5% (from 0.706) |
| `similarity` with symbols counted by their bits | 85.4% (from 0.881) | 98.6% (from 0.643) |
| `good_odds` over the STM's own evidence | 66.2% (from 0.761) | 90.6% (from 0.523) |
| Evidence ratio, `present` only | not reached | not reached |
| `bayesian_posterior` of the top pattern | 17.1% (from 1 - 5e-08) | 26.4% (from 0.999) |
| 1 - `chance_posterior` | 87.0% (from 1 - 3e-10) | 93.3% (from 1 - 3e-06) |
| Matched information, both sides | not reached | not reached |
| Matched information, share of the STM | not reached | not reached |
| `good_odds` of the top pattern, in bits | 87.0% (from 31.3 bits) | 93.7% (from 17.1 bits) |
| Cost of the difference, whole pattern, in bits | 0.7% (at most 4.3 bits) | 0.7% (at most 4.3 bits) |

By the length of the STM, each value at its threshold for 99 in 100. Each cell: true variants found, of those
stored; then sequences sent to a different pattern, of those the value fired on.

| Gate value, at its threshold for a precision of 99% | STM of 2 to 10 symbols | STM of 11 to 30 symbols | STM of 31 to 60 symbols | STM of 61 symbols or more |
|---|---|---|---|---|
| Evidence ratio, whole pattern, from 0.663 | 55% of 164; 10 of 101 | 96% of 499; 0 of 479 | 99% of 344; 0 of 341 | 99% of 97; 0 of 96 |
| `similarity`, from 0.842 | 71% of 164; 10 of 127 | 99% of 499; 0 of 494 | 100% of 344; 0 of 344 | 100% of 97; 0 of 97 |
| `similarity` with symbols counted by their bits, from 0.881 | 46% of 164; 9 of 84 | 89% of 499; 0 of 445 | 96% of 344; 0 of 330 | 96% of 97; 0 of 93 |
| `good_odds` of the top pattern, in bits, from 31.3 bits | 14% of 164; 4 of 27 | 100% of 499; 4 of 501 | 100% of 344; 1 of 345 | 100% of 97; 0 of 97 |

- **`similarity` finds the most.** At equal thresholds the evidence ratio looks the more careful of the two:
  at 0.65 it sends 12 sequences to a different pattern and `similarity` 71. That is the scale. With each at
  its own threshold for 99 in 100, `similarity` finds 95.3% of the true variants and the evidence ratio 91.2%.
- **Counting symbols by their bits finds fewer.** `similarity` with each symbol counted by its bits is the
  same formula on the same alignment, so the two rows differ in the weighting alone: 85.4% against 95.3% at 99
  in 100, and 98.6% against 98.5% at 95 in 100.
- **The probabilities do not grade.** The row of 1 - `chance_posterior` hardly changes between 0.5 and 0.95: 3
  points in what it fires on. Of its 1,528 values, 54 lie between 0.2 and 0.8. The 170 sequences it sent to a
  different pattern at 0.8 went to patterns with a median `similarity` of 0.24. What it can tell apart lies
  above 1 - 3e-06, where it is `good_odds` in another notation.
- **`bayesian_posterior` misses the variants it should find.** Precision stays near 94% at every threshold
  while recall falls. **Reasoning:** several stored variants of one sequence share the posterior, as P and its
  twin do in section 2.2.
- **`good_odds` in bits finds nearly every true variant of a long STM and few of a short one.** At 31.3 bits
  it finds 99.8% of the true variants of STMs of more than 10 symbols, against 99.5% for `similarity` and
  97.4% for the evidence ratio. It sends 5 of those STMs to a different pattern, where the two shares send
  none. Of the shorter ones it finds 14%.
- **A fixed number of bits of difference does not work at all** (the last row of the second table).
  **Reasoning:** a short STM differs from a different short pattern by fewer bits than a long STM differs from
  its own noisy copy.
- **Short STMs are where every value is weakest.** 342 of the new sequences have up to 10 symbols, and 164 of
  them have a true variant stored. `similarity` finds 71% of those and the evidence ratio 55%. Every sequence
  either of them sends to a different pattern is among the short ones: 10 for `similarity` and 10 for the
  evidence ratio.
- **Without the charge for the unobserved part, the evidence ratio never reaches 95 in 100.** 68 sequences
  score 0.95 or more against a pattern from a different library pattern. With the charge, 0 do. **Reasoning:**
  they are stretches of longer patterns.
- **Matched information without the 4.32-bit charges** (the last two rows of the first table) sends more
  sequences to a different pattern than `similarity` at every threshold.
- **`good_odds` over the STM's own evidence** adds the prior, `log2(frequency / F)`, to the numerator. It
  finds fewer true variants than the evidence ratio at every threshold. **Reasoning:** `F` grows with every
  learn, so the same match scores lower in a larger node: a gate that tightens as training goes on.
- **Two values together** were tried one way: a sequence goes where `good_odds` sends it when that reaches its
  threshold, and otherwise where the share sends it. With `similarity` that finds 95.7% at a precision of
  98.2%, and with the evidence ratio 93.3% at 98.2%: a few more true variants, and the wrong choices of both.

### 2.5 What this says about the choice, and what it cannot say

- **Not a probability.** Neither posterior field.
- **A share, read against the whole pattern.** `similarity` or the evidence ratio with the unobserved symbols
  charged. `good_odds` then breaks ties between patterns that pass, and the pattern name after it.
- **Leave a short STM out of the gate. Reasoning:** an STM of up to 10 symbols is where every value makes its
  wrong choices, and it is the cheapest pattern to store whole.
- **`similarity` did better here, and this data favours it. Reasoning:** the generator's noise falls on every
  symbol alike, so which symbol a sequence lost or gained says nothing about the pattern it came from. A value
  that weights symbols by information charges more when the noise happens to fall on a rare symbol (0.811
  against 0.892 in section 2.2). That is the right price for storing the difference. As evidence about
  sameness it is scatter, and a threshold has to be set above it.
- **Where weighting should matter is not in this data. Reasoning:** `similarity` is at risk where two
  different sequences share many frequent symbols, as two sentences share their function words. A weighted
  value is at risk where a sequence carries symbols that are new every time, such as identifiers: each is the
  most expensive difference there is. Both need data that has them, so the value should be a setting until
  real data has been read.

## 3. What a learn does when the gate fires

### 3.1 The arms

A 300-pattern library, about 1,200 noisy occurrences learned in order (1,199 on seed 1, 1,192 on seed 2), then
400 next-event queries: an STM of 5 events from the middle of a clean library pattern, through the same 5%
noise. A query is right when the top entry of `future_potentials` is the event that followed. Seed 1 is
20261228, seed 2 is 20270101.

| Arm | When the gate fires |
|---|---|
| `all` | No gate: every sequence is its own pattern, as KATO learns |
| `oracle` | No gate: the clean library pattern of each occurrence is learned instead |
| `count:<value>:<threshold>` | The STM is not stored; the chosen pattern is learned once more |
| `drop:<value>:<threshold>` | The STM is not stored and nothing is counted |
| `cleanfirst_count:...` | As `count`, on a stream whose first occurrence of each library pattern is the clean one |
| `variation:<value>:<threshold>` | The STM is kept as a variation of the chosen proto; the gate is asked against protos only |

| Arm | Seed 1: patterns stored whole | Seed 1: share right | Seed 1: gained, lost (p) | Seed 2: patterns stored whole | Seed 2: share right | Seed 2: gained, lost (p) |
|---|---|---|---|---|---|---|
| `all` | 803 (100%) | 0.873 | - | 775 (100%) | 0.840 | - |
| `oracle` | 224 (28%) | 0.855 | 1, 8 (0.039) | 218 (28%) | 0.855 | 8, 2 (0.109) |
| `count:evidence_ratio:0.5` | 202 (25%) | 0.835 | 3, 18 (0.001) | 199 (26%) | 0.802 | 8, 23 (0.011) |
| `count:evidence_ratio:0.65` | 240 (30%) | 0.830 | 3, 20 (<0.001) | 251 (32%) | 0.815 | 5, 15 (0.041) |
| `count:evidence_ratio:0.8` | 382 (48%) | 0.860 | 2, 7 (0.180) | 390 (50%) | 0.830 | 3, 7 (0.344) |
| `count:information_coverage:0.8` | 213 (27%) | 0.833 | 4, 20 (0.002) | 208 (27%) | 0.805 | 5, 19 (0.007) |
| `count:information_coverage:0.9` | 363 (45%) | 0.863 | 3, 7 (0.344) | 342 (44%) | 0.825 | 4, 10 (0.180) |
| `count:similarity:0.8` | 234 (29%) | 0.833 | 3, 19 (0.001) | 228 (29%) | 0.787 | 7, 28 (0.001) |
| `count:similarity:0.9` | 333 (41%) | 0.835 | 1, 16 (<0.001) | 331 (43%) | 0.833 | 8, 11 (0.648) |
| `count:one_minus_chance:0.8` | 160 (20%) | 0.820 | 2, 23 (<0.001) | 160 (21%) | 0.760 | 5, 37 (<0.001) |
| `count:bayesian_posterior:0.8` | 217 (27%) | 0.828 | 3, 21 (<0.001) | 219 (28%) | 0.762 | 5, 36 (<0.001) |
| `count:good_odds:32` | 272 (34%) | 0.830 | 2, 19 (<0.001) | 263 (34%) | 0.800 | 6, 22 (0.004) |
| `count:evidence_ratio_whole:0.65` | 271 (34%) | 0.833 | 2, 18 (<0.001) | 283 (37%) | 0.825 | 8, 14 (0.286) |
| `drop:evidence_ratio:0.65` | 239 (30%) | 0.818 | 1, 23 (<0.001) | 244 (31%) | 0.815 | 10, 20 (0.099) |
| `cleanfirst_count:evidence_ratio:0.65` | 220 (27%) | 0.850 | 1, 10 (0.012) | 224 (29%) | 0.855 | 8, 2 (0.109) |
| `variation:evidence_ratio_whole:0.65` | 272 (34%) | 0.873 | 0, 0 (1.000) | 284 (37%) | 0.840 | 0, 0 (1.000) |

Gained, lost: the queries only that arm, or only `all`, gets right. p: an exact two-sided sign test.

- **On the plain stream, every arm that does not store the STM is below `all` on both seeds,** by 1.0 to 5.5
  points on seed 1 and 0.8 to 8.0 on seed 2 (12 arms). 6 of the 24 differences are within chance at 400
  queries (p above 0.1). This is a result on generated data, whose queries ask for the continuation of the
  very patterns whose copies were left out. On nine real data sets the arm with `similarity` at 0.9 was within
  chance of `all` on every one, and the arms that left out more lost answers on two of them: [the real-data
  notes](../real/notes.md), section 2.
- **Which sequence stands for the family matters.** `cleanfirst_count` is 0.850 and 0.855, against 0.830 and
  0.815 for the same gate on the plain stream, and `oracle` is 0.855 and 0.855. **Reasoning:** the first
  learned member is a noisy copy, and in a `count` arm it is all that is left of its family.
- **`count` against `drop`:** 0.830 against 0.818, and 0.815 against 0.815.
- **`oracle` against `all` has no steady sign:** 1.8 points below it on seed 1 (p = 0.039) and 1.5 above it on
  seed 2 (p = 0.109). One clean pattern for each family is not reliably better than every noisy copy.
- **The gate values cannot be ranked on these answers.** The arms differ by a few queries, and their order
  changes between the seeds.
- **The variation arms give `all`'s answers:** 0 of 4,000 differ, over both seeds and all 5 gates. That is by
  construction, since every sequence and its own count are kept, and it checks the bookkeeping.

### 3.2 What each choice gives up

**Reasoning**, apart from the first row.

| | Not stored (`count`, `drop`) | Stored as a variation |
|---|---|---|
| Answers | Change; in the pilot, for the worse | Unchanged, while a family is opened whenever a member can match |
| What the threshold trades | Storage against answers | Storage against work at prediction |
| The same learns in another order | A different node: the first learned member is the one that stays | The same patterns and counts; only the grouping differs |
| Two sessions learning into one node | Which sequence is kept depends on timing | The grouping depends on timing; the content does not |
| Trace | `count`: a frequency that includes sequences the pattern never was. `drop`: learns that leave no record | Every learned sequence can be rebuilt |

A unit test learns one stream forwards and backwards. With variations the two nodes hold the same patterns and
counts and give the same `future_potentials`. With `count` they hold different patterns.

### 3.3 What a gate costs at learn

A learn runs no matching today (`PatternProcessor.learn_from`, `SuperKnowledgeBase.learnPattern`).
**Reasoning:** a gate needs one matching pass for each sequence whose content is new, so a gated learn of new
content costs about what a prediction costs. Two things limit that. A content the node already holds needs no
gate: the claim of its frequency key already says it is known. And when auto-learning fires inside an observe
with `process_predictions` on, the same STM has just been matched, so the gate can read that pass instead of
making its own.

## 4. A variation as a difference

### 4.1 Splices

A pattern is laid out as a flat list of items: its symbols in order, with a boundary item between two events.
A difference is a list of splices on the proto's items:

```
[[position in the proto's items, items removed, [items inserted]], ...]      in rising position
```

- The matcher already works on the flat layout, and `SequenceMatcher(proto, variation).get_opcodes()` with the
  `equal` entries left out is the list of splices. No new alignment code is needed.
- Rebuilding is one pass of copying.
- The boundary is an item that no symbol can be (`None` in the harness, `null` in JSON), so no symbol is
  reserved, and a difference that leaves the events alone carries nothing about them.
- A string such as `+X-Y@5` is this list written as text. It can be how a difference is shown. As a stored
  form it has to be parsed, and a symbol can hold any character.

Differences from the matcher's alignment and from a longest common subsequence (RapidFuzz, with operations
that touch merged) were within 1.9% of each other in bytes. The matcher's were the smaller in 10 of 10 arms:
the longest common subsequence writes out fewer symbols and needs more splices. All 5,190 variations of the
variation arms were rebuilt from each kind, 10,380 rebuilds, and every one gave the name of the sequence that
was learned.

**A limit of the matcher.** It takes the longest block first and can pair the wrong occurrences where a symbol
repeats. For P of section 2.2 with every other symbol replaced it finds 4 matches where the longest common
subsequence has 10. A difference built on that alignment is still exact, but larger than it has to be, and
every gate value built on the matches reads such a pair too low.

### 4.2 Sizes

The shares are for differences from the matcher's alignment, the one KATO has at hand.

| Seed | Gate | Protos + variations | Largest family | Deltas as a share of the variations stored whole: JSON bytes; symbols written | Node with deltas as a share of the node stored whole: JSON bytes; symbols | Delta bytes: matcher's alignment / LCS | Delta bytes by base, LCS: first learned / most learned / medoid |
|---|---|---|---|---|---|---|---|
| 1 | `evidence_ratio:0.5` | 202 + 601 | 165 | 15.0%; 6.4% | 32.8%; 26.0% | 33,942 / 34,540 | 34,540 / 62,137 / 28,028 |
| 1 | `evidence_ratio:0.65` | 241 + 562 | 164 | 14.4%; 6.2% | 34.1%; 27.8% | 31,754 / 32,194 | 32,194 / 46,825 / 24,649 |
| 1 | `evidence_ratio:0.8` | 381 + 422 | 148 | 11.3%; 4.4% | 47.4%; 43.3% | 19,202 / 19,431 | 19,431 / 30,781 / 17,704 |
| 1 | `evidence_ratio_whole:0.5` | 240 + 563 | 161 | 14.6%; 6.4% | 33.0%; 26.6% | 32,796 / 33,219 | 33,219 / 27,739 / 24,340 |
| 1 | `evidence_ratio_whole:0.65` | 272 + 531 | 160 | 14.2%; 6.2% | 34.4%; 28.3% | 31,099 / 31,462 | 31,462 / 26,726 / 23,295 |
| 2 | `evidence_ratio:0.5` | 200 + 575 | 175 | 19.9%; 8.8% | 35.9%; 27.0% | 49,856 / 50,798 | 50,798 / 49,106 / 29,148 |
| 2 | `evidence_ratio:0.65` | 250 + 525 | 91 | 18.7%; 7.9% | 38.1%; 29.9% | 44,397 / 45,190 | 45,190 / 52,836 / 26,568 |
| 2 | `evidence_ratio:0.8` | 390 + 385 | 69 | 12.2%; 4.6% | 51.2%; 47.0% | 21,100 / 21,281 | 21,281 / 24,794 / 16,545 |
| 2 | `evidence_ratio_whole:0.5` | 240 + 535 | 175 | 19.6%; 8.7% | 36.2%; 27.6% | 48,444 / 49,158 | 49,158 / 31,130 / 25,877 |
| 2 | `evidence_ratio_whole:0.65` | 284 + 491 | 121 | 18.4%; 8.1% | 38.4%; 30.6% | 43,240 / 43,922 | 43,922 / 31,276 / 24,758 |

- **At thresholds of 0.5 and 0.65** the node's content is 33% to 38% of its JSON bytes and 26% to 31% of its
  stored symbols, with 25% to 37% of the patterns kept whole.
- **A stricter threshold stores less as differences:** at 0.8 the content is 47% to 51%.
- **Families are uneven.** The largest holds 69 to 175 members, and 45% to 72% of the protos have no
  variation.
- **Without the charge, a family collects stretches.** Under the evidence ratio of `present` only, 6% to 10%
  of the variations are a contiguous part of their proto. Under the whole-pattern form, 2% to 3%.
- These are bytes of pattern content as compact JSON. ClickHouse's compressed bytes and Redis memory were not
  measured.

### 4.3 Which member the differences are taken from

The last column of the table, with differences from a longest common subsequence. From the **medoid**, the
member with the smallest total difference to the others, differences were 9% to 27% smaller than from the
first learned member on seed 1 and 22% to 47% on seed 2. From the most learned member they changed by -3% to
+80% under the `present`-only gate and by -37% to -15% under the whole-pattern gate.

**Reasoning.** The first learned member is a noisy copy, so every difference taken from it first undoes its
noise. Under the `present`-only gate a family also holds short stretches that are learned often, and the most
learned member can be one of them. With names that come from content (4.4), changing the base is a storage
operation: no name changes, in this node or in a node above it.

This is a property of the generated families, which are noisy copies of one clean pattern. On nine real data
sets the first learned member was as good a base as any, and the most learned one was never a smaller one:
[the real-data notes](../real/notes.md), section 3.

### 4.4 Names

**Reasoning.** A variation's name should be the SHA-1 of its own content, computed as `Pattern.name` is today,
and never a hash of the difference: two different lists of splices can give the same content.

| Name of a variation | Read back by name | A node above | The base changes later | Today's check on a stored name |
|---|---|---|---|---|
| **SHA-1 of its own content** | Exact, rebuilt from the proto | Learns the strings it would have learned without the feature | Nothing to rename | Passes |
| Proto's name plus the stored difference | Exact | Names depend on which proto a sequence met first | Every name of the family changes, and every pattern above that holds one | Would have to be widened |
| Proto's name plus the difference to the STM | Not the learned sequence | The name at prediction differs from the name at learn | As above | Would have to be widened |
| Proto's name only | Gives the proto's content | Sees one symbol for a whole family | Names change | Passes |

- A stored pattern name is checked against `^[0-9a-f]{40}$` today (`validate_pattern_name` in
  `kato/storage/identifiers.py`): the storage code writes names into ClickHouse statement text where a
  parameter cannot be bound, and a name that embeds symbols would put observed data there. That is a safeguard
  of the present code and not a rule of the design. It governs what is stored, not what one node sends to
  another.
- **What a node sends up is a separate question from what a variation is called,** and it was tested on real
  data: the proto's name with the member's name, with the stored difference, or with the difference in parts,
  each as one event of the node above. [The real-data notes](../real/notes.md), section 4.
- Where one node's pattern names are another node's symbols, the node above learns the names the node below
  returned from its learns and later observes the names the node below predicts. A name has to be the same
  string both times. A name that includes the difference to the current STM is new for every observation and
  matches nothing above.
- The difference between a pattern and the STM is already in every prediction: `missing`, `extras` and
  `anomalies`. A prediction for a variation could carry one more field naming its proto.

### 4.5 Where it could be stored

For each pattern KATO writes a `patterns_data` row (`pattern_data`, `token_set`, a MinHash signature of 100
values, 20 LSH band hashes), a `patterns_metadata` row, a Redis frequency key, and the pattern's name into one
Redis set for each of its distinct symbols. `patterns_metadata` is a `ReplacingMergeTree`: a change writes the
whole row again.

**Reasoning, not built and not measured.** Kept as a field of the proto's row, every new variation would write
all the earlier ones of its family again. A table of its own gives the same ownership without that:

```
pattern_variations     MergeTree, PARTITION BY kb_id, ORDER BY (kb_id, proto_name, name)
    kb_id, proto_name, name, length,
    positions Array(UInt32), removed Array(UInt32), inserted Array(Array(Nullable(String)))
```

- A family is one contiguous range, so one read brings a proto's variations. A row is written once.
- Frequency stays where it is for every pattern. The learn path's claim and increment and the prediction
  path's read then serve a variation unchanged, and a re-learn of a variation never needs its proto.
- A variation gets no MinHash signature, no LSH bands, no `token_set` and no entries in the per-symbol sets.
- The node's counts (symbols, learns, patterns) count a variation as the pattern it is. Every score then
  equals that of the node without the feature.
- Reading a variation by name needs the way from its name to its proto: a skip index or a second narrow table.

Open: the emotives and metadata of a variation, retiring and purging a proto that has variations, and what all
of this takes on disk.

## 5. Prediction

### 5.1 A family is a mixture

Every sum of the ensemble can be taken family by family and then over the families:

- a family's odds against chance are the sum of its members' `2^good_odds`, and `chance_posterior` is one over
  one plus the sum over the families;
- a family's weight is the sum of its members' `e^potential`, and `future_potentials` adds each family's
  weight by next event.

Over 100 queries of each variation arm the two-level sums differed from KATO's flat sums by at most 1.3e-14
(`future_potentials`) and 2.7e-15 (`chance_posterior`): floating-point rounding. A prediction object for a
family, with its own `future_potentials` over its members, is therefore consistent with the ensemble, and
families can be summed independently of each other.

### 5.2 What has to be read and matched

| Seed | Gate | `recall_threshold` | Patterns in the node | Rows KATO's recall bound returns today | Candidates the matcher keeps (protos among them) | Family bound: proto rows + variation rows | Proto-gated: candidates kept; top answers changed; right, against the full set |
|---|---|---|---|---|---|---|---|
| 1 | `evidence_ratio:0.65` | 0.1 | 803 | 590 | 372 (105) | 162 + 502 = 664 | 354; 8 of 400; 342, against 349 |
| 1 | `evidence_ratio:0.65` | 0.3 | 803 | 93 | 30 (12) | 51 + 291 = 343 | 26; 24 of 400; 250, against 260 |
| 1 | `evidence_ratio_whole:0.65` | 0.1 | 803 | 590 | 372 (119) | 175 + 469 = 644 | 359; 8 of 400; 342, against 349 |
| 1 | `evidence_ratio_whole:0.65` | 0.3 | 803 | 93 | 30 (15) | 43 + 85 = 128 | 28; 12 of 400; 254, against 260 |
| 2 | `evidence_ratio:0.65` | 0.1 | 775 | 583 | 379 (122) | 177 + 475 = 652 | 360; 3 of 400; 334, against 336 |
| 2 | `evidence_ratio:0.65` | 0.3 | 775 | 125 | 36 (15) | 61 + 169 = 230 | 31; 36 of 400; 256, against 263 |
| 2 | `evidence_ratio_whole:0.65` | 0.1 | 775 | 583 | 379 (137) | 190 + 439 = 629 | 369; 3 of 400; 334, against 336 |
| 2 | `evidence_ratio_whole:0.65` | 0.3 | 775 | 125 | 36 (17) | 56 + 106 = 162 | 33; 23 of 400; 263, against 263 |

- **Today**, KATO's recall bound returns 73% to 75% of the node at a `recall_threshold` of 0.1, and the
  matcher keeps 46% to 49% of the node as candidates. Each candidate costs one pass of the matcher.
- **The candidates do not change** when variations are stored as differences: a variation that matches is
  still a candidate, and has to be rebuilt and matched.
- **A recall-safe family bound returns more rows than today's bound,** not fewer: 627 to 679 against 583 to
  590 at 0.1. It is today's bound taken over a family: its shortest and longest member, and each symbol's
  highest count in a member. It never left out a pattern the matcher keeps, which the run checks on every
  query. Opening a family brings all of its members, including those that could not pass alone.
- **Proto-gated** opening (a family is read only when its proto is itself a candidate) changes the top answer
  of 1 to 8 of 400 queries at 0.1 and of 12 to 40 at 0.3.

### 5.3 Where speed can and cannot come from

**Reasoning** on the measurements above.

| Source | Status |
|---|---|
| Fewer indexed rows to scan, protos only | Real; its size was not measured |
| Less data in each variation's row | Real; not measured |
| Fewer passes of the matcher | No: the candidates are the same |
| A thread for each family | Not in CPython: the matcher holds the interpreter lock (`kato/searches/pattern_search.py`, the comment on `PROCESS_POOL_CANDIDATE_THRESHOLD`) |
| Proto-gated opening | Fewer rows, at the price of changed answers (5.2) |
| Scoring a variation from its proto's alignment and its splices, instead of matching it | The one route to a large gain. Not built. It gives valid alignments that are not always the matcher's, so its agreement with the matcher has to be measured |

## 6. Determinism

| Change | Effect |
|---|---|
| A gate that reads the node's counts | The decision for a sequence depends on what was learned before it |
| `count` or `drop` | The node's content depends on the order of learning and on the timing of sessions that learn at once. KATO has neither dependence today |
| Variations, families opened by a recall-safe bound, flat sums | Predictions do not depend on the grouping: the same learns in any order give the same answers |
| Variations, proto-gated opening | Predictions depend on the grouping, and so on the order of learning |
| Sums taken family by family | Differences in the last bits between two groupings of the same content. KATO sums in the order of the pattern names so that the same candidates give the same bits; keeping that order for the ensemble's own sums, and grouping only for display, keeps answers bit-equal |
| The choice among protos that pass | Needs a total order: the gate value, then `good_odds`, then the name |

Two more things a design has to settle. **Reasoning:**

- **Session or node.** With names that come from content, a gate that differs between sessions changes no
  pattern's name, so two sessions with different thresholds can learn into one node. Reading is another
  matter: every session of a node has to rebuild variations, whatever its own settings.
- **Rolling windows.** With `max_pattern_length` set and `stm_mode` ROLLING, each learned window is the last
  one shifted by an event. P shifted by 3 of 20 scores 0.581 on the evidence ratio and 0.482 with the whole
  pattern charged. With short windows and a low threshold the gate would chain consecutive windows as
  variations of one another. That is cheap storage for overlapping windows. It is not a family of noisy
  copies, and under `count` it would throw windows away.

## 7. What this does not show

1. **Generated data only.** One symbol in each event. Noise that treats every symbol alike. No symbol that
   varies without carrying information. Nine real data sets are in [the real-data notes](../real/notes.md).
2. **Small.** Nodes of a few hundred to 1,534 patterns. Two seeds for the answers and one for the separation.
   400 queries, so one point is four queries.
3. **Thresholds chosen on the data they are reported on.** The thresholds "for 99 in 100" in section 2.4 are
   read from the same stream they are scored on. They compare the values. They are not settings.
4. **In process.** KATO's matcher and scores, not a running service. No ClickHouse or Redis bytes and no
   request times.
5. **One `recall_threshold` at learn (0.1), two at prediction (0.1 and 0.3), one noise level.**
6. **Not run:** a gate inside KATO; emotives and metadata; events of several symbols; vectors; rolling
   windows; retiring and purging; scoring a variation from its splices; a changed base in a live node. A
   hierarchy of two nodes is in the real-data notes, section 4.

## 8. Files

`run.json` beside this file holds the settings, the KATO code the run was made with and a SHA-256 of each
result file. To run everything again and rebuild this file:

```bash
python -m benchmarks.variation_learning.run --fresh
python -m benchmarks.variation_learning.report
```
