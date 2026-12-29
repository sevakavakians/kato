# Gated learning and variation patterns: what the pilot says

A learn stores the short-term memory as a pattern. Where each learned sequence differs a little from the
last, nearly every learn is a new pattern and the node grows with its data. This pilot looks at a learn that
first asks the node what it already holds:

1. **A gate.** One number, read from a prediction of the STM against the node, that says a stored pattern
   already explains the STM. A threshold on it could be a setting of a session.
2. **What the learn does when the gate fires.** It can leave the STM out, or keep it as a **variation**: its
   difference from the stored pattern, under its own name and with its own frequency.

**KATO has no gate and no variations.** Nothing in `kato/` is changed by this study. Everything ran in process
on KATO's own matcher and scores, on generated data, on nodes of a few hundred to {{sep.patterns}} patterns.
[The harness](../../../variation_learning/README.md) says how. Section 7 lists what that leaves open.

A figure is in a table below unless the text says where else it comes from. **Reasoning** marks an argument
that was not measured. A point is one query in a hundred. This file is built from the result files beside
it: `python -m benchmarks.variation_learning.report`.

## In short

1. **A probability is the wrong scale for the threshold.** `bayesian_posterior` and `chance_posterior` are
   built from `2^good_odds`, and `good_odds` moves by tens of bits between a close pattern and a distant
   one. On a pattern of {{cases.p.symbols}} symbols both read {{sweep.posterior.6}} with 6 symbols
   replaced, {{sweep.posterior.7}} with 7 and {{sweep.posterior.8}} with 8. On a stream of {{sep.new}} new
   sequences, "1 - `chance_posterior` at least 0.8" fired on {{sep.one_minus_chance.fires.080}} and sent
   {{sep.one_minus_chance.wrong.080}} sequences to a different pattern. It sends 99 in 100 to a true variant
   only {{sep.one_minus_chance.threshold_at_99}}.
2. **`good_odds` in bits works for a long STM and cannot work for a short one.** At a threshold of
   {{sep.good_odds.value_at_99}} bits it finds {{sep.good_odds.longer.found}} of the true variants of STMs
   of more than {{sep.short.symbols}} symbols and {{sep.good_odds.short.found}} of the shorter ones. An STM
   of a few symbols cannot earn that many bits, however well it matches.
3. **As a share, the same evidence does not depend on the STM's length:** the weight of evidence divided by
   what the STM would earn against a pattern identical to itself. This **evidence ratio** is 1 for an exact
   copy, and one minus it is what the difference costs in the model's bits, as a share of the STM stored
   whole. It has to charge the part of the pattern the STM never
   reached: without that charge, any stretch of a longer pattern scores 1, and the value never sends 95 in
   100 to a true variant.
4. **On this data `similarity` is the better share, and weighting symbols by information did not help.**
   With 99 in 100 sent to a true variant, `similarity` finds {{sep.similarity.recall_at_99}} of the true
   variants, the evidence ratio {{sep.evidence_ratio_whole.recall_at_99}}, and `similarity` with each symbol
   counted by its bits {{sep.information_similarity.recall_at_99}}. Section 2.5 says why this data is a weak
   test of the weighting.
5. **Every value is at its weakest for an STM of up to {{sep.short.symbols}} symbols.** At those thresholds,
   `similarity` and the evidence ratio send no longer STM to a different pattern: all their wrong choices
   are short STMs. Those hold {{sep.short.symbol_share}} of the symbols of the new sequences, so leaving
   them out of the gate costs little.
6. **Not storing the STM cost answers.** Every arm that left it out answered fewer next-event queries right
   than the node that learns everything, on both seeds: {{fb.lossy.below.min}} to {{fb.lossy.below.max}}
   points fewer, for {{fb.lossy.fewer.min}} to {{fb.lossy.fewer.max}} fewer patterns.
   {{fb.lossy.within_chance}} of the {{fb.lossy.differences}} differences are within chance. **On real
   data there was no cost beyond chance with `similarity` at 0.9, and a cost on two data sets of nine with
   gates that left out more:** [the real-data notes](../real/notes.md), section 2.
7. **Keeping the STM as a variation cost none.** The node then holds what it holds today and answers as it
   does today. Stored as differences from one whole pattern, its content came to {{st.loose.json.min}} to
   {{st.loose.json.max}} of its JSON bytes at thresholds of 0.5 and 0.65, with {{st.loose.protos.min}} to
   {{st.loose.protos.max}} of the patterns still stored whole.
