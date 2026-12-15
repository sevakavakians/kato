"""KATO monitoring: what each worker records, and the numbers every worker reports.

- recorder: lock-free, per-process recording (counters, histograms, levels)
- instrument: store-call wrappers (ClickHouse, Redis) and timing helpers
- aggregator: exactly-once cross-worker aggregation in Redis
- monitor: the per-process loop (drain, resource samples, flush)
- reports: the monitoring routes' responses

Import the submodule you need; this package imports nothing itself, so the
hot paths can import the recorder without pulling in the rest.
"""
