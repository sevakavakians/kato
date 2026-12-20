# KATO Pattern Matching System

## Table of Contents
1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Algorithms](#algorithms)
4. [Configuration](#configuration)
5. [Performance](#performance)
6. [Implementation Flow](#implementation-flow)
7. [Examples](#examples)
8. [Troubleshooting](#troubleshooting)

## Overview

KATO uses a sophisticated multi-layered pattern matching system to identify and compare sequences of symbols. The system is designed to be both fast and accurate, with configurable trade-offs between performance and precision.

### Key Characteristics
- **Deterministic**: Same inputs always produce same outputs
- **Scalable**: ~300x performance improvement over naive approaches
- **Configurable**: Multiple optimization levels can be enabled/disabled
- **Graceful Degradation**: System maintains functionality even with optimizations disabled

## Architecture

Pattern matching runs in two stages: candidate selection in ClickHouse, then
similarity scoring and match extraction in the KATO process.

```
┌─────────────────────────────────────────────┐
│           Application Layer                 │
│   (PatternSearcher.causalBeliefAsync)       │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│        Candidate Selection (ClickHouse)     │
│   • Filter pipeline (default: empty)        │
│   • Recall-safe bound: drops only patterns  │
│     that cannot reach recall_threshold      │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│       Scoring (batched, thread pool)        │
│  (KATO_USE_FAST_MATCHING=true: RapidFuzz)   │
│   • token: LCS prefilter, then difflib      │
│     blocks give similarity                  │
│   • char: fuzz.ratio is the similarity      │
│   • Keep similarity >= recall_threshold     │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│           Match Extraction                  │
│   • past / present / future                 │
│   • missing / extras                        │
└─────────────────────────────────────────────┘
```

## Algorithms

### 1. Core Algorithm: SequenceMatcher

**Location**: `kato/informatics/extractor.py`

The foundation of KATO's pattern matching is the SequenceMatcher algorithm, based on Python's difflib. This algorithm is **always active** and provides the final detailed matching information.

**How it works**:
- Finds the longest contiguous matching subsequence between two sequences
- Recursively applies to remaining segments
- Produces "human-friendly" matches rather than minimal edit sequences

**Capabilities**:
- Exact matching block identification
- Temporal region extraction (past/present/future)
- Missing and extra symbol detection
- Similarity ratio calculation

**Example**:
```python
# Comparing sequences ['A', 'B', 'C', 'D'] and ['B', 'C', 'E']
# Produces:
# - Matching blocks: [(1, 0, 2)] meaning indices 1-2 of first match 0-1 of second
# - Similarity: 0.57 (4 matches out of 7 total elements)
```

### 2. Fast Matching Layer

**Location**: `kato/searches/pattern_search.py` (`_match_batch`)

With `KATO_USE_FAST_MATCHING=true` (the default) and RapidFuzz installed,
candidates are screened in batches with RapidFuzz. In token mode (the default)
RapidFuzz's LCS score is only a prefilter: `similarity` always comes from
difflib's matching blocks, the same alignment that produces `matches`. In
character mode `fuzz.ratio` on the joined strings is the similarity. Without
fast matching, difflib's SequenceMatcher scores each candidate.

#### 2.1 RapidFuzz Integration (Optional)
- **Purpose**: ~10x faster similarity calculations
- **Installation**: `pip install rapidfuzz`
- **Fallback**: Automatically uses SequenceMatcher if not available
- **Algorithm**: Optimized Levenshtein distance calculations

**Matching Modes: Token-Level vs Character-Level**

KATO supports two pattern matching modes, chosen per session with `use_token_matching`:

**Character-Level Mode** (`use_token_matching: false`):
- Joins lists to strings: `'m1 m2 m3'` vs `'m1 m2 m3 m4 m5 m6 m7'`
- Uses Levenshtein distance on joined strings
- **Performance**: 75x faster than difflib baseline
- **Accuracy**: ~0.03 score difference from difflib
- **Use case**: Production environments, high throughput

**Token-Level Mode** (`use_token_matching: true`, default):
- Compares lists directly: `['m1', 'm2', 'm3']` vs `['m1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7']`
- Prefilters candidates with RapidFuzz LCSseq (longest common subsequence), then scores the survivors with difflib's matching blocks; the LCS score is never below difflib's, so the prefilter drops nothing difflib would keep
- **Performance**: 9x faster than difflib baseline
- **Accuracy**: EXACT difflib.SequenceMatcher compatibility: `similarity`, `matches` and every other field come from the same difflib alignment
- **Use case**: Testing, exact similarity requirements, regulatory compliance

**Example Comparison**:
```python
State:   ['m1', 'm2', 'm3']
Pattern: ['m1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7']

difflib (baseline):     0.6000 (3 tokens / 10 total)
Token mode:             0.6000 (EXACT match)
Character mode (fuzz):  0.5714 (~0.03 difference)
```

**Configuration** (session config, at creation or with `POST /sessions/{session_id}/config`):
```json
{"use_token_matching": false}
```
selects character-level (fastest); `{"use_token_matching": true}` is token-level (the default, exact difflib compatibility). `use_token_matching` selects the algorithm only: character-level matching compares events as observed, so it belongs on a node that sets `sort_symbols` false (`POST /sessions/{session_id}/node-config`).

**Recommendation**: Keep token-level (the default) for tokenized symbols. Use character-level only for document chunks, where fuzzy string similarity is wanted.

#### 2.2 Fuzzy Token Matching

**Purpose**: Handle misspellings, typos, and minor token variations during pattern matching.

**Location**: `kato/searches/pattern_search.py` (`InformationExtractor.extract_prediction_info`)

Fuzzy token matching allows KATO to match similar-but-not-identical tokens, treating them as matches when their similarity exceeds a configured threshold. This is particularly useful for handling:
- User input with typos (`"bannana"` → `"banana"`)
- OCR errors
- Transliteration variations
- Spelling mistakes

**Configuration**:
```python
# Session configuration
{
  "fuzzy_token_threshold": 0.85  # 0.0-1.0, where 0.0 = disabled (exact matching only)
}
```

**Algorithm**:
1. For each observed token in STM
2. Compare against all pattern tokens using `fuzz.ratio()` (RapidFuzz)
3. If similarity ≥ threshold, treat as match
4. Select best match (highest similarity) per observed token
5. Track non-exact matches in `fuzzy_matches` field

**Similarity Calculation**:
```python
from rapidfuzz import fuzz

similarity = fuzz.ratio("bannana", "banana") / 100.0  # Returns 0.93
```

**Fuzzy Match Tracking**:

Fuzzy matches generate `fuzzy_matches` records in prediction objects, and the
observed token is also listed in `anomalies` alongside any missing/extras symbols:
```json
{
  "matches": ["bannana", "cherry"],  // Includes fuzzy matches
  "fuzzy_matches": [
    {
      "observed": "bannana",
      "expected": "banana",
      "similarity": 0.93
    }
  ],
  "missing": [],  // Fuzzy-matched tokens NOT in missing
  "extras": [],   // Fuzzy-matched tokens NOT in extras
  "anomalies": ["bannana"]  // missing + extras + fuzzy-observed tokens
}
```

**Behavior**:
- **Threshold = 0.0** (default): Exact matching only, `fuzzy_matches` always empty
- **Threshold > 0.0**: Tokens with similarity ≥ threshold are treated as matches
- **Below threshold**: Tokens treated as mismatches, appear in `missing`/`extras` (and therefore `anomalies`)
- **Exact matches**: Do not generate fuzzy match entries (only non-exact matches tracked)

**Performance**:
- Uses RapidFuzz for 5-10x faster similarity calculation vs difflib
- Complexity: O(n×m) where n=STM tokens, m=pattern tokens per candidate
- Recommendation: Use filter pipeline to reduce candidates before fuzzy matching
- Minimal overhead when disabled (threshold=0.0)

**Example**:
```python
# Pattern: ['apple', 'banana', 'cherry']
# Observation: ['apple', 'bannana', 'chery']
# Threshold: 0.85

# Results:
# - 'apple' → 'apple' (exact match, similarity=1.0)
# - 'bannana' → 'banana' (fuzzy match, similarity=0.93)
# - 'chery' → 'cherry' (fuzzy match, similarity=0.91)

# Prediction:
{
  "matches": ["apple", "bannana", "chery"],
  "anomalies": [
    {"observed": "bannana", "expected": "banana", "similarity": 0.93},
    {"observed": "chery", "expected": "cherry", "similarity": 0.91}
  ],
  "missing": [],  // All tokens fuzzy-matched
  "extras": []
}
```

**Recommended Thresholds**:
- **0.80**: Moderate tolerance (1-2 character errors)
- **0.85**: Recommended default for most applications
- **0.90**: Conservative (single character variations)
- **0.95**: Very strict (capitalization, punctuation only)

**Compatibility**:
- Works with both token-level and character-level matching modes
- Compatible with all filter pipeline configurations
- Integrates with RapidFuzzFilter for efficient candidate filtering
- Full backward compatibility (default threshold=0.0 maintains exact matching)

### 2.3 Affinity-Weighted Matching

**Known limitation (being fixed).** Affinity-weighted matching (`affinity_emotive` and the metrics `weighted_similarity`, `weighted_evidence`, `weighted_confidence` and `weighted_snr`) is supported, but its metrics are not yet correct. For an STM of two or more symbols only the observed symbols are weighted and the rest of the pattern counts as zero, so the values overstate the match: a pattern one third observed can score a `weighted_evidence` of 1.0. The metrics have not been measured on any data set. Until they are corrected, read the weighted metrics as indicative rather than ranking on them. This section describes the design; the code departs from it as stated.

**Location**: `kato/searches/pattern_search.py`, `kato/workers/pattern_processor.py`

When `affinity_emotive` is set in session configuration, pattern matching incorporates per-symbol affinity weights derived from KATO's emotive system. This allows the similarity calculation to discount noise tokens and amplify signal tokens based on their emotive charge.

#### Weight Function

For a chosen emotive `e`, each token `t` receives weight:

```
w(t) = |aff(t, e)| / freq(t) + epsilon
```

- `aff(t, e)`: cumulative affinity from Redis (`{kb_id}:affinity:{t}`, field `e`)
- `freq(t)`: learn frequency from Redis (`{kb_id}:symbols:freq`, field `t`)
- `epsilon = 0.01`: floor weight preventing zero-weight tokens

This is **frequency-normalized** — a symbol seen 10 times with average intensity 0.8 has the same weight as one seen 1000 times with intensity 0.8.

#### Weighted Dice-Sorensen Coefficient

The standard similarity formula `sim = 2|M| / (|A| + |B|)` generalizes to:

```
sim_w = 2 * sum(w(t) for t in M) / (sum(w(t) for t in A) + sum(w(t) for t in B))
```

Where `M` is the set of matched tokens (difflib's matching blocks), `A` is the state, and `B` is the pattern.

**Properties**:
- Range `[0, 1]`
- Reduces to standard formula when all weights are equal
- Reduces to standard formula when no affinity data exists (all weights = epsilon)
- Signal-signal matches boost the score; noise-noise matches contribute minimally

#### Integration with RapidFuzz

Since RapidFuzz's C-optimized LCS cannot incorporate weights, a two-phase approach is used:

1. **Phase 1** (batch, unweighted): Standard `process.extract()` for fast candidate elimination
2. **Phase 2** (per-pattern, weighted): Weighted similarity computed from `get_matching_blocks()` results

Performance impact is minimal — Phase 2 adds O(k) dict lookups per candidate.

#### Example

With emotive `"cost"` and affinities `A=10/12, B=8/10, NOISE_x=0/50`:

| Metric | Unweighted | Weighted |
|--------|-----------|----------|
| Similarity | 0.308 | 0.782 |

Noise tokens (weight 0.01) are effectively discounted while signal tokens (weight ~0.8) dominate.

### 3. Candidate Selection

**Location**: `kato/filters/executor.py`, `kato/filters/recall_bounds.py`

Candidates are read from ClickHouse, partitioned by `kb_id`. With the default
empty `filter_pipeline`, the query carries a recall-safe bound: a length window
and a shared-symbol count derived from `recall_threshold`, which remove only
patterns whose similarity could not reach the threshold. Optional pipeline
stages (MinHash/LSH, Jaccard, RapidFuzz) trade recall for speed. See the
[Filter Pipeline Guide](../reference/filter-pipeline-guide.md).

## Configuration

### Server Setting

| Variable | Default | Description | Impact |
|----------|---------|-------------|--------|
| `KATO_USE_FAST_MATCHING` | `true` | Enable fast matching algorithms | ~10x performance improvement |

### Session Settings

| Setting | Default | Description | Impact |
|---------|---------|-------------|--------|
| `recall_threshold` | `0.1` | Minimum similarity for matches (>0.0-1.0) | Lower = more results, Higher = stricter |
| `max_predictions` | `100` | Maximum predictions to return | Limits result set size |

These are set per session (at creation or with `POST /sessions/{session_id}/config`); KATO refuses to start when `RECALL_THRESHOLD` or `MAX_PREDICTIONS` is set as an environment variable.

### Configuration Examples

#### Default
```bash
export KATO_USE_FAST_MATCHING=true
# session config: {"recall_threshold": 0.1}
```

#### difflib Scoring (Slower)
```bash
export KATO_USE_FAST_MATCHING=false  # Use only SequenceMatcher
```

#### Stricter Matching
```json
{"recall_threshold": 0.5}
```
Session config: fewer, closer matches.

## Performance

### Benchmarks

Measure end-to-end prediction latency with
`benchmarks/test_service_scaling.py`, and the in-process breakdown with
`benchmarks/bottleneck_runner.py`. See `benchmarks/README.md`.

### Memory Usage

Each prediction request loads its candidates' pattern data and releases it when
the request ends (`PatternSearcher.release_request_data`). No per-pattern index
is kept in memory between requests.

## Implementation Flow

### Pattern Matching Process

```python
async def causalBeliefAsync(state):
    # 1. CANDIDATE SELECTION (ClickHouse)
    candidates = filter_pipeline.execute(state)  # recall-safe bound by default

    # 2. SCORING, in batches on a thread pool
    #    (a process pool when PROCESS_POOL_CANDIDATE_THRESHOLD is exceeded)
    for batch in batches(candidates):
        if KATO_USE_FAST_MATCHING and rapidfuzz_available:
            # Token mode: LCS score >= difflib's, so this drops nothing
            # difflib would keep. It is NOT the similarity.
            survivors = rapidfuzz.process.extract(state, batch,
                                                  score_cutoff=recall_threshold)
        else:
            survivors = batch

        # 3. MATCH EXTRACTION: one difflib alignment gives similarity,
        #    matches, past/present/future, missing and extras
        for pattern in survivors:
            blocks = SequenceMatcher(pattern, state).get_matching_blocks()
            similarity = 2 * sum(b.size for b in blocks) / (len(pattern) + len(state))
            if similarity >= recall_threshold:
                past, present, future, missing, extras = extract(pattern, blocks)
                results.append(Prediction(...))

    return sorted(results, key=potential, reverse=True)
```

## Examples

### Example 1: Basic Pattern Matching

```python
# Learned pattern
pattern = [['A'], ['B'], ['C'], ['D']]

# Observation
observation = [['B'], ['C']]

# Matching process:
# 1. ClickHouse returns the pattern as a candidate
# 2. Scoring: 2 * M / (4 + 2) = 2 * 2 / 6 = 0.67 >= recall_threshold,
#    where M = 2 tokens in difflib's matching blocks (B, C)
# 3. Match extraction:
#    - past: [['A']]
#    - present: [['B'], ['C']]
#    - future: [['D']]
#    - similarity: 0.67
```

### Example 2: Partial Matching with Extras

```python
# Learned pattern
pattern = [['apple', 'banana'], ['cherry']]

# Observation (sorted automatically)
observation = [['banana', 'apple', 'date'], ['cherry', 'elderberry']]

# Result:
# - matches: ['apple', 'banana', 'cherry']
# - extras: ['date', 'elderberry']
# - missing: []
# - similarity: 0.6
```

### Example 3: Configuration Impact

```python
# Pattern database: 50,000 patterns
# Query: ['sensor_1', 'sensor_2', 'alert']

# Configuration 1: RapidFuzz scoring (default)
KATO_USE_FAST_MATCHING=true
# Result: 15 matches

# Configuration 2: difflib scoring
KATO_USE_FAST_MATCHING=false
# Result: the same candidates, scored more slowly

# Configuration 3: Stricter threshold (session config)
{"recall_threshold": 0.8}
# Result: 3 matches in 8ms (fewer results to process)
```

## Troubleshooting

### Issue: Too Many Predictions

**Symptom**: Receiving hundreds of low-quality predictions

**Solution**: Increase the session's `recall_threshold` (default 0.1)
```json
{"config": {"recall_threshold": 0.5}}
```

### Issue: Missing Expected Matches

**Symptom**: Known patterns not appearing in predictions

**Possible Causes**:
1. Threshold too high - reduce the session's `recall_threshold`
2. Pattern not learned - check with `/patterns` endpoint
3. Insufficient STM content - need at least 1 string

### Issue: Slow Performance

**Symptom**: Pattern matching takes >100ms

**Solutions**:
1. Enable fast matching:
   ```bash
   export KATO_USE_FAST_MATCHING=true
   ```

2. Install RapidFuzz:
   ```bash
   pip install rapidfuzz
   ```

3. Reduce the session's `max_predictions` to limit result processing

### Issue: High Memory Usage

**Symptom**: Container using excessive memory

**Solutions**:
1. Disable suffix arrays (already off by default)
2. Increase bloom filter size for better filtering:
   ```python
   # In code: BloomFilter(size=50000)  # Larger but more accurate
   ```

### Issue: Non-Deterministic Results

**Symptom**: Same query produces different results

**This should never happen** - KATO is fully deterministic. If observed:
1. Check for concurrent modifications to pattern database
2. Verify `session_id` isolation
3. Report as bug with reproduction steps

## Advanced Topics

### Custom Similarity Metrics

While KATO uses ratio-based similarity by default, the system calculates multiple metrics:

- **Ratio**: 2.0 * matches / (len(seq1) + len(seq2))
- **Quick Ratio**: Upper bound estimate (faster)
- **Real Quick Ratio**: Very rough upper bound (fastest)

### Parallel Processing

PatternSearcher uses multiprocessing for parallel pattern evaluation:
```python
self.procs = multiprocessing.cpu_count()
```

### Database Considerations

- Patterns indexed by SHA1 hash for O(1) lookup
- ClickHouse uses multi-stage filter pipeline (MinHash/LSH)
- Redis provides fast metadata access
- Qdrant uses HNSW algorithm for vector similarity

## See Also

- [Configuration Management](../developers/configuration-management.md)
- [System Overview](../developers/architecture.md)
- [API Reference](../users/api-reference.md)
- [Performance Tuning](../operations/performance-tuning.md)