# Changelog

All notable changes to KATO will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Read-only vector endpoints.** `GET /vectors/{name}` returns a vector's
  values by its `VCTR|` name, `GET /vectors` lists a node's learned vectors in
  pages, `GET /vectors/count` counts them, and `POST /vectors/search` finds the
  nearest to a given vector. They need no session and change nothing: no STM,
  no stored vector, no node setting. A search takes `limit`, `max_distance` or
  both, and is a 422 with neither. `exact: true` compares with every vector;
  a search by distance alone always does. A store that cannot answer is a 503,
  never an empty answer. The example client (5.1.0) has `get_vector()`,
  `list_vectors()`, `get_vector_count()` and `search_vectors()`.
  Reference: `docs/reference/api/vectors.md`.
- **KATO keeps a vector's exact values.** Qdrant stores float32, and unit length
  under `cosine`, so its numbers do not hash to the vector's name. A learn now
  also stores the float64 values in the point's payload (`values_f64`, about 11
  bytes per dimension, on disk), and the vector endpoints return them after
  checking them against the name. Vectors learned earlier answer with Qdrant's
  numbers and `precision: "float32"` until they are learned again. Pattern
  names and predictions do not change.
- **A study harness for gated learning and variation patterns,
  `benchmarks/variation_learning/`.** It asks what would change if a learn
  first looked at what the node already holds: which value, read from a
  prediction of the STM against the node, says that a stored pattern explains
  the STM, and what it costs to leave the STM out or to keep it as a
  difference from that pattern. It runs in process on KATO's own matcher and
  scores. KATO has no gate and no variations, and nothing in `kato/` changes.
  Three runs are kept under `benchmarks/results/variation_learning/`, each with
  a `notes.md` that is built from its result files and that a unit test
  builds again and compares byte for byte. `pilot/` is generated data. `real/`
  is nine public data sets: the ranking benchmark's seven and two tables of
  kato-tutorials. It measures what not storing a near copy does to a node's
  answers and to its dependence on the order of learning, what storing
  differences saves, and what a node could send up to a node that learns from
  it once its patterns come in families. `design/` asks, on the same data
  sets, what a design needs to know: whether a guard or later learning brings
  back the answers a gate loses, what a learn costs under each name a
  variation could have, what a prediction matches when it goes through the
  protos, and what a pattern and a variation take in ClickHouse, measured in
  an in-process engine (the `chdb` package, needed by that one experiment
  only), and in Redis.
- **A design for review: gated learning and variations,
  `docs/architecture-decisions/ADR-003-gated-learning-and-variations.md`.**
  Status: proposed. It sets out the session settings, the learn path with a
  gate, where a variation and a second counter would be stored, what a learn
  and a prediction would return, retire and purge, and the tests, each with
  the measurement it rests on. Nothing in `kato/` implements it.

### Fixed
- **A request holding `NaN` or an infinity that fails validation is a 422.** It
  was a 500: the error body echoes the refused input, and JSON has no such
  numbers. They are echoed as strings.
- **The example client never sends a request KATO may have applied.**
  `examples/python-client.py` retried read errors for every method, POST
  included, so an observe or learn whose answer timed out was sent again, up
  to three more times, and each copy applied: in a test, one observe-sequence
  that learned at its end was learned three times. A POST is now raised after
  a read error; it is still retried when it could not connect or KATO answered
  502/503/504, and GET, PUT and DELETE are retried as before. A learn whose
  session expired after KATO stored its pattern (404 `SESSION_NOT_FOUND` with
  `error.context.persisted`) is raised too, instead of being sent again on a
  new session, which learned it twice. The client is version 5.0.1.
- **An observe whose vector Qdrant cannot be asked about is a 503.** With Qdrant
  down, an observe with a vector answered 200 and put the vector's own name in
  the event without its neighbors; the learn that followed stored that event, so
  the same input gave another pattern because of an outage. The observe now
  answers `503 STORAGE_ERROR` with `storage_type` `qdrant` and changes nothing:
  send it again. The dimension check no longer reads an outage as "no vector
  yet", which could record a wrong dimension for the node. Observes without
  vectors do not need Qdrant, and a node without vectors still has no neighbors.
- **A vector holding `NaN` or an infinity is refused at the observe (422).** It
  was accepted, and its learn then answered a retryable 503 for ever, because
  Qdrant can never store it.

### Documentation
- **The docs describe `potential`'s weights as a session setting everywhere.**
  Several pages still said the weights were fixed, and
  `docs/research/potential-function.md` said `potential` was not configurable.
  They now say which weights are defaults and what `potential_weights` changes.
  The page has a new section, "Setting Your Own Weights": what follows the
  weights and what does not, how their scale sets the spread of
  `future_potentials`, how to read the eleven terms of a prediction, how to fit
  weights to your own data, and which terms coincide when the STM holds a single
  event. The user, operations, API and developer pages list the setting.
- **Prediction examples show the `metadata` field.**
- **Examples and commands that could not work are corrected:** the workflow
  snippets in `examples/README.md` called async methods the client does not
  have; the performance guide used endpoints without a session; the
  performance-issues page called `/admin` endpoints KATO does not serve and
  Redis key patterns it does not use; the FAQ named a route that does not exist.
  Four broken links are fixed.

## [9.0.0] - 2026-12-23

### Changed (BREAKING)
- **The example client's `invalidate_cache()` takes no `session_id`.** KATO
  ignored the parameter and 9.0 removed it; the client (`examples/python-client.py`
  5.0.0) no longer sends it. Its answer has `status`, `scope`, `generation` and
  `applies_within_seconds`.
- **A key that is not a session setting is a 400.** A session config key KATO
  did not know was dropped with 200 (and, since B14, listed in
  `ignored_keys` / `ignored_config_keys`), so a typo such as
  `recal_threshold` left the session on the default. Session create and
  config update now answer `400 INVALID_CONFIGURATION` naming each such key
  in `error.context.validation_errors`, with the setting it most resembles
  ("Not a session setting; did you mean recall_threshold?"), and apply
  nothing of the request. The `ignored_keys` and `ignored_config_keys`
  response fields are gone: there is nothing left to list.
- **Distinct node ids never share a memory.** A node's storage id (kb_id: its
  ClickHouse partitions, Redis keys and Qdrant collection) was derived by
  turning every character outside `[A-Za-z0-9_]` into `_`, so `team-a`,
  `team.a` and `team_a` shared one memory. Node ids are now encoded
  injectively: letters, digits and single underscores are kept, every other
  character becomes an escape (`-` → `__2d`), and ids over 60 characters are
  shortened with a SHA-256 of the whole id.
- **A vector's name identifies exactly that vector.** `VCTR|` names were the
  SHA1 of numpy's printed form, which keeps 8 significant digits and
  abbreviates vectors over 1000 values, so distinct vectors shared a name and
  one Qdrant point, while the int and float forms of one vector did not. Names
  now hash the vector's shape and exact float64 values.