8. **The difference runs from the stored pattern to the variation,** as splices on its flat symbols.
   KATO's own `SequenceMatcher.get_opcodes()` gives them. All {{st.variations}} variations of the pilot were
   rebuilt to the name of the sequence that was learned.
9. **A variation's name should be the SHA-1 of its own content,** as for every pattern today. Then a node above
   learns the same names it would have learned without the feature, and nothing has to be renamed when a
   family is regrouped.
10. **The structure does not make a prediction faster by itself.** The matcher runs once for each candidate,
    and the candidates are the same patterns: {{sel.candidates.share.min.010}} to
    {{sel.candidates.share.max.010}} of the node at a `recall_threshold` of 0.1.
11. **If a family's base is changed, take its medoid.** Differences taken from it were
    {{st.medoid.smaller.min.1}} to {{st.medoid.smaller.max.1}} smaller than from the first learned member on
    one seed and {{st.medoid.smaller.min.2}} to {{st.medoid.smaller.max.2}} on the other. **On real data the
    first learned member was as good a base as any:** [the real-data notes](../real/notes.md), section 3.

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

- `chance_posterior` is the probability that **no** learned pattern explains the STM better than chance,
  taken over every candidate at once. It is not the probability that one given pattern explains the STM.
- "1 - `chance_posterior` at least 0.8" says the same as "the sum of `2^G` is at least 4". One candidate
  with a `good_odds` of 2 bits is enough.
- `bayesian_posterior` is a share among the candidates. It falls when a second pattern explains the STM as
  well as the first, which is what a growing family of near copies produces.

### 2.2 Controlled cases

P is a learned pattern of {{cases.p.symbols}} single-symbol events in a node of {{cases.node.patterns}}
patterns ({{cases.node.learns}} learns). In that node a matched symbol earns {{cases.bits.lowest}} to
{{cases.bits.highest}} bits, and a missing or extra symbol costs 4.32. A block of P's symbols is replaced by
symbols the node has rarely or never learned, and the result is presented as the STM.

{{table:sweep}}

- **The two posterior values are a switch.** `good_odds` falls from {{sweep.odds.0}} bits to
  {{sweep.odds.6}} while both stay at {{sweep.posterior.6}}. They read {{sweep.posterior.7}} at
  {{sweep.odds.7}} bits, {{sweep.posterior.8}} at {{sweep.odds.8}} and {{sweep.posterior.9}} at
  {{sweep.odds.9}}. A threshold of 0.8 on either sits between 7 and 8 replaced symbols.
- **They are shared.** With a twin of P in the node (one other symbol differs, the same frequency) and an
  STM both explain equally, P and the twin each get a `bayesian_posterior` of {{split.P.posterior}}. Both
  have an evidence ratio of {{split.P.ratio}}.
- **The evidence ratio is a scale, and a steep one:** {{sweep.ratio.1}} at one replaced symbol in
  {{cases.p.symbols}}, {{sweep.ratio.2}} at two. The replacing symbols here are the most expensive kind.

Other kinds of difference, same P:

{{table:cases}}

- **A stretch of P is "fully explained"** by the evidence ratio as `bayesian_likelihood` has it:
  {{case.first_half.ratio}} for either half. The model takes the unobserved past and future as given. With
  those symbols charged at 4.32 bits each, the halves score {{case.first_half.whole}} and
  {{case.second_half.whole}}.
- **A different ending is the cheapest replacement without the charge** ({{case.last_replaced_rare.ratio}}
  against {{case.replaced_1_rare.ratio}} for the same replacement in the middle): the pattern's own last
  symbol falls into `future` and is not counted missing. With the charge it costs what the others cost
  ({{case.last_replaced_rare.whole}}). The ending is what a next-event query asks for.
- **A rarer foreign symbol costs more.** Replaced by one of the node's most frequent symbols
  ({{cases.bits.common}} bits), a symbol lowers the ratio to {{case.replaced_1_common.ratio}}. Replaced by
  one the node has never learned ({{cases.bits.rare}} bits), to {{case.replaced_1_rare.ratio}}.
  `similarity` reads both as {{case.replaced_1_rare.similarity}}.

### 2.3 The evidence ratio

```
W_self          = sum over the STM's symbols of log2(0.95 / q(s))     what the STM earns against itself
evidence ratio  = W / W_self
whole pattern   = (W - 4.32 x symbols of the pattern in past and future) / W_self
```

