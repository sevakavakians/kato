# KATO Glossary

Comprehensive definitions of terms and concepts used in the KATO system.

## Core Concepts

### Pattern
The fundamental learning unit in KATO. A pattern represents a learned structure that can be:
- **Temporal Pattern (Sequence)**: Time-ordered events with temporal dependency
- **Profile Pattern**: Collections without temporal dependency or ordering requirements

All patterns are identified by a unique hash: `PTRN|<sha1_hash>` where the hash is computed from the pattern's data structure.

### STM (Short-Term Memory)
Temporary storage for current observation sequences. STM is a deque (double-ended queue) containing events that haven't been learned yet. When STM reaches the session's `max_pattern_length` (if above 0), auto-learning is triggered.

### LTM (Long-Term Memory)
Persistent storage of learned patterns in ClickHouse. Each pattern is stored with its frequency, emotives, and structural data.

### Event
A single observation unit containing one or more symbols. Events are represented as lists of strings, e.g., `["hello", "world"]`. Events can contain:
- String symbols (direct observations)
- Vector-derived symbols (e.g., `VCTR|<hash>`)
- Both types mixed

### Symbol
An atomic unit of information within an event. Symbols are strings that represent either:
- Direct string observations
- Vector embeddings converted to symbolic form
- Other data converted to string representation

## Data Types

### Observation
Input data sent to KATO containing:
- **strings**: List of string symbols
- **vectors**: Optional vector embeddings of any dimension (one dimension per node)
- **emotives**: Optional emotional/utility values
- **unique_id**: Optional tracking identifier

### Prediction
Output from pattern matching containing temporal segmentation and match metrics. Key fields include:
- **past/present/future**: Temporal segmentation of the pattern
- **matches**: Symbols that match between observation and pattern
- **missing**: Pattern symbols not observed
- **extras**: Observed symbols not in pattern

### Emotives
Emotional, utility, or contextual values associated with observations and patterns. Input as dictionary `Dict[str, float]` where keys are emotive names and values are numeric (can be positive, negative, integer, or float). Stored in patterns as rolling window arrays limited by the node's maximum persistence (5 unless the node sets its own). When retrieved for predictions, arrays are averaged to produce single values per emotive.

## Processing Concepts

### Percept Data
The raw input perception - the last observation received by the processor before any processing. This includes the original strings, vectors, and emotives exactly as provided.

### Cognition Data
The current cognitive state after processing, including:
- Current predictions
- Active symbols (after vector processing)
- Short-term memory state
- Averaged emotives
- Processing metadata

### Session Configuration
Configuration parameters that control processor behavior. These can be updated at runtime per session via `POST /sessions/{session_id}/config` and include:
- `recall_threshold`: Pattern matching sensitivity
- `max_predictions`: Maximum predictions to return
- `persistence`: How many of each pattern's newest emotive entries the session's predictions average (capped at the node maximum)
- And many others (see [Configuration Reference](../users/configuration.md))

### Configuration Profile
The complete configuration for a session, containing all parameters and their effective values (session overrides merged with system defaults).

## Pattern Processing

### Pattern Hashing
Deterministic SHA1 hashing of pattern data structures to create unique identifiers. The hash is computed from the string representation of the pattern's event sequence.

### Pattern Frequency
The number of times a specific pattern has been learned. Starts at 1 when first learned and increments each time the same pattern structure is re-learned.

### Temporal Segmentation
The process of dividing patterns into three temporal regions:
- **Past**: Events before the first matching event
- **Present**: ALL events containing matching symbols (complete events, not just matched symbols)
- **Future**: Events after the last matching event

### Recall Threshold
A value between 0.0 and 1.0 controlling pattern matching sensitivity:
- 0.0: Include all patterns (even with no matches)
- 0.1: Default - permissive matching
- 0.5: Moderate filtering
- 1.0: Exact matches only

## Metrics

### Normalized Entropy
An entropy-like measure of pattern complexity. Calculates the information content based on symbol distribution within the state. Requires non-empty state to compute.

### Global Normalized Entropy
Extended version of the normalized entropy using global symbol probability cache. Provides a more comprehensive entropy calculation considering the entire knowledge base.

### Confluence
How far a pattern is from a chance co-occurrence of its symbols, in bits: `log2(frequency / total_pattern_frequencies) + Σ log2(1 / q(s))` over the pattern's symbols, where `q(s)` is the symbol's share of all learned symbol occurrences. A property of the pattern and the node, the same for every prediction of the pattern.