- **Configuration has three scopes: server, session and node.** Server
  settings are only operational (connections, workers, timeouts, logging,
  `SESSION_TTL`, `SESSION_AUTO_EXTEND`, `KATO_USE_FAST_MATCHING`) plus the new
  `ENABLE_FILTER_METRICS` (default true: log the filter pipeline's per-stage
  timing and candidate counts). How a session learns and predicts is set per
  session, and what a node stores per node.
  - **KATO refuses to start** when any of these is set as an environment
    variable or in a `KATO_CONFIG_FILE` `learning` or `processing` section:
    `MAX_PATTERN_LENGTH`, `STM_MODE`, `RECALL_THRESHOLD`, `MAX_PREDICTIONS`,
    `PROCESS_PREDICTIONS`, `RANK_SORT_ALGO`, `KATO_USE_TOKEN_MATCHING` (or
    `USE_TOKEN_MATCHING`), `KATO_FUZZY_TOKEN_THRESHOLD` (or
    `FUZZY_TOKEN_THRESHOLD`) (session values), `PERSISTENCE` and
    `SORT_SYMBOLS` (node values) and `INDEXER_TYPE` (not a setting). The error,
    "These are not server settings. Unset them to start KATO: ...", names each
    one and where it is set. The session defaults are fixed: `max_pattern_length`
    0, `stm_mode` CLEAR, `recall_threshold` 0.1, `max_predictions` 100,
    `process_predictions` true, `rank_sort_algo` potential,
    `use_token_matching` true, `fuzzy_token_threshold` 0.0.
  - **Node configuration** (`GET`/`POST /sessions/{id}/node-config`) holds
    `max_persistence` (1-100, default 5), `sort_symbols` (default true),
    `vector_event_mode` (`neighbors_plus_self`, the default, or `self_only`)
    and `vector_search_limit` (1-100, default 3). They decide what the node
    stores (event order and vector symbols are part of a pattern's name), so
    every session of the node uses them. A POST changes only the fields sent
    (unknown fields are a 422) and `null` resets a field to its default. The
    response gives the four values and `sources` (per field, `"node"` or
    `"default"`). The values are stored in ClickHouse `kato.node_config`
    (new columns `sort_symbols`, `vector_event_mode`, `vector_search_limit`;
    KATO adds them to an existing table at startup), and clear-all keeps them.
    The node's `sort_symbols` takes effect on every observation: a node with
    `sort_symbols` false keeps the observed order.
  - **A session config refuses node and server keys.** Session create and
    config update answer 400, with `validation_errors` naming the key and where
    it is set, for `sort_symbols`, `sort`, `vector_event_mode`,
    `vector_search_limit` (node values), `indexer_type` (not a setting: a node
    stores its vectors in its Qdrant collection and matches them by
    nearest-neighbour search) and `enable_filter_metrics` (a server setting).
    Stored sessions holding those keys still load, without them.
  - **`use_token_matching` selects the matching algorithm only.** It no longer
    sets `sort_symbols`; a node used with character-level matching sets
    `sort_symbols` false.
  - **The compose files, `deployment/.env.example` and the Helm chart** no
    longer pass or list the moved variables. The chart drops the values
    `kato.maxPatternLength`, `kato.recallThreshold`, `kato.stmMode`,
    `kato.maxPredictions`, `kato.useTokenMatching` and `kato.rankSortAlgo`,
    and sets `ENABLE_FILTER_METRICS` from the new `kato.enableFilterMetrics`
    (default true); both compose files pass `ENABLE_FILTER_METRICS`.
- **The root `GET /percept-data` and `GET /cognition-data` are removed**, and
  so is `GET /sessions/test/{id}`. The root routes returned hard-coded empty
  data: the node-level state they once read was shared by every session on
  the node. Use `GET /sessions/{id}/percept-data` and
  `/sessions/{id}/cognition-data`, which return that session's data. The test
  route was unreachable behind the session middleware. The reference client
  (`examples/python-client.py` 4.0.0) drops `get_node_percept_data` and
  `get_node_cognition_data`.
- **`KATO_VECTOR_DB_BACKEND` accepts only `qdrant`.** Any other value now stops
  KATO at startup with an error naming the setting. Before, `faiss`, `milvus`
  and `weaviate` started and failed at the first vector, and any other name
  fell back to Qdrant silently.
- **`KATO_USE_REDIS_CACHE` and `KATO_USE_BLOOM_FILTER` are removed.** Neither
  toggled anything: the pattern cache they named was never filled, and the
  `bloom` filter stage tests token overlap in ClickHouse. Setting them is
  harmless.
- **Per-request detail logs at DEBUG.** Observe, learn and predict traces
  (including the STM and session-config payloads) moved from INFO to DEBUG;
  INFO keeps startup, lifecycle, operations and errors. Without `REDIS_URL`,
  KATO logs one WARNING that sessions are per worker instead of an ERROR with
  a stack trace.
- **`indexer_type` and `INDEXER_TYPE` are removed.** KATO has one vector
  indexer (Qdrant nearest-neighbour search); `LSH`, `ANNOY` and `FAISS` were
  accepted and ignored. A session config that sends `indexer_type` gets a 400
  naming it, and `INDEXER_TYPE` stops KATO at startup.
- **Vector settings KATO never read now stop it at startup.** A node's first
  vector sets its dimension (1 to 65,536), and every node's Qdrant collection
  is created with HNSW `m=16`, `ef_construct=128`, `full_scan_threshold=10000`,
  whatever was configured. `KATO_VECTOR_DIM` is now refused like the moved
  settings, and a vector config file (`KATO_VECTOR_CONFIG_FILE`) that sets
  `index` or `vector_dim` stops KATO with an error naming the key. The Python
  `IndexConfig` class and the `EXAMPLE_CONFIGS` presets are removed, and so
  are the preset files in `config/vectordb_examples/`, none of which loaded:
  each set keys the vector config rejects, so KATO logged a warning and
  ignored the file. The same holds for the other vector settings nothing
  read: `KATO_GPU_ENABLED` and `KATO_GPU_DEVICES` are refused (KATO does no
  GPU work), and so are a vector config file's `gpu`, `connection_pool_size`,
  `enable_filtering`, `enable_payload`, `enable_async`,
  `auto_create_collection`, `qdrant.grpc_port`, `qdrant.collection_name` and
  `qdrant.vector_size`. The Python `GPUConfig` class and
  `QdrantConfig.get_grpc_url()` are removed.
- **A vector configuration KATO cannot use stops it at startup.** A
  `KATO_VECTOR_CONFIG_FILE` that named no file was skipped silently, and one
  that could not be parsed or set an unknown key was logged and skipped, so
  KATO ran on the environment's settings instead of the file's. A
  configuration that failed validation, from the file or the environment, was
  replaced by the defaults, which point at Qdrant on `localhost:6333`. Each
  now stops KATO with an error naming the file and the problem (an unknown
  key is named, nested ones as `qdrant.<key>`). The same holds for
  `KATO_CONFIG_FILE`: a path that names no file was skipped silently, and a
  file that was not one mapping of settings failed with an unrelated error;
  both now stop KATO, naming the path.
- **A vector config file and the environment merge.** A
  `KATO_VECTOR_CONFIG_FILE` replaced the environment's vector settings, so a
  file that only tuned the metric or quantization connected to Qdrant on
  `localhost:6333` whatever `QDRANT_HOST` said, and learned vectors never
  reached Qdrant. The vector configuration is now the defaults, then the
  file, then every vector variable that is set (`QDRANT_HOST`,
  `QDRANT_PORT`, `QDRANT_API_KEY`, `QDRANT_HTTPS`, `KATO_SIMILARITY_METRIC`,
  `KATO_VECTOR_DB_BACKEND`, `KATO_QUANTIZATION_*`): the environment wins, as
  for `KATO_CONFIG_FILE`.

- **Monitoring responses changed shape** (the fields kato-dashboard reads keep
  their names and units):
  - `/cache/stats` reports the real in-process caches and the monitor's
    health; the never-filled Redis pattern cache it described is gone.
  - `POST /cache/invalidate` returns `status`, `scope`, `generation` and
    `applies_within_seconds` (no `patterns_invalidated` or
    `symbols_invalidated`), and its ignored `session_id` parameter is gone.
  - `/connection-pools` no longer returns the hard-coded
    `connection_optimization` and `performance_improvements` blocks.
  - `/stats` and `/metrics/{name}` accept `minutes` from 1 to 1440 only, and
    an unknown metric name is a 404 listing the known ones.
  - `performance.error_rate` covers the last 5 minutes;
    `error_rate_total` covers all time.
- **Every error has one body: `{"error": {"code", "message", "context"}}`.**
  Errors came in five shapes: a `{"detail": "<message>"}` string, a
  `{"detail": {...}}` object, FastAPI's `{"detail": [...]}` list for 422s, the
  session middleware's `{"error": {..., "session_id"}}` and KATO's own
  envelope, so an unknown session alone answered two ways. Now `code` is a
  stable string to branch on, `message` is for a person and `context` (an
  object, `{}` when empty) names what the error is about; KATO's own errors
  add `type`, `recoverable`, `timestamp` and, for some, `recovery_suggestions`.
  - An unknown or expired session is `SESSION_NOT_FOUND` with
    `context.session_id` on every session path, `GET /sessions/{session_id}`
    included.
  - Request validation (422) is `VALIDATION_ERROR`; `context.validation_errors`
    lists `loc`, `field`, `message`, `type` and `input` per problem.
  - An invalid session configuration (400) is `INVALID_CONFIGURATION` with
    `context.validation_errors`; a vector of another dimension (400) is
    `VECTOR_DIMENSION_ERROR` with `expected_dimension`, `actual_dimension` and
    `vector_name` (and `observation_index` in an observe-sequence) in
    `context`, and a message without the code and context appended.
  - Every other error's code follows its status: `BAD_REQUEST`, `NOT_FOUND`,
    `METHOD_NOT_ALLOWED`, `INTERNAL_ERROR` and so on. The generic 500 no
    longer has a `details` member.
  - `setup_error_handlers` has no `include_http_handlers` switch: the
    handlers for HTTP errors and request validation are always on.
  - The reference client (`examples/python-client.py`) recognises a session
    404 in the new body, and still in the bodies of servers before 9.0.
- **A full Redis refuses writes instead of evicting.** `config/redis.conf`
  now sets `maxmemory-policy noeviction` (was `allkeys-lru`). Under
  `allkeys-lru` a full Redis evicted keys of any kind without an error: in a
  test, filling it dropped every key of a node, its pattern frequencies,
  global totals and its session. Now a full Redis refuses every write that
  needs memory, and KATO answers those requests `503 STORAGE_ERROR` (safe to
  retry) until Redis has room; reads keep working. `deployment/kato-manager.sh`
  now recommends `noeviction`.

### Upgrade notes (9.0.0)
- **Node ids**: a node whose id contains characters other than letters,
  digits and single underscores, contains `__`, or is long enough to be
  shortened has a new storage id; until its data is moved, 9.0 sees the node
  as empty. Stop KATO and run
  `scripts/migrate_kb_id_encoding.py --node-id <id> ...` (or `--discover` to
  take the node ids from live sessions): without `--apply` it prints the plan,
  with it it moves ClickHouse, Redis and Qdrant data and can be re-run if
  interrupted. Node ids whose old data was already merged (`a-b` and `a.b`)
  are refused unless `--assign-collided <id>` names the one that keeps it.
  `node0`-style ids need nothing.
- **Vectors**: patterns learned before 9.0 keep their old vector names.
  Matching through nearest neighbours still finds them; a self-only match
  does not, and re-learning such a pattern creates a new one.
- **Moved settings**: unset `MAX_PATTERN_LENGTH`, `STM_MODE`,
  `RECALL_THRESHOLD`, `MAX_PREDICTIONS`, `PROCESS_PREDICTIONS`,
  `RANK_SORT_ALGO`, `KATO_USE_TOKEN_MATCHING`, `KATO_FUZZY_TOKEN_THRESHOLD`,
  `SORT_SYMBOLS`, `INDEXER_TYPE` and `KATO_VECTOR_DIM` (and their
  `learning`/`processing` keys in a config file) before starting 9.0, or KATO
  refuses to start. Unset `KATO_GPU_ENABLED` and `KATO_GPU_DEVICES` too, and
  remove `index`, `vector_dim`, `gpu`, `connection_pool_size`, the `enable_*`
  flags, `auto_create_collection` and the Qdrant section's `grpc_port`,
  `collection_name` and `vector_size` from a vector config file for the same
  reason. A `KATO_VECTOR_CONFIG_FILE` must name a file that
  loads, with only keys KATO knows, and the vector configuration must pass
  validation; KATO used to skip such a file or fall back to defaults, and now
  refuses to start. Where the file and a vector variable both set something,
  the variable now wins: check a file that sets the Qdrant host, port or
  metric against the environment. Clients that
  relied on a server value send it in their session config instead. Helm
  users drop the removed `kato.*` values; the chart ignores them.
- **Helm chart**: the chart for 9.0 is version 0.2.0
  (`helm upgrade ... --version 0.2.0`). Since 0.1.1 it drops the six moved
  `kato.*` values, adds `kato.enableFilterMetrics`, and its `init.sql` adds
  `kato.node_config` and `kato.retired_patterns`. Chart 0.1.1 still passes the
  moved settings, so 9.0 refuses to start under it. The chart still accepts
  the six dropped values but does nothing with them; the notes printed after
  `helm install` or `helm upgrade` name each one that is set and the session
  setting that replaced it.
- **Node values**: set them once per node with
  `POST /sessions/{session_id}/node-config` where the defaults do not fit. In
  particular, a node whose patterns were learned unsorted, or that is used
  with character-level matching (`use_token_matching: false`), sets
  `sort_symbols` false; a node learned with another `vector_search_limit` or
  `vector_event_mode` sets that value. Until then the node uses the defaults,
  and the same events learn under a new pattern name, so frequencies of
  patterns learned before do not continue.
- **Session configs**: clients stop sending `sort_symbols`, `sort`,
  `vector_event_mode`, `vector_search_limit`, `indexer_type` and
  `enable_filter_metrics`, which a session config refuses with a 400, and
  any other key that is not a session setting, which is now refused too
  rather than ignored.
- **`PERSISTENCE`**: unset it (environment, `.env`, compose file or
  `learning.persistence` in a config file) before starting 9.0, or KATO
  refuses to start. A deployment that ran with a value other than 5 sets it
  on each node after the upgrade with
  `POST /sessions/{session_id}/node-config` `{"max_persistence": N}`; nodes
  that leave it unset use 5.
- **Retirements**: KATO creates `kato.retired_patterns` at startup (and
  `init.sql` defines it). Tombstones a node held in Redis before the upgrade
  are copied into it the first time KATO opens the node after the upgrade.
- **Error bodies**: clients that read `detail` read `error` instead:
  `error.message` for the text, `error.code` to branch on, `error.context`
  for the details (`validation_errors`, `expected_dimension`, `session_id`).
  A client that branched on the top-level key no longer needs to.
- **Redis**: a Redis started from `config/redis.conf` uses `noeviction` from
  its next start. Size `maxmemory` with headroom, because a full Redis now
  stops learning (503s) instead of silently dropping data. A Redis you run
  yourself should set `maxmemory-policy noeviction`, and its KATO user needs
  `+INFO` for the new `/health` memory checks (see
  `docs/operations/helm-grants.md`).

### Fixed
- **A learn whose vector Qdrant cannot store is a 503.** With Qdrant down, a
  learn holding a vector answered 200 "learned" while the vector stayed in
  staging; unless a later learn named it before the staging expired, the
  pattern kept a `VCTR|` symbol with no vector behind it, which similarity
  search never finds. The learn (and an observe that auto-learns) now answers
  `503 STORAGE_ERROR` with `storage_type` `qdrant` before anything is written:
  the session keeps its STM, the vector stays staged, and the retry stores it.
- **A stalled Qdrant holds only the observe that is waiting for it.** An
  observe with vectors asked Qdrant for the node's dimension and the nearest
  vectors through synchronous wrappers on the worker's event loop, so a
  stalled Qdrant held every request of the worker, `/health` included. The
  vector step is async end to end now: the observe awaits the store's async
  search, which runs the Qdrant client on an executor.
- **A stalled store holds only the request that is waiting for it.** The
  learn (manual and automatic), an observe's read of the node configuration,
  `GET /pattern/{id}`, `GET /patterns/count`, retire, un-retire, clear-all and
  `finalize-training` made their ClickHouse, Redis and Qdrant calls on the
  worker's event loop, so a stalled ClickHouse held every request of the
  worker, `/health` included, until the call timed out (14.5 s measured).
  They run in threads now, as predictions do, and a cancelled request still
  waits for its thread. Learns therefore run concurrently on one worker, as
  they always have across workers: the ClickHouse writer inserts each
  pattern row from its own call instead of a shared client-side buffer, so
  no learn can send another's row twice or drop it.
- **A retirement survives a Redis loss.** Retirements and purge tombstones
  lived only in Redis (`{kb_id}:retired_patterns`): a Redis loss brought
  retired patterns back into predictions and let purged ones be learned again,
  and `scripts/rehydrate_redis.py` could not restore them. They are now
  recorded in a new ClickHouse table, `kato.retired_patterns`, before Redis
  (retire, un-retire and a purge's last step), and the rehydrate puts the
  tombstones back. A ClickHouse that cannot record a retirement answers 503,
  with nothing retired. `clear-all` drops the node's retirements, as it drops
  its Redis tombstones; the rehydrate's `--all` also finds nodes that have
  only retirements left.
- **A learn Redis refuses midway is safe to retry.** A learn claims a new
  pattern (or counts a known one), writes its row, emotives and metadata to
  ClickHouse, then updates the symbol statistics and affinity in Redis, in
  separate pipelines. When Redis refused part of that (a Redis at its exact
  memory limit takes small writes and refuses larger ones), the learn answered
  503 with its claim and part of its statistics stored, and the retry counted
  the pattern twice and appended its emotives twice. Every Redis write of a
  learn after its claim (the re-learn's frequency count, the symbol statistics
  and global counters, the affinity and its ledger) is now one transaction,
  which Redis applies whole or not at all. A failure puts the pattern's
  emotives and metadata back and gives back a new pattern's claim, so the 503
  is safe to retry; if the metadata cannot be put back, the learn answers 500
  `DATA_CONSISTENCY_ERROR`, saying what stayed.
- **A stalled ClickHouse no longer freezes a worker through a prediction.**
  The first prediction a worker serves on a node after a learn drains
  ClickHouse's async insert queue so the new pattern is queryable. The drain
  ran on the worker's event loop: with ClickHouse stalled, every other request
  on that worker, `/health` included, waited for the ClickHouse timeout
  (measured: `/health` 14.5 s). The drain now runs on the prediction's own
  thread and gives up after 2 seconds, and the prediction answers
  `503 STORAGE_ERROR` (safe to retry); `GET /pattern` and purge use the same
  bounded drain. A timed-out drain was also taken for a refused privilege,
  which switched the drain off for the rest of the worker's life, so its
  predictions could miss patterns learned a moment before; only a refused
  privilege (ClickHouse `ACCESS_DENIED`) switches it off now.
- **A request Redis refuses because it is full answers 503, not 500.** Learn
  and session create on a full Redis answered `500 INTERNAL_ERROR`, and so
  did an observe whose predictions could not be stored. Any request that fails
  because Redis refused a write for lack of memory now answers
  `503 STORAGE_ERROR`, with `context.storage_type` `redis` and a message
  naming `maxmemory`. An error that already reports that part of the request
  took effect (`DATA_CONSISTENCY_ERROR`) keeps its own answer.
- **A pattern learned again after Redis lost it is not stored twice.** A learn
  takes a pattern for new when Redis has no frequency for it. After a Redis
  loss or an eviction, ClickHouse still held the pattern, and the learn wrote a
  second, identical `patterns_data` row: `GET /patterns/count` then counted the
  pattern twice, and `finalize-training` processed it twice. The learn now
  checks ClickHouse first and writes no second row; the pattern's frequency
  starts again at 1, as for every pattern Redis lost. If ClickHouse cannot
  answer the check, the learn answers 503 and stores nothing. `GET
  /patterns/count` and `finalize-training` count each pattern once, including
  on a node that already holds a second row. An ordinary re-learn is unchanged:
  it adds 1 to the frequency and writes no row.
- **`GET /sessions/{id}/percept-data` reports the last observation's own
  emotives.** Its `strings`, `vectors` and `metadata` were the last
  observation's, but `emotives` was the average of every emotive the session
  had observed since its last learn, so an observation without emotives still
  showed values. `emotives` is now the observation's own (`{}` when it had
  none). Stored patterns and prediction emotives are unchanged.
- **The Redis backup, restore and rehydrate scripts do what they say.**
  - `scripts/backup_redis.sh` and `scripts/restore_redis.sh` read
    `REDIS_PASSWORD` and pass it to `redis-cli` through `REDISCLI_AUTH`. With
    Redis auth on, the backup waited forever for a snapshot Redis had refused,
    and the restore failed with `NOAUTH`.
  - The restore stops the container, empties its data directory, copies the
    backup in and checks the key count. It now also restores a backup taken
    with the AOF off into a Redis with the AOF on; before, Redis started from
    its old AOF and the restore reported success.
  - `scripts/rehydrate_redis.py` moves the node's stats version, so every
    running worker reloads its symbol statistics; a worker that had cached them
    after the loss kept them. It counts a pattern stored twice in ClickHouse
    once, and no longer writes entropy and TF-vector keys KATO never reads.
  - Each script's header and output now say what Redis holds and what is in
    ClickHouse: emotives and metadata are in ClickHouse, not only in Redis.
- **`GET /concurrency` and `GET /status` report every worker, not the one that
  answers.** With several uvicorn workers, each answered with its own numbers.
  - `/concurrency` now sums the requests in flight on every live worker and
    reports each worker, as of its last monitor flush. Its status follows the
    busiest worker, because uvicorn enforces the limit per worker. Its peak is
    the highest any live worker reached.
  - `/status` counted only the sessions the answering worker had touched. It
    now counts the sessions held in Redis, as `/health` and `/metrics` do, and
    adds the sessions every worker created and deleted. Its processor counts
    are summed over the workers and also given per worker.
  - Both responses keep every key they had, and gain a `scope` field
    (`cluster`, or `worker` without Redis). `/status` still lists the answering
    worker's processors (each worker keeps its own processor cache) and its
    `uptime_seconds`; `processors_worker` names that worker.
- **`GET /pattern` reports the frequency predictions use when a pattern's
  frequency counter is missing.** After a Redis loss, a stored pattern has no
  counter in Redis. Predictions count such a pattern as learned once and log a
  warning; `GET /pattern` reported `frequency: 0` for it and logged nothing. It
  now reports `1` and logs `Pattern <name> of <kb_id> has no frequency in Redis
  -- possible Redis data loss`. Patterns whose counter is present report it
  unchanged.
- **Settings set in `.env` reach KATO through both compose files.**
  `docker-compose.yml` and `deployment/docker-compose.yml` passed none of
  `MAX_PATTERN_LENGTH`, `STM_MODE`, `PERSISTENCE`, `RECALL_THRESHOLD`,
  `MAX_PREDICTIONS`, `SORT_SYMBOLS`, `PROCESS_PREDICTIONS`, `INDEXER_TYPE`,
  `CONNECTION_POOL_SIZE`, `KATO_USE_FAST_MATCHING`, `LOG_FORMAT`, `LOG_OUTPUT`
  and `ENVIRONMENT`, and hard-coded `LOG_LEVEL`, `SESSION_TTL`,
  `SESSION_AUTO_EXTEND` and `REQUEST_TIMEOUT`, so setting any of them in `.env`
  did nothing. Both files now pass the server settings among them (the others
  are session and node values, which are not passed and stop startup when
  set). One not set in `.env` stays as before: the compose file's value, or
  KATO's own default. `SERVICE_NAME` and the store addresses stay fixed in the
  compose files. `deployment/.env.example` drops `KATO_BATCH_SIZE` (nothing
  reads it), and no longer lists the store addresses as settings.
- **The example Python client recreates its session only when KATO says the
  session is gone.** `examples/python-client.py` treated every `404` as an
  expired session, so `get_pattern()` for an unknown ID, or
  `get_metric_history()` for an unknown metric, opened a new session twice,
  backed off and only then raised the `404`. The client's session changed
  under the caller, the STM it copied across lost its emotives (the next learn
  stored a pattern without them), and the old sessions stayed on the server
  until their TTL. Those `404`s are now raised at once and the session is
  kept. A `404` whose body says the session is not found is recovered as
  before.
- **`GET /symbols/{symbol}/affinity` reads any symbol, including one with a
  `/`.** It answered `404 Not Found` for a symbol containing `/` (a URL, a file
  path, a fraction), even with the slash encoded as `%2F`, and for the empty
  symbol, which observe accepts. The symbol is now everything between
  `/symbols/` and the final `/affinity`, so `a/b` can be sent as `a%2Fb` or
  `a/b`.
- **The pattern-count and symbol endpoints answer 503 when a store cannot be
  read.** `GET /patterns/count` answered `200` with `pattern_count: 0` when
  ClickHouse could not count, the same as a node with no patterns; `GET
  /symbols/affinity` and `GET /symbols/{symbol}/affinity` answered `200` with
  no affinity when Redis could not be read; `GET /symbols/stats` answered `500`.
  Each is now `503 STORAGE_ERROR`.
- **`GET /pattern` answers 503 when a store cannot be read.** With the pattern
  unreadable in ClickHouse it answered `404` "not found"; with its metadata
  unreadable, `200` without emotives or metadata; with its frequency unreadable
  in Redis, `200` with frequency 0; with its retirement state unreadable, `500`.
  Each is now `503 STORAGE_ERROR`. A pattern the node does not have is still a
  `404`.
- **A Redis read failure on the prediction path answers 503.** Unreadable
  frequencies scored every candidate as learned once, and unreadable global
  counters scored them against zero totals, both behind a `200`; unreadable
  symbol statistics or retired patterns answered `500`. Each is now `503
  STORAGE_ERROR`. A failed retirement read also makes a learn answer `503`, not
  `500`; it is the learn's first step, before anything is written.
- **A ClickHouse read failure on the prediction path answers 503.** With the
  node's patterns unreadable, predictions answered `200` with none; with their
  metadata unreadable, `200` with predictions whose emotives were empty; and an
  observe answered `200` and stored empty predictions. Each now answers `503
  STORAGE_ERROR` (recoverable, nothing written, safe to repeat), as the error
  contract says; an observe that fails this way leaves the STM unchanged. A
  filter stage that fails still filters nothing and the request goes on; a
  large filter query split into chunks no longer drops a failed chunk's
  candidates silently.
- **A learn whose ClickHouse insert is refused answers 503,** not 500. Its
  new-pattern claim in Redis is given back and its row leaves the insert
  buffer, so the retry learns the pattern once, with frequency 1, and no later
  learn writes the refused row.
- **The first vector sent to a node sets its dimension.** Until a node's first
  learn created its Qdrant collection, nothing recorded its dimension, so
  vectors of different dimensions were all answered 200 and the learn silently
  failed to store those not matching the first. The first vector observed now
  records the node's dimension in Redis (`{kb_id}:vector_dimension`, shared by
  every worker), and a vector of another dimension is refused at observe with
  the same 400 `VectorDimensionError` as once the collection exists. Of two
  concurrent first vectors, exactly one sets the dimension. `clear-all` frees
  it on a node that has never learned; a learned node keeps its dimension, as
  before.
- **An empty vector, or one of more than 65,536 dimensions, is refused.** It
  was answered 200 and never stored, and its learn locked the node to a
  dimension Qdrant cannot hold, so the node refused every later vector. The
  observe request now refuses it with a 422 naming the vector, like any other
  malformed vector; an observe-sequence holding one is refused whole.
- **Each node keeps its own emotives maximum, the `PERSISTENCE` server
  setting is removed, and a session's `persistence` takes effect as a read
  window.** The session setting was accepted, validated and echoed by
  `GET /sessions/{id}/config`, but had no effect: every learn trimmed the
  pattern's emotives window to the server's `PERSISTENCE`.
  - The node maximum is how many emotive entries each pattern of a node keeps.
    Every learn (learn endpoint, auto-learn, observe-sequence) trims the
    stored window to it, whatever the learning session's `persistence`. It is
    5 unless the node sets its own with the new
    `POST /sessions/{id}/node-config` `{"max_persistence": N}` (1-100; `null`
    resets it to 5); `GET /sessions/{id}/node-config` reports it, and its
    entry in `sources` is `"node"` when the node set it and `"default"` when
    it uses 5. It
    applies to every session of the node_id and outlives sessions.
  - The node value is stored in ClickHouse, in the new `kato.node_config`
    table (`ReplacingMergeTree(version)` ordered by `kb_id`; the newest
    version wins, `NULL` means the default). All three `init.sql` files
    create it, and KATO creates it at startup too. It is not in Redis, so a
    Redis loss or `rehydrate_redis.py` leaves it alone.
  - clear-all keeps the node value: it is the node's configuration, not its
    memory.
  - **`PERSISTENCE` is no longer a setting, and KATO refuses to start when it
    is set** (as an environment variable, or as `learning.persistence` in a
    `KATO_CONFIG_FILE`), with an error naming the node-config endpoint. The
    compose files and `deployment/.env.example` no longer pass or list it.
  - A session's `persistence` does not change what is stored: its
    predictions average the newest min(session `persistence`, node maximum)
    entries. A session that has not set its own adopts the node maximum, and
    the create-session response, `GET /sessions/{id}` and
    `GET /sessions/{id}/config` report the node's value as its `persistence`.
  - The maximum can be raised or lowered without clearing the node. Reads
    follow it at once and each later learn of a pattern trims to it; stored
    windows are not rewritten, so a pattern not learned while the maximum was
    lower keeps its older entries.
  - Nodes and sessions that set neither keep the window of 5 they had with
    the default `PERSISTENCE`.
- **`INDEXER_TYPE` stops KATO at startup**, whatever its value, with an error
  naming the setting. Any value but `VI` (a typo like `vi` included) was
  accepted and switched vector handling off: vectors were no longer indexed,
  clear-all left them in Qdrant, and every observe with a vector failed.
- **The monitoring routes report real numbers, the same from every worker.**
  - Before:
    - the per-store sections of `/metrics` and `/stats` were never recorded;
    - `error_rate` read a counter nothing incremented, so the dashboard's
      error-rate alert could not fire;
    - request numbers were per worker and jumped between polls;
    - `/cache/stats` ran four keyspace SCANs per call to describe a cache
      nothing filled;
    - every request took a lock to record itself.
  - Now each worker records requests, store calls (ClickHouse, Qdrant and
    Redis, by client) and cache events without locks or I/O, and adds them to
    shared totals in Redis exactly once.
- **The bloom filter stage filters, and a failing stage no longer empties a
  prediction.** The `bloom` stage raised on every pattern (it treated the
  event-structured pattern as a flat token list), the error was swallowed, and
  it never filtered; listed first it raised before doing anything and the
  prediction came back empty, as did any Python-side stage listed first
  (`['rapidfuzz']`). The stage now keeps the patterns that share a token with
  the STM, in ClickHouse on `token_set` (whose `idx_token_bloom` skip index is
  the bloom filter), first or after other stages; in character mode it keeps
  every candidate. A stage that fails now filters nothing, and a Python stage
  listed first starts from every candidate, as an empty pipeline does.
- **MinHash works with every documented layout.** Patterns store a 100-hash
  signature and band hashes for 20 bands x 5 rows. A session with other
  `minhash_rows`/`minhash_bands` compared band hashes built for a different
  layout and matched nothing (zero predictions); with `minhash_num_hashes`
  other than 100 the Jaccard check raised and was silently skipped. Other
  layouts are now matched band by band on the stored signature, and the
  Jaccard check compares the signatures' common prefix.
- **The `rapidfuzz` stage uses the recall threshold the scorer uses.** It read
  the session's raw `recall_threshold`, None unless the session set it, and
  fell back to 0.1, dropping patterns the scorer keeps on a node whose
  `RECALL_THRESHOLD` is lower.
- **A vector of the wrong dimension gets the documented 400.** Nothing checked
  dimensions at observe: a vector of another dimension was observed with no
  neighbour symbols and then failed to index on every learn, and vectors of
  different dimensions in one observation gave a 500. Both are now
  `400 VectorDimensionError` with the expected and actual dimensions, and
  nothing is staged.
- **Session config updates apply only configuration fields.** Any attribute
  name was applied: `"to_dict"` replaced the method and broke every later save
  of the session, `"__dict__"` wiped it. Other keys are now ignored and listed
  in the response (`ignored_keys`; `ignored_config_keys` on create).
- **Error responses carry CORS headers.** `CORSMiddleware` was the innermost
  middleware, so the 404 for an unknown session, the answer to an OPTIONS
  preflight on a session route, and every unhandled 500 had no CORS headers;
  browsers reported a CORS failure instead of the error. It is now outermost,
  and unhandled 500s also carry CORS headers and the request's `X-Trace-ID`.
- **A WebSocket client gets its state snapshot before any event.** An event
  broadcast while a new connection's snapshot was being built reached the
  client first; such events now follow the snapshot, in order.
- **Collecting CPU metrics no longer blocks the event loop.**
  `psutil.cpu_percent(interval=0.1)`, called twice per collection, stalled
  each worker for about 200 ms every 10 s; it is now non-blocking.
- **`/metrics/{name}?minutes=N` returns N minutes of history**, not N seconds.
- **`LOG_LEVEL` is accepted in any case.** `LOG_LEVEL=info` made `import
  kato` raise, so KATO could not start.
- **The Redis password no longer appears in logs or in `/status`.** The Redis
  URL, password included, was logged at INFO and returned by the
  unauthenticated `GET /status`; it is now shown as `redis://user:***@host`.
- A one-symbol prediction no longer lists a pattern twice when its
  `patterns_data` row is duplicated.