The difference between the two weights is exact, and a unit test holds every candidate of a small node to
it:

```
W_self - W  =  4.32 x missing  +  sum over extras of (4.32 + log2(0.95 / q(s)))
```

**Reasoning.** The right-hand side is what it costs, in the model's bits, to turn the pattern's `present`
into the STM: 4.32 bits to drop a symbol, 4.32 bits plus the symbol's own bits to add one. So one minus the
evidence ratio is the size of the difference as a share of the size of the STM stored whole, and a threshold
has an operational meaning: at 0.8, a variation costs at most a fifth of an independent pattern. This is
also the sense in which the ratio measures information gained. What a learn would add to the node, beyond
the pattern it already holds, is the difference.

"Evidence ratio" is a working name. Neither form is a field of the prediction object. Both are computed from
what a prediction already has: `bayesian_likelihood`, `past`, `future` and the node's symbol counts.

### 2.4 True variants against different patterns

A stream of {{sep.learns}} noisy occurrences of a {{sep.library}}-pattern library was learned in order, as
KATO learns today. {{sep.new}} of them were new sequences, and {{sep.with_true}} of those had a **true
variant** stored: a pattern that came from the same library pattern. Before a new sequence was learned it
was presented as the STM at a `recall_threshold` of 0.1, and each value picked its best candidate.

Each cell: the share of the new sequences the value fires on; the share of those it sends to a true variant
(precision); the share of the {{sep.with_true}} it finds (recall); the sequences it sends to a different
pattern.

{{table:separation}}

The scales differ, so equal thresholds are not equal demands. The next table gives each value the lowest
threshold at which it sends 99, or 95, in 100 to a true variant, and says how many true variants it then
finds. The last two rows are in bits and have no place in the table above.

{{table:separation_at_precision}}

By the length of the STM, each value at its threshold for 99 in 100. Each cell: true variants found, of
those stored; then sequences sent to a different pattern, of those the value fired on.

{{table:separation_by_length}}

- **`similarity` finds the most.** At equal thresholds the evidence ratio looks the more careful of the
  two: at 0.65 it sends {{sep.evidence_ratio_whole.wrong.065}} sequences to a different pattern and
  `similarity` {{sep.similarity.wrong.065}}. That is the scale. With each at its own threshold for 99 in
  100, `similarity` finds {{sep.similarity.recall_at_99}} of the true variants and the evidence ratio
  {{sep.evidence_ratio_whole.recall_at_99}}.
- **Counting symbols by their bits finds fewer.** `similarity` with each symbol counted by its bits is the
  same formula on the same alignment, so the two rows differ in the weighting alone:
  {{sep.information_similarity.recall_at_99}} against {{sep.similarity.recall_at_99}} at 99 in 100, and
  {{sep.information_similarity.recall_at_95}} against {{sep.similarity.recall_at_95}} at 95 in 100.
- **The probabilities do not grade.** The row of 1 - `chance_posterior` hardly changes between 0.5 and 0.95:
  {{sep.chance.fires_spread}} points in what it fires on. Of its {{sep.chance.values}} values,
  {{sep.chance.between}} lie between 0.2 and 0.8. The {{sep.one_minus_chance.wrong.080}} sequences it sent
  to a different pattern at 0.8 went to patterns with a median `similarity` of
  {{sep.chance.wrong_similarity_median}}. What it can tell apart lies above
  {{sep.one_minus_chance.value_at_95}}, where it is `good_odds` in another notation.
- **`bayesian_posterior` misses the variants it should find.** Precision stays near 94% at every threshold
  while recall falls. **Reasoning:** several stored variants of one sequence share the posterior, as P and
  its twin do in section 2.2.
- **`good_odds` in bits finds nearly every true variant of a long STM and few of a short one.** At
  {{sep.good_odds.value_at_99}} bits it finds {{sep.good_odds.longer.found}} of the true variants of STMs
  of more than {{sep.short.symbols}} symbols, against {{sep.similarity.longer.found}} for `similarity` and
  {{sep.evidence_ratio_whole.longer.found}} for the evidence ratio. It sends
  {{sep.good_odds.longer.wrong}} of those STMs to a different pattern, where the two shares send none. Of
  the shorter ones it finds {{sep.good_odds.short.found}}.
- **A fixed number of bits of difference does not work at all** (the last row of the second table).
  **Reasoning:** a short STM differs from a different short pattern by fewer bits than a long STM differs
  from its own noisy copy.
- **Short STMs are where every value is weakest.** {{sep.short.new}} of the new sequences have up to
  {{sep.short.symbols}} symbols, and {{sep.short.with_true}} of them have a true variant stored.
  `similarity` finds {{sep.similarity.short.found}} of those and the evidence ratio
  {{sep.evidence_ratio_whole.short.found}}. Every sequence either of them sends to a different pattern is
  among the short ones: {{sep.similarity.short.wrong}} for `similarity` and
  {{sep.evidence_ratio_whole.short.wrong}} for the evidence ratio.
- **Without the charge for the unobserved part, the evidence ratio never reaches 95 in 100.**
  {{sep.evidence_ratio.wrong.095}} sequences score 0.95 or more against a pattern from a different library
  pattern. With the charge, {{sep.evidence_ratio_whole.wrong.095}} do. **Reasoning:** they are stretches of
  longer patterns.
- **Matched information without the 4.32-bit charges** (the last two rows of the first table) sends more
  sequences to a different pattern than `similarity` at every threshold.
- **`good_odds` over the STM's own evidence** adds the prior, `log2(frequency / F)`, to the numerator. It
  finds fewer true variants than the evidence ratio at every threshold. **Reasoning:** `F` grows with every
  learn, so the same match scores lower in a larger node: a gate that tightens as training goes on.
- **Two values together** were tried one way: a sequence goes where `good_odds` sends it when that reaches
  its threshold, and otherwise where the share sends it. With `similarity` that finds
  {{sep.either.similarity.recall}} at a precision of {{sep.either.similarity.precision}}, and with the
  evidence ratio {{sep.either.evidence_ratio_whole.recall}} at
  {{sep.either.evidence_ratio_whole.precision}}: a few more true variants, and the wrong choices of both.

### 2.5 What this says about the choice, and what it cannot say

- **Not a probability.** Neither posterior field.
- **A share, read against the whole pattern.** `similarity` or the evidence ratio with the unobserved
  symbols charged. `good_odds` then breaks ties between patterns that pass, and the pattern name after it.
- **Leave a short STM out of the gate. Reasoning:** an STM of up to {{sep.short.symbols}} symbols is
  where every value makes its wrong choices, and it is the cheapest pattern to store whole.
- **`similarity` did better here, and this data favours it. Reasoning:** the generator's noise falls on
  every symbol alike, so which symbol a sequence lost or gained says nothing about the pattern it came
  from. A value that weights symbols by information charges more when the noise happens to fall on a rare
  symbol ({{case.replaced_1_rare.ratio}} against {{case.replaced_1_common.ratio}} in section 2.2). That is
  the right price for storing the difference. As evidence about sameness it is scatter, and a threshold has
  to be set above it.
- **Where weighting should matter is not in this data. Reasoning:** `similarity` is at risk where two
  different sequences share many frequent symbols, as two sentences share their function words. A weighted
  value is at risk where a sequence carries symbols that are new every time, such as identifiers: each is
  the most expensive difference there is. Both need data that has them, so the value should be a setting
  until real data has been read.

## 3. What a learn does when the gate fires

### 3.1 The arms

A {{fb.library}}-pattern library, about 1,200 noisy occurrences learned in order ({{fb.learns.1}} on seed 1,
{{fb.learns.2}} on seed 2), then {{fb.queries}} next-event queries: an STM of 5 events from the middle of a
clean library pattern, through the same {{fb.noise}}% noise. A query is right when the top entry of
`future_potentials` is the event that followed. Seed 1 is {{fb.seed.1}}, seed 2 is {{fb.seed.2}}.

| Arm | When the gate fires |
|---|---|
| `all` | No gate: every sequence is its own pattern, as KATO learns |
| `oracle` | No gate: the clean library pattern of each occurrence is learned instead |
| `count:<value>:<threshold>` | The STM is not stored; the chosen pattern is learned once more |
| `drop:<value>:<threshold>` | The STM is not stored and nothing is counted |
| `cleanfirst_count:...` | As `count`, on a stream whose first occurrence of each library pattern is the clean one |
| `variation:<value>:<threshold>` | The STM is kept as a variation of the chosen proto; the gate is asked against protos only |

{{table:accuracy}}

Gained, lost: the queries only that arm, or only `all`, gets right. p: an exact two-sided sign test.

- **On the plain stream, every arm that does not store the STM is below `all` on both seeds,** by
  {{fb.lossy.below.min.1}} to {{fb.lossy.below.max.1}} points on seed 1 and {{fb.lossy.below.min.2}} to
  {{fb.lossy.below.max.2}} on seed 2 ({{fb.lossy.arms}} arms). {{fb.lossy.within_chance}} of the
  {{fb.lossy.differences}} differences are within chance at {{fb.queries}} queries (p above 0.1). This is a
  result on generated data, whose queries ask for the continuation of the very patterns whose copies were
  left out. On nine real data sets the arm with `similarity` at 0.9 was within chance of `all` on every
  one, and the arms that left out more lost answers on two of them:
  [the real-data notes](../real/notes.md), section 2.
- **Which sequence stands for the family matters.** `cleanfirst_count` is
  {{fb.right.cleanfirst_count:evidence_ratio:0.65.1}} and {{fb.right.cleanfirst_count:evidence_ratio:0.65.2}},
  against {{fb.right.count:evidence_ratio:0.65.1}} and {{fb.right.count:evidence_ratio:0.65.2}} for the same
  gate on the plain stream, and `oracle` is {{fb.right.oracle.1}} and {{fb.right.oracle.2}}. **Reasoning:**
  the first learned member is a noisy copy, and in a `count` arm it is all that is left of its family.
- **`count` against `drop`:** {{fb.right.count:evidence_ratio:0.65.1}} against
  {{fb.right.drop:evidence_ratio:0.65.1}}, and {{fb.right.count:evidence_ratio:0.65.2}} against
  {{fb.right.drop:evidence_ratio:0.65.2}}.
- **`oracle` against `all` has no steady sign:** {{fb.points.oracle.1}} points below it on seed 1
  (p = {{fb.p.oracle.1}}) and {{fb.points.oracle.2}} above it on seed 2 (p = {{fb.p.oracle.2}}). One clean
  pattern for each family is not reliably better than every noisy copy.
- **The gate values cannot be ranked on these answers.** The arms differ by a few queries, and their order
  changes between the seeds.
- **The variation arms give `all`'s answers:** {{fb.variation.differing}} of {{fb.variation.answers}}
  differ, over both seeds and all {{fb.variation.arms}} gates. That is by construction, since every sequence
  and its own count are kept, and it checks the bookkeeping.

### 3.2 What each choice gives up

**Reasoning**, apart from the first row.

| | Not stored (`count`, `drop`) | Stored as a variation |
|---|---|---|
| Answers | Change; in the pilot, for the worse | Unchanged, while a family is opened whenever a member can match |
| What the threshold trades | Storage against answers | Storage against work at prediction |
| The same learns in another order | A different node: the first learned member is the one that stays | The same patterns and counts; only the grouping differs |
| Two sessions learning into one node | Which sequence is kept depends on timing | The grouping depends on timing; the content does not |
| Trace | `count`: a frequency that includes sequences the pattern never was. `drop`: learns that leave no record | Every learned sequence can be rebuilt |

A unit test learns one stream forwards and backwards. With variations the two nodes hold the same patterns
and counts and give the same `future_potentials`. With `count` they hold different patterns.

### 3.3 What a gate costs at learn

A learn runs no matching today (`PatternProcessor.learn_from`, `SuperKnowledgeBase.learnPattern`).
**Reasoning:** a gate needs one matching pass for each sequence whose content is new, so a gated learn of new
content costs about what a prediction costs. Two things limit that. A content the node already holds needs
no gate: the claim of its frequency key already says it is known. And when auto-learning fires inside an
observe with `process_predictions` on, the same STM has just been matched, so the gate can read that pass
instead of making its own.

## 4. A variation as a difference

### 4.1 Splices

A pattern is laid out as a flat list of items: its symbols in order, with a boundary item between two
events. A difference is a list of splices on the proto's items:

```
[[position in the proto's items, items removed, [items inserted]], ...]      in rising position
```

- The matcher already works on the flat layout, and `SequenceMatcher(proto, variation).get_opcodes()` with
  the `equal` entries left out is the list of splices. No new alignment code is needed.
- Rebuilding is one pass of copying.
- The boundary is an item that no symbol can be (`None` in the harness, `null` in JSON), so no symbol is
  reserved, and a difference that leaves the events alone carries nothing about them.
- A string such as `+X-Y@5` is this list written as text. It can be how a difference is shown. As a stored
  form it has to be parsed, and a symbol can hold any character.

Differences from the matcher's alignment and from a longest common subsequence (RapidFuzz, with operations
that touch merged) were within {{st.alignment.spread}} of each other in bytes. The matcher's were the
smaller in {{st.alignment.blocks_smaller}} of {{st.alignment.arms}} arms: the longest common subsequence
writes out fewer symbols and needs more splices. All {{st.variations}} variations of the variation arms were
rebuilt from each kind, {{st.rebuilds}} rebuilds, and every one gave the name of the sequence that was
learned.

**A limit of the matcher.** It takes the longest block first and can pair the wrong occurrences where a
symbol repeats. For P of section 2.2 with every other symbol replaced it finds {{miss.matcher}} matches where
the longest common subsequence has {{miss.lcs}}. A difference built on that alignment is still exact, but
larger than it has to be, and every gate value built on the matches reads such a pair too low.

### 4.2 Sizes

The shares are for differences from the matcher's alignment, the one KATO has at hand.

{{table:storage}}

- **At thresholds of 0.5 and 0.65** the node's content is {{st.loose.json.min}} to {{st.loose.json.max}} of
  its JSON bytes and {{st.loose.symbols.min}} to {{st.loose.symbols.max}} of its stored symbols, with
  {{st.loose.protos.min}} to {{st.loose.protos.max}} of the patterns kept whole.
- **A stricter threshold stores less as differences:** at 0.8 the content is {{st.strict.json.min}} to
  {{st.strict.json.max}}.
- **Families are uneven.** The largest holds {{st.largest.min}} to {{st.largest.max}} members, and
  {{st.alone.min}} to {{st.alone.max}} of the protos have no variation.
- **Without the charge, a family collects stretches.** Under the evidence ratio of `present` only,
  {{st.contiguous.evidence_ratio.min}} to {{st.contiguous.evidence_ratio.max}} of the variations are a
  contiguous part of their proto. Under the whole-pattern form, {{st.contiguous.evidence_ratio_whole.min}}
  to {{st.contiguous.evidence_ratio_whole.max}}.
- These are bytes of pattern content as compact JSON. ClickHouse's compressed bytes and Redis memory were
  not measured.

### 4.3 Which member the differences are taken from

The last column of the table, with differences from a longest common subsequence. From the **medoid**, the member with the smallest total difference to the
others, differences were {{st.medoid.smaller.min.1}} to {{st.medoid.smaller.max.1}} smaller than from the
first learned member on seed 1 and {{st.medoid.smaller.min.2}} to {{st.medoid.smaller.max.2}} on seed 2.
From the most learned member they changed by {{st.most.evidence_ratio.min}} to
{{st.most.evidence_ratio.max}} under the `present`-only gate and by {{st.most.evidence_ratio_whole.min}} to
{{st.most.evidence_ratio_whole.max}} under the whole-pattern gate.

**Reasoning.** The first learned member is a noisy copy, so every difference taken from it first undoes its
noise. Under the `present`-only gate a family also holds short stretches that are learned often, and the
most learned member can be one of them. With names that come from content (4.4), changing the base is a
storage operation: no name changes, in this node or in a node above it.

This is a property of the generated families, which are noisy copies of one clean pattern. On nine real
data sets the first learned member was as good a base as any, and the most learned one was never a smaller
one: [the real-data notes](../real/notes.md), section 3.

### 4.4 Names

**Reasoning.** A variation's name should be the SHA-1 of its own content, computed as `Pattern.name` is
today, and never a hash of the difference: two different lists of splices can give the same content.

| Name of a variation | Read back by name | A node above | The base changes later | Today's check on a stored name |
|---|---|---|---|---|
| **SHA-1 of its own content** | Exact, rebuilt from the proto | Learns the strings it would have learned without the feature | Nothing to rename | Passes |
| Proto's name plus the stored difference | Exact | Names depend on which proto a sequence met first | Every name of the family changes, and every pattern above that holds one | Would have to be widened |
| Proto's name plus the difference to the STM | Not the learned sequence | The name at prediction differs from the name at learn | As above | Would have to be widened |
| Proto's name only | Gives the proto's content | Sees one symbol for a whole family | Names change | Passes |

- A stored pattern name is checked against `^[0-9a-f]{40}$` today (`validate_pattern_name` in
  `kato/storage/identifiers.py`): the storage code writes names into ClickHouse statement text where a
  parameter cannot be bound, and a name that embeds symbols would put observed data there. That is a
  safeguard of the present code and not a rule of the design. It governs what is stored, not what one node
  sends to another.
- **What a node sends up is a separate question from what a variation is called,** and it was tested on real
  data: the proto's name with the member's name, with the stored difference, or with the difference in
  parts, each as one event of the node above. [The real-data notes](../real/notes.md), section 4.
- Where one node's pattern names are another node's symbols, the node above learns the names the node below
  returned from its learns and later observes the names the node below predicts. A name has to be the same
  string both times. A name that includes the difference to the current STM is new for every observation
  and matches nothing above.
- The difference between a pattern and the STM is already in every prediction: `missing`, `extras` and
  `anomalies`. A prediction for a variation could carry one more field naming its proto.

### 4.5 Where it could be stored

For each pattern KATO writes a `patterns_data` row (`pattern_data`, `token_set`, a MinHash signature of 100
values, 20 LSH band hashes), a `patterns_metadata` row, a Redis frequency key, and the pattern's name into
one Redis set for each of its distinct symbols. `patterns_metadata` is a `ReplacingMergeTree`: a change
writes the whole row again.

**Reasoning, not built and not measured.** Kept as a field of the proto's row, every new variation would
write all the earlier ones of its family again. A table of its own gives the same ownership without that:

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
- Reading a variation by name needs the way from its name to its proto: a skip index or a second narrow
  table.

Open: the emotives and metadata of a variation, retiring and purging a proto that has variations, and what
all of this takes on disk.

## 5. Prediction

### 5.1 A family is a mixture

Every sum of the ensemble can be taken family by family and then over the families:

- a family's odds against chance are the sum of its members' `2^good_odds`, and `chance_posterior` is one
  over one plus the sum over the families;
- a family's weight is the sum of its members' `e^potential`, and `future_potentials` adds each family's
  weight by next event.

Over 100 queries of each variation arm the two-level sums differed from KATO's flat sums by at most
{{two.future}} (`future_potentials`) and {{two.chance}} (`chance_posterior`): floating-point rounding. A
prediction object for a family, with its own `future_potentials` over its members, is therefore consistent
with the ensemble, and families can be summed independently of each other.

### 5.2 What has to be read and matched

{{table:selection}}

- **Today**, KATO's recall bound returns {{sel.today.share.min.010}} to {{sel.today.share.max.010}} of the
  node at a `recall_threshold` of 0.1, and the matcher keeps {{sel.candidates.share.min.010}} to
  {{sel.candidates.share.max.010}} of the node as candidates. Each candidate costs one pass of the matcher.
- **The candidates do not change** when variations are stored as differences: a variation that matches is
  still a candidate, and has to be rebuilt and matched.
- **A recall-safe family bound returns more rows than today's bound,** not fewer:
  {{sel.family.rows.min.010}} to {{sel.family.rows.max.010}} against {{sel.today.rows.min.010}} to
  {{sel.today.rows.max.010}} at 0.1. It is today's bound taken over a family: its shortest and longest
  member, and each symbol's highest count in a member. It never left out a pattern the matcher keeps, which
  the run checks on every query. Opening a family brings all of its members, including those that could not
  pass alone.
- **Proto-gated** opening (a family is read only when its proto is itself a candidate) changes the top
  answer of {{sel.gated.changed.min.010}} to {{sel.gated.changed.max.010}} of {{fb.queries}} queries at 0.1
  and of {{sel.gated.changed.min.030}} to {{sel.gated.changed.max.030}} at 0.3.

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
  one shifted by an event. P shifted by 3 of {{cases.p.symbols}} scores {{case.shifted_3.ratio}} on the
  evidence ratio and {{case.shifted_3.whole}} with the whole pattern charged. With short windows and a low
  threshold the gate would chain consecutive windows as variations of one another. That is cheap storage
  for overlapping windows. It is not a family of noisy copies, and under `count` it would throw windows away.

## 7. What this does not show

1. **Generated data only.** One symbol in each event. Noise that treats every symbol alike. No symbol that
   varies without carrying information. Nine real data sets are in
   [the real-data notes](../real/notes.md).
2. **Small.** Nodes of a few hundred to {{sep.patterns}} patterns. Two seeds for the answers and one for the
   separation. {{fb.queries}} queries, so one point is four queries.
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