### Evidence
The strength of pattern match, calculated as the ratio of matched symbols to total pattern length (0.0 to 1.0).

### Confidence
The ratio of matched symbols to the length of the "present" segment (0.0 to 1.0). Indicates how completely the current observation matches the relevant portion of the pattern.

### SNR (Signal-to-Noise Ratio)
A measure of match quality considering both matches and extras:
```
SNR = (2 * matches - extras) / (2 * matches + extras)
```

### Similarity
Overall pattern similarity score (0.0 to 1.0) computed using sequence matching algorithms.

### Fragmentation
A measure of pattern cohesion, calculated as the number of matching blocks minus 1. Can be -1 in edge cases, indicating no matches.

### Potential
The default metric for ranking predictions: a weighted sum of eleven terms that describe the match. The weights have fitted defaults, and a session can replace them with `potential_weights`.
```
potential = Σ weight × term
```
The terms cover agreement on rare symbols, whether the newest event is matched, recency, coverage of the pattern up to the last matched event, missing and extra symbols, fragmentation and frequency. See [Prediction Object Reference](prediction-object.md#25-potential-float).

### Good-Odds
The base-2 logarithm of the posterior odds of a pattern against chance, named for I. J. Good:
```
good_odds = log2(bayesian_prior) + bayesian_likelihood
```
Above 0 the pattern explains the observation better than chance does. Each further bit doubles the odds.

### Weight of Evidence
The logarithm of the factor by which an observation multiplies the odds of a hypothesis. In KATO it is the `bayesian_likelihood` field, in bits: each matched symbol adds `log2(0.95 / q(s))`, and each missing or extra symbol costs `log2(20)` = 4.32.

### Bayesian Prior
A pattern's share of everything the node has learned: `frequency / total_pattern_frequencies`.

### Bayesian Posterior
The probability that a pattern, and not another candidate or chance, produced the observation: `2^good_odds / (1 + Σ 2^good_odds)` over every candidate above the recall threshold.

### Chance Posterior
The probability that no learned pattern explains the observation better than chance: `1 / (1 + Σ 2^good_odds)`. Returned beside the predictions. It is 1.0 when nothing matched, which is KATO's "I don't know".

### Future Potentials
The probability of each next event the candidates propose, returned beside the predictions. Each candidate that has a `future` votes for its next event with weight `e^potential`, and each event's votes are divided by the weight of every candidate. With `ends_here` the probabilities add up to 1.

### Ends Here
The probability that no event follows the observation, returned beside the predictions: the share of the candidates' weight (`e^potential`) held by patterns that end where the observation ends.

### Predictive Information
A prediction's part of the information the STM carries about the next event, in bits. Over the predictions of a request the values add up to `Σ P(E) × log2(P(E) / q(E))` over the events proposed, which is the Kullback-Leibler divergence of the next-event distribution from chance when no candidate has ended.

### Candidate
A learned pattern whose similarity to the STM reaches the recall threshold. Every candidate is scored before the list is ranked and cut to `max_predictions`.

### ITFDF Similarity
Inverse Term Frequency-Document Frequency similarity: `1 - distance × frequency / candidate_frequency`. The distance is one minus the cosine between the STM and `present`, each symbol weighted by the share of patterns that hold it; `candidate_frequency` is the summed frequency of every candidate.

## Processing Modes

### Auto-Learning
Automatic pattern learning triggered when STM reaches the session's `max_pattern_length` (0 means manual learning only). When triggered:
1. Creates a pattern from current STM
2. Clears STM (`stm_mode` CLEAR) or keeps the last `max_pattern_length - 1` events (`stm_mode` ROLLING)
3. Stores pattern in long-term memory

### Manual Learning
Explicit pattern learning triggered by API call. Learns current STM contents regardless of length (minimum 2 strings required).

### Vector Processing
Conversion of numerical vectors to symbolic representations:
1. Vector is hashed to create unique identifier
2. Stored in Qdrant vector database
3. Represented symbolically as `VCTR|<hash>`

### Sorting Mode
When the node's `sort_symbols` is true (the default), symbols within events are sorted alphabetically for deterministic pattern matching. It is a node value (`POST /sessions/{session_id}/node-config`), shared by every session of the node, because event order is part of a pattern's name. A node used with character-level matching sets it false to keep the observed order.

## Architecture Components

### KatoProcessor
The core processing engine that:
- Manages observations and predictions
- Maintains STM and coordinates with LTM
- Handles vector and pattern processing

### PatternProcessor
Specialized component for pattern operations:
- Creates new patterns from STM
- Recognizes known patterns
- Generates predictions

### VectorProcessor
Handles vector embeddings:
- Converts vectors to symbols
- Manages vector database operations
- Performs similarity searches

### PatternSearcher
Optimized pattern matching engine:
- Parallel pattern searching
- Fast sequence matching algorithms
- Index-based optimization

## Database Terms

### ClickHouse Tables
- **patterns_data**: One row per pattern: name, kb_id, pattern_data (the events), length (symbol count) and the filter-pipeline columns (token_set, minhash_sig, lsh_bands, ...)
- **patterns_metadata**: Per-pattern emotives window, metadata and pre-computed metrics, read with `argMax(column, version)`
- Partitioning: By kb_id for node isolation. Frequency is a Redis counter, not a column. See [Database Schema](database-schema.md)

### Qdrant Collections
Vector database collections named `vectors_{kb_id}` storing:
- Vector embeddings
- Associated metadata
- HNSW index for fast similarity search

### Processor Isolation
Each processor instance uses a unique `kb_id` for complete database isolation:
- ClickHouse: Partitioning by kb_id provides data isolation
- Redis: Key namespacing by session_id
- Qdrant: Collection name = `vectors_{kb_id}`
- Prevents cross-contamination between instances

## Configuration Terms

### Persistence
Rolling window size for emotive value history in patterns, at two levels. The node maximum is how many emotive entries (one per observation that carried emotives) each pattern of a node keeps: every learn trims the stored window to it, whatever the learning session's setting. It is the node's own value when set with `POST /sessions/{session_id}/node-config` (`max_persistence`), otherwise 5; it is stored in ClickHouse (`kato.node_config`) and `clear-all` keeps it. It can be raised or lowered without clearing the node, and stored windows are not rewritten when it changes. A session's `persistence` limits how many of the newest stored entries its predictions average: min(session `persistence`, node maximum); a session that has not set its own adopts and reports the node maximum. When patterns are re-learned with new emotives, oldest values drop off, creating an adaptive window. Lower values (1-5) enable fast adaptation, higher values (10+) provide longer memory but slower adaptation to changes.

### Rolling Window
A data structure mechanism used for emotives storage where a bounded list keeps the most recent N entries, N being the node's maximum persistence (`max_persistence`, default 5). When a learn adds entries beyond the limit, the oldest are dropped. Each pattern's window is a JSON list in ClickHouse `patterns_metadata.emotives`; every learn appends the new entries and trims the list to the node maximum.

### Smoothness
Smoothing factor for pattern matching algorithms. Higher values provide more lenient matching.

### Quiescence
Period of inactivity before certain operations trigger. Used for pattern stabilization.

### Search Depth
Maximum depth for pattern search operations. Controls how extensively the system searches for matches.

### Indexer Type
The vector indexer: how a node stores its vectors and finds the nearest ones. 'VI', the default and only indexer, stores them in the node's Qdrant collection and matches them by nearest-neighbour search.

### Auto-Act Method
Method for automatic actions (default: 'none'). Can trigger automated responses based on patterns.

### Auto-Act Threshold
Threshold value for triggering automatic actions (0.0 to 1.0).

## Special Symbols

### PTRN| Prefix
Identifier prefix for patterns. Format: `PTRN|<sha1_hash>`

### VCTR| Prefix
Identifier prefix for vector-derived symbols. Format: `VCTR|<hash>`

## Edge Cases and Boundaries

### Empty Events
Empty events `[]` are NOT supported and should be filtered before observation.

### Minimum Pattern Length
Patterns require at least 1 string in STM to generate predictions. Single-symbol observations use an optimized fast path that skips the filter pipeline and selects every pattern containing the symbol.

### Division by Zero Protection
Various metrics include protection against division by zero:
- Normalized entropy calculations check for empty state
- SNR calculations handle zero denominators
- Confidence calculations check for zero present length

### Fragmentation = -1
Special case indicating no matching blocks found. In `potential` it counts as no blocks broken and earns no `inverse_fragmentation`.