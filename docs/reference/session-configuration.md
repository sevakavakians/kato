# Session Configuration Reference

Complete reference for session-specific configuration parameters.

## Overview

Session configuration allows per-session customization of KATO's behavior. Each session can have different settings while sharing learned patterns (LTM) via `node_id`.

**Configuration Method**: See [API - Configuration](api/configuration.md)

A session config (create or update) that sends a node value (`sort_symbols`, `vector_event_mode`, `vector_search_limit`), `indexer_type` (not a setting: a node stores its vectors in its Qdrant collection and matches them by nearest-neighbour search) or `enable_filter_metrics` (a server setting, `ENABLE_FILTER_METRICS`) gets `400` with `validation_errors` naming the key and where it is set.

## Node Configuration

These shape what a node stores, so they are set per node with `POST /sessions/{session_id}/node-config` and every session of the node uses them. Only the fields sent change; `null` resets a field to its default. `GET /sessions/{session_id}/node-config` returns the four values and `sources` (per field, `"node"` or `"default"`). They are stored in ClickHouse `kato.node_config`, and `clear-all` keeps them.

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `max_persistence` | integer | 1-100 | 5 | How many emotive entries each pattern keeps; every learn trims the stored window to it |
| `sort_symbols` | boolean | true\|false | true | Sort symbols alphabetically within each event. Event order is part of a pattern's name. A node used with character-level matching sets false |
| `vector_event_mode` | string | neighbors_plus_self\|self_only | neighbors_plus_self | Symbols a vector observation emits: nearest-neighbour IDs plus its own ID, or only its own ID |
| `vector_search_limit` | integer | 1-100 | 3 | Nearest-neighbour IDs retrieved per vector. They become STM symbols, so changing this changes the identity of patterns learned afterwards |

## Learning Configuration

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `max_pattern_length` | integer | 0+ | 0 | Auto-learn when STM reaches this length (0=manual only) |
| `persistence` | integer | 1-100 | the node maximum | How many of each pattern's newest stored emotive entries this session's predictions average, capped at the node maximum (`POST /sessions/{session_id}/node-config`, default 5). Unset, the session reports the node maximum. Does not change what a learn stores |
| `recall_threshold` | float | >0.0-1.0 | 0.1 | Pattern matching sensitivity threshold |
| `stm_mode` | string | CLEAR\|ROLLING | CLEAR | STM behavior after auto-learning |

## Processing Configuration

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `return_vector_search_results` | boolean | true\|false | false | Include vector search diagnostics in observation responses |
| `max_predictions` | integer | 1-10000 | 100 | Maximum predictions to return |
| `process_predictions` | boolean | true\|false | true | Enable prediction processing |
| `use_token_matching` | boolean | true\|false | true | Token-level (true) vs character-level (false) matching. Selects the algorithm only; character-level matching belongs on a node with `sort_symbols` false |
| `fuzzy_token_threshold` | float | 0.0-1.0 | 0.0 | Fuzzy token matching threshold (0.0=disabled, exact matching only) |
| `rank_sort_algo` | string | See below | potential | Prediction ranking metric |
| `potential_weights` | list of 11 numbers | finite numbers | the fitted weights | The weights `potential` gives its eleven terms (see below) |

### Prediction Ranking

The `rank_sort_algo` parameter controls how predictions are sorted and prioritized. It accepts every numeric metric of the prediction object. Predictions are ranked highest value first, equal values are ordered by pattern name, and every candidate above `recall_threshold` is ranked before the list is cut to `max_predictions`.

| Value | Description | Use Case |
|-------|-------------|----------|
| `potential` | Weighted sum of eleven match terms (default) | General purpose; the best ranking key, or level with the best, in nearly every case measured |
| `good_odds` | Posterior log-odds of the pattern against chance, in bits | Rankings explained term by term; comparing matches across requests |
| `similarity` | Pattern match score | Whole-sequence matches |
| `evidence` | Share of the pattern observed | Nearly complete patterns first |
| `confidence` | Share of the matched events observed | Complete events first |
| `snr` | Signal-to-noise ratio | Matches with few unexpected symbols |
| `fragmentation` | Matched blocks minus one | Diagnostics: the most fragmented matches first |
| `frequency` | Pattern frequency | Common patterns first |
| `bayesian_posterior` | Probability that the pattern produced the observation | Same order as `good_odds` |
| `bayesian_prior` | The pattern's share of the node's learns | Same order as `frequency` |
| `bayesian_likelihood` | Weight of evidence for the pattern over chance, in bits | Match strength without frequency |
| `predictive_information` | The prediction's part of the STM's information about the next event, in bits | Informative patterns first |
| `confluence` | How far the pattern is from a chance co-occurrence, in bits | Distinctive learned patterns first |
| `entropy` | Shannon entropy of the pattern's symbols | Varied patterns first |
| `normalized_entropy` | Entropy over the node's maximum | Information density |
| `global_normalized_entropy` | Entropy from node-wide symbol probabilities | Cross-pattern comparison |
| `tfidf_score` | TF-IDF score of the pattern | Patterns with rare symbols first |
| `itfdf_similarity` | Closeness on shared symbols, scaled by frequency share | Symbol-overlap ranking |
| `event_cohesion` | Observed events sitting together in pattern events | Co-occurrence over sequence |
| `onset_alignment` | How early in the pattern the observation lands | Patterns that start with the observation first |
| `weighted_similarity` | Emotive-weighted similarity | Overstated for multi-symbol STMs (known limitation, being fixed) |
| `weighted_evidence` | Emotive-weighted evidence | Overstated for multi-symbol STMs (known limitation, being fixed) |
| `weighted_confidence` | Emotive-weighted confidence | Overstated for multi-symbol STMs (known limitation, being fixed) |
| `weighted_snr` | Emotive-weighted SNR | Overstated for multi-symbol STMs (known limitation, being fixed) |

