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

KATO's pattern matching uses a **layered architecture** where each layer can be independently enabled or disabled:

```
┌─────────────────────────────────────────────┐
│           Application Layer                 │
│         (PatternSearcher API)               │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│          Indexing Layer                     │
│   (Optional - KATO_USE_INDEXING=true)       │
│   • Inverted Index                          │
│   • Bloom Filter                            │
│   • Length Partitioning                     │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│       Fast Matching Layer                   │
│  (Optional - KATO_USE_FAST_MATCHING=true)   │
│   • Rabin-Karp Rolling Hash                 │
│   • N-gram Indexing                         │
│   • RapidFuzz (if installed)                │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│         Core Algorithm Layer                │
│     (Always Active - SequenceMatcher)       │
│   • Longest Common Subsequence              │
│   • Detailed Match Extraction               │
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

**Location**: `kato/searches/fast_matcher.py`

This optional layer provides rapid filtering and similarity calculations.

#### 2.1 Rabin-Karp Rolling Hash
- **Purpose**: Quick equality checking and sliding window search
- **Complexity**: O(1) for window updates
- **Use Case**: Fast filtering of exact matches or fixed-length patterns

**Algorithm**:
```
hash(sequence) = (s[0]*p^(n-1) + s[1]*p^(n-2) + ... + s[n-1]) mod m
where p = prime number (101), m = large prime (2^31 - 1)
```

#### 2.2 N-gram Indexing
- **Purpose**: Similarity search based on subsequence overlap
- **Default**: 3-grams (trigrams)
- **Metric**: Jaccard similarity between n-gram sets

**Example**:
```python
# Sequence: ['A', 'B', 'C', 'D']
# 3-grams: {('A','B','C'), ('B','C','D')}
# Similarity calculated as: |intersection| / |union|
```

#### 2.3 RapidFuzz Integration (Optional)
- **Purpose**: ~10x faster similarity calculations
- **Installation**: `pip install rapidfuzz`
- **Fallback**: Automatically uses SequenceMatcher if not available
- **Algorithm**: Optimized Levenshtein distance calculations

**Matching Modes: Token-Level vs Character-Level**

KATO supports two pattern matching modes via the `KATO_USE_TOKEN_MATCHING` environment variable:

**Character-Level Mode** (`KATO_USE_TOKEN_MATCHING=false`):
- Joins lists to strings: `'m1 m2 m3'` vs `'m1 m2 m3 m4 m5 m6 m7'`
- Uses Levenshtein distance on joined strings
- **Performance**: 75x faster than difflib baseline
- **Accuracy**: ~0.03 score difference from difflib
- **Use case**: Production environments, high throughput

**Token-Level Mode** (`KATO_USE_TOKEN_MATCHING=true`, default):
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

**Configuration**:
```bash
# Character-level (fastest)
export KATO_USE_TOKEN_MATCHING=false