- **The distributed STM event log is bounded, per node, and complete.** Every
  observation was appended to `stm:events:<id>` and `stm:global` with no
  length limit, so both grew until Redis ran out of memory (under
  `allkeys-lru`, evicting real keys first). Each worker logged every node's
  events into the stream of the first node it had served, labelled with that
  node's id, and kept an unbounded in-memory copy of every observation. Only
  observations were logged, and before the session save, so an observation
  whose save failed was logged anyway. Now each node has its own stream,
  trimmed to about `KATO_DISTRIBUTED_STM_MAXLEN` (1000) entries, and
  `stm:global` to `KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN` (1000); learns,
  auto-learns and clears are logged as well as observations, each after its
  session save succeeds; clear-all deletes the node's stream; the in-memory
  copy is gone (`get_distributed_stm_state` replays the stream); and
  `GET /distributed-stm/stats` lists every stream the worker writes with its
  real length, without the hard-coded "expected improvements".
- **A failed read is never written back as empty data.** Pattern metadata is
  read, merged and written back as a full row, and the newest row wins every
  column. The read turned any ClickHouse error into "no row", so a failure
  wrote empty emotives and metadata, or NULL entropy and TF vectors, over good
  data -- history that cannot be recomputed. Now every write path reads
  strictly and fails before writing anything:
  - a learn whose metadata read fails answers `503` and writes nothing (no
    frequency increment, no row); retrying it is safe;
  - finalize-training reads every chunk before writing; one failed chunk used
    to wipe the emotives and metadata of up to 500 patterns. It also refuses
    (`500 DATA_CONSISTENCY_ERROR`, nothing written) when Redis holds no symbol
    statistics for the node's patterns, instead of storing
    `global_normalized_entropy = 0` for every pattern;
  - the purge's affinity estimate reads strictly; a failed read used to record
    "contributed nothing", leaving the pattern's affinity behind forever. The
    pattern stays retired and the purge can be re-run;
  - a Qdrant that cannot answer no longer reads as "no collection": a purge
    used to report its vectors deleted (and clear-all answered `200`) while
    the points stayed in Qdrant. The purge now leaves the pattern resumable,
    and clear-all answers `503` and can be repeated.
  Two related fixes need no fault to show: a pattern learned again after its
  Redis frequency was lost (a Redis loss before rehydration) keeps its stored
  emotives and metadata instead of having them replaced; and
  `KatoProcessor.update_pattern` keeps the pattern's metadata (it wrote `{}`),
  stores emotives in the same shape learning does, and accepts `None` for an
  unchanged frequency or emotives. Read-only paths (predictions) still degrade
  instead of failing. `StorageError` and `DataConsistencyError` now pass
  through the learn, observe and clear-all wrappers with their status codes.
- **A session save that fails is reported instead of answered with success.**
  Saving a session swallowed every Redis error, and the endpoints ignored the
  result: the client got `200` while Redis still held the old state, so after a
  learn the STM was never cleared and the next learn counted the same events
  again. Now:
  - when nothing durable happened (config update, clear-stm, observe without
    auto-learn), or the operation is safe to repeat (retire, purge), the
    response is `503 STORAGE_ERROR`, which clients retry;
  - `learn` writes a receipt before saving, so its `503` is safe to retry: the
    retry does not learn the pattern again and answers `"replayed": true`;
  - when a pattern was already learned and the client must not blindly re-send
    (observe that auto-learned, observe-sequence that learned), the response is
    `500 DATA_CONSISTENCY_ERROR` with the learned patterns in
    `context.persisted` and `context.safe_recovery`;
  - clear-stm and clear-all no longer report a failed save as `404`, and
    clear-all now clears the session's STM before the node's memory, so a
    failed save no longer leaves the memory wiped;
  - a Redis read error is a `503`, no longer a `404` that made clients
    recreate a session that still existed;
  - observe-sequence that fails part way after learning saves the session as
    far as it got and reports where to resume.
  `StorageError` and `DataConsistencyError` responses carry recovery
  suggestions saying whether to retry. A KATO error raised in the session
  middleware is answered with its structured response, no longer a bare 500.
- **Sessions in use are no longer deleted as expired.** A session's expiry is
  now read from its Redis key's TTL, which every access extends. KATO used to
  trust an `expires_at` stored in the session record, which only a save
  rewrote, so a session that was only being read (polling `/stm` or
  `/predictions`, the observe-sequence heartbeat) was deleted once its TTL had
  passed since its last write, and deleting it recursed until Python's
  recursion limit. `/exists` no longer deletes anything.
- **`POST /sessions/{id}/extend` sets a TTL that lasts.** The new TTL, counted
  from now, also becomes the session's sliding window; it used to be undone by
  the next access. TTLs on create and extend must be 1 to 86400 seconds (422
  otherwise): a negative TTL used to give a 500 on create, and 0 on extend
  deleted the session while answering 200.
- The create-session response reports the session's actual TTL; it said 3600
  whenever no TTL was given, whatever `SESSION_TTL` was.
- A save never brings back a session that expired or was deleted while the
  request ran.
- **A Redis that stops answering no longer holds requests forever.** No Redis
  client set a socket timeout, so while Redis was paused, partitioned or
  swapping, every request that touched it waited until Redis came back. Every
  client now fails a command after `REDIS_SOCKET_TIMEOUT` seconds (default 30)
  and a connection attempt after `REDIS_SOCKET_CONNECT_TIMEOUT` (default 10).
- **Every refused session-config value names its field.** Two validators
  held different parts of the rules; a value only the second checked (for
  example `fuzzy_token_threshold` above 1, or a MinHash band setting out of
  range) got a 400 that named no field. One rule set now serves create, update
  and validation; values accepted before are still accepted.
- **A pattern's stored `token_set` no longer depends on which process wrote
  it.** It was the pattern's distinct tokens in Python set order, which follows
  the process's hash seed, so the same pattern learned on two workers was
  stored in two orders. It is now sorted. Queries on the column ignore order,
  so no prediction changes; rows written before keep their order.
- **A session or processor manager shut down and used again restarts its
  cleanup loop.** Shutdown left the cancelled task in place, and the start check
  treated it as running.

### Added
- **The example Python client covers 9.0** (`examples/python-client.py` 5.0.0):
  - every error answer is raised as `KATOError`, a `requests.HTTPError`
    carrying KATO's `code`, `message` and `context`, so a caller can branch on
    `INVALID_CONFIGURATION` and read the key it names;
  - the session configuration goes with the session create request, so a
    configuration KATO refuses no longer leaves a session behind;
  - a request that cannot connect (KATO restarting) waits up to
    `reconnect_wait` seconds (default 60) for `/health` and is sent again on
    the same session; other connection errors are raised as before;
  - `get_predictions(unique_id=...)`, `retire_patterns`, `un_retire_patterns`,
    `purge_patterns`, and `rank_sort_algo` in the constructor.
- **A session sets its own `potential` weights.** `potential_weights` in a
  session's configuration is a list of eleven finite numbers, the weights of
  `potential`'s terms in the order `snr`, `fragmentation`,
  `inverse_fragmentation`, `last_event_matched`, `last_event_share`,
  `recency_07`, `recency_09`, `tversky`, `cosine_idf_present`,
  `evidence_to_end`, `log_frequency`. They replace the fitted weights for that
  session's predictions, and so also shape its `future_potentials`,
  `ends_here` and `predictive_information`. Unset, the fitted weights apply
  and every score is unchanged; any other value is a 400 naming the key.
- **`/health` warns about Redis memory.** Each worker samples Redis's
  `INFO memory` every 10 seconds. `/health` lists an issue (status
  `degraded`) when Redis is at 90% or more of `maxmemory`, and when its
  `maxmemory-policy` evicts keys, and KATO logs a warning when either starts.
  `/metrics` has a `redis_memory` section (`used_bytes`, `max_bytes`,
  `percent`, `policy`), and `/metrics-prom` exports
  `kato_redis_memory_used_bytes` and `kato_redis_memory_max_bytes`.
- **Predictions carry their pattern's metadata.** Each prediction has a
  `metadata` field: the pattern's accumulated metadata, each key a sorted list
  of unique strings, `{}` when it has none. It is the value `GET /pattern`
  returns, read in the same lookup as the emotives, for the returned
  predictions only. The docs had always said predictions include it.
- **Monitoring detail:**
  - per-operation request counts, errors and p50/p95/p99 latency
    (`performance.by_operation`);
  - per-store and per-client call counts and latency;
  - cache hits, misses, reloads and evictions (`caches`);
  - pool use and calls in flight per store (`/connection-pools`);
  - Prometheus histograms at `/metrics-prom`.
- **`POST /cache/invalidate` clears every worker's caches** (symbol tables and
  session searchers) within one flush interval.
- **New settings:**
  - `KATO_MONITOR_FLUSH_SECONDS` and `KATO_MONITOR_NAMESPACE`;
  - `KATO_MAX_PROCESSORS` (default 100) and
    `KATO_SESSION_SEARCHER_CACHE_SIZE` (default 1024), which were hard-coded.
- **An isolated live-test stack and fault-injection harness.**
  `docker-compose.test.yml` now defines compose project `kato-livetest`: its
  own ClickHouse, Redis, Qdrant and a 4-worker KATO built from the working tree
  or any git ref, on 127.0.0.1 ports 18000/18123/16379/16333 and its own
  network and volumes. `tests/livestack/stack.sh` drives it and refuses any
  configuration that names, binds or overlaps the deployment stack.
  `tests/tests/live/` holds tests that read the real stores after real API
  calls; `tests/tests/fixtures/faults.py` injects real store faults (a revoked
  ClickHouse privilege, Redis OOM or a write-denied key prefix, a paused or
  stopped store). `tests/livestack/red_green.sh` shows a live test fails on
  the unfixed build and passes on the fix. See docs/developers/testing.md.
- **`GET /sessions/{id}/predictions?unique_id=` returns an observation's
  stored predictions.** Each observe that predicts stores them under its
  `unique_id` for the session TTL; the documented parameter was ignored and
  the current predictions came back instead. Unknown or expired ids return
  404; a Redis failure returns 503.
- **An equivalence check for changes that should alter nothing.**
  `tests/livestack/equivalence.py` runs a fixed API scenario (about 350 steps
  over all workers) against two builds on the live-test stack and compares
  every response and the scenario's ClickHouse rows, Redis keys and Qdrant
  points; intended differences are listed per change with their reasons.

### Removed
- **Code nothing reached** (no API change):
  - the legacy stateful processor layer: `PatternProcessor.setSTM`/`learn()`/`processEvents()` and the instance STM, and the matching `KatoProcessor` and `MemoryManager` methods, several of which crashed if called. The two benchmarks that used it now drive `learn_from`/`predictPattern` and run again;
  - `kato/storage/metrics_cache.py` (a per-learn Redis write nothing read);
  - ten unused `RedisWriter` methods, eight unused aggregation queries, unused `Settings` exporters and session-middleware helpers;
  - three never-raised, unmapped exception classes;
  - the FAISS/Milvus/Weaviate imports (no such modules) and the Qdrant backup/restore placeholders.
- **Dead tests and scripts:** `tests/stress/` (it called routes that no longer exist), a disabled performance test, an unused fixture with a Docker mode that built a missing Dockerfile, and `scripts/setup_gpu_dev.sh`.
- **`config/qdrant_config.yaml` and `config/qdrant_config_simple.yaml`**: no
  compose file, deployment script, chart or image used them, so editing them
  changed nothing. Qdrant runs on its defaults and the environment. A unit
  test now fails for any file under `config/` that nothing uses.

### Changed
- **Duplicated internals merged** (no API or stored-data change; checked by the
  equivalence run): one chunk size for statements that name patterns
  (`PATTERN_NAMES_PER_STATEMENT`), one `PTRN|` prefix helper, one
  retired-prediction filter, one `process_vectors`, one list of session config
  keys (`CONFIG_KEYS`), one entropy and one term-frequency helper, and shared
  observe/observe-sequence request plumbing. The MongoDB-shaped
  `patterns_kb`/`symbols_kb`/`predictions_kb`/`metadata` shims are gone; their
  callers use the ClickHouse and Redis writers they wrapped.
- **One development setup** (no API change):
  - KATO runs only in Docker, and tests run from a Python 3.10 venv against
    the isolated live-test stack. CLAUDE.md states the rule;
    `PROJECT-HYGIENE.md` and `.claude-code-rules.md` are folded into it and
    removed. The Makefile, `run_tests.sh` and the docs follow it, and the docs
    no longer describe the removed `test-harness.sh`.
  - `setup.py` is removed; `pyproject.toml` alone defines the package
    (Python >=3.10, the `kato` package only).
  - ruff targets Python 3.10 and also lints `scripts/` and `examples/`.
    pre-commit runs CI's ruff and bandit, and bandit no longer skips assert
    checks.
  - `tests/pytest.ini` is the only pytest configuration.
- **The image's dependencies match what KATO imports**: `pyyaml` (for YAML
  config files) is declared rather than arriving through uvicorn, and
  `python-multipart` and `pygments` are no longer installed.
- **`run_tests.sh` touches no containers by default.** It used to start and
  stop the root compose stack and run `FLUSHALL` on the container named
  `kato-redis`, which on a host running the deployment stack is the
  deployment's Redis. It now runs pytest against the configured target, never
  flushes anything, and passes every argument to pytest (it used to run only
  the last test path it was given). `--stack up|reuse` runs against the
  isolated live-test stack. `--no-start`/`--no-stop` are accepted and are the
  default.
- **`start.sh` refuses `start`, `stop`, `restart`, `clean`, `clean-data` and
  `clean-all` while the deployment stack's containers or volumes exist,** because
  the root `docker-compose.yml` resolves to the same container and volume names.
  `clean-all` removes only volumes labelled as belonging to the root project.
- **ClickHouse is pinned** to 26.11.13.2 by digest in `docker-compose.yml` and
  `deployment/docker-compose.yml`, the build `:latest` resolved to when the
  deployment was last started. The next `kato-manager.sh update` recreates the
  ClickHouse container once (same image, same volumes). CI now tests the same
  ClickHouse and Qdrant (v1.17.1) versions the compose files run.
- Test helpers read one set of variables for the server and stores
  (`KATO_BASE_URL`, `KATO_TEST_REDIS_URL`, `KATO_TEST_CLICKHOUSE_URL`,
  `QDRANT_URL`; see `tests/tests/fixtures/endpoints.py`), and the fixtures
  compute kb_ids with KATO's own function instead of a copy that had drifted.
  The worker-topology tests skip instead of cloning the deployment's KATO
  container unless `KATO_TOPOLOGY_ALLOW_DEPLOYMENT=1`.

### Documentation
- **The Python client guide matches 9.0.** `docs/users/python-client.md`
  reads KATO's error body (`code`, `message`, `context`), treats only
  `SESSION_NOT_FOUND` as an expired session (any 404 on a session path did),
  sends the session TTL as `ttl_seconds` (it sent `ttl`, which KATO ignored),
  and points to `examples/python-client.py` as the complete client.
- **The developer docs show KATO's real code.** `architecture.md`, `data-flow.md`,
  `debugging.md`, `design-patterns.md`, `database-management.md` and
  `performance-profiling.md` showed classes, methods, Redis keys and profiler
  output that KATO does not have: an STM deque on the processor, `store_pattern`,
  `increment_observation_count`, `_get_candidates`, `_rank_patterns`,
  `_hash_pattern`, `observation_count`, Redis keys `pattern:{kb_id}:{name}:*`,
  and made-up timing tables. They now follow the code: the stateless request
  path, `learnPattern`'s claim-then-write order, the prediction pipeline and
  its ranking, the real ClickHouse tables and Redis keys, and profiling examples
  that call real functions (including the thread pool cProfile cannot see
  into). `database-management.md` labels its destructive commands and no longer
  calls `FLUSHDB` a cache clear. `docs/reference/database-schema.md` lists
  `{kb_id}:retired_patterns` and `{kb_id}:pattern_affinity_ledger:{name}`, and
  `docs/users/api-reference.md` shows the `GET /health` response KATO sends.
- **`GET /pattern/{pattern_id}` and the error responses are documented as KATO
  sends them.** The pattern is in `pattern.pattern`, beside a `status`; its
  events are `pattern_data`, its emotives a list (one object per observation
  that carried emotives, the newest `persistence` kept), and `node_id` is the
  node's `kb_id`. The pages showed a flat object with `data`, emotives as
  per-emotive arrays and `session_id` or `kb_id` fields. Errors are documented
  as the five body shapes KATO uses: the KATO error envelope (`type`, `code`,
  `message`, `recoverable`, `context`), the `SESSION_NOT_FOUND` body, FastAPI's
  422 body, and the two `detail` forms. The pages claimed one shared format and
  a 503 meaning "Processor not initialized". The purge page's "What purge cannot
  recover" no longer refers to "this version".
- **The symbol endpoints are documented.** `GET /symbols/stats`,
  `GET /symbols/affinity` and `GET /symbols/{symbol}/affinity` are in the Utility
  Operations API reference: what `frequency`, `pattern_member_frequency` and
  affinity count, how learn, retire, purge and clear-all change them, and their
  `503 STORAGE_ERROR`. The page also says how the pattern and symbol endpoints
  choose a node: `node_id`, else the `X-Node-ID` header, else `default_node`.
- **The first-session tutorial matches KATO.** Every step was run against a
  live KATO. The health, session and observe responses it shows are KATO's,
  step 7's averaged `energy` is 0.25 (it said 0.43), the predictions name the
  pattern the tutorial learns, and the two "Common Patterns" examples run as
  written. The developer docs show KATO's learning code (`data-flow.md`,
  `code-organization.md`, and a `memory_profiler` example that runs) instead of
  an invented `Pattern(..., emotive_profile=...)` signature.
- **The docs match the code on learning, rolling mode, emotives, metadata and
  configuration.** The README fixes a wrong pattern by retiring it and teaching
  the right one, not with a SQL `UPDATE` (which left the pattern's name, filter
  columns and symbol statistics describing the old events). `STM_MODE=ROLLING`
  is described as keeping the last `max_pattern_length - 1` events after an
  auto-learn, and a manual learn as always clearing the STM. A learn needs two
  symbols, not two events, and one symbol answers 200 with an empty
  `pattern_name`. Emotive windows are shown as KATO stores them, and emotive
  values are any number. The configuration pages drop the `length` filter,
  ClickHouse's native port, Redis Sentinel and cluster URLs, and a
  `recall_threshold` of 0.0, none of which KATO accepts; sessions take
  `ttl_seconds`. Developer and research pages show KATO's code instead of
  functions that do not exist. Purge's `nothing_to_purge` status is documented.

## [8.1.0] - 2026-12-07

### Added
- **The image is published for linux/arm64 as well as linux/amd64.** Each tag
  is one multi-platform tag, so `docker pull ghcr.io/sevakavakians/kato:<tag>`
  gives a native image on Apple Silicon Macs, ARM servers and Windows on ARM,
  which until now ran the amd64 image under emulation. Nothing changes on
  amd64. `build-and-push.sh` builds both platforms with Docker Buildx and
  builds every platform from one `python:3.10-slim` digest, recorded in the
  image's `org.opencontainers.image.base.digest` label. `--no-push` builds
  this machine's platform only. `build-and-push.sh --check` reports whether
  the machine can build every platform; `container-manager.sh` runs it before
  bumping the version. The build adds no provenance attestations, so each
  tag lists just its two platform images.
- `scripts/add_arm64_to_release.sh` adds an arm64 image to a release that was
  published for amd64 only, keeping the release's amd64 image and digest.

## [8.0.4] - 2026-12-05

### Fixed
- **A prediction no longer holds up the rest of its worker.** A prediction ran
  on the event loop: its ClickHouse and Redis reads, and the matching, scoring
  and ranking that take seconds of CPU on a large node. While it ran, every
  other request on that uvicorn worker waited, health checks included. Now
  only the check that recent learns are visible runs on the event loop;
  everything else runs on a thread, for multi-symbol and single-symbol
  predictions alike. On a single-worker server with 1,250 patterns:
  - one prediction at a time: `/health` answered with a 90th percentile of
    29-32 ms (max 85-90 ms) during predictions, against 237-243 ms (max
    243-477 ms) before;
  - 8 concurrent predictions: `/health` peaked at 149-375 ms, against
    997-1,676 ms before.

  Prediction times are unchanged. A request that is cancelled while its
  prediction runs waits for the prediction's thread to finish before it
  returns, so the session's next request cannot reach a searcher still in use.

### Changed
- **The ClickHouse client no longer uses a ClickHouse session**, so one client
  accepts concurrent queries from several threads. With a session it refused
  a second query while one was in flight ("Attempt to execute concurrent
  queries within the same session"), which is why every ClickHouse read had
  to stay on the event loop. KATO keeps no session state (no `SET`, no
  temporary tables; settings are passed per query), so nothing relied on it.

## [8.0.3] - 2026-12-04

### Removed
- **The vector search result cache, and `KATO_CACHE_ENABLED`.** The cache
  never stored a result: it checked whether it already held entries before
  adding any, so every search has always gone to Qdrant, and searches behave
  exactly as before. Had it worked, it would have returned stale neighbours:
  each uvicorn worker held its own, so a `clear-all`, purge or learn through
  one worker would not reach the others, and adding a vector did not even
  invalidate the handling worker's entries. `KATO_CACHE_ENABLED` was never
  effective and is no longer read. A vector config file's `cache` section is
  still accepted and ignored.

## [8.0.2] - 2026-12-04

### Fixed
- **`clear-all` and purge now remove vectors from Qdrant.** `clear-all`
  dropped a node's patterns from ClickHouse and Redis but left every vector
  in its Qdrant collection, so nearest-neighbour search on later
  observations kept returning pre-clear `VCTR|` symbols, and they ended up
  in newly learned patterns. It now deletes every point in the collection,
  and fails rather than reporting success if it cannot. The collection is
  kept, with its dimension, because every worker caches that it exists.
  Purge never touched Qdrant. It now deletes the vectors that no remaining
  pattern references, before marking the patterns purged. A failed delete
  leaves the pattern resumable and is reported in `failed`.
- **Observed vectors reach Qdrant whichever worker handles the learn.** A
  vector waited for its learn in a list on the node's processor, which every
  session shared and each uvicorn worker held separately. If the learn
  landed on a different worker than the observe, the vector was not indexed.
  It reached Qdrant later, with some other learn on that worker, possibly in
  another session, or never. With 4 workers, 2 of 20 observed vectors were
  missing after their learn. Observed vectors now wait in Redis
  (`{kb_id}:vector_staging:{VCTR|hash}`, kept for the session's TTL and
  renewed on each observe), and a learn indexes exactly the vectors its own
  STM names. A vector that is never learned expires instead of accumulating
  in worker memory.

## [8.0.1] - 2026-12-04

### Fixed
- **A matching batch that raises now fails the prediction request.** The
  thread and process pools that match candidates in batches logged a batch's
  error and returned the other batches' matches, so the request succeeded with
  that batch's patterns silently missing from the predictions. The error now
  propagates, and the request fails with a 500; batches not yet started are
  cancelled.

## [8.0.0] - 2026-12-04

### Upgrade notes
- **Token-matching predictions can be fewer.** `similarity` now comes from
  the same alignment as `matches`, and `recall_threshold` is applied to it, so
  patterns that passed only on RapidFuzz's longer LCS score are no longer
  returned. Fast and exact matching now return the same predictions. See
  Fixed below. Character-level matching is unchanged.
- **Remove `use_indexing` from the `performance` section of any config file.**
  The setting is gone, and config files are validated strictly, so a file that
  still names it fails at startup with `performance.use_indexing: Extra inputs
  are not permitted`. A `KATO_USE_INDEXING` / `USE_INDEXING` environment
  variable is ignored; delete it from `.env` files and manifests too.

### Fixed
- **Token-matching `similarity` agrees with `matches`, and fast and exact
  matching return the same predictions.** With fast matching on (the
  default), `similarity` and the `recall_threshold` check used RapidFuzz's
  longest-common-subsequence score, while `matches`, `present`, `missing`,
  `extras`, `fragmentation` and everything built on them (`evidence`, `snr`,
  `potential`, …) came from difflib's matching blocks, which can match fewer
  symbols. A prediction could report `similarity` 0.2 with one match out of
  sixteen and an `snr` of -0.2, and a pattern could pass the threshold on
  symbols its own `matches` did not hold. `similarity` is now the ratio of
  those blocks (`2 * len(matches) / (len(pattern) + len(STM))`), the threshold
  is applied to it, and the LCS score is only a prefilter, which never drops a
  pattern difflib would keep. **Fewer patterns can be returned:** those whose
  LCS score reached `recall_threshold` but whose matched symbols do not. Their
  absence also changes the ensemble figures (`bayesian_posterior`,
  `future_potentials`, `predictive_information`, `itfdf_similarity`) of the
  rest. Output now equals that of `KATO_USE_FAST_MATCHING=false`. Pattern
  names are unchanged; predictions already stored by observation `unique_id`
  keep their old values. Character matching is unchanged.
- **A pattern exactly on a `recall_threshold` such as 1/3 or 2/3 is no longer
  dropped by fast matching.** The fast path re-checked `score / 100`, which
  can sit one unit in the last place below the threshold that the exact ratio
  meets.
- **The process-pool matcher returns what the thread pool returns.** With
  `PROCESS_POOL_CANDIDATE_THRESHOLD` set and exceeded (it is `0`, off, by
  default), the worker dropped the affinity weights, so `weighted_similarity`
  (and the weighted metrics built on it) came back `null` while the thread pool
  set them. It also scored with RapidFuzz whenever it was installed, ignoring
  `KATO_USE_FAST_MATCHING=false`. Both pools now run the same matcher.

### Removed
- **The searcher's learn-time indexes.** Every learn added the pattern to an
  `IndexManager` and a `FastSequenceMatcher` (n-gram index, rolling hashes)
  that nothing read: candidates come from the ClickHouse filter pipeline.
  Neither was emptied between requests, so both grew with every pattern a
  node learned, for as long as its processor lived. Each `InformationExtractor`
  also built an unused `FastSequenceMatcher`. `kato/searches/index_manager.py`
  and `kato/searches/fast_matcher.py` are deleted.
- **`KATO_USE_INDEXING` / `USE_INDEXING`.** It only switched on that
  `IndexManager`. See Upgrade notes.
- **`PatternSearcher.causalBelief`, the synchronous matcher.** Nothing in KATO
  called it; every prediction goes through `causalBeliefAsync`. Callers of the
  searcher should `await searcher.causalBeliefAsync(state)`.
- **The "MongoDB mode" branch of `causalBeliefAsync`, and with it
  `target_class_candidates`.** Without that argument the branch never ran:
  candidates always come from the filter pipeline. With it, the branch raised
  `RuntimeError` from `getPatternsAsync()` when the searcher's pattern cache
  was empty, and otherwise matched only the named patterns. A non-empty
  `target_class_candidates` is now always rejected with a `RuntimeError` that
  names the parameter. KATO itself always passes an empty list, so predictions
  through the API are unaffected; only code that calls the searcher directly
  with that argument changes.
- **`benchmarks/baseline.py`, `benchmarks/compare_matchers.py` and
  `scripts/benchmark_hybrid_architecture.py`.** They could not run: each
  imported `pymongo` and loaded patterns into MongoDB, which KATO no longer
  uses, and built a `PatternSearcher` without the ClickHouse client it requires.
  `benchmarks/test_service_scaling.py` and `benchmarks/bottleneck_runner.py`
  measure the prediction path.

### Tests
- A golden-output test pins the searcher's predictions for every matcher
  (thread pool, process pool, difflib), matching mode, `recall_threshold`,
  STM shape and affinity setting, in process and without services. Each
  prediction is compared field for field. The thread and process-pool matchers
  are also checked against each other.

## [7.2.2] - 2026-12-04

### Fixed
- **Evicting a processor no longer deletes a node's data.** When a worker's
  processor cache (100 entries) evicted a node whose name starts with `test_`,
  the server deleted its Qdrant collection, its ClickHouse partitions and all
  its Redis keys. The cache is per worker but the data is shared, so a node
  still in use through another worker could be wiped mid-request: under
  parallel test runs this happened thousands of times in minutes, and a real
  node named `test_*` lost its data the same way. Eviction now only frees
  memory. Test data is removed by the test suite's own cleanup.
- **`POST /sessions/{id}/learn` and `GET /sessions/{id}/predictions` answer
  404, not 500, for a session deleted or expired mid-request.** Every other
  session endpoint already did.

### Tests
- The suite's start-up cleanup also deletes stale test Qdrant collections, and
  the Redis keys and vectors of test nodes that hold no learned patterns, once
  those have been idle for the quiet window (`KATO_TEST_PURGE_QUIET_MINUTES`,
  default 15) across runs. A node is dropped only when all of its ClickHouse
  partitions are quiet; previously each table was judged on its own.
- The purge API tests re-run a purge that reports its deletes are still being
  applied, as the API instructs, and no longer depend on a synchronous
  ClickHouse mutation in their setup.

## [7.2.1] - 2026-12-01

### Fixed
- **A purge no longer fails other requests with a 500.** Purging a pattern
  that has no affinity ledger (one learned without emotives, or before the
  ledger existed) read its emotives through the node's shared ClickHouse client
  from the purge's worker thread. While that read was in flight, any request
  that used the same client in that worker process failed with "Attempt to
  execute concurrent queries within the same session": setting up the processor
  for a new node, observing, predicting or learning. On the purge side the
  failed read came back empty, so a legacy pattern's affinity contribution was
  silently not reversed. The read now goes through the purge's own client.

### Tests
- `test_metrics_collection_after_requests` no longer depends on which worker
  answers or on the `/metrics` cache. It sends every request over one
  keep-alive connection and checks that `worker_pid` is the same each time.
  It then polls until the `/metrics` snapshot is newer than its last request.
  The old version compared two readings that could come from different workers
  and re-read the snapshot inside its cache window, so it failed against any
  multi-worker server.

## [7.2.0] - 2026-11-30

### Upgrade notes
- **`observe-sequence` with `learn_at_end` on a retired pattern answers `409
  RETIRED_PATTERN`, not `200 completed`.** The session is saved with the
  sequence in the STM, as after a refused `POST /learn`: un-retire and `POST
  /learn`, or `clear-stm`. A client that checked `final_learned_pattern` for
  `null` should handle the 409 instead.
- **`GET /pattern/{id}` answers `404` for an ID the node has no pattern for**,
  not `200` with `{"status": "error"}`.
- **Auto-learn on a retired pattern no longer answers `500`.** The observation
  succeeds; read `auto_learn_refused_pattern` to see that nothing was learned.

### Added
- **A ranking benchmark for running instances, `benchmarks/ranking/`.** It
  learns generated data and seven public data sets through the REST API, asks
  held-out next-event queries at three recall thresholds, and records what each
  of the 20 `rank_sort_algo` values would have put on top, together with
  `future_potentials`, `ends_here`, `chance_posterior` and request times.
  `python -m benchmarks.ranking.report` builds a docs page with charts and a
  self-contained interactive page from the result files, which are kept
  compressed. Standard library only; it writes to nodes named `rankbench_...`
  and clears them. No change to the service.
- **Which `rank_sort_algo` to use, measured:
  `docs/reference/ranking-benchmark.md`.** The benchmark's guide suite on a
  running instance: 5,112 held-out queries on eight kinds of data, four of
  them kinds that `potential` was not fitted on. The page says which key to use
  for which way of reading a response, what a higher `recall_threshold` costs,
  how far `future_potentials`, `ends_here` and `chance_posterior` can be
  trusted, and what a request costs. It is generated from the result files in
  `benchmarks/results/ranking/guide/`, and a unit test rebuilds it and compares
  it byte for byte.
- **Why `future_potentials` is weighted by `e^potential`, measured:
  `python -m benchmarks.ranking.weights`.** It rebuilds `future_potentials` and
  `ends_here` from every candidate of the guide suite's queries under 23 other
  weights (each ranking key, `2^good_odds`, `frequency`, every candidate
  equal). None names the next event as often as `e^potential` or states its
  probability as faithfully; the closest, `2^good_odds`, is 1.8 points behind.
  The table is under `future_potentials` in the Prediction Object Reference.
  No change to the service.

### Changed
- **Docs: `potential` is no longer called the most accurate ranking key
  without qualification.** It is the best key or level with the best in nearly
  every case measured; `predictive_information` is the better choice when
  `predictions[0]` is taken as it stands, and for the next event alone the top
  entry of `future_potentials` is right more often than any key's top
  prediction. No change to the service.

### Fixed
- **Learning a retired pattern is reported the same way on every path.**
  `observe-sequence` with `learn_at_end` answered `200 completed` with
  `final_learned_pattern: null` and kept the unlearned events in the STM, so the
  caller's next sequence was learned joined onto them; it now answers
  `409 RETIRED_PATTERN`, as `/learn` does. The final learn no longer hides any
  failure. `learn_after_each` names the refused observation in
  `context.observation_index`. On both, the session is saved as far as the batch
  got, so un-retire followed by `POST /learn` finishes the job.
- **Auto-learn on a retired pattern no longer fails the observation.** It answered
  `500 INTERNAL_ERROR` and left the observation unapplied: a `CLEAR` stream failed
  on it every time, and a `ROLLING` stream that skipped it learned a window that
  never occurred. Now the observation is applied, the STM moves on as `stm_mode`
  says, nothing is learned, and the new field `auto_learn_refused_pattern`
  (`auto_learn_refused_patterns` on `observe-sequence`) names the pattern.
- **`GET /pattern/{id}` says whether a pattern is retired** (`"retired": true`
  or `false`), and answers `404` for an ID the node has no pattern for. It
  answered `200` with `{"status": "error"}`. The retirement documents said every
  read path filters a retired pattern; it is every prediction path, and reading
  by name is kept so a pattern can be inspected before a purge.
- **Requests answered with a 500 are counted in the request metrics.** The
  metrics middleware recorded an unhandled exception with
  `record_request(endpoint=..., error=...)`, which the collector does not
  accept; the `TypeError` was swallowed with a `Failed to record error metrics`
  warning, so every 500 was missing from `kato_requests_total`,
  `kato_request_duration_seconds` and `kato_requests_failed`. Errors with a
  typed handler (404, 409, 422 and the like) were already counted.

### Deprecated
- **Affinity-weighted matching: `affinity_emotive` and the metrics
  `weighted_similarity`, `weighted_evidence`, `weighted_confidence` and
  `weighted_snr`, including their use as `rank_sort_algo`.** Do not use them;
  they are scheduled for removal in the next major release. For an STM of two
  or more symbols only the observed symbols are weighted, so the values
  overstate the match, and the metrics have not been measured on any data set.
  No code changes in this entry: the fields are still returned. Stored symbol
  affinities and the `/symbols/affinity` endpoints are not affected.

## [7.1.0] - 2026-11-16

### Upgrade notes
- **`probability` in `future_potentials` no longer adds up to 1 on its own.** The
  entries and the new `ends_here` field add up to 1. A client that treats the
  entries as a complete distribution, or that acts on a threshold over
  `probability`, should read `ends_here` as well. Requests in which no candidate
  has ended return the same values as before, with `ends_here` at 0.0.
- **`predictive_information` changes** for requests in which some candidate has
  ended, because it is built on the same probabilities.

### Added
- **`ends_here`, beside `future_potentials` and `chance_posterior`.** The
  probability that no event follows the observation: the share of the
  candidates' weight (`e^potential`) held by patterns that end where the STM
  ends. `null` when there is no candidate.

### Changed
- **`future_potentials` shares the probability among every candidate.** It used
  to share it among the candidates that have a future. A pattern that ends
  where the STM ends is often the best match, and it proposes no next event;
  with it left out, a poor match could be given 1.0 for an event the fitting
  pattern never led to. A node that learned `a b c` and `a b d` and observed
  `a`, `b`, `c` returned `d` at 1.0. It now returns `d` at 0.0004 and
  `ends_here` at 0.9996. The denominator is the one the weights of `potential`
  were fitted under.
- **`predictive_information` uses the same shares.** Its values add up over the
  events proposed; the total is the Kullback-Leibler divergence from chance when
  no candidate has ended.
- **Measured on 58,600 held-out queries, each followed by an event:** `ends_here`
  averages 0.046 and is above 0.5 for 0.6% of them. The top entry of
  `future_potentials` is the same entry as before and right as often (0.648,
  mean of four kinds of data); its stated probability averages 0.593, where it
  was 0.616. As a ranking key `predictive_information` moves from 0.617 to
  0.616. `ends_here` has not been measured on sequences that end.

## [7.0.0] - 2026-11-16

### Upgrade notes
- **Recount the pattern-frequency total once per Redis:**
  `python scripts/recount_pattern_frequencies.py --all` (`--dry-run` first to see
  what would change). `total_pattern_frequencies` now counts every learn, and a
  node written before this change holds the number of patterns instead. Until it
  is recounted, `bayesian_prior`, `good_odds` and `confluence` come out too high
  on that node. Where a request's candidates were learned more often than the
  counter says the whole node was, KATO takes the priors against the candidates'
  own total and logs a warning that names the script. A purge of a pattern
  learned more often than the counter holds is refused, with the same pointer.
- **The predictions response changed shape.** `future_potentials` entries are now
  `{next_event, probability, supporting_patterns}`, and a `chance_posterior` field
  sits beside them. Clients that read `future`, `aggregate_potential` or
  `total_weighted_frequency` need updating.
- **Metric values changed scale.** `potential` is no longer a number between 0 and
  about 4, and `bayesian_likelihood`, `predictive_information` and `confluence` are
  in bits. Any threshold an application applies to these fields has to be set
  again. To decide whether to act on a prediction, use `probability` in
  `future_potentials` and `chance_posterior`.
- **Sessions that set `affinity_emotive`** and rely on the default ranking: the
  affinity-weighted metrics no longer enter `potential`. Set `rank_sort_algo` to
  `weighted_similarity` (or another weighted metric) to rank by affinity.

### Added
- **`good_odds`, a new field of every prediction.** The base-2 logarithm of the
  posterior odds of the pattern against chance, named for I. J. Good:
  `log2(frequency / F) + Σ log2((1 - e) / q(s))` over the matched symbols
  `- log2(1 / e) × (missing + extras)`. `F` is the node's total of pattern
  frequencies, `q(s)` a symbol's share of all learned symbol occurrences, and
  `e` = 0.05 the only constant. Above 0 the pattern explains the observation
  better than chance. `log2(bayesian_prior) + bayesian_likelihood == good_odds`
  holds exactly, which is Good's identity: prior log-odds plus weight of evidence
  equal posterior log-odds.
- **`chance_posterior`, beside `predictions` and `future_potentials`.** The
  probability that no learned pattern explains the observation better than
  chance: `1 / (1 + Σ 2^good_odds)` over every candidate. It is 1.0 when nothing
  matched and `null` when no prediction was computed. It is the graded form of
  the empty ensemble's "I don't know".
- **Every numeric metric of a prediction is a `rank_sort_algo` value.** `good_odds`,
  `entropy`, `event_cohesion` and `onset_alignment` join the list. Equal values
  are ordered by pattern name, and a prediction whose value for the key is `null`
  ranks below every prediction that has one.
- **`scripts/recount_pattern_frequencies.py`** sets a node's
  `total_pattern_frequencies` to the sum of its patterns' frequencies. It holds
  no lock: the count is written only if the node's statistics did not change
  while it was taken, and a node that changes is counted again and then reported
  as busy.
- **`kato/informatics/prediction_metrics.py`** holds the scores that read the
  node's counts, as pure functions with a stated order for every sum.

### Changed
- **`potential` is a weighted sum of eleven terms.** The terms: the cosine between
  the STM and `present` with rare symbols counting more, whether the newest STM
  event is matched and how much of it, two recency counts of the matched symbols,
  matches over the symbols of `past` and `present`, a Tversky index over missing
  and extra symbols, `snr`, `fragmentation` and its inverse, and the logarithm of
  the frequency. The weights are constants in the code (`POTENTIAL_WEIGHTS`),
  fitted once on held-out sequences from generated libraries, system logs, click
  streams and text; nothing is fitted at prediction time and no seed is involved.
  It reads nothing from the other candidates and does not fall as a pattern's
  unobserved future grows. On 117,200 test queries the top prediction that has a
  future names the right next event 63.1% of the time (mean of the four kinds of
  data), against 43.1% for the previous formula.
  - `onset_alignment` is no longer added for a single-event STM. Position enters
    through the `evidence_to_end` term: the less of a pattern lies before the
    match, the higher it scores.
  - The affinity-weighted metrics no longer replace `evidence`, `confidence` and
    `snr` inside `potential` when `affinity_emotive` is set.
- **`bayesian_prior` is the pattern's share of the node:** `frequency / F`. It was
  the share among the candidates kept for the request, so it depended on the
  observation, and a lone candidate had a prior of 1.0.
- **`bayesian_likelihood` is the weight of evidence, in bits:** the logarithm of how
  much more probable the observation is under the pattern than under chance. It
  was a copy of `similarity`, which falls as a pattern's unobserved part grows.
- **`bayesian_posterior` is weighed against chance:** `2^good_odds / (1 + Σ 2^good_odds)`
  over every candidate above the recall threshold. A lone weak match is no longer
  given 1.0. The posteriors of every candidate and `chance_posterior` add up to 1;
  the returned predictions alone add up to less when `max_predictions` cuts the
  list.
- **`future_potentials` is the probability of each next event.** Each candidate that
  has a `future` votes for the first event of it with weight `e^potential`. Entries
  are `{next_event, probability, supporting_patterns}`, most probable first, equal
  probabilities going to the event that sorts first. It was a share of
  `frequency × similarity` grouped by the whole remaining future, so two patterns
  that agreed on the next event and differed later split their support.
- **`predictive_information` is in bits:** the prediction's part of the
  Kullback-Leibler divergence of the next-event distribution from chance,
  `share × log2(P(E | STM) / q(E))`. It is 0.0 for a prediction with no future and
  can be negative.
- **`confluence` is in bits:** `log2(frequency / F) + Σ log2(1 / q(s))` over the
  pattern's symbols, the logarithm of how much more often the pattern was learned
  than chance would produce it. It was a product whose second factor is 1 to many
  decimals for any pattern past two or three symbols.
- **`itfdf_similarity` and `tfidf_score` no longer depend on which candidates were
  kept.** `itfdf_similarity` counts every STM symbol, holds the cosine to [0, 1]
  so that an STM equal to `present` scores exactly 1.0, and takes the frequency
  share over every candidate. `tfidf_score` reads each symbol's stored pattern
  count.
- **Every candidate is scored before the list is cut.** The provisional cut to
  `3 × max_predictions` is gone, and the frequency of every candidate is read
  (in batches of 5,000) before scoring. A returned value no longer depends on
  `max_predictions`, on the order storage returns the candidates in, or on the
  ranking key, and `rank_sort_algo` ranks every candidate instead of the survivors
  of a cut made on a provisional `potential`. Cost, measured on a node of 20,000
  patterns with about 10,400 candidates per request at a recall threshold of 0.1:
  11.5% more time in the prediction path, plus the frequency reads.
- **Sums over the candidates run in pattern-name order.** `bayesian_posterior`,
  `chance_posterior`, `future_potentials` and `predictive_information` give the
  same bits whatever order the candidates arrive in.

### Removed
- **`pattern_probability` and `weighted_strength`** no longer appear in a
  prediction. They were undocumented by-products of the ensemble pass.
- **`kato/informatics/predictive_information.py`**, and `confluence()` in
  `kato/informatics/metrics.py`. Their replacements are in
  `kato/informatics/prediction_metrics.py`.

### Fixed
- **`total_pattern_frequencies` counts every learn.** The counter went up only when
  a pattern was new, so it held the number of patterns, and every prior and
  `confluence` computed from it was too high on a node that had learned any
  pattern twice. A learn now adds 1 whether or not the pattern is new, a purge
  subtracts the purged pattern's frequency, and setting or deleting a pattern's
  frequency through the pattern-edit paths moves the counter by the difference in
  one atomic step. See the upgrade notes for the one-time recount.
- **`deployment/kato-manager.sh` now loads a local `docker-compose.override.yml`.**
  The script passes `-f docker-compose.yml` explicitly, which stops Compose from
  loading the override file on its own. So `start`, `stop`, `restart`, `update`,
  `logs` and `status` ignored a version pinned there, and any other local
  settings in it, and `start` ran `kato:latest`. The script now adds the override
  when it exists. `pull` and `update` pull the image the compose files name, which
  is the pinned version when one is set, instead of always pulling `:latest`. The
  deployment docs no longer say that `pull` then `restart kato` moves KATO to a
  new image; `restart` keeps the old container, so they use `update` or
  `start kato`.

### Documentation
- **The Prediction Object reference has a table of every metric.** "Metrics at a
  Glance" gives, for each metric, what it answers, its formula, its unit and
  range, what it reads, what to use it for and what kind of data it suits.
  "Measured Accuracy" gives each metric's accuracy and precision as a ranking key
  on four kinds of data, and how well `future_potentials` and `chance_posterior`
  state their own certainty. The page also has the ensemble fields, the order in
  which scores are computed, and a worked example with every number derived.
- **The research notes on the potential function, the Bayesian framework and
  predictive information describe the formulas KATO computes,** with their
  derivations, their limits and the references they come from.
- **The configuration guide now shows how much of a pattern each
  `recall_threshold` requires.** A table under `recall_threshold` gives, for
  thresholds from 0.02 to 1.0, the share of a pattern that must be observed
  before the pattern clears the threshold, the STM length that takes for a
  100-symbol pattern, and the longest pattern a 10-symbol STM can return. The
  rule behind it is `L / P >= recall_threshold / (2 - recall_threshold)`. The
  Prediction Object reference now states the `similarity` formula and links to
  the table. `tests/tests/unit/test_recall_threshold_observed_share.py` pins
  every row to the scorer and the candidate bound.

## [6.4.3] - 2026-11-10

### Fixed
- **A manual learn now resets the session's emotives and metadata accumulators.**
  `POST /sessions/{id}/learn` replaced the session's STM and nothing else, so the
  emotives and metadata accumulated for one pattern carried into the next pattern
  learned in the same session; only `clear-stm` reset them. The legacy stateful
  `learn()` reset both, and the stateless rewrite dropped that. The same gap was
  in `observe-sequence` with `learn_after_each` and `learn_at_end`. All three now
  go through `SessionState.apply_learn_result`.
- **Auto-learning stores the session's emotives and metadata and resets them.**
  A pattern learned automatically when `max_pattern_length` was reached was stored
  with empty emotives and metadata, and the session's accumulators kept growing
  across auto-learned patterns, so the next manual learn picked up emotives and
  metadata from events an earlier pattern had already consumed. Auto-learning now
  stores the accumulators (including the triggering observation's) and resets
  them, as a manual learn does. Patterns auto-learned from sessions that send
  emotives or metadata now carry them; existing patterns are unchanged.
- **`clear_stm_between` now drops the emotives and metadata of the events it
  clears.** `observe-sequence` in isolation mode emptied the STM before each
  observation and left the session's accumulators alone, so the emotives and
  metadata of a cleared observation were stored with the next pattern learned in
  the session, which that observation is not part of. `learn_after_each` hid
  this, because each learn resets the accumulators. Clearing now goes through
  `SessionState.discard_stm`, which empties the STM and both accumulators
  together. In isolation mode the percept's emotives are therefore the current
  observation's alone, not an average that includes cleared observations.
  Existing patterns are unchanged.

### Removed
- **`keep_tail`.** `KatoProcessor.learn()` no longer takes `keep_tail`, and
  `PatternOperations.learn_pattern()` no longer takes it or restores a tail event,
  which also removes the unused `MemoryManager.set_stm_tail_context`. No caller
  used it; learning always consumes the whole STM. `KatoProcessor.learn()`
  therefore returns just the pattern name instead of `(pattern_name, new_stm)`.

## [6.4.2] - 2026-10-16

### Fixed
- **`GET /sessions/{id}/predictions` no longer returns another session's
  `future_potentials`.** The value was kept on the node's shared processor and
  read back after predicting. A request with an empty STM returns before
  predicting, so it served whatever the previous request in that worker had
  computed, including another session's learned futures. Each response's
  `future_potentials` is now returned with that request's own predictions, and
  an empty STM gets an empty list.
- **Tied `future_potentials` come out in the same order on every request.** Futures
  with equal `aggregate_potential` were listed in database arrival order, which
  is not stable. They are now ordered by a hash of the future.
- **The predictions reference shows the real `future_potentials` fields.** It
  listed `symbol`, `total_potential`, `prediction_count` and `patterns`, which
  the API does not return, and its examples read them. It also said the list is
  computed from all matching patterns; it is computed from the scored
  candidates, up to 3 × `max_predictions`.

## [6.4.1] - 2026-10-13

### Fixed
- **A session's `rank_sort_algo` now orders its predictions.** The setting was
  accepted and stored but never read: predictions were always ranked by the
  node's default, `potential` unless `RANK_SORT_ALGO` was set.
- **Predictions returned by observe now use the session's prediction settings.**
  The observe path passed no configuration, so the predictions it stored on
  the session (served by `/sessions/{id}/cognition-data`) used the node defaults
  for `recall_threshold`, `max_predictions`, `use_token_matching`,
  `rank_sort_algo`, the filter pipeline, fuzzy matching and `affinity_emotive`.
- **Concurrent sessions on one node no longer pick up each other's prediction
  settings.** `GET /sessions/{id}/predictions` applied a session's settings by
  swapping the searcher and `max_predictions` on the node's shared processor
  around an await, then restoring them. A concurrent request on the same node
  could run with the other session's settings. Interleaved restores could also
  leave the processor with one session's `max_predictions` for every later request
  on that node. The settings still live only in the session's stored
  configuration. The server now reads them into the prediction code as an
  argument and never writes them onto the processor.

### Changed
- **A session's pattern searcher is built once and reused.** The searcher
  carries the session's matching settings. It was rebuilt on every
  `GET /sessions/{id}/predictions`, and observe now needs one too. Each session's
  searcher is now cached and rebuilt only when that session's configuration
  changes. The pattern data a request loads is released when the request ends,
  so a cached searcher holds only its configuration.

## [6.4.0] - 2026-10-12

A single observed symbol now matches a pattern wherever the symbol occurs. Two
new metrics describe where and how the observation lands in the pattern.

### Fixed
- **A lone symbol no longer has to be the first sorted token of a pattern to
  match it** ([#15](https://github.com/sevakavakians/kato/issues/15)).
  Single-symbol candidate selection read only patterns whose `first_token` was
  the symbol. Events are sorted, so of `[["A","B","C"],["marker"]]` a lone `A`
  matched, but `B`, `C` and `marker` returned nothing. Lowering
  `recall_threshold` did not help, because the pattern was excluded before
  scoring. Selection now takes every pattern containing the symbol, filtering on
  `token_set` and its bloom index. **More predictions** are returned for
  single-symbol observations.

### Added
- **`event_cohesion`** prediction field: for each STM event, the largest share of
  its symbols found together in one pattern event, averaged over STM events. Flat
  matching scores `[["A","C"]]` as a complete match for `[["A"],["C"]]`; cohesion
  scores it 0.5.
- **`onset_alignment`** prediction field: the overlap of the first STM event with
  each pattern event, divided by `1 + event index`, maximised over events. It is
  1.0 when the first pattern event holds every observed symbol.
- Both are valid `rank_sort_algo` values.

### Changed
- **`potential` includes `onset_alignment` when the STM is a single event**, so
  for the first observation after a clear, patterns that start with the observed
  symbols rank above patterns that hold them later. **Values and rankings
  change** for single-event STMs. Multi-event STMs are unaffected. The term also
  enters the top-K pre-prune, so starting patterns are not dropped before the
  final ranking.

## [6.3.2] - 2026-10-06

Pattern-intrinsic metrics are now computed the same way before and after
`finalize-training`.

### Fixed
- **Pattern-intrinsic metrics no longer change when `finalize-training` runs.**
  `entropy`, `normalized_entropy` (formerly `hamiltonian`),
  `global_normalized_entropy` (formerly `grand_hamiltonian`) and `tfidf_score`
  describe the pattern. `finalize-training` precomputes them over the whole
  pattern, but until it runs — and again after every learn, which clears the
  stored values for the node — predictions computed them at request time over
  `present`, the matched events only. The same pattern therefore reported one value
  before finalization and another after (Shannon entropy 1.0 vs 1.92 in the
  regression test), and any ranking on these metrics shifted with it. The runtime
  path now uses the whole pattern, and `global_normalized_entropy` looks up corpus
  probabilities for every pattern symbol rather than reading 0 for symbols in
  `past` or `future`. Both paths now call the same functions in
  `kato/informatics/metrics.py`. **Values change** for predictions served from
  a node that has learned since its last `finalize-training`; finalized values do
  not change.

## [6.3.1] - 2026-10-05

Single-symbol predictions now return the same fields, computed the same way, as
every other prediction.

### Fixed
- **Single-symbol predictions now carry the same fields as every other prediction.**
  A state of one symbol takes a cheaper candidate selection — it reads patterns by
  `first_token` from ClickHouse instead of running the filter pipeline — but it also
  computed its own metrics and returned early, so a one-symbol STM produced a
  prediction missing fourteen fields that a two-symbol STM returns:
  `predictive_information`, `confluence`, `entropy`, `normalized_entropy`,
  `global_normalized_entropy`, `itfdf_similarity`, `tfidf_score`,
  `pattern_probability`, `bayesian_prior`, `bayesian_likelihood`,
  `bayesian_posterior`, `weighted_strength`, `type` and `sequence`. Client code
  reading any of them worked at one STM length and raised `KeyError` at another.

  Three fields it did return disagreed, which is worse than absence because nothing
  signals it. **`potential` — the ranking key — omitted its `itfdf_similarity`
  term**, so it was the provisional score used for pruning rather than the final
  one, and single-symbol rankings were not comparable with any other. `snr` used
  `m/(m+x)` where the shared code uses `(2m-x)/(2m+x)`; the two agree exactly when
  there are no extras, which is what a single-symbol smoke test produces, so the
  divergence never surfaced. `evidence` divided by a different length.

  The path now selects candidates and builds predictions through the same
  constructor as every other path, then shares one enrichment tail — metadata,
  metrics, ensemble predictive information, potential, ranking. Selection is the
  only thing that still differs, which is the only thing that should; the speed
  benefit is unchanged, because it came from skipping the filter pipeline rather
  than from skipping metrics.

- **`future_potentials` is populated for single-symbol states.** It was empty
  because the ensemble pass had not run.

- **Retirement filtering covers the single-symbol path from one place.** The
  barrier lives in the searcher, which this path skips, so the path applied it
  itself; it now runs once in the shared tail, after selection and before pruning,
  so a retired pattern cannot occupy a `max_predictions` slot on either path.

### Changed
- **Single-symbol predictions no longer include `pattern_data` or `length`.** No
  other prediction ever did — `pattern_data` is dropped to save bandwidth and
  `length` is not set at all — so the single-symbol path was the anomaly. Use
  `sequence`, which carries exactly the content `pattern_data` did and is present
  on every path.

### Removed
- Last references to the GPU documentation deleted in 6.1.0: the developers README
  advertised it as "Phase 1-2 complete", `code-organization.md` still listed
  `kato/gpu/` in the source tree, and `benchmarks/README.md` linked two deleted
  guides and set targets against a `gpu_benchmarks.py` that does not exist. Qdrant's
  own GPU support is unaffected.

## [6.3.0] - 2026-10-01

Completes the pattern lifecycle: retired patterns can now be permanently erased,
with their contribution to the node's statistics unwound.

### Added
- **Pattern purging.** `POST /sessions/{id}/patterns/purge` permanently deletes
  retired patterns and unwinds their contribution to the node's statistics,
  completing the lifecycle that [6.2.0](#620---2026-10-01) began. Only a retired
  pattern can be purged, so erasure always passes through a reversible step first:
  retire, confirm the effect on predictions, then purge.

  Each pattern's rows are deleted from `patterns_data` and `patterns_metadata`, and
  its share of the node's symbol frequencies, pattern-member frequencies, symbol
  indices, per-symbol emotive affinity and global counters is subtracted — leaving
  the node as if the pattern had never been learned. Omit `pattern_ids` to purge
  every retired pattern; `max_patterns` (default 1000) bounds one call, and
  `remaining` reports the backlog so repeated calls can drive it to zero.

  **Resumable, and never corrupting.** A tombstone advances
  `retired → prepared → redis_cleaned → purged`, and each transition is durable
  before the work it authorises begins. The snapshot of what a pattern owes is
  written before anything is subtracted, and the counters are subtracted in the
  same atomic Lua script that records them as subtracted — so an interrupted purge
  can be retried without subtracting twice, and a pattern is marked `purged` only
  after both stores confirm it absent. Errors are isolated per pattern: one bad or
  contended ID is reported in `failed` with a reason, and the rest of the batch
  completes.

  Redis is reversed before ClickHouse is deleted. The Redis step is guarded and
  abortable — it verifies the node still matches the snapshot and writes nothing if
  it does not — while the ClickHouse delete is irreversible, so a rejected purge
  costs nothing.

  The tombstone survives the purge. Without it purge would undo itself, since the
  next observation of the same sequence re-learns the same hash; learning that
  sequence therefore still returns 409 until the pattern is un-retired.

  See [pattern retirement and purging](docs/users/pattern-retirement.md).

- Emotive contributions to per-symbol affinity are now journalled per pattern, so
  a purge can reverse exactly what a learn added. Affinity accumulates *averaged*
  emotives and the average shifts with the rolling persistence window on every
  learn, so the figure cannot be recovered after the fact. Patterns learned before
  this version have no journal and are reversed from a clamped estimate instead;
  the estimate is exact for a pattern learned once whose emotives are still inside
  the window. Affinity values themselves are unchanged — the journal is purely
  additive.

### Changed
- Purging invalidates the node's precomputed entropy metrics. `normalized_entropy`
  uses the node's unique-symbol count and `global_normalized_entropy` its symbol
  probabilities, so a purge makes both wrong for every remaining pattern, including
  ones that shared no symbol with what was purged. Predictions stay correct by
  falling back to computing them per request; re-run `finalize-training` to restore
  the precomputation.

### Fixed
- `OptimizedConnectionManager.build_clickhouse_client()` creates a dedicated
  ClickHouse client. clickhouse-connect clients are session-bound and reject
  concurrent use, so any work that queries ClickHouse from a worker thread while
  the event loop keeps serving requests could raise *"Attempt to execute concurrent
  queries within the same session"* — surfacing as a 500 on an unrelated request.
  The purge driver holds its own client for the duration.

- `GET /patterns/count` no longer queries the shared ClickHouse client off the
  event loop, which could raise that same error and fail an unrelated concurrent
  request. It was offloaded to a thread because `flush_async_insert_queue()` used
  to sleep 0.5s without the FLUSH privilege; it no longer sleeps, so the reason had
  lapsed while the hazard remained.

## [6.2.0] - 2026-10-01

Pattern retirement, plus a config-endpoint inconsistency and a round of
documentation corrections.

### Added
- **Pattern retirement.** `POST /sessions/{id}/patterns/retire` hides a learned
  pattern from every read path without deleting it, and
  `POST /sessions/{id}/patterns/un-retire` puts it back. Batches of 1-1000 pattern
  IDs, with or without the `PTRN|` prefix; the response separates what changed
  from what was already in that state, so re-sending a batch is unambiguous.

  Tombstones are node-scoped, like the learned patterns they hide: every session
  sharing the `node_id` stops seeing the pattern, a session on another node is
  unaffected, and the tombstone outlives the session that set it. Filtering covers
  `/predictions`, observe-time predictions, `/cognition-data` (including a
  snapshot taken before the retirement) and the single-symbol fast path, where it
  runs before `max_predictions` truncation so a retired pattern cannot consume a
  slot and leave the caller short.

  Learning a sequence whose pattern is retired returns **409 Conflict** with code
  `RETIRED_PATTERN` rather than silently resurrecting it — pattern identity is the
  SHA1 of the data, so the same sequence always yields the same hash. Un-retire
  first if it should exist again.

  On a node with no tombstones each read path costs one Redis `EXISTS` against a
  missing key. Prediction output is unchanged when nothing is retired.

  Retirement does not reclaim storage; the row, its metadata and its symbol
  statistics remain. Physical deletion is a separate operation and is not yet
  available. See [pattern retirement](docs/users/pattern-retirement.md).

### Fixed
- **The two session-config endpoints now agree about `use_token_matching` and
  `sort_symbols`.** The pair is not independent — token-level matching compares
  sorted symbols, character-level compares the event as written — so supplying one
  derives the other. That derivation existed only on `POST /sessions/{id}/config`,
  which meant an identical request body configured a session differently depending
  on which endpoint received it: creating with `use_token_matching: false` left
  `sort_symbols` at `true`, a combination nobody selects deliberately. Extracted
  to `ConfigurationService.normalize_session_config()` and applied by both.

  The mismatch warning also now runs against the effective pair rather than only
  when both fields arrive together, so setting one against an opposing stored
  value no longer passes in silence. Logging only — a caller asking for a
  conflicting pair still gets what it asked for.

  Note this makes the endpoints agree about a value that currently has no effect
  on sorting: the observation path reads the processor's construction-time
  default, which is shared by every session on a node, so a per-session
  `sort_symbols` is inert. That is a separate tracked item, left alone because
  fixing it changes pattern hashes for anyone relying on the shared default.

### Documentation
- Corrected stale commands, container names and API shapes across 21 files,
  including `./start.sh` invocations with flags the script no longer parses and
  `PUT` on endpoints that only accept `POST`.


## [6.1.0] - 2026-09-30

Configurable vector retrieval, and a fix for predictions issued immediately
after a learn returning nothing.

### Added
- **Session-scoped vector event modes.** `vector_event_mode` chooses between
  `neighbors_plus_self` (the previous behaviour, still the default) and
  `self_only`, which skips the neighbour search and emits only the query
  vector's own ID. Both modes still queue the vector for learning.
- **`vector_search_limit`**, 1 to 100, sets the nearest-neighbour count for a
  vector observation. It defaults to 3, which is what the count was previously
  hard-coded to, so existing behaviour is unchanged. The retrieved IDs become
  symbols in the STM event and therefore feed the learned pattern's SHA1, so
  changing this changes the identity of patterns learned from vector input; a
  corpus learned at one limit is not comparable with one learned at another.
- **`return_vector_search_results`**, default false, adds a `vector_search`
  object to an individual observation's response carrying the query vector ID,
  requested limit, search status, metric, score direction and ranked matches.
  Diagnostics are request-local: they are never written to session state or
  into learned pattern events. `VectorIndexer.findNearestResults()` exposes the
  full results; `findNearestPoints()` remains the ID-only wrapper.
- **`KATO_DISTRIBUTED_STM_ENABLED=false`** skips initialising the optional
  distributed STM mirror, which is a cross-worker event log rather than session
  STM or learned pattern storage. The default remains enabled.

  See [vector event modes](docs/users/vector-modes.md).

### Changed
- **Metric cache invalidation rotates a generation token** instead of
  maintaining a `kato:metrics:_index` set and scanning it on every learned
  pattern. Invalidation scope is unchanged -- the previous implementation also
  invalidated every indexed key regardless of which pattern changed -- so this
  is the same behaviour at O(1) rather than O(keys). Rotated-away values are no
  longer deleted; they lapse on their existing TTL.

### Fixed
- **A prediction issued shortly after a learn could return nothing.**
  `patterns_data` is inserted with `wait_for_async_insert=0`, so the row waits
  in ClickHouse's server-side async buffer, and ClickHouse *increases* that
  delay under load toward `async_insert_busy_timeout_max_ms`. The window was
  therefore widest exactly when traffic was heaviest, and absent on an idle
  server. The read paths meant to prevent this and called `flush_if_pending()`,
  which drains only the client buffer -- permanently empty at `batch_size=1` --
  so it did nothing.

  Prediction paths now drain the server queue before reading, gated on the
  Redis stats version so the drain is skipped unless a learn has landed since
  the last one. A read-only workload pays nothing; a prediction following a
  learn costs about 6ms more. Prediction output is unchanged.

  `finalize-training` remains optional, as documented -- predicting straight
  after learning is supported usage and now behaves that way.

  One limit is not closed: between the insert being enqueued and the stats
  version being bumped a few lines later, a reader can still miss the row. That
  gap is microseconds rather than up to 200ms, and the next read corrects it.
- **Vector event symbols are now deterministically ordered.** They were
  assembled with `list(set(...))`, whose iteration order over strings varies
  with `PYTHONHASHSEED`, so an event -- and the pattern hash built from it --
  was not reproducible across processes. The downstream sort that masked this
  is conditional on `sort_symbols`, which character-level matching turns off.
- A non-finite vector search score no longer raises out of the diagnostics
  builder, which turned an otherwise-successful observation into a 500 over a
  reporting detail on an opt-in response field. It is logged and reported as a
  null score.

### Development
- **CI now starts a KATO service for the unit job.** It started Redis, Qdrant
  and ClickHouse but never the application, so 291 tests skipped and 10 failed
  on connection-refused after exhausting their retries -- red on every commit,
  and about 59 minutes to say so. Now 528 tests pass in roughly two minutes.
  `REDIS_ENABLED=true` is required for the service to serve observations, and
  `KATO_WORKERS` is pinned so worker-dependent test gates evaluate correctly.
- **The test suite reclaims learned patterns instead of accumulating them.**
  Sessions were cleaned between runs; patterns, being durable by design, never
  were, so every run left its corpus behind -- 17,869 patterns on one stack,
  nearly all dead test data, which inflated `total_unique_patterns` and
  filter-pipeline candidate counts and made the suite slower and less
  reproducible. Test node ids now carry a recognisable prefix, and only
  partitions idle for `KATO_TEST_PURGE_QUIET_MINUTES` (default 15) are dropped,
  so a suite running alongside another is not disturbed. No runtime code is
  affected.

## [6.0.2] - 2026-09-23

Documentation and test corrections following an investigation into whether
KATO distinguishes a pattern learned as one multi-symbol event from the same
symbols learned as separate events. It does; the reported bug did not
reproduce. No prediction behavior changes in this release.

### Fixed
- **`POST /sessions/{id}/learn` reported "from 0 events" on every call.** The
  response message was built from `len(session.stm)` after the STM had already
  been replaced with the post-learn remainder. It now counts the events before
  learning. Only the human-readable `message` string changes; `status` and
  `pattern_name` are unaffected.

### Documentation
- **`docs/users/concepts.md` showed a prediction KATO does not produce.** The
  "Simple Sequential Match" example observed `[['B']]` against
  `[['A'],['B'],['C']]`, which returns no predictions: single-symbol
  observations take a fast path that only considers patterns whose *first*
  token is that symbol. The example now observes `[['A']]`, with a note on the
  restriction. Its three examples also showed flat `missing`/`extras` where the
  API returns one sub-list per event, and omitted within-event sorting; all are
  corrected against live output.
- `docs/reference/prediction-object.md` contradicted itself on the same point,
  showing `missing` as flat `["b", "d"]` in one example and nested
  `[["b"], ["d"]]` in another. Nested is what ships.
- Both documents now state that event grouping is part of a pattern's identity:
  learned as `[["hello", "world"]]`, observing `["hello"]` reports `world` in
  `missing`; learned as `[["hello"], ["world"]]`, it reports `world` in
  `future`.
- `PatternProcessor.learn_from()` and two docstrings in `PatternOperations`
  claimed patterns "shorter than two events" are not learned. The check is
  `len(pattern) <= 1` and `Pattern.__len__` counts *symbols*, so a single event
  of two or more symbols is learned.

### Added
- Four tests in `tests/tests/unit/test_multi_symbol_event_predictions.py`
  pinning the event-grouping distinction head to head: the two groupings'
  divergent segmentation, that they hash differently, and that they coexist in
  one node without interfering. The semantics were previously covered only
  piecemeal, and never with a single-symbol observation against a single-event
  pattern.

## [6.0.1] - 2026-09-21

### Fixed
- **An unknown filter in `filter_pipeline` is now named in the rejection.**
  `filter_pipeline` was not validated by the configuration service at all, so the
  check fell through to `SessionConfiguration.validate()`, which returns a bare
  `False`. Callers got a generic message naming no field — and on create, one
  citing `recall_threshold` as an example, which is misleading when the real
  problem is a filter name. Both the create and update paths now return `400`
  with the offending name and the list of valid filters.
- The valid-filter list is now a single shared constant. It was duplicated
  between two validators, which is what let them disagree about which names are
  accepted.

### Changed
- **Runtime messages no longer carry deprecation notices or version history.**
  Error messages, API response bodies and log lines state the current
  requirement only; what changed, when, and why lives in this changelog. Applies
  to the `filter_pipeline` rejection, the session-rehydration warning for an
  out-of-range `recall_threshold`, the `getPatterns()`/`getPatternsAsync()`
  errors, the `symbols_kb.update_one()` no-op warning, and the `warning` field
  returned by `/percept-data` and `/cognition-data` (which keeps its pointer to
  the session-scoped endpoint, without the commentary). No response field is
  added, removed or renamed.

## [6.0.0] - 2026-09-21

Stops every prediction pulling the node's entire pattern corpus into Python.
ClickHouse now evaluates a provable upper bound on the similarity score, so
patterns that cannot reach `recall_threshold` are never loaded. Prediction
output is byte-identical: the real scorer still decides, unchanged, on every
pattern that survives.

Two settings are removed in the process, which is what makes this a major
release. See Upgrade notes.

### Upgrade notes — BREAKING

**`recall_threshold = 0` is rejected.** It previously meant "return every
pattern regardless of similarity". It is now a `400` from `POST /sessions` and
`POST /sessions/{id}/config`, and a startup validation error from
`RECALL_THRESHOLD=0`. A session already persisted with `0` is not broken: it
rehydrates with a warning and falls back to the system default. Use a small
positive value such as `0.01` for the same practical effect.

**`LengthFilter` is removed**, along with the `length_min_ratio` and
`length_max_ratio` settings and the `'length'` entry in `filter_pipeline`. A
`filter_pipeline` naming `'length'` is now rejected by config validation rather
than being silently skipped. Remove the entry; the recall-safe bound replaces it
and needs no configuration.

> In 6.0.0 that rejection does not name the offending filter — the create path
> returns a generic message citing `recall_threshold` as an example. Fixed in
> 6.0.1, which names the filter and lists the valid ones.

The filter was recall-lossy and always had been. It bounded pattern length by
fixed `0.5x`/`2.0x` ratios that ignored `recall_threshold`, so at
`recall_threshold=0.1` with a 20-token STM it kept only lengths `[10, 40]` where
recall-safety requires `[1, 380]` — silently discarding patterns scoring as high
as 0.66. If you had it in a pipeline, removing it means you will now see
predictions it had been hiding.

No endpoint, request schema or response field is added, removed or renamed, and
no prediction value changes.

### Added
- **Recall-safe candidate bounding** (`kato/filters/recall_bounds.py`). ClickHouse
  cannot evaluate KATO's scorer — it has no longest-common-subsequence function,
  and `arrayLevenshteinDistance` is a different metric (it permits substitution,
  which LCS does not), so using it would change predictions. Instead a *necessary
  condition* is pushed down: from `LCS <= min(P, L)` a window on pattern length,
  and from `LCS <= (count of pattern tokens present in the STM)` an overlap
  predicate. Both are provable upper bounds on `2*LCS/(P+L)`, so anything they
  reject cannot clear `recall_threshold`. Uses the existing `idx_token_bloom` and
  the `(kb_id, length, name)` primary key — no schema migration.
- **`KATO_RECALL_BOUND_ENABLED`** (default `true`) — kill switch. When disabled
  the emitted query is identical to the pre-6.0 one.
- **`KATO_RECALL_BOUND_AUDIT`** (default `false`) — shadow-runs the unbounded
  query and logs `RECALL BOUND VIOLATION` for anything dropped that was
  reachable. Recommended for the first day on a new corpus shape.
- `--boundary` mode for `scripts/check_prediction_parity.py`, building patterns
  that sit exactly on the bound's edge.

### Changed
- `recall_threshold` must now be `> 0.0` and `<= 1.0` (was `>= 0.0`). Validation
  moved in lockstep across the Pydantic field, `SessionConfiguration.validate()`
  and `ConfigurationService`, and now also rejects `bool`, which is an `int`
  subclass and previously passed as `1.0`.

### Fixed
- **`POST /sessions` never validated its `config` payload**, unlike
  `POST /sessions/{id}/config`. Create-time configuration was accepted unchecked.
- **Both session managers discarded `SessionConfiguration.update()`'s result**, so
  a rejected value silently became the default instead of raising.
- `RapidFuzzFilter` read `recall_threshold` with `or 0.1` (coercing a legitimate
  `0.0`) and `getattr(config, 'use_token_matching', True)`, which returns `None`
  — not `True` — when the attribute exists and is `None`, silently selecting
  character-level matching.
- Corrected two comments asserting that query parameters are bound server-side.
  `clickhouse-connect` resolves `%(name)s` client-side; values are escaped, but
  they do land in the statement text and count against `max_query_size`.

### Performance
Measured on a 3,000-pattern corpus, identical prediction counts in both
configurations:

| corpus shape | bound on | bound off |
|---|---|---|
| wide vocabulary (4,000 symbols) | 25.4 ms | 89.5 ms |
| narrow vocabulary (40 symbols) | 109.9 ms | 160.8 ms |

The predicate evaluated over 1,000,000 synthetic patterns with no index
assistance takes 206 ms and returns 3,925 rows.

The benefit depends entirely on how much vocabulary a corpus shares with its
probes: large on diverse data, near-none where most patterns genuinely match.
It never costs correctness.

## [5.2.0] - 2026-09-18

Makes the prediction path give the same answer twice, and stops it doing work
that grows with the corpus to produce a fixed-size result. Also clears the
deprecation warnings left behind by the 5.1.1 dependency upgrade, plus three
resource-teardown defects found in the code that migration rewrites.

Three ways the same request could return different answers are fixed, one of
them a session-isolation break. Prediction latency falls by 27% at 6,000
patterns, and by more as a corpus grows, because a lookup that scaled with the
number of matching patterns now scales with `max_predictions` instead.

### Upgrade notes

Some prediction values change. All of these are corrections — the previous values
were not reproducible — but they are observable:

- **Single-symbol predictions return an empty `future_potentials`.** They
  previously returned whichever list the last multi-symbol prediction on that
  node had left behind, which belonged to a different session. The fast path
  computes no ensemble predictive information, so empty is the honest answer.
- **`confluence`, `normalized_entropy`, `global_normalized_entropy` and
  `itfdf_similarity` may change on a multi-worker deployment.** They were computed
  from whatever symbol statistics the answering worker happened to have cached;
  a worker that had missed a learn returned figures for data that no longer
  existed (confluence 0.049 where the correct value was 0.025).
- **`global_normalized_entropy` may move by one unit in the last place.** Three
  float sums iterated unordered sets, so the result depended on the process hash
  seed and changed when the container restarted.

Nothing in the HTTP contract changes: no endpoint, request schema or response
field is added, removed or renamed.

### Changed
- **Migrated from `@app.on_event` to a `lifespan` context manager.** FastAPI
  deprecated `on_event`, and it emitted a `DeprecationWarning` on every import of
  `kato/services/kato_fastapi.py`. `startup_event`/`shutdown_event` are now
  `_startup()`/`_shutdown()`, driven by a `lifespan` context manager passed to
  `FastAPI(...)`. Startup and shutdown step order is unchanged, and shutdown keeps
  its per-step try/except-and-continue behaviour. `setup_error_handlers(app)`
  deliberately **stays at module scope** — Starlette builds its middleware stack
  before dispatching the lifespan scope and snapshots `app.exception_handlers`, so
  registering from the lifespan would be as dead as the old startup hook was.
  Note that `@app.on_event` on this app is now a silent no-op; new startup and
  shutdown work belongs in `_startup`/`_shutdown`.
- **`redis` async `close()` → `aclose()`** in `RedisSessionManager.shutdown()`,
  `CacheManager.cleanup()` and `DistributedSTMManager.close()`. redis-py deprecated
  the async `close()` in 5.0.1; the floor in `requirements.txt` is raised to match,
  and `tests/requirements.txt` (which sat below the runtime floor at `>=4.5.0`) is
  aligned. The **sync** client in `connection_manager.py` is untouched — `close()`
  is not deprecated there.
- **`httpx2` added to `tests/requirements.txt`.** starlette 1.6's test client
  prefers `httpx2` and warns on the `httpx` fallback. `httpx` stays: `qdrant-client`
  depends on it, as does `tests/tests/fixtures/kato_session_client.py`.
- **`anyio` floor raised to `>=4.10,<4.15`** (locked 3.7.1 → 4.14.2). The floor is
  what `httpx2` requires; the 3.7.1 pin was stale rather than deliberate, since
  nothing under `kato/` imports anyio and `httpcore[asyncio]` already wanted `>=4.0`.
  The **cap is measured, not cautionary**: anyio 4.15.0 deprecated the
  `anyio.abc.BlockingPortal` alias that `starlette/testclient.py` still imports, so
  `>=4.15` merely trades the old httpx warning for a new one that cannot be fixed
  from here. Drop the cap once starlette moves to `anyio.from_thread.BlockingPortal`.
  Only `anyio` moved in the lock (`sniffio` drops out, being an anyio 3 dependency).
- **Pattern metadata is fetched after the top-K prune, not before.** The lookup
  ran for every matching pattern, then the list was cut to `max_predictions * 3`
  — 300 by default — and only then was the metadata used. Nothing the prune reads
  comes from metadata, and every consumer of `frequency` or `emotives` runs after
  it, so the fetch moved. Measured end to end, output unchanged:

  | corpus | before | after | |
  |---|---|---|---|
  | 500 | 195.9 ms | 189.7 ms | −3% |
  | 2,000 | 488.9 ms | 421.9 ms | −14% |
  | 6,000 | 1288.1 ms | 937.5 ms | −27% |

  The saving grows with the corpus, because an O(matched) term became
  O(`max_predictions` × 3). At 6,000 matches the lookup went from 12 chunked
  round trips to one.
- **`patterns_metadata` is read once per prediction instead of twice.** The second
  read fetched the precomputed entropy and tf columns that the first query had
  already selected and discarded.

### Fixed
- **The session manager was never shut down.** Shutdown guarded on
  `hasattr(session_manager, 'close')`, but neither `RedisSessionManager` nor the
  in-memory `SessionManager` has ever defined `close()` — both define `shutdown()`.
  The branch was therefore always false and silently did nothing, leaking the Redis
  connection pool and the session cleanup task on every restart. Shutdown now calls
  `shutdown()`, and reads the private `_session_manager` rather than the lazy
  property so teardown cannot *construct* a session manager the process never used.
  Verified by driving the real ASGI lifespan protocol: the shutdown sequence now
  logs `RedisSessionManager shutdown complete`, which it never did before.
- **The concurrency reporter task was unmanaged.** `asyncio.create_task(...)`
  discarded the handle, so the task could be garbage-collected mid-flight and was
  never cancelled — it was torn down abruptly when the loop closed. The handle is
  kept and cancelled first during shutdown, before anything holding resources.
- **`MetricsCacheManager` leaked its Redis client.** It opened a `redis.asyncio`
  client in `initialize()` and had no teardown path at all. It now has `close()`,
  plus a `close_metrics_cache_manager()` companion that drops the singleton so a
  later `get_metrics_cache_manager()` re-initializes cleanly; shutdown calls it,
  guarded so it does not construct the manager during teardown.
- **Single-symbol predictions leaked another session's `future_potentials`.** The
  field is stored on the `PatternProcessor`, which every session on a node shares,
  and the endpoint reads it off that instance after the call. The single-symbol
  fast path returned before both places it is ever assigned, so it left the
  previous request's value in place. Demonstrated across three sessions on one
  node: session A produced two entries, and sessions B and C then got A's two
  entries back verbatim — B while returning no predictions of its own. This breaks
  the session-isolation guarantee, not only determinism.
- **uvicorn workers disagreed about the same data.** Each worker memoises the
  node's symbol table and global counters and dropped them only when *that*
  process served a learn, so a worker that missed one kept answering from stale
  figures indefinitely. Every write now stamps a per-node version that readers
  check before reusing a cache; the stamp travels in an MGET and a pipeline that
  were already being issued, so it costs no extra round trip. Reproducing it needs
  three steps in order — cache, miss a learn, answer again — which is why it went
  unnoticed.
- **Three float sums depended on the process hash seed.**
  `global_normalized_entropy` in `metrics.py` and two inlined copies in
  `pattern_processor.py` summed over raw `set` iteration order, and floating-point
  addition is not associative. Restarting the container with no code change
  returned `0.6586558556598887`, `...887`, then `...888`. All three now sum in
  sorted order.
- **Pattern metadata reads could fail silently above ~2000 `max_predictions`.**
  Names are expanded into the statement text and ClickHouse rejects anything over
  `max_query_size`; the error was caught and `{}` returned, so predictions fell
  back to `frequency=1` and runtime entropy with nothing surfaced. Two call sites
  passed unbounded lists. Chunking now lives in the writer, where the constraint
  applies, so every caller is covered.
- **`metrics.py`'s `global_normalized_entropy` docstring** gave a result the code
  had never produced (`0.3918295834173894` against an actual
  `0.6442358590725441`). Note 5 of that module's 15 doctests still fail and
  nothing runs them.

### Added
- **`scripts/check_prediction_parity.py`** — captures the full prediction payload
  for a fixed corpus and diffs it against a later run, which is how every
  prediction change in this release was verified. Its corpus is built so patterns
  carry `frequency > 1` and non-empty emotives, and so a low `max_predictions`
  forces the top-K prune; it refuses to report success if either signal is
  missing, because without them a change that dropped metadata entirely would
  produce identical output and the tool would pass while proving nothing.
- **Tests** for the cross-worker cache contract (`test_stats_version.py`) and for
  metadata query chunking (`test_metadata_query_chunking.py`), each confirmed to
  fail when its fix is reverted.

## [5.1.2] - 2026-09-17

Build hygiene only. No code, dependency or behaviour changes from 5.1.1 — the
sole difference is what the image does **not** contain.

### Fixed
- **Published images no longer carry the builder's Python bytecode.** The
  `.dockerignore` added for 5.1.1 was written in gitignore syntax, but
  `.dockerignore` matches each pattern against the whole path from the context
  root, so a bare `__pycache__` excluded only a top-level one and every nested
  cache still shipped. v5.1.1 therefore contained 76 `.pyc` files across 17
  `__pycache__` directories, and v5.1.0 contained 164. They were inert — the
  bytecode was `cpython-313` from the builder's virtualenv while the image runs
  `cpython-310`, so the interpreter could not load them and imports came from
  source — but they meant an image's contents varied with whoever built it.
  Nested patterns now carry the required `**/` prefix, verified with caches
  present on disk rather than absent: `/app/kato` is 1.1M instead of 2.2M, with
  zero `.pyc`.

## [5.1.1] - 2026-09-17

A security-driven dependency upgrade clearing every advisory against the pinned
runtime set, plus the two defects that upgrade surfaced. No API changes.

### Security
- **Dependency upgrade clearing 23 published advisories across 10 packages.** `pip-audit` against the v5.1.0 lock reported vulnerabilities in `starlette` (6), `python-multipart` (6), `urllib3` (4), `click`, `h2`, `idna`, `protobuf`, `pygments`, `pytest` and `python-dotenv`; it now reports none. The upgrade was deliberately narrow — only packages with advisories moved, plus what their resolution required. `clickhouse-connect`, `redis`, `datasketch`, `numpy`, `scipy`, `uvicorn`, `websockets`, `pydantic` and `rapidfuzz` are all unchanged, `datasketch` especially so: its MinHash output is persisted in `lsh_bands`/`minhash_sig`, and changing it would invalidate every stored signature.
- **`fastapi` 0.118.3 → 0.141.1 and `starlette` 0.48.0 → 1.6.0.** The previous `fastapi<0.119.0` cap dated from an unrelated routing investigation rather than a known incompatibility, and it held `starlette` below every version that fixes its advisories. Verified on the new pair: `on_event` handlers still run, import-time exception handlers still fire, and `HTTPException` responses keep their flat `{"detail": ...}` shape.
- **Test dependencies no longer ship in the runtime image.** `pytest` and `pytest-asyncio` were declared in `requirements.txt`, so they were installed into every published image — which is why a `pytest` advisory appeared in the audit at all. They are declared in `tests/requirements.txt`, where they belong.
- **The Qdrant server image is pinned** (`qdrant/qdrant:v1.17.1`), so it cannot drift again. It was `:latest` and had moved to 1.17 while `qdrant-client` stayed at 1.15, which the client warns about on every startup. `qdrant-client` is deliberately held at `<1.16` rather than raised to close that gap: **1.17 removed `QdrantClient.search()`**, which `kato/storage/qdrant_store.py` calls, and `QdrantStore.search` catches the resulting `AttributeError` — so on 1.17 nearest-neighbour lookup returns nothing, multimodal observations stop resolving to their `VCTR|` symbols, and predictions silently lose matches. Verified: the 1.15 client returns correct results against the 1.17.1 server despite the warning. Moving past 1.15 requires migrating to `query_points()` first.

### Fixed
- **The vector search cache was never cleared.** `VectorSearchEngine.clear_cache` was a coroutine, but its only caller — the synchronous `clearPatternsFromRAM` — called it without awaiting, so the body never ran and Python emitted "coroutine 'clear_cache' was never awaited" on every clear-all while stale vectors survived. It does no I/O, so it is now an ordinary function.
- **`HTTP_422_UNPROCESSABLE_ENTITY`** is resolved through a compatibility shim; Starlette 1.6 renamed it to `HTTP_422_UNPROCESSABLE_CONTENT` and deprecated the old spelling.

### Added
- **`pip-audit` runs in CI** against `requirements.lock`, so a new advisory fails the build rather than waiting for someone to look.
- **`tests/tests/unit/test_qdrant_client_api.py`**: asserts the Qdrant client still exposes the methods and `search()` keyword arguments `qdrant_store.py` depends on. The 1.17 removal above degraded silently and was only caught by a vector test that happened to rely on nearest-neighbour recall; this fails immediately and explains why.

## [5.1.0] - 2026-09-16

Fixes a set of live defects found by a repo-wide review, makes prediction output
deterministic, removes a large amount of dead code, and adds the project's first
Python CI. Prediction payloads and error responses both change observably —
see "Upgrade notes" before deploying.

### Upgrade notes

- **`node_id` sanitisation changed, and it determines where data lives.** The
  derived `kb_id` (the ClickHouse partition, Redis namespace and Qdrant
  collection name) is now built from an allowlist: every character outside
  `[A-Za-z0-9_]` becomes `_`. The previous rule replaced a fixed list of 14
  characters, so a `node_id` containing anything else — `!`, `@`, `#`, `+`, `~`,
  `(`, `)`, or a single quote — kept it verbatim and now maps to a *different*
  `kb_id`, leaving that node's existing patterns and vectors unreachable. Node
  ids made only of letters, digits, `_`, and the previously-replaced characters
  are unaffected and map exactly as before. Check with:
  `SELECT DISTINCT kb_id FROM kato.patterns_data WHERE NOT match(kb_id, '^[A-Za-z0-9_]{1,60}$')`
  — if that returns nothing, nothing moves.
- **KATO exceptions now produce their intended HTTP status and body.** They
  previously escaped as a plain-text `500 Internal Server Error` because the
  handlers were never registered (see Fixed). A client that treated any 500 as
  retryable will now see `404`, `410`, `422`, `429`, `503` or `504` with a
  structured `{"error": {...}}` body instead. Responses raised as
  `HTTPException` by route handlers are unchanged — still flat
  `{"detail": "..."}`.
- **Tied predictions now come back in a defined order**, which may differ from
  whichever order a given worker happened to produce before.
- **Backing-store ports are now published on `127.0.0.1` only**
  (Redis 6379, ClickHouse 8123/9000, Qdrant 6333, in both `docker-compose.yml`
  and `deployment/docker-compose.yml`). Container-to-container traffic and
  host-local tooling are unaffected; access from other machines is not.

### Added
- **Multi-symbol-event prediction tests** (`tests/tests/unit/test_multi_symbol_event_predictions.py`, 34 tests): patterns with 1–4 symbols per event and repeated symbols across events, observed as the full pattern, halves, middle, single events, mid-event starts/ends, dropped/added symbols, unexpected whole events, split/merged/reordered events, duplicates, gaps, single symbols (fast path), and two near-identical patterns — each asserting `past`/`present`/`future`/`missing`/`extras`/`anomalies` in full.
- **Python CI** (`.github/workflows/ci.yml`): `ruff`, `bandit`, and the unit suite on every push and pull request. The repository previously had no Python CI at all — only the Helm chart workflow — and `.pre-commit-config.yaml` was never installed in practice, so `ruff check kato/` had accumulated 282 unreported errors. It now passes; the remaining stylistic categories are parked in a labelled backlog in `pyproject.toml` so the correctness rules (unused imports and variables, undefined names) are enforced from here on.
- **`PROCESS_POOL_CANDIDATE_THRESHOLD`** (default `0`, disabled): candidate count above which prediction matching fans out to a `ProcessPoolExecutor` instead of a `ThreadPoolExecutor`. See Changed for why it is off.
- **`kato/storage/identifiers.py`**: allowlist validation (`validate_kb_id`, `validate_pattern_name`) for the identifiers that must be inlined into statement text because ClickHouse accepts no bound parameters in `ALTER TABLE ... DROP PARTITION` or in an `ALTER TABLE ... DELETE` predicate.
- **`rank_predictions()`** in `kato/representations/prediction.py`: the single, deterministic ranking used by every prediction ranking, pruning and truncation site.
- **`PatternFilter.get_query_parameters()`**: filters now supply bind values for their SQL instead of formatting them into it.
- **New tests** (55): error-handler registration and status mapping, identifier validation, observation validation, processor eviction, prediction ranking determinism, and metadata-batch chunking.

### Changed
- **Prediction ranking tie-breaks on the pattern name.** Ranking used the configured metric alone, so ties were settled by the order candidates happened to arrive in — which is not stable, because candidates come out of a `set` (string hashing is randomised per process, so each uvicorn worker iterates differently) and batch results are gathered with `as_completed()`. Ranking is now on `(metric, name)`, a total order since names are unique. Only tied predictions are affected; their order, and which of them survive `max_predictions`, are now fixed rather than arbitrary.
- **The per-request `ProcessPoolExecutor` is off by default.** It engaged above 500 candidates and built a fresh pool — up to four interpreters, plus pickling each batch across the boundary — on *every* request. Measured at 6000 patterns / 6000 candidates: **3378 ms** with it engaged versus **1231 ms** on the thread pool alone, for byte-identical prediction payloads. RapidFuzz already releases the GIL, so the thread pool had real parallelism regardless. Re-enable for heavier per-candidate workloads with `PROCESS_POOL_CANDIDATE_THRESHOLD`.
- **`POST /sessions/{id}/config` now validates every field.** It wrote attributes directly and never called `SessionConfiguration.validate()`, so out-of-range filter parameters (`jaccard_threshold`, length ratios, MinHash bands) were accepted and reached the query layer, and identity fields such as `node_id` could be overwritten. Updates now go through `SessionConfiguration.update()`, which validates and rolls back atomically; a rejected update returns `400` where it previously returned `200`.
- **CORS `allow_credentials` is now `false`.** With `allow_origins=["*"]` Starlette reflects the caller's `Origin` when credentials are enabled, which makes every origin trusted for credentialed requests. KATO has no cookie or browser-session auth, so nothing needed it.
- **Redis prediction keys are written with a TTL** (the session TTL) instead of never expiring. One key was produced per observation and nothing reaped them.
- **`kato.exceptions.MemoryError` → `MemoryOperationError`, `TimeoutError` → `KatoTimeoutError`.** Both shadowed Python builtins: `handlers.py` imported the KATO `TimeoutError`, shadowing the builtin for that whole module, while `websocket/event_broadcaster.py` raises the builtin one. `MemoryOperationError` was already the name every caller used via an alias.
- **`config/redis.conf` sets `protected-mode no` explicitly.** It cannot be enabled while no password is configured — with `protected-mode yes` and no password, Redis refuses every non-loopback connection, and a `bind` directive does not exempt it. Setting it explicitly rather than inheriting the base image's default (`redis:7-alpine` ships `no`, upstream Redis ships `yes`) keeps behaviour independent of the image. Set `REDIS_PASSWORD` to add authentication, after which protected mode can be turned back on.

### Fixed
- **KATO's structured error handling never ran.** `setup_error_handlers(app)` was called from inside `@app.on_event("startup")`. Starlette builds its middleware stack on the first `__call__` — the lifespan scope — and `build_middleware_stack()` copies `app.exception_handlers` into a fresh dict, so handlers registered afterwards are discarded silently. Every KATO exception therefore escaped as a plain-text `500 Internal Server Error`, and the whole of `kato/exceptions/handlers.py` — status mapping, recovery suggestions, and the traceback-suppressing catch-all — was dead. Registration moved to module scope, scoped to `KatoV2Exception` and the `Exception` catch-all so `HTTPException` responses keep their existing flat `{"detail": ...}` shape.
- **Every `ValidationError` raise site raised `TypeError` instead.** All 12 sites in `observation_processor.py` and `pattern_operations.py` passed the message positionally *and* `field_name=` as a keyword; `field_name` is the first positional parameter, so each one raised `TypeError: got multiple values for argument 'field_name'`. Masked by the dead handlers, since everything became a 500 either way.
- **LRU processor eviction permanently deleted a live node's vectors.** `ProcessorManager._evict_oldest()` called `delete_collection()` unconditionally, but `vectors_{processor_id}` is persistent per-node storage, not a cache — so any node pushed out of the 100-entry LRU lost its embeddings for good. Now gated on a `test_` prefix, matching the pattern-database branch beside it and the TTL-expiry path, neither of which ever did this.
- **Pattern metadata was silently lost above roughly 6000 patterns.** The names go into an `IN` list expanded into the statement text, and ClickHouse rejects anything over `max_query_size` (262144 bytes). `ClickHouseWriter` logged the rejection and returned `{}`, so every prediction quietly fell back to `frequency=1` and default metrics. Lookups are now chunked at 500.
- **`delete_pattern` reported success after a failed delete.** It removed the in-memory copy, then swallowed ClickHouse and Redis failures with a warning, leaving the pattern in persistent storage while the caller was told it was gone. Failures now propagate.
- **`KatoProcessor.get_stm()` called a method that does not exist** (`MemoryManager.get_stm_state()`), so any call raised `AttributeError`. It had no callers and has been removed.
- **Database connections were never closed on shutdown.** `shutdown_event` called `OptimizedConnectionManager.get_instance()`, which is not a method on that class; the resulting `AttributeError` was swallowed by the surrounding `except`.
- **Predictions are no longer re-ranked by chance.** See Changed — 40 identical requests over 10 tied patterns with `max_predictions=3` previously returned 7 distinct orderings and 5 distinct result sets.
- **Startup counted every tenant's patterns.** The `SELECT COUNT(*) FROM kato.patterns_data` run when a processor is first created had no `kb_id` predicate.
- **`.gitignore` was corrupt.** `*.nvvp` had lost its trailing newline and merged with the following line into a single nonsense pattern, so neither it nor the path after it was ignored.
- **Prediction segmentation now follows the matcher's positions, not symbol identity.** `present`'s boundaries and per-event `missing`/`extras` were re-derived from flat lengths plus a "first matched symbol" heuristic, which misplaced the boundary and misattributed `missing` when a symbol recurs across events (observing `[['y','z'],['x']]` on `[['x','y'],['y','z'],['x'],…]` pulled event 0 into `present` and reported two phantom missing symbols). The exact-match path now passes its matched pattern/state indices through, and `Prediction` segments from them; the fuzzy path keeps the previous symbol-based accounting.
- **Repeated symbols are attributed to the right event.** The flat matcher cannot tell which occurrence of a recurring symbol an observation refers to (dropping the `y` from event 1 of `[[x,y],[y,z],[x],[w,y,z]]` flattens to the same state as dropping it from event 0), and difflib's longest-run tie-break reported the earlier occurrence missing regardless. Segmentation now refines the alignment with event structure: a matched symbol goes to the pattern event where its observed neighbours matched, and a symbol observed alone prefers the occurrence leaving the fewest symbols missing (a lone `[x]` now matches the exact event `[x]`, not the `x` of `[x,y]`). Match count and `similarity` are unchanged.
- **Single-symbol predictions were flat.** The fast path hand-built `past`/`present`/`future`/`missing`/`extras` as flat symbol lists (`present: ['a']`); it now uses the same event-structured segmentation as every other prediction (`present: [['a','b','c']]`, `missing: [['b','c']]`).
- **Test suite no longer deletes live sessions on a shared Redis.** The session-scoped cleanup fixture deleted every `kato:session:*` key at the start of each pytest run, so running the suite next to a training notebook — or two suites at once — destroyed their sessions mid-flight. It now removes only sessions (plus node pointers, active-index entries and distributed-STM streams) whose `node_id` carries a test prefix (`test`, `topology_`, `perf_`, `load_test`; override with `KATO_TEST_NODE_PREFIXES`) and never touches `stm:global`. `tests/tests/fixtures/redis_test_cleanup.py`, with a self-test.

### Removed
- **`kato/gpu/`** and its supporting `kato/config/gpu_settings.py`, `tests/tests/gpu/` and `docs/developers/gpu/` (~1,300 lines). Nothing outside `kato/gpu/` imported it, its 34 tests were skipped in every environment, and its encoder was still written against the MongoDB layer removed in v3.0.
- **Dead modules with no importers**: `kato/sessions/session_middleware.py` (a pass-through that still carried a `process_request_old` method), `kato/sessions/session_middleware_fixed.py`, `kato/storage/connection_pool_monitor.py` (the `/connection-pools` endpoint does not use it), and the empty packages `kato/auxiliary/`, `kato/scripts/`, `kato/utils/`. The live middleware, `session_middleware_simple.py`, is renamed to `session_middleware.py`.
- **`kato/sessions/redis_session_store.py`**, which had no importer in `kato/` and defaulted to `pickle` for session serialisation. This closes the `pickle.loads` finding recorded in `docs/maintenance/security-review-baseline.md`.
- **`aioredis`** from `requirements.txt` — nothing imported it (everything uses `redis.asyncio`) and the project is archived. Every other pin in `requirements.lock` is unchanged.
- **MongoDB remnants** from `docker-compose.test.yml`: the `mongo:4.4` service, its volume and healthcheck, and the `MONGO_BASE_URL` variable that nothing read.

### Security
- **User input no longer reaches ClickHouse as SQL text.** An observation token was interpolated into `WHERE first_token = '{symbol}'`, and STM tokens were concatenated into an array literal in the Jaccard filter; `kb_id` and pattern names were interpolated across `clickhouse_writer.py` and the filter executor. All of these now bind server-side. The two statement types that cannot bind parameters (`DROP PARTITION`, `ALTER ... DELETE`) validate their identifiers against a strict allowlist first.
- **`node_id` sanitisation is an allowlist, not a blacklist.** The previous 14-character blacklist did not include the single quote, tab or newline, any of which could survive into statement text via `kb_id`. See "Upgrade notes".
- **`GET /pattern/{pattern_id}` validates its path parameter** as a SHA1 digest before it reaches a query.
- **Backing stores are no longer published on every host interface.** Redis, ClickHouse and Qdrant all run without authentication by default, so their published ports are now bound to `127.0.0.1`.
- **CORS no longer allows credentialed requests from arbitrary origins** (see Changed).

## [5.0.2] - 2026-09-10

Fixes a worker deadlock under concurrent same-node requests that is present in every 5.x image so far, makes the request path lock-free, and makes clear-all actually clean up.

### Added
- **`scripts/check_store_parity.py`**: reports per-`kb_id` pattern counts that disagree between Redis (`frequency` keys) and ClickHouse (`patterns_data`); `--purge-prefix PREFIX --execute` removes the residue of mismatched kb_ids with that prefix from both stores.
- **Opt-in multi-worker throughput and integrity test** (`tests/tests/performance/test_multi_worker_throughput.py`, `KATO_PERF=1`): runs the parallel-training shape against self-launched 1- and 4-worker containers, reports the speedup, and asserts exact pattern counts, exact shared-pattern frequency under contention, Redis/ClickHouse agreement, and a clean clear-all.
- **Documented limitation — one writer per session.** Overlapping mutating requests on the same `session_id` from different uvicorn workers lose updates (per-worker read-modify-write of the whole session). Stated in the session docs and the API reference; `test_concurrent_session_modifications` is now a strict xfail under `KATO_WORKERS > 1` instead of a skip, so the limitation stays visible.

### Fixed
- **Observe/learn/predict no longer stage session state in the shared processor (Phase 1.6).** `ObservationProcessor.process_observation` and `check_auto_learning`, `PatternOperations.learn_pattern_from`, and `PatternProcessor.learn_from`/`predict_from` now take the session's STM (and accumulators) as arguments and return the updated STM, instead of loading it into `pattern_processor.STM` for the duration of a request. Concurrent requests for the same node on one worker therefore run without any lock — the stopgap `asyncio.Lock` below was removed again — and can overlap while one waits on ClickHouse or Redis. The legacy stateful `learn()`/`processEvents()` remain as thin delegates. Verified by a new same-worker interleaving test and the perf/integrity test (1.83× on 4 workers vs 1).
- **Overlapping requests for one node deadlocked the uvicorn worker serving them.** `ObservationProcessor.process_observation` held a blocking `multiprocessing.Lock` across its awaits; on a single event loop, the second concurrent request blocked the loop thread waiting for a lock the first request could no longer release. The worker stopped answering everything, `/health` included, and stayed dead. Reproduced deterministically with two clients training one `node_id`; on the default 4-worker deployment it killed workers one by one. Both `multiprocessing` locks are gone; `KatoProcessor` now serializes its observe/learn/predict bridge sections with an await-aware `asyncio.Lock` per processor (requests for different nodes never contend; requests for the same node still run in parallel across workers). This is a stopgap ahead of making the bridge per-request (Phase 1.6). `KatoProcessor.learn` is now a coroutine.
- **Image HEALTHCHECK always failed.** The Dockerfile probe did `import requests`, which is not installed in the image, so containers started with `docker run` reported unhealthy forever (the compose files probe with `urllib` and were unaffected). The Dockerfile now uses the same `urllib` probe.
- **Clear-all silently left Redis keys behind for kb_ids containing glob metacharacters.** `RedisWriter` built `SCAN MATCH {kb_id}:*` unescaped; a kb_id such as `name[case]_kato` (pytest parametrize ids reach kb_ids this way) is a character class, matched nothing, and every key survived. All four scan sites now escape the kb_id (`escape_glob`); the test suite's own cleanup helper too.
- **Clear-all never dropped `patterns_metadata`.** `clear_all_memory` dropped the `patterns_data` partition and Redis keys but left the per-pattern metadata sidecar rows; it now drops that partition as well.
- **A pattern learned just before clear-all could survive it.** Inserts sit in ClickHouse's server-side `async_insert` queue (~200 ms); `clear_all_memory` dropped the partition without draining the queue first, so the row landed afterwards. The queue is now flushed before the drop.

## [5.0.1] - 2026-09-10

One fewer ClickHouse round trip per re-learn, and a working reference Python client.

### Changed
- **Metadata sidecar re-learn path reads its ClickHouse row once, not twice.** `learnPattern` fetched the pattern's `patterns_metadata` row, discarded its metric columns, and `upsert_pattern_metadata` then re-issued the identical `SELECT` to recover them (plus an unused Redis frequency lookup). New `MetadataRouter.get_metadata_for_merge()` returns the full row and `upsert_pattern_metadata(prev=...)` reuses it. Behaviour is unchanged; the new-pattern path deliberately keeps its own read, because Redis and ClickHouse can disagree after a Redis loss + rehydrate and that read is what preserves rehydrated patterns' emotives and metrics.

### Fixed
- **Reference Python client (`examples/python-client.py`)**: session-recovery retry never worked — it retried against the dead session's URL and its "skip lifecycle ops" guard matched every session-scoped `POST`; both fixed, with a re-entrancy guard. `get_percept_data()`/`get_cognition_data()` repointed from deprecated node-scoped routes (which return empty payloads) to the session-scoped ones; `get_session_config()` now actually calls its route; 9 missing wrappers added, bringing coverage to 37 of 38 HTTP routes. `examples/README.md`'s client section rewritten to match the real (synchronous, `requests`-based) API.

## [5.0.0] - 2026-09-09

Redefines the `anomalies` prediction field (breaking), makes WebSocket events reach every uvicorn worker, and lands the configuration audit: settings that were documented but never bound now work, and dead configuration surface is gone.

### Added
- **`worker_pid`** on `/health` responses and on the WebSocket `state.snapshot` event: the uvicorn worker process that served the request / owns the connection. Lets clients and tests reason about cross-worker delivery.
- **Worker-topology tests** (`tests/tests/integration/test_worker_topology.py`): launch a dedicated `kato:latest` container per `KATO_WORKERS` value (1, 2, 4) and assert the same WebSocket-delivery and `/sessions/count` contracts against each. Clients are provably placed on ≥2 workers before asserting delivery, so the in-process `EventBroadcaster` limitation now fails deterministically instead of by scheduling luck. Replaces the four scheduling-dependent websocket tests and the immediate-consistency assertion in `test_session_cleanup`, which now honours the documented `/sessions/count` cache TTL.
- **`GET /patterns/count`** endpoint returning `{pattern_count, node_id}` for a node, plus a matching client method. The storage-layer count already existed but had no caller.
- **`make run`** target to start KATO without Docker (`HOST`/`PORT`/`RELOAD` overridable), and `.env.example` rewritten to list only variables the code actually reads.
- **`python-dotenv`** declared as a direct dependency (it is imported by `kato/env_loader.py`); `requirements.lock` regenerated, which also restored `xxhash`, previously declared but missing from the lock.
- **Configuration reference** now documents the live-but-undocumented variables (`MINHASH_HASH_FUNC`, `KATO_USE_BLOOM_FILTER`, `KATO_USE_REDIS_CACHE`, `SESSION_COUNT_CACHE_TTL_SECONDS`, `METRICS_CACHE_TTL_SECONDS`, `KATO_ENV_FILE`, `KATO_SKIP_DOTENV`, `KATO_WORKERS`, `KATO_LIMIT_CONCURRENCY`, the vectordb `KATO_*` family).

### Changed (BREAKING)
- **`anomalies` prediction field** is now a flat list of every symbol that deviates from the pattern: missing symbols, then extras, then the observed token of each fuzzy match. It was previously the list of fuzzy-match records.
- **New `fuzzy_matches` prediction field** carries the `{observed, expected, similarity}` records that `anomalies` used to hold. Consumers reading fuzzy-match details from `anomalies` must switch to `fuzzy_matches`.
- **Environment names that never bound now do.** `json_schema_extra={'env': ...}` is a pydantic-v1 idiom that pydantic-settings v2 ignores, so `KATO_USE_TOKEN_MATCHING`, `KATO_FUZZY_TOKEN_THRESHOLD`, `KATO_USE_FAST_MATCHING`, `KATO_USE_INDEXING` and `KATO_CONFIG_FILE` were silently inert; both the `KATO_`-prefixed and bare spellings are now accepted. `SORT` is deliberately not aliased — use `SORT_SYMBOLS`.
- **Previously inert settings now take effect**, with defaults chosen to preserve current behaviour: `LOG_FORMAT`/`LOG_OUTPUT` (structured logging is now actually configured — **logs default to stdout, previously stderr**), `CONNECTION_POOL_SIZE` (Redis connections per worker; default 10 → 200 to match the value that was hardcoded), `REQUEST_TIMEOUT` (ClickHouse send/receive timeout, previously hardcoded 30 s). `fuzzy_token_threshold` now reaches the default configuration, not only per-session config.

### Removed
- **Four modules nothing imported**: `kato/config/database.py`, `kato/config/api.py`, `kato/config/user_config.py`, `kato/storage/query_batcher.py`.
- **Vestigial settings fields**: `performance.batch_size`, `use_optimized`, `vector_batch_size`, `vector_search_limit`, `learning.auto_learn_*` (auto-learn is driven solely by `MAX_PATTERN_LENGTH`), `service_version`, `QDRANT_COLLECTION_PREFIX`, and the whole `APIConfig` class. `batch_size` must not be reintroduced: ClickHouse `async_insert` already batches server-side across all workers, and client-side buffering was disabled on purpose because per-worker buffers orphaned rows.
- **Deployment variables nothing read**, from `docker-compose.yml`, `deployment/docker-compose.yml` and the Helm chart: `KATO_BATCH_SIZE`, `KATO_ARCHITECTURE_MODE`, `KATO_STRICT_MODE`, `QDRANT_COLLECTION_PREFIX`, `AUTO_LEARN_ENABLED`/`AUTO_LEARN_THRESHOLD`, and `CONNECTION_POOL_SIZE=50` (honouring it now would have cut the Redis pool from the long-standing effective 200).
- Roughly twenty documented-but-dead environment variables removed from the configuration reference, along with two endpoints that never existed (`/admin/log-level`, `/admin/config`).

### Fixed
- **WebSocket events lost across uvicorn workers**: `EventBroadcaster` kept its connection list per process, so `session.created` / `session.destroyed` only reached clients whose WebSocket happened to be held by the worker that served the HTTP request. Events are now published to a Redis pub/sub channel (`kato:ws_events`, override with `KATO_WS_EVENTS_CHANNEL`) and each worker delivers what it receives to its own connections — exactly-once per client on any worker count. Falls back to local delivery without `REDIS_URL`.
- **Repeated symbols under-reported in `missing`/`extras`**: event alignment used a flat membership test, so an earlier occurrence of a symbol masked a later unobserved one (e.g. the second `o` of `world`). Symbols are now consumed as a multiset.
- **Non-Docker runs crashed at import** with `redis_persistence: Extra inputs are not permitted`: pydantic-settings forwarded every `.env` key onto `Settings`, which forbids extras. `.env` is now loaded into `os.environ` by `kato/env_loader.py` instead.
- **`/concurrency` always reported `workers=1`, `total_capacity=100`**: it read `UVICORN_WORKERS`/`UVICORN_LIMIT_CONCURRENCY`, which nothing sets; it now reads `KATO_WORKERS`/`KATO_LIMIT_CONCURRENCY` (the `UVICORN_*` spellings remain a fallback).
- **`./start.sh clean-data` never cleared ClickHouse**: it dropped `default.patterns_data`, but the tables live in the `kato` database, and stderr was suppressed so it reported success anyway. It now truncates the four real `kato.*` tables and reclaims Redis AOF disk.
- **Test suite wiped live Redis**: the session-scoped conftest fixture ran an unconditional `FLUSHALL` against the shared `kato-redis` container, destroying unrecoverable pattern metadata. Cleanup is now scoped to session/STM keys; `KATO_TEST_REDIS_FLUSHALL=1` opts back in.
- Documentation referenced a nonexistent `kato.api.main` module in twelve places, including ten runnable commands that could not work as written; all point at `kato.services.kato_fastapi` now.

### Migration from 4.x
- Read fuzzy-match details from `fuzzy_matches`, not `anomalies`. `anomalies` is now `list[str]`; code that indexed `anomaly['observed']` will break.
- If you parse KATO logs from stderr, switch to stdout (or set `LOG_OUTPUT=stderr`).
- Replace `SORT` with `SORT_SYMBOLS`. If you relied on `KATO_USE_TOKEN_MATCHING` et al. and they seemed to do nothing, they now do — check the values you set.
- If you imported `kato.config.database`, `kato.config.api`, `kato.config.user_config` or `kato.storage.query_batcher`, those modules are gone (nothing in KATO used them).
- `CONNECTION_POOL_SIZE` now applies per worker; a low value copied from an old compose file will shrink the Redis pool.

## [4.0.0] - 2026-06-18

Completes the Redis → ClickHouse per-pattern metadata migration and fixes a metadata-loss regression.

### Fixed
- **Metadata loss on rapid re-learn (regression)**: The `patterns_metadata` ReplacingMergeTree used `updated_at DateTime` (1-second resolution) as both the engine version and the `argMax` read tiebreaker. Same-second learn→re-learn produced tied versions, so reads/merges could return a stale row — silently dropping emotive rolling-window merges, metadata set-union accumulation, and finalize-training metric updates. Now uses a strictly-monotonic `version UInt64` (`time.time_ns()`).

### Changed
- **Metadata version column**: `patterns_metadata` now has a `version UInt64` column used as `ReplacingMergeTree(version)` and `argMax(field, version)`; `updated_at` downgraded to informational `DateTime64(3)`.
- **Metadata write durability**: per-pattern metadata writes now use `wait_for_async_insert=1` (low volume) for immediate read-after-write visibility.
- `MetadataRouter` is now ClickHouse-only (frequency still merged from Redis).

### Removed (BREAKING)
- **`KATO_METADATA_*` configuration parameters** removed (`KATO_METADATA_DUAL_WRITE`, `KATO_METADATA_READ_FROM`, `KATO_METADATA_READ_VERIFY`); these rollout flags are now no-ops. ClickHouse is the sole store for per-pattern metadata.
- Dead Redis metadata methods (`write_metadata`, `get_metadata`, `get_metadata_batch`, `write_precomputed_metrics_batch`, `get_precomputed_metrics_batch`); frequency and symbol-stats methods retained.
- Migration scripts `scripts/backfill_pattern_metadata.py` and `scripts/delete_moved_redis_keys.py`, and migration-specific tests.

### Migration
- **Required**: the `kato.patterns_metadata` table must be recreated with the new schema (it gains a `version UInt64` column and switches the engine version column from `updated_at` to `version`). The column cannot be altered in place. Drop and recreate the table (`init.sql` updated; `_ensure_patterns_metadata_table` recreates on startup if absent).

## [3.x Unreleased backlog]

### Removed
- **MongoDB Dead Code**: Removed `connection_pool.py`, `MongoDBConfig`, `DatabaseManager`, and pymongo imports
- **MongoDB Fallback Logic**: Hybrid architecture (ClickHouse + Redis) is now the only mode; no MongoDB fallback

### Changed
- Default `KATO_ARCHITECTURE_MODE` changed from `mongodb` to `hybrid`
- `update_pattern()` and `delete_pattern()` now use ClickHouse/Redis instead of MongoDB APIs

### Documentation
- Fixed README.md: updated container tags (v2.0.0 → v3.4.0), test counts (185 → 445+), broken doc links
- Fixed ARCHITECTURE_DIAGRAM.md: single instance on port 8000, correct ClickHouse columns, added FilterPipelineExecutor
- Updated MODE_SWITCHING.md: removed MongoDB mode, hybrid is the only architecture
- Updated known-issues.md: refreshed test counts and removed stale September 2025 issues

## [3.4.0] - 2026-03-15

### Added
- **Database Authentication**: Optional authentication support for ClickHouse, Redis, and Qdrant

### Fixed
- Prevent empty Qdrant API key from blocking all vector operations

## [3.3.1] - 2026-03-10

### Fixed
- Minor stability improvements

## [3.3.0] - 2026-02-20

### Added
- **Redis OOM Protection**: Comprehensive memory monitoring and Redis protection
- **Manager Enhancements**: Memory monitoring command for kato-manager.sh
- **Request Limit**: Increased uvicorn request limit from 10k to 100k for training workloads

### Fixed
- Use `_run_async_in_sync` for vector sync wrappers to prevent event loop crash
- Recreate ClickHouse schema after clean-data command

## [3.2.1] - 2026-01-28

### Fixed
- Prevent ClickHouse system log bloat causing memory exhaustion

### Added
- Semantic version display in kato-manager.sh status command

## [3.2.0] - 2026-01-15

### Added
- **Single-Symbol Predictions**: 1+ STM prediction support with fast path optimization (previously required 2+ symbols)

### Fixed
- Remove DEBUG prefixes from production INFO-level logs

## [3.1.2] - 2025-12-20

### Fixed
- Remove DEBUG prefixes from production INFO-level logs

## [3.1.1] - 2025-12-16

### Fixed
- Resolve critical deployment configuration bugs for fresh installations
- Auto-create Docker network in deployment package

## [3.1.0] - 2025-12-12

### Added
- **Fuzzy Token Matching**: Token-level similarity matching with configurable threshold (0.0-1.0)
  - Uses RapidFuzz for 5-10x faster similarity calculation vs difflib
  - Configurable via `fuzzy_token_threshold` parameter (default: 0.0, disabled)
  - New `anomalies` field in predictions tracking fuzzy matches with similarity scores
  - Handles typos, misspellings, and minor token variations
  - Recommended threshold: 0.85 for balanced fuzzy matching
  - Complete documentation across 9 documentation files

### Changed
- Removed exception masking in metric calculations for better error visibility

### Documentation
- Updated reference docs: configuration-vars.md, session-configuration.md, prediction-object.md
- Updated API docs: api/configuration.md, api/predictions.md
- Updated research docs: pattern-matching.md
- Updated user docs: configuration.md, predictions.md

## [3.0.2] - 2025-11-13

### Added
- Container image versioning with semantic version tags
- OCI-compliant image labels for metadata
- `build-and-push.sh` script for automated multi-tag builds
- `bump-version.sh` utility for version management
- CHANGELOG.md for version history tracking
- RELEASING.md for release process documentation

### Changed
- Standardized version to 3.0.2 across all files (pyproject.toml, setup.py, __init__.py)
- Enhanced Dockerfile with version build arguments

## [2.0.0] - 2025-10-31

### Added
- **GPU Optimization Foundation**: CUDA-accelerated pattern matching with cuPy integration
- **Token-level Pattern Matching**: Configurable matching mode with exact difflib compatibility
- **Standalone Deployment Package**: Pre-built container images for simplified deployment
- **Session Auto-Extension**: Sliding window session expiration for long-running tasks
- **WebSocket Event Notifications**: Real-time session monitoring and updates
- **Session Isolation**: Complete STM isolation per user session with Redis-backed state
- **Write Guarantees**: MongoDB majority write concern to prevent data loss

### Changed
- **FastAPI Architecture**: Direct embedding of KATO processor (removed REST/ZMQ complexity)
- **Vector Database**: Migrated from linear search to Qdrant (10-100x performance improvement)
- **HTTP Client**: Migrated from aiohttp to httpx for 100% reliable concurrent requests
- **Configuration Optimization**: Tuned for hierarchical training workloads

### Fixed
- Broken performance benchmark in RapidFuzz unit tests
- KATO_SERVICES_RUNNING gate interference in RapidFuzz tests
- Prediction computation when `process_predictions=False`
- Missing asyncio import in sessions endpoint
- Session expiration during long-running training operations
- Race condition in session lock creation causing lost observations
- Event alignment for missing/extras fields in predictions
- Resource cleanup on processor eviction
- Missing trace_context context manager causing ImportError

### Performance
- 3.57x throughput improvement
- 72% latency reduction
- Comprehensive CPU optimizations
- Connection retry logic for improved reliability
- Optimized session storage (TTL-only updates to prevent race conditions)

### Documentation
- Documented observe_sequence emotives and metadata placement behavior
- Comprehensive logging technical debt cleanup
- Enhanced API endpoint documentation

## [1.0.0] - 2024-09-15

### Added
- Initial public release
- Core KATO processor with deterministic learning
- MongoDB pattern storage with SHA1-based pattern identification
- Basic vector storage with linear search
- FastAPI service with core endpoints
- Multi-modal support (strings, vectors, emotives)
- Temporal prediction with past/present/future segmentation
- Auto-learning modes (CLEAR and ROLLING)
- Docker Compose deployment with MongoDB, Redis, and Qdrant

### Features
- Deterministic pattern learning and recall
- Emotive context tracking with rolling windows
- Pattern metadata with set-union accumulation
- Short-term and long-term memory architecture
- Configurable recall thresholds
- Pattern frequency tracking
- Session-based configuration

---

## Version History

- **3.4.0** (2026-03-15): Database authentication support
- **3.3.0** (2026-02-20): Redis OOM protection, memory monitoring
- **3.2.0** (2026-01-15): Single-symbol predictions, ClickHouse memory fix
- **3.1.0** (2025-12-12): Fuzzy token matching with RapidFuzz
- **3.0.2** (2025-11-13): Container image versioning
- **2.0.0** (2025-10-31): Major architecture modernization, GPU support, performance optimizations
- **1.0.0** (2024-09-15): Initial public release

---

## Upgrade Notes

### Upgrading to 2.0.0

**Breaking Changes:**
- API endpoint migration to session-based architecture
- FastAPI direct embedding (removed REST/ZMQ services)
- Vector database change from custom implementation to Qdrant

**Migration Steps:**
1. Update docker compose.yml to use new service configuration
2. Migrate existing patterns to Qdrant (migration script provided)
3. Update client code to use session-based endpoints
4. Review and update configuration for new defaults

**Compatibility:**
- Automatic session middleware provides backward compatibility for non-session endpoints
- Existing pattern data can be migrated without loss

---

## Contributing

When adding entries to the CHANGELOG:
1. Add unreleased changes under `[Unreleased]` section
2. Categorize changes: Added, Changed, Deprecated, Removed, Fixed, Security, Performance, Documentation
3. Use present tense ("Add feature" not "Added feature")
4. Reference issue numbers when applicable
5. On release, move `[Unreleased]` entries to new version section with date
