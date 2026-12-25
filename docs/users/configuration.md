# Configuration Guide

User guide for configuring KATO behavior and performance.

## Configuration Levels

KATO has three scopes of configuration:

1. **Server (Environment Variables)**: operational settings only, such as
   connections, workers, timeouts, logging and the session lifecycle. With
   docker compose, set them in `.env`; see
   [which `.env` settings reach KATO](../operations/docker-deployment.md#which-env-settings-reach-kato)
2. **Session (Per-Session Config)**: how a session learns and predicts. A field
   the session does not set uses KATO's default
3. **Node (Node Config)**: what a node stores, shared by every session of its
   `node_id`: `max_persistence`, `sort_symbols`, `vector_event_mode` and
   `vector_search_limit`

Runtime API parameters override the session config for one operation.

Session and node values are not environment variables: KATO refuses to start
when one of them is set as a variable (for example `RECALL_THRESHOLD`,
`STM_MODE`, `SORT_SYMBOLS`, `PERSISTENCE` or `INDEXER_TYPE`), and the error says
where each is set. A session config that sends a node value, `indexer_type` or
`enable_filter_metrics` gets a 400 naming the key.

## Session Configuration

### Creating Session with Configuration

```bash
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "node_id": "my_app",
    "config": {
      "recall_threshold": 0.3,
      "max_predictions": 50,
      "use_token_matching": true,
      "rank_sort_algo": "potential"
    }
  }'
```

### Updating Session Configuration

```bash
# Update configuration for existing session
curl -X POST http://localhost:8000/sessions/{session_id}/config \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "recall_threshold": 0.5,
      "max_predictions": 100
    }
  }'
```

### Viewing Current Configuration

```bash
# Get session details including configuration
curl http://localhost:8000/sessions/{session_id}
```

## Core Configuration Options

### Pattern Matching

#### recall_threshold

Minimum similarity score for pattern matching (greater than 0.0, up to 1.0).

```json
{
  "recall_threshold": 0.3
}
```

**Values**:
- **0.01**: Most permissive (0.0 is refused; the threshold must be greater than 0.0)
- **0.1**: Very permissive (default) - fuzzy matching
- **0.3**: Balanced - partial matches allowed
- **0.5**: Strict - requires majority overlap
- **0.9**: Very strict - near-exact matches only
- **1.0**: Exact matches only

**Use Cases**:
- **Low (0.1-0.3)**: Chatbots, exploratory search, loose associations
- **Medium (0.3-0.6)**: Recommendations, error diagnosis
- **High (0.7-1.0)**: Exact recall, structured workflows

**Example - Strict Matching**:
```bash
# Create session requiring 70% similarity
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "strict_workflow",
    "config": {"recall_threshold": 0.7}
  }'
```

**How Much of a Pattern Must Be Observed**:

With token matching (the default), KATO compares the threshold with the
similarity between the STM and each pattern:

```
similarity = 2 * M / (len(pattern) + len(STM))
```

Lengths are counted in symbols. `M` is the number of matched symbols, the
length of the prediction's `matches`. KATO matches with difflib's method: the
longest run of symbols the two share, then the same again on each side of it.
`M` is never more than the longest common subsequence (the most symbols the
pattern and the STM share in the same order) and is usually equal to it. It
can be smaller when the shared symbols are spread through the pattern: against
`it was the age … it was the epoch`, the STM `the best times was` matches only
`was`, though `the … was` is also in order.

The pattern's whole length is in the denominator, so the threshold decides how
much of a pattern has to be observed before KATO predicts from it. In the best
case, where every STM symbol matches, a pattern of `P` symbols clears the
threshold once the STM holds `L` of them and:

```
L / P >= recall_threshold / (2 - recall_threshold)
```

| `recall_threshold` | Share of the pattern that must be observed | STM symbols needed for a 100-symbol pattern | Longest pattern a 10-symbol STM can return |
|---|---|---|---|
| 0.02 | 1.0% | 2 | 990 symbols |
| 0.1 (default) | 5.3% | 6 | 190 symbols |
| 0.2 | 11.1% | 12 | 90 symbols |
| 0.3 | 17.6% | 18 | 56 symbols |
| 0.4 | 25.0% | 25 | 40 symbols |
| 0.5 | 33.3% | 34 | 30 symbols |
| 0.6 | 42.9% | 43 | 23 symbols |
| 0.7 | 53.8% | 54 | 18 symbols |
| 0.8 | 66.7% | 67 | 15 symbols |
| 0.9 | 81.8% | 82 | 12 symbols |
| 1.0 | 100% | 100 | 10 symbols |

How to read the table:

- **The share observed is where prediction starts.** At 0.8 a pattern is used
  only for its last third. At 1.0 only a fully observed pattern is returned, and
  it has no `future` left to predict.
- **Choose the threshold from how early you need the prediction.** For
  predictions once a share `f` of a pattern has been observed, set
  `recall_threshold` no higher than `2f / (1 + f)`: 0.18 for 10%, 0.40 for 25%,
  0.66 for 50%, 0.85 for 75%.
- **These are best cases.** An STM symbol that the pattern does not match adds
  to the denominator and not to `M`, so more of the pattern has to be
  observed. With 25 matching symbols and one unmatched symbol, a 100-symbol
  pattern no longer clears 0.4.
- **Symbols are counted, not events.** An event of three symbols counts as three.
- **Position does not matter.** The observed symbols can lie at the start of the
  pattern or in the middle of it.
- **An STM of one symbol is a lookup, not a match.** KATO looks up the patterns
  that hold the symbol and does not apply the threshold.
- **The table describes the default, empty `filter_pipeline`.** A configured
  filter runs before the similarity comparison and can drop a pattern that would
  have cleared the threshold. See the
  [Filter Pipeline Guide](../reference/filter-pipeline-guide.md).

A pattern that clears the threshold is a candidate.
[max_predictions](#max_predictions) then limits how many predictions are
returned.

#### use_token_matching

Token-level (true) vs character-level (false) matching.

```json
{
  "use_token_matching": true
}
```

**Token-Level (Default)**:
- Treats each string as atomic unit
- 9x faster than character-level
- Use for: tokenized text, discrete symbols, structured data

**Character-Level**:
- Fuzzy string matching within strings
- 75x faster than legacy difflib
- Use for: document chunks, raw text (rare cases)

**Example - Character Matching**:
```bash
# For fuzzy text matching
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "fuzzy_text",
    "config": {"use_token_matching": false}
  }'
```

**Recommendation**: Always use `true` (token-level) unless matching raw document text.

`use_token_matching` selects the algorithm only. Character-level matching
compares events as observed, so use it on a node that sets
[`sort_symbols`](#sort_symbols) false.

#### fuzzy_token_threshold

Enable fuzzy token matching to handle typos and misspellings (0.0-1.0).

```json
{
  "fuzzy_token_threshold": 0.85
}
```

**Values**:
- **0.0**: Disabled (default) - exact token matching only
- **0.80**: Moderate - handles 1-2 character errors
- **0.85**: **Recommended** - balanced fuzzy matching
- **0.90**: Conservative - single character variations only
- **0.95**: Very strict - minimal fuzzy matching

**How It Works**:

When enabled, KATO will treat similar tokens as matches if their similarity score exceeds the threshold:

```python
# Pattern learned with: ['apple', 'banana', 'cherry']
# User observes with typos: ['apple', 'bannana', 'chery']

# With fuzzy_token_threshold=0.85:
# - 'apple' → 'apple' (exact match, similarity=1.0) ✓
# - 'bannana' → 'banana' (fuzzy match, similarity=0.93) ✓
# - 'chery' → 'cherry' (fuzzy match, similarity=0.91) ✓
# Result: Pattern matched successfully!

# With fuzzy_token_threshold=0.0 (disabled):
# - Only 'apple' matches exactly
# - 'bannana' and 'chery' treated as extras
# Result: Partial match only
```

**Fuzzy Match Tracking**:

Fuzzy matches are tracked in the `fuzzy_matches` field of predictions, and the
observed tokens are also listed in `anomalies` (the flat list of every symbol
that deviates from the pattern — missing, extras, and fuzzy-observed):

```json
{
  "matches": ["apple", "bannana", "chery"],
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
  ],
  "anomalies": ["bannana", "chery"]
}
```

**Use Cases**:
- **User input validation**: Detect typos in forms
- **OCR processing**: Handle recognition errors
- **Search tolerance**: Match queries with spelling mistakes
- **Data cleaning**: Identify inconsistent data entry

**Example - Enable Fuzzy Matching**:
```bash
# Create session with fuzzy matching
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "fuzzy_app",
    "config": {
      "fuzzy_token_threshold": 0.85,
      "recall_threshold": 0.3
    }
  }'
```

**Performance**:
- Uses RapidFuzz library (5-10x faster than difflib)
- Minimal overhead when disabled (threshold=0.0)
- Recommended: Use with moderate `recall_threshold` (0.3-0.5)

**Compatibility**:
- Works with both token-level and character-level matching modes
- Compatible with all filter pipeline configurations
- Anomalies field always present (empty array when disabled)

### Prediction Control

#### max_predictions

Maximum number of predictions to return (1-10000).

```json
{
  "max_predictions": 100
}
```

**Values**:
- **10-50**: Fast response, top predictions only
- **100**: Balanced (default)
- **500+**: Comprehensive results, slower response
- **10000**: Maximum allowed

**Performance Impact**:
- Higher values = slower response times
- Minimal impact below 100
- Linear scaling above 100

**What it does not limit**: every candidate above `recall_threshold` is matched and scored before the list is cut. The values of a returned prediction, `future_potentials`, `ends_here` and `chance_posterior` are therefore the same whatever `max_predictions` is. To bound the work of a request, raise `recall_threshold` or configure a `filter_pipeline`.

**Example - Limited Predictions**:
```bash
# Return top 10 predictions only
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "fast_api",
    "config": {"max_predictions": 10}
  }'
```

#### rank_sort_algo

Metric for ranking predictions.

```json
{
  "rank_sort_algo": "potential"
}
```

**Options**: every numeric metric of a prediction. Predictions are ranked highest value first, and equal values are ordered by pattern name.

*Core metrics:*
- **potential** (default): Weighted sum of eleven match terms (recommended). Its weights are set with [`potential_weights`](#potential_weights)
- **good_odds**: Posterior log-odds of the pattern against chance, in bits
- **similarity**: Pattern match score
- **evidence**: Share of the pattern observed
- **confidence**: Share of the matched events observed
- **snr**: Signal-to-noise ratio
- **fragmentation**: Pattern fragmentation score (the most fragmented first)
- **frequency**: Pattern frequency count

*Bayesian:*
- **bayesian_posterior**: Probability of the pattern (ranks as `good_odds` does)
- **bayesian_prior**: The pattern's share of the node's learns (ranks as `frequency` does)
- **bayesian_likelihood**: Weight of evidence for the pattern over chance, in bits

*Information-theoretic:*
- **predictive_information**: The prediction's part of the STM's information about the next event
- **confluence**: How far the pattern is from a chance co-occurrence, in bits
- **entropy**: Shannon entropy of the pattern's symbols
- **normalized_entropy**: Entropy over the node's maximum
- **global_normalized_entropy**: Entropy from node-wide symbol probabilities

*TF-IDF:*
- **itfdf_similarity**: Closeness on shared symbols, scaled by frequency share
- **tfidf_score**: TF-IDF score

*Position:*
- **event_cohesion**: Observed events sitting together in pattern events
- **onset_alignment**: How early in the pattern the observation lands

*Affinity-weighted (known limitation: overstated for multi-symbol STMs, being fixed):*
- **weighted_similarity**: Emotive-weighted similarity
- **weighted_evidence**: Emotive-weighted evidence
- **weighted_confidence**: Emotive-weighted confidence
- **weighted_snr**: Emotive-weighted SNR

**Use Cases**:
- **potential**: General purpose (default); the best ranking key, or level with the best, in nearly every case measured
- **predictive_information**: When `predictions[0]` is taken as it stands; its top prediction almost always names a next event
- **good_odds**: Rankings that must be explained term by term, in bits
- **bayesian_likelihood**: Match strength alone, leaving out how often a pattern was learned
- **frequency**: Most often learned patterns first
- **similarity**: Whole-sequence match priority

A prediction whose value for the chosen metric is `null` (an affinity-weighted metric without `affinity_emotive`) ranks below every prediction that has one.

What each metric measures, and how each performs as a ranking key: [Prediction Object Reference](../reference/prediction-object.md#metrics-at-a-glance).

For the next event alone, read the top entry of `future_potentials`: it does not depend on the ranking key and is right more often than any key's top prediction. It does depend on `potential_weights`.

Which key to use when, measured on eight kinds of data at three recall thresholds: [Ranking Benchmark](../reference/ranking-benchmark.md). To see how the keys rank on your own instance and your own kinds of data, run the [benchmark](../../benchmarks/ranking/README.md) yourself. It measures all of them through the REST API and builds the same report.

**Example - Similarity Ranking**:
```bash
# Rank by match quality
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "exact_match",
    "config": {"rank_sort_algo": "similarity"}
  }'
```

#### potential_weights

The weights of the eleven terms of `potential`: a list of eleven finite numbers.

```json
{
  "potential_weights": [0.584, -0.770, 0.387, 2.755, 0.022, 1.790, 0.063, 0.948, 6.038, 2.205, 0.680]
}
```

**Default**: unset. The session uses the fitted weights, which are the numbers above at full precision. `null` goes back to them.

**Order**: `snr`, `fragmentation`, `inverse_fragmentation`, `last_event_matched`, `last_event_share`, `recency_07`, `recency_09`, `tversky`, `cosine_idf_present`, `evidence_to_end`, `log_frequency`.

**What it changes**: `potential` and the ranking by it, `future_potentials`, `ends_here` and `predictive_information`, for this session only. No learned pattern changes, and `good_odds`, the `bayesian_*` fields and `chance_posterior` stay as they are.

**When to set it**: when the default weights do not suit your data and other weights do better on queries you held back. The defaults carry over well, so measure before you change them.

- To make frequently learned patterns count more, raise the last number (`log_frequency`).
- To let more patterns share `future_potentials`, divide all eleven by the same number, for example 6. The ranking does not change.

Any other value (a list of another length, a string, `NaN`) is a 400 naming `potential_weights`. How to read each term and fit the weights: [Setting Your Own Weights](../research/potential-function.md#setting-your-own-weights).

### Node Configuration

These shape what a node stores, so they are set per node and every session of
the node uses them. Set them through any session of the node; only the fields
sent change, and `null` resets a field to its default:

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"sort_symbols": false}'

# Read them; sources says, per field, "node" or "default"
curl http://localhost:8000/sessions/$SESSION_ID/node-config
```

They are stored in ClickHouse, and `clear-all` keeps them.

#### sort_symbols

Sort symbols alphabetically within each event (default `true`).

**true (Default)**:
- `["zebra", "apple"]` → stored as `["apple", "zebra"]`
- Order-independent matching
- Use for: sets, tags, unordered data

**false**:
- `["zebra", "apple"]` → stored as `["zebra", "apple"]`
- Position matters
- Use for: sequences, ordered lists, and any node used with character-level
  matching

**Important**: Event order is part of a pattern's name, so the same events
learned sorted and unsorted are two different patterns. A change applies to
later observations; patterns learned before keep their names. Choose the value
when the node is new.

#### max_persistence

How many emotive entries each pattern keeps (1-100, default `5`). A session's
`persistence` reads at most this many. See
[Emotives Processing](../research/emotives-processing.md).

#### vector_search_limit, vector_event_mode

Control what a vector observation adds to STM.

```json
{
  "vector_search_limit": 10,
  "vector_event_mode": "neighbors_plus_self"
}
```

- **vector_search_limit** (1-100, default `3`): nearest-neighbour IDs retrieved per vector.
- **vector_event_mode** (default `neighbors_plus_self`): emit the neighbour IDs plus the vector's own ID; `self_only` emits only the own ID and skips the search.

**Important**: The retrieved IDs become symbols in the STM event, so they feed the
learned pattern's SHA1. Patterns learned at one `vector_search_limit` or
`vector_event_mode` are not comparable with patterns learned at another. Pick the
values before learning a corpus and keep them fixed for it.

The vector indexer is not configurable: a node's vectors are stored in its
Qdrant collection and matched by nearest-neighbour search. Qdrant uses an HNSW
index (approximate search) for large collections and scans small ones exactly.

### Vector Search Diagnostics

#### return_vector_search_results

A session setting (default `false`): include the ranked matches and scores in
the observation response.

See [Vector event modes](vector-modes.md) for the diagnostics format.

## Session Management

### session_ttl

Session expiration time in seconds.

**Global Configuration** (Environment Variable):
```bash
# .env file
SESSION_TTL=7200  # 2 hours
```

**Per-Session** (API parameter):
```bash
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "long_session",
    "ttl_seconds": 7200
  }'
```

**Values**:
- **60-3600**: Short sessions (1 min - 1 hour)
- **3600**: Default (1 hour)
- **7200-86400**: Long sessions (2-24 hours)

### session_auto_extend

Automatically extend TTL on each access (sliding window).

**Global Configuration**:
```bash
# .env file
SESSION_AUTO_EXTEND=true
```

**Behavior**:
- **true** (default): Each API call resets TTL
- **false**: Absolute timeout from creation

**Example - Absolute Timeout**:
```bash
# Session expires exactly 1 hour after creation
# Environment: SESSION_AUTO_EXTEND=false

curl -X POST http://localhost:8000/sessions \
  -d '{"node_id": "timed_session"}'
```

## Learning Configuration

### max_pattern_length

Auto-learn when STM reaches this length (0 = manual). A session setting:

```json
{"max_pattern_length": 10}
```

**Values**:
- **0**: Manual learning only (default)
- **5-20**: Auto-learn at fixed length
- **100+**: Large patterns

**Example - Auto-Learning**:
```bash
# Auto-learn every 10 observations: session config {"max_pattern_length": 10}

# STM automatically cleared and learned when length reaches 10
```

### stm_mode

Behavior after auto-learning. A session setting:

```json
{"stm_mode": "CLEAR"}
```

**Options**:
- **CLEAR** (default): Reset STM to empty after auto-learn
- **ROLLING**: After an auto-learn, keep the last `max_pattern_length - 1` events, so the next observation triggers the next learn. With `max_pattern_length` 3, observing A B C D E learns ABC, BCD and CDE

A manual learn (`POST /sessions/{session_id}/learn`) always clears the STM, in either mode.

**Use Cases**:
- **CLEAR**: Discrete patterns, sessions
- **ROLLING**: Continuous streams, overlapping patterns

## Filter Pipeline Configuration

Control how KATO filters candidate patterns during prediction generation. The filter pipeline executes sequentially, progressively narrowing down candidates for final similarity scoring.

### filter_pipeline

Ordered list of filter stages to execute.

```json
{
  "filter_pipeline": []
}
```

**Available Filters**:
- **jaccard**: Filter by token overlap similarity (fast, mid-precision)
- **minhash**: LSH-based approximate matching (very fast, scalable to millions)
- **bloom**: Bloom filter for fast set membership (fastest, probabilistic)
- **rapidfuzz**: High-precision similarity scoring (slower, most accurate)

**Default Pipeline**: `[]` (no pre-filtering - all patterns pass to matching algorithm)

Any other filter name is refused with a 400.

**Pipeline Strategy**:
1. **Database filters first** (jaccard, minhash, bloom) - run in ClickHouse
2. **Python filters last** (rapidfuzz) - run on filtered candidates

**Example - Custom Pipeline**:
```bash
# Add MinHash for scale
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "large_scale",
    "config": {
      "filter_pipeline": ["minhash", "jaccard", "rapidfuzz"],
      "minhash_threshold": 0.7
    }
  }'
```

### Jaccard Filter Parameters

Control token overlap filtering (second stage - fast).

```json
{
  "jaccard_threshold": 0.3,
  "jaccard_min_overlap": 2
}
```

**jaccard_threshold**: Minimum Jaccard similarity (0.0-1.0)
- `0.3` (default): 30% token overlap required
- **Jaccard similarity** = |A ∩ B| / |A ∪ B|
- **Higher values** (0.5-0.8): Stricter filtering, fewer candidates, faster
- **Lower values** (0.1-0.2): More permissive, more candidates, better recall

**jaccard_min_overlap**: Minimum absolute token count
- `2` (default): At least 2 tokens must overlap
- Prevents matching on single-token overlap
- **Higher values**: Require more substantial overlap

**Example**:
```bash
# Require substantial overlap
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "high_overlap",
    "config": {
      "jaccard_threshold": 0.5,
      "jaccard_min_overlap": 5
    }
  }'
```

**Use Cases**:
- **Low threshold** (0.1-0.3): Exploratory search, loose matching
- **Medium threshold** (0.3-0.5): Balanced filtering (default)
- **High threshold** (0.5-0.8): Strict similarity requirements

### MinHash/LSH Filter Parameters

Control locality-sensitive hashing for large-scale pattern matching (alternative to Jaccard, scales to millions).

```json
{
  "minhash_threshold": 0.7,
  "minhash_bands": 20,
  "minhash_rows": 5,
  "minhash_num_hashes": 100
}
```

**minhash_threshold**: Estimated Jaccard threshold (0.0-1.0)
- `0.7` (default): 70% estimated similarity
- Controls LSH bucket membership
- **Higher values**: Fewer false positives, may miss some candidates
- **Lower values**: More candidates, more false positives

**minhash_bands**: Number of LSH bands (1-100)
- `20` (default): Balanced speed/accuracy
- **More bands**: Faster queries, more false negatives
- **Fewer bands**: Slower queries, better recall

**minhash_rows**: Rows per band (1-20)
- `5` (default): Standard configuration
- **More rows**: More accurate, slower
- **Fewer rows**: Faster, less accurate
- **Important**: `bands × rows = num_hashes`

**minhash_num_hashes**: Total signature size (10-256)
- `100` (default): Full MinHash signature size
- Must equal `bands × rows`
- **Common configurations**:
  - 100 = 20 bands × 5 rows (default)
  - 128 = 16 bands × 8 rows (more accurate)
  - 200 = 20 bands × 10 rows (high accuracy)

**Example - Large Scale**:
```bash
# Configure for millions of patterns
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "large_scale",
    "config": {
      "filter_pipeline": ["minhash", "bloom", "rapidfuzz"],
      "minhash_threshold": 0.6,
      "minhash_bands": 25,
      "minhash_rows": 4,
      "minhash_num_hashes": 100
    }
  }'
```

**When to Use MinHash**:
- ✅ **Use when**: Millions of patterns, scalability critical
- ❌ **Skip when**: < 100K patterns (Jaccard is faster)

### Bloom Filter Parameters

Control Bloom filter false positive rate (fastest set membership test).

```json
{
  "bloom_false_positive_rate": 0.01
}
```

**bloom_false_positive_rate**: False positive probability (0.0001-0.1)
- `0.01` (default): 1% false positive rate
- **Lower values** (0.001): More memory, fewer false positives, higher precision
- **Higher values** (0.05): Less memory, more false positives, faster

**Trade-offs**:
- **Lower FPR**: More accurate filtering, uses more memory
- **Higher FPR**: Faster filtering, some irrelevant candidates pass through

**Example**:
```bash
# Very accurate Bloom filter
curl -X POST http://localhost:8000/sessions \
  -d '{
    "node_id": "accurate_bloom",
    "config": {
      "filter_pipeline": ["bloom", "jaccard", "rapidfuzz"],
      "bloom_false_positive_rate": 0.001
    }
  }'
```

### Pipeline Control Parameters

Global pipeline behavior controls.

```json
{
  "max_candidates_per_stage": 100000
}
```

**max_candidates_per_stage**: Safety limit per filter stage
- `100000` (default): Maximum candidates between stages
- Prevents memory exhaustion on large datasets
- **Lower values**: More conservative, may truncate results
- **Higher values**: Allow more candidates, use more memory

**Filter metrics** are a server setting, `ENABLE_FILTER_METRICS` (not a session
field; a session config that sends `enable_filter_metrics` gets a 400):
- `true` (default): log timing and candidate counts for each stage (debug log)
- `false`: disable that logging (slight performance gain)

**Example Metrics**:
```
Filter 'jaccard': 1234 candidates (5.7ms)
Filter 'rapidfuzz': 234 candidates (45.2ms)
```

### Filter Pipeline Examples

**High-Precision Pipeline** (quality over speed):
```json
{
  "filter_pipeline": [],
  "recall_threshold": 0.8,
  "max_predictions": 10
}
```
**Use for**: Security, exact matching, high-confidence predictions

**High-Scale Pipeline** (millions of patterns):
```json
{
  "filter_pipeline": ["minhash", "bloom", "rapidfuzz"],
  "minhash_threshold": 0.6,
  "minhash_bands": 20,
  "minhash_rows": 5,
  "bloom_false_positive_rate": 0.02,
  "max_candidates_per_stage": 50000,
  "max_predictions": 100
}
```
**Use for**: Large databases, high-throughput systems

**Fast Pipeline** (fewer stages):
```json
{
  "filter_pipeline": ["rapidfuzz"],
  "recall_threshold": 0.5,
  "max_predictions": 50
}
```
**Use for**: Low-latency requirements, small pattern sets

**Exploratory Pipeline** (maximum recall):
```json
{
  "filter_pipeline": [],
  "recall_threshold": 0.1,
  "max_predictions": 1000
}
```
**Use for**: Pattern discovery, research, exploratory analysis

An empty `filter_pipeline` is the default and does **not** mean an unbounded
corpus scan: the recall-safe bound (`kato/filters/recall_bounds.py`) is applied
to the candidate query regardless, and only ever removes patterns that provably
cannot reach `recall_threshold`.

## Performance Configuration

### Connections and Timeouts

**Global Configuration** (Environment Variables):
```bash
# .env file
CONNECTION_POOL_SIZE=200
REQUEST_TIMEOUT=30
```

**CONNECTION_POOL_SIZE**:
- Maximum Redis connections **per worker**
- Total connections ≈ `CONNECTION_POOL_SIZE × KATO_WORKERS`
- Default: 200

**REQUEST_TIMEOUT**:
- ClickHouse send/receive timeout, in seconds
- Does not affect Qdrant or Redis, which have their own timeouts
- Default: 30

**Batching**: there is no batch-size setting. ClickHouse batches inserts
server-side via `async_insert`; the client-side write buffer is deliberately
disabled because per-worker buffers orphaned rows across workers.

### Optimization Flags

**Global Configuration**:
```bash
# .env file
KATO_USE_FAST_MATCHING=true
```

**KATO_USE_FAST_MATCHING** (also accepted as `USE_FAST_MATCHING`):
- Use RapidFuzz for pattern matching
- 9x-75x faster than legacy difflib
- Default: true

**MINHASH_HASH_FUNC**:
- `sha1` (default) or `xxhash` (faster)
- Changing it changes stored signatures — existing patterns must be reindexed

**Recommendation**: Keep all optimizations enabled unless debugging.

## Configuration Recipes

### Chatbot (Fuzzy, Fast)

```json
{
  "recall_threshold": 0.1,
  "max_predictions": 50,
  "use_token_matching": true,
  "rank_sort_algo": "potential",
  "filter_pipeline": []
}
```

### Workflow Engine (Strict, Ordered)

On a node that sets `sort_symbols` false (node-config), so order matters:

```json
{
  "recall_threshold": 0.8,
  "max_predictions": 10,
  "use_token_matching": true,
  "rank_sort_algo": "similarity",
  "filter_pipeline": []
}
```

### Recommendation System (Balanced)

```json
{
  "recall_threshold": 0.3,
  "max_predictions": 100,
  "use_token_matching": true,
  "rank_sort_algo": "evidence",
  "filter_pipeline": []
}
```

### Real-Time Analytics (Auto-Learning)

```bash
# .env file
SESSION_TTL=86400
```

```json
{
  "max_pattern_length": 50,
  "stm_mode": "ROLLING",
  "recall_threshold": 0.3,
  "max_predictions": 100,
  "use_token_matching": true,
  "rank_sort_algo": "potential",
  "filter_pipeline": ["rapidfuzz"]
}
```

### Large-Scale System (Millions of Patterns)

```json
{
  "recall_threshold": 0.3,
  "max_predictions": 100,
  "use_token_matching": true,
  "rank_sort_algo": "potential",
  "filter_pipeline": ["minhash", "bloom", "rapidfuzz"],
  "minhash_threshold": 0.7,
  "minhash_bands": 20,
  "minhash_rows": 5,
  "bloom_false_positive_rate": 0.02,
  "max_candidates_per_stage": 50000
}
```

## Environment Variables

For complete list of environment variables, see [Environment Variables Reference](../reference/configuration-vars.md).

### Quick Reference

**Service**:
- `SERVICE_NAME`: Service name identifier (default `kato`)
- `LOG_LEVEL`: DEBUG, INFO, WARNING, ERROR
- `LOG_FORMAT`: `json` (structured, includes `trace_id` and `duration_ms`) or `human`
- `LOG_OUTPUT`: `stdout` (default), `stderr`, or a file path

**Database**:
- `QDRANT_HOST`: qdrant host
- `REDIS_URL`: redis://host:port/db
- `CLICKHOUSE_HOST`: clickhouse host

**Session**:
- `SESSION_TTL`: Session timeout (seconds)
- `SESSION_AUTO_EXTEND`: Auto-extend on access (true/false)

**Processing**:
- `ENABLE_FILTER_METRICS`: Log per-stage filter timing and candidate counts (default true)
- `KATO_USE_FAST_MATCHING`: RapidFuzz prefilter (default true)

Learning and matching settings (`max_pattern_length`, `recall_threshold`,
`stm_mode`, `use_token_matching`, `fuzzy_token_threshold` and the rest) are
session settings, and `sort_symbols` is a node setting; none is an environment
variable, and KATO refuses to start when one is set as a variable.

**Workers**:
- `KATO_WORKERS`: uvicorn worker processes (default 4)
- `KATO_LIMIT_CONCURRENCY`: concurrent connections per worker (default 100)

**Loading**:
- `KATO_ENV_FILE`: explicit `.env` path
- `KATO_SKIP_DOTENV=1`: disable `.env` loading

## Configuration File

KATO supports loading configuration from YAML or JSON files.

### YAML Configuration

```yaml
# config.yaml
environment: production

logging:
  log_level: INFO

database:
  CLICKHOUSE_HOST: clickhouse-cluster
  QDRANT_HOST: qdrant-cluster
  REDIS_URL: redis://redis-cluster:6379/0

session:
  session_ttl: 7200
  session_auto_extend: true

processing:
  enable_filter_metrics: true
```

A `learning` or `processing` key that names a session or node value (such as
`recall_threshold` or `sort_symbols`) stops KATO at startup with an error saying
where it is set.

### Load Configuration File

```bash
# Via environment variable
export KATO_CONFIG_FILE=/path/to/config.yaml
./start.sh start

# Or in docker compose.yml
environment:
  - KATO_CONFIG_FILE=/etc/kato/config.yaml
```

## Validation and Troubleshooting

### View Effective Configuration

```bash
# Get current session configuration
curl http://localhost:8000/sessions/{session_id} | jq '.session_config'
# or
curl http://localhost:8000/sessions/{session_id}/config | jq '.config'
```

### Configuration Warnings

KATO validates configuration on startup:

```bash
docker compose logs kato | grep "Configuration warning"
```

**Warnings**:
- Debug mode enabled in production environment (`ENVIRONMENT=production` with `DEBUG=true`)

### Testing Configuration

```bash
# Create test session
TEST_SESSION=$(curl -s -X POST http://localhost:8000/sessions \
  -d '{"node_id": "config_test", "config": {...}}' | jq -r '.session_id')

# Verify configuration applied
curl http://localhost:8000/sessions/$TEST_SESSION | jq '.session_config'

# Test behavior
curl -X POST http://localhost:8000/sessions/$TEST_SESSION/observe \
  -d '{"strings": ["test"], "vectors": [], "emotives": {}}'

# Check predictions use configuration
curl http://localhost:8000/sessions/$TEST_SESSION/predictions
```

## Best Practices

### Production Configuration

1. **Use configuration files** instead of environment variables for complex setups
2. **Set appropriate session TTLs** based on usage patterns
3. **Tune each session's recall_threshold** based on precision/recall requirements
4. **Monitor performance** and adjust batch sizes
5. **Enable auto-extend** for interactive applications
6. **Use token matching** unless specifically need character-level fuzzy matching
7. **Set node values once**, when a node is new: `sort_symbols`, `vector_event_mode` and `vector_search_limit` are part of learned pattern names

### Development vs Production

**Development**:
```bash
LOG_LEVEL=DEBUG
LOG_FORMAT=human
SESSION_TTL=3600
# sessions: {"recall_threshold": 0.1}
```

**Production**:
```bash
LOG_LEVEL=INFO
LOG_FORMAT=json
SESSION_TTL=7200
# sessions: {"recall_threshold": 0.3}
```

## Related Documentation

- [Environment Variables Reference](../reference/configuration-vars.md)
- [Session Management](session-management.md)
- [Pattern Learning](pattern-learning.md)
- [Performance Tuning](../operations/performance-tuning.md)