# Token-level (default, exact difflib compatibility)
export KATO_USE_TOKEN_MATCHING=true
```

**Recommendation**: Keep token-level (the default) for tokenized symbols. Use character-level only for document chunks, where fuzzy string similarity is wanted.

#### 2.4 Fuzzy Token Matching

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

### 2.4 Affinity-Weighted Matching

**Deprecated. Do not use.** Affinity-weighted matching (`affinity_emotive` and the metrics `weighted_similarity`, `weighted_evidence`, `weighted_confidence` and `weighted_snr`) is scheduled for removal. For an STM of two or more symbols only the observed symbols are weighted and the rest of the pattern counts as zero, so the values overstate the match: a pattern one third observed can score a `weighted_evidence` of 1.0. The metrics have not been measured on any data set. Leave `affinity_emotive` unset and do not use a weighted metric as `rank_sort_algo`. This section describes the design; the code departs from it as stated.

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

### 3. Indexing Layer

**Location**: `kato/searches/index_manager.py`

This layer dramatically reduces the search space before detailed matching.

#### 3.1 Inverted Index
- **Structure**: Maps each symbol to patterns containing it
- **Purpose**: Fast candidate filtering
- **Modes**: AND (all symbols must be present) or OR (any symbol)

**Example**:
```python
# Index structure:
{
    'A': {'pattern1', 'pattern3'},
    'B': {'pattern1', 'pattern2'},
    'C': {'pattern2', 'pattern3'}
}
# Query ['A', 'B'] with AND mode returns: {'pattern1'}
```

#### 3.2 Bloom Filter
- **Purpose**: Probabilistic data structure for fast negative lookups
- **Guarantee**: If bloom filter says "not present", it's definitely not there
- **Trade-off**: May have false positives but never false negatives
- **Size**: 10,000 bits with 3 hash functions by default

#### 3.3 Length-Partitioned Index
- **Purpose**: Groups patterns by length for faster search
- **Partition Size**: 10 symbols by default
- **Tolerance**: Configurable search range around target length

**Example**:
```python
# Patterns of length 0-9 in partition 0
# Patterns of length 10-19 in partition 1
# Searching for length 15 primarily checks partition 1
```

## Configuration

### Environment Variables

| Variable | Default | Description | Impact |
|----------|---------|-------------|--------|
| `KATO_USE_FAST_MATCHING` | `true` | Enable fast matching algorithms | ~10x performance improvement |
| `KATO_USE_INDEXING` | `true` | Enable pattern indexing | Reduces candidates from O(n) to O(log n) |
| `RECALL_THRESHOLD` | `0.1` | Minimum similarity for matches (>0.0-1.0) | Lower = more results, Higher = stricter |
| `MAX_PREDICTIONS` | `100` | Maximum predictions to return | Limits result set size |

### Configuration Examples

#### Maximum Performance (Default)
```bash
export KATO_USE_FAST_MATCHING=true
export KATO_USE_INDEXING=true
export RECALL_THRESHOLD=0.1
```

#### Maximum Accuracy (Slower)
```bash
export KATO_USE_FAST_MATCHING=false  # Use only SequenceMatcher
export KATO_USE_INDEXING=false       # Check all patterns
export RECALL_THRESHOLD=0.01         # Very permissive matching
```

#### Balanced Configuration
```bash
export KATO_USE_FAST_MATCHING=true
export KATO_USE_INDEXING=true
export RECALL_THRESHOLD=0.5          # Moderate filtering
```

## Performance

### Benchmarks

| Configuration | Patterns | Query Time | Relative Speed |
|--------------|----------|------------|----------------|
| Naive (no optimizations) | 10,000 | ~3000ms | 1x |
| With Indexing | 10,000 | ~300ms | 10x |
| With Fast Matching | 10,000 | ~100ms | 30x |
| Full Optimizations | 10,000 | ~10ms | 300x |
| + RapidFuzz | 10,000 | ~3ms | 1000x |

### Memory Usage

| Component | Memory Overhead | When to Use |
|-----------|----------------|-------------|
| Base SequenceMatcher | Minimal | Always active |
| Inverted Index | O(unique_symbols × patterns) | Default on |
| Bloom Filter | 10KB fixed | Default on |
| N-gram Index | O(patterns × n-grams) | Default on |
| Suffix Arrays | O(pattern_length²) | Disabled by default (memory intensive) |

## Implementation Flow

### Pattern Matching Process

```python
def match_patterns(query, patterns):
    # 1. INDEXING LAYER (if enabled)
    if KATO_USE_INDEXING:
        # Quick negative check
        if not bloom_filter.possibly_contains(query):
            return []
        
        # Filter by length
        candidates = length_index.get_candidates(len(query))
        
        # Filter by symbol presence
        candidates &= inverted_index.search(query)
    else:
        candidates = all_patterns
    
    # 2. FAST MATCHING LAYER (if enabled)
    if KATO_USE_FAST_MATCHING:
        if rapidfuzz_available:
            # Use RapidFuzz for batch similarity
            similarities = rapidfuzz.process.extract(query, candidates)
        else:
            # Use n-gram similarity
            similarities = ngram_index.calculate_similarities(query, candidates)
        
        # Filter by recall threshold
        candidates = filter(lambda p: similarity(p) >= RECALL_THRESHOLD, candidates)
    
    # 3. CORE ALGORITHM LAYER (always active)
    results = []
    for pattern in candidates:
        # Detailed extraction using SequenceMatcher
        matcher = SequenceMatcher(pattern, query)
        
        if matcher.ratio() >= RECALL_THRESHOLD:
            # Extract temporal regions
            matching_blocks = matcher.get_matching_blocks()
            past, present, future = extract_temporal_regions(matching_blocks)
            missing, extras = extract_anomalies(pattern, query)
            
            results.append({
                'pattern': pattern,
                'similarity': matcher.ratio(),
                'past': past,
                'present': present,
                'future': future,
                'missing': missing,
                'extras': extras
            })
    
    return results
```

## Examples

### Example 1: Basic Pattern Matching

```python
# Learned pattern
pattern = [['A'], ['B'], ['C'], ['D']]

# Observation
observation = [['B'], ['C']]

# Matching process:
# 1. Index lookup finds pattern contains 'B' and 'C'
# 2. Fast matching calculates rough similarity: 0.5
# 3. SequenceMatcher extracts:
#    - past: [['A']]
#    - present: [['B'], ['C']]
#    - future: [['D']]
#    - similarity: 0.5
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

# Configuration 1: All optimizations
KATO_USE_INDEXING=true
KATO_USE_FAST_MATCHING=true
# Result: 15 matches in 12ms

# Configuration 2: No optimizations
KATO_USE_INDEXING=false
KATO_USE_FAST_MATCHING=false
# Result: 15 matches in 3500ms

# Configuration 3: Stricter threshold
RECALL_THRESHOLD=0.8
# Result: 3 matches in 8ms (fewer results to process)
```

## Troubleshooting

### Issue: Too Many Predictions

**Symptom**: Receiving hundreds of low-quality predictions

**Solution**: Increase `RECALL_THRESHOLD`
```bash
export RECALL_THRESHOLD=0.5  # Default is 0.1
```

### Issue: Missing Expected Matches

**Symptom**: Known patterns not appearing in predictions

**Possible Causes**:
1. Threshold too high - reduce `RECALL_THRESHOLD`
2. Pattern not learned - check with `/patterns` endpoint
3. Insufficient STM content - need at least 1 string

### Issue: Slow Performance

**Symptom**: Pattern matching takes >100ms

**Solutions**:
1. Enable optimizations:
   ```bash
   export KATO_USE_FAST_MATCHING=true
   export KATO_USE_INDEXING=true
   ```

2. Install RapidFuzz:
   ```bash
   pip install rapidfuzz
   ```

3. Reduce `MAX_PREDICTIONS` to limit result processing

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