# KATO Performance Benchmarks

This directory contains performance benchmarking tools for KATO pattern matching.

---

## Available Benchmarks

1. **test_service_scaling.py** - End-to-end prediction latency over the HTTP API, by corpus size. **Start here when judging a change to the prediction path.**
2. **bottleneck_runner.py** - In-process timing breakdown of the learn and predict paths
3. **ranking/** - Which `rank_sort_algo` to use: accuracy of every ranking key over the HTTP API, with a report. **Start here when choosing a ranking key or judging a change to a prediction metric.**
4. **variation_learning/** - A study, in process: what would change if a learn looked at the node first, and kept a near copy of a stored pattern as a difference from it. KATO has no such feature.

---

## Ranking (accuracy, end to end)

`benchmarks/ranking/` asks a running instance held-out next-event queries on
generated data and on seven public data sets, and records what each of the 20
ranking keys would have put on top. It needs only the standard library.

```bash
./start.sh start                                  # the service must be running

python -m benchmarks.ranking.run --suite smoke    # a couple of minutes, no downloads
python -m benchmarks.ranking.run                  # the guide suite
python -m benchmarks.ranking.report               # a docs page and an interactive report
```

The guide suite's results, measured on a running instance, are in
[docs/reference/ranking-benchmark.md](../docs/reference/ranking-benchmark.md).

It writes only to nodes named `rankbench_...` and clears each afterwards. See
[ranking/README.md](ranking/README.md) for what it measures, the data sets and
their licences, and the result files.

---

## Gated learning and variation patterns (a study, in process)

`benchmarks/variation_learning/` studies a possible feature. A learn stores the
short-term memory as a pattern whatever the node already holds; the harness
asks which value, read from a prediction of the STM against the node, says that
a stored pattern already explains it, and what it costs to leave the STM out or
to keep it as a difference from that pattern. It calls KATO's own matcher and
scores on a node kept in dicts, so it needs no service and changes nothing in
`kato/`.

```bash
python -m benchmarks.variation_learning.run        # about three quarters of an hour on two cores
python -m benchmarks.variation_learning.report     # notes.md, built from the result files
```

Three runs are kept: generated data in
[results/variation_learning/pilot/notes.md](results/variation_learning/pilot/notes.md),
nine public data sets in
[results/variation_learning/real/notes.md](results/variation_learning/real/notes.md),
which also asks what a node could send up to a node that learns from it, and
on the same data sets what a design of the feature has to know in
[results/variation_learning/design/notes.md](results/variation_learning/design/notes.md).
One experiment of the third run sizes KATO's rows in an in-process ClickHouse
(the `chdb` package, which is not one of KATO's requirements).
See [variation_learning/README.md](variation_learning/README.md) for what is
measured and what the harness cannot tell.

---

## Service Scaling (end to end)

`test_service_scaling.py` measures what a client actually waits for — uvicorn,
the session layer, the filter pipeline, matching, metrics and ranking — rather
than driving `PatternProcessor` in-process like the other benchmarks. It is the
harness that showed the per-request `ProcessPoolExecutor` cost 3378 ms where the
thread pool cost 1231 ms, for byte-identical output.

```bash
./start.sh                                    # the service must be running

python -m benchmarks.test_service_scaling                      # default tiers 500/2000/6000
python -m benchmarks.test_service_scaling --tiers 500,2000     # smaller/faster
python -m benchmarks.test_service_scaling --keep               # leave the corpus for the next run
python -m benchmarks.test_service_scaling --rebuild            # clear first

# Compare against a previous run — this is the point of the tool
python -m benchmarks.test_service_scaling \
    --baseline benchmarks/results/service_scaling_<id>.json
```

Each run writes `benchmarks/results/service_scaling_<timestamp>.json` and, by
default, clears the corpus it built. `--keep` makes a repeat run much faster,
since the loader only tops the corpus up to the requested tier.

### What it reports, and why those three numbers

| column | what it times |
|---|---|
| `scan` | the exact unfiltered `SELECT` that `FilterPipelineExecutor._get_all_patterns` issues, which is the default path because `filter_pipeline` defaults to `[]` |
| `meta/chunk` | one `patterns_metadata` lookup of `PATTERN_NAMES_PER_STATEMENT` names — the prediction path issues one per chunk of matched patterns, so multiply, don't read it as a total |
| `predict` | `GET /sessions/{id}/predictions`, end to end, median of 12 samples after a warm-up |

Splitting them out settles where the time goes. Measured 2026-09-16 at 6000
patterns with everything matching: scan ~12 ms (1%), metadata ~430 ms across 12
chunks (35%), matching and metrics the remaining ~57%. **The full-corpus scan is
not the bottleneck**, which is the assumption this benchmark exists to keep
honest.

### Reference numbers

Committed baseline: `benchmarks/results/service_scaling_baseline.json` (KATO
5.1.2, local Docker stack). Hardware varies — compare a run against a run you
took yourself on the same machine, not against these absolutes.

### Why loading uses `process_predictions: false`

With predictions on (the default), every observe runs a full-corpus prediction,
so building a corpus is O(N²). At ~700 patterns that had collapsed to roughly 8
patterns/min across 8 concurrent writers; with predictions off it is ~950/min.
That is why the older `bottleneck_*` results in this directory stop at 100
patterns — larger tiers were impractical to build, not uninteresting.

---

## Troubleshooting

**ClickHouse connection errors:**
```bash
# Check services
docker ps | grep clickhouse

# Start services
./start.sh start
```

## Adding New Benchmarks

1. Create the benchmark file: `benchmarks/my_benchmark.py`
2. Save results to `benchmarks/results/` with timestamps
3. Update this README

## See Also

- `CLAUDE.md` - KATO project documentation