The affinity-weighted metrics overstate the match for STMs of two or more symbols (a known limitation, being fixed). The metrics are `null` unless `affinity_emotive` is set; a prediction with a `null` value ranks below every prediction that has one. Formulas, and the note that they have not been measured: [Prediction Object Reference](prediction-object.md#32-weighted_similarity-weighted_evidence-weighted_confidence-weighted_snr-float-or-null).

Which key to use when, measured on eight kinds of data: [Ranking Benchmark](ranking-benchmark.md). To measure the keys on your own instance, run the [benchmark](../../benchmarks/ranking/README.md) yourself.

**Example:**
```json
{
  "rank_sort_algo": "similarity",
  "max_predictions": 10
}
```

### Potential Weights

`potential`, the default ranking key, is a weighted sum of eleven terms with weights fitted once offline. `potential_weights` replaces those weights for the session: a list of eleven finite numbers, one per term, in this order: `snr`, `fragmentation`, `inverse_fragmentation`, `last_event_matched`, `last_event_share`, `recency_07`, `recency_09`, `tversky`, `cosine_idf_present`, `evidence_to_end`, `log_frequency`. Any other value (another length, a string, a boolean, NaN or infinity) is a 400 naming `potential_weights`, on session create and on config update alike. `null` restores the fitted weights, and `GET /sessions/{session_id}/config` shows them when the session has none of its own.

The weights also shape `future_potentials`, `ends_here` and `predictive_information`, which are computed from `e^potential` over the candidates, whatever `rank_sort_algo` is. `good_odds`, the `bayesian_*` fields and `chance_posterior` do not use them. Dividing every weight by the same number above 1 keeps the ranking and spreads `future_potentials` over more candidates.

The terms and the fitted weights are described in [Predictive Potential Function](../research/potential-function.md#terms-and-weights). How to choose weights for your own data is in [Setting Your Own Weights](../research/potential-function.md#setting-your-own-weights).

**Example** (rank on frequency alone):
```json
{
  "potential_weights": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]
}
```

## Filter Pipeline Configuration

### Pipeline Specification

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `filter_pipeline` | array[string] | [] | Ordered list of filter stages (empty = no pre-filtering) |

**Valid Filters**: `jaccard`, `bloom`, `minhash`, `rapidfuzz`. Any other name is refused with a 400.

### Jaccard Filter

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `jaccard_threshold` | float | 0.0-1.0 | 0.3 | Minimum Jaccard similarity |
| `jaccard_min_overlap` | integer | 1+ | 2 | Minimum absolute token overlap count |

### MinHash/LSH Filter

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `minhash_threshold` | float | 0.0-1.0 | 0.7 | Estimated Jaccard threshold for LSH |
| `minhash_bands` | integer | 1-100 | 20 | Number of LSH bands (higher = faster, less accurate) |
| `minhash_rows` | integer | 1-20 | 5 | Rows per LSH band |
| `minhash_num_hashes` | integer | 10-256 | 100 | Total MinHash signature size; keep it equal to bands × rows |

**Tuning Guide:**
- **More bands**: Faster queries, more false negatives
- **More rows**: Higher accuracy, slower queries
- **Total hashes = bands × rows** is advised, not enforced. Stored signatures hold 100 hashes, so only the first 100 are compared. When bands × rows is larger than the hashes available, the bands are reduced to fit and a warning is logged; when it is smaller, the bands use only the first bands × rows hashes. The stored layout, 20×5, is matched fastest; any other layout is compared band by band on the stored signature

### Bloom Filter

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `bloom_false_positive_rate` | float | 0.0001-0.1 | 0.01 | False positive rate (1%) |

### Pipeline Control

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `max_candidates_per_stage` | integer | 100+ | 100000 | Safety limit per filter stage |

Filter timing and candidate counts are logged when the server setting `ENABLE_FILTER_METRICS` is true (the default).

## Fuzzy Token Matching

KATO supports fuzzy token-to-token matching for handling misspellings, typos, and minor variations in observed data. When enabled, tokens are compared using similarity scoring, and matches above the threshold are treated as valid matches.

### Configuration

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `fuzzy_token_threshold` | float | 0.0-1.0 | 0.0 | Similarity threshold for fuzzy matching (0.0 = disabled) |

**How It Works:**
- **Disabled (threshold=0.0)**: Only exact token matches are considered (default behavior)
- **Enabled (threshold>0.0)**: Tokens with similarity ≥ threshold are treated as matches
- **Similarity Calculation**: Uses RapidFuzz `fuzz.ratio()` for fast string comparison (0.0-1.0 scale)

**Example:**
```json
{
  "fuzzy_token_threshold": 0.85
}
```

With threshold=0.85, the following fuzzy matches would occur:
- `"bannana"` → `"banana"` (similarity ~0.93) ✓ Match
- `"chery"` → `"cherry"` (similarity ~0.91) ✓ Match
- `"wrld"` → `"world"` (similarity ~0.80) ✗ Below threshold

### Fuzzy Matches Field

When fuzzy matching is enabled, predictions include a `fuzzy_matches` array documenting non-exact matches:

```json
{
  "fuzzy_matches": [
    {
      "observed": "bannana",
      "expected": "banana",
      "similarity": 0.93
    },
    {
      "observed": "chery",
      "expected": "cherry",
      "similarity": 0.91
    }
  ]
}
```

**Key Points:**
- Fuzzy-matched tokens appear in `matches`, not `missing` or `extras`
- Only non-exact matches appear in `fuzzy_matches` (exact matches have no entry)
- Tokens below threshold are treated as mismatches and appear in `missing`/`extras`
- The `fuzzy_matches` field is always present (empty array when fuzzy matching disabled)
- The observed token of each fuzzy match is also listed in `anomalies`, the flat list of every symbol that deviates from the pattern (missing + extras + fuzzy-observed)

### Recommended Thresholds

| Threshold | Tolerance Level | Use Case |
|-----------|----------------|----------|
| 0.0 | Exact only | Production systems requiring precision |
| 0.80 | Moderate | Handling minor typos (1-2 character errors) |
| 0.85 | **Recommended** | Balanced fuzzy matching for most applications |
| 0.90 | Conservative | Near-exact matches only (single character variations) |
| 0.95 | Very strict | Minimal fuzzy matching (capitalization, punctuation) |

### Performance Considerations

- **Library**: Uses RapidFuzz for 5-10x faster similarity calculation vs difflib
- **Overhead**: Minimal performance impact when disabled (threshold=0.0)
- **Active Matching**: O(n×m) where n=STM tokens, m=pattern tokens per candidate
- **Recommendation**: Use with `filter_pipeline` to reduce candidates before fuzzy matching

## Configuration Presets

### High-Precision Mode

```json
{
  "recall_threshold": 0.9,
  "use_token_matching": true,
  "max_predictions": 10,
  "rank_sort_algo": "similarity",
  "jaccard_threshold": 0.8,
  "filter_pipeline": ["jaccard", "rapidfuzz"]
}
```

**Use Cases**: Security, exact matching, high-confidence predictions

### Exploratory Mode

```json
{
  "recall_threshold": 0.1,
  "max_predictions": 1000,
  "use_token_matching": false,
  "rank_sort_algo": "potential",
  "filter_pipeline": ["rapidfuzz"]
}
```

**Use Cases**: Pattern discovery, research, large-scale analysis

Use it on a node that sets `sort_symbols` false (`POST /sessions/{session_id}/node-config`), so events keep their observed order.

### Auto-Learning Mode

```json
{
  "max_pattern_length": 10,
  "stm_mode": "ROLLING",
  "recall_threshold": 0.3,
  "persistence": 5,
  "rank_sort_algo": "evidence",
  "max_predictions": 100
}
```

**Use Cases**: Real-time learning, streaming data, continuous adaptation

### Document Analysis Mode

```json
{
  "use_token_matching": false,
  "recall_threshold": 0.5,
  "max_predictions": 100,
  "rank_sort_algo": "potential"
}
```

**Use Cases**: Document similarity, NLP, fuzzy text matching

Use it on a node that sets `sort_symbols` false (`POST /sessions/{session_id}/node-config`), so events keep their observed order.

### Large-Scale Mode

```json
{
  "filter_pipeline": ["minhash", "bloom", "rapidfuzz"],
  "minhash_threshold": 0.7,
  "minhash_bands": 20,
  "minhash_rows": 5,
  "recall_threshold": 0.3,
  "max_predictions": 100,
  "rank_sort_algo": "potential"
}
```

**Use Cases**: Millions of patterns, scalable similarity search, high-throughput systems

## See Also

- [Configuration API](api/configuration.md) - How to update configuration
- [Environment Variables](configuration-vars.md) - System-level defaults
- [Pattern Matching](../research/pattern-matching.md) - Matching algorithms
