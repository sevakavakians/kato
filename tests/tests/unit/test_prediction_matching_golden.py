"""
Golden-output and equivalence tests for the searcher's candidate matching.

PatternSearcher.causalBeliefAsync can match candidates three ways: a thread
pool running RapidFuzz (the default), a process pool
(PROCESS_POOL_CANDIDATE_THRESHOLD > 0) and difflib (KATO_USE_FAST_MATCHING
false). Each used to carry its own copy of the threshold check and the hand-off
to extract_prediction_info, so a fix to one could miss the others.

Two guarantees are pinned here, in process and without services (ClickHouse is
a stub that serves a fixed corpus; Redis is absent):

1. Golden output. For a matrix of matcher x matching mode x recall_threshold
   x STM x affinity weights, every returned prediction is serialised in full
   (every field, every value) and its digest is compared with
   tests/tests/unit/data/prediction_matching_golden.json. Any change to what
   the searcher returns fails here, and the failure names the patterns whose
   prediction changed.

2. Equivalence. The thread and process-pool matchers return the same
   predictions for the same input.

The process-pool matcher runs its real worker function, _process_batch_worker,
but in-process: starting interpreters for every case would take minutes and
tests nothing the worker logic does not. One test runs it in a real process
pool, to prove the worker still pickles.

Regenerate the golden file only for an intended change, and say why in the
commit:

    KATO_REGENERATE_GOLDEN=1 PYTHONPATH="$PWD:$PWD/tests" \\
        venv/bin/python -m pytest tests/tests/unit/test_prediction_matching_golden.py
"""

import concurrent.futures
import hashlib
import json
import os
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from kato.searches import pattern_search
from kato.searches.pattern_search import PatternSearcher

GOLDEN_PATH = Path(__file__).parent / 'data' / 'prediction_matching_golden.json'
REGENERATE = os.environ.get('KATO_REGENERATE_GOLDEN') == '1'

# Small enough that every request spans several batches, so batching and the
# merge of batch results are exercised.
BATCH_SIZE = 7
MAX_WORKERS = 4

MATCHERS = ('thread', 'process', 'difflib')
MODES = ('token', 'char')
THRESHOLDS = (0.1, 0.3, 0.6)

STMS = {
    'two_events': [['a1'], ['b2']],
    'multi_symbol_events': [['a1', 'c3'], ['d4'], ['e5', 'f6']],
    'repeated_symbols': [['a1'], ['a1'], ['b2'], ['a1']],
    'with_unknown_symbols': [['a1', 'zz'], ['qq'], ['c3']],
    'long': [['a1'], ['b2'], ['c3'], ['d4'], ['e5'], ['f6'], ['g7'], ['h8']],
    'no_overlap': [['nope1'], ['nope2']],
}

WEIGHTS = {
    'none': None,
    'affinity': {'a1': 2.0, 'b2': 0.5, 'c3': 1.5, 'd4': 0.05, 'zz': 3.0},
}


def _corpus():
    """A fixed corpus: multi-symbol events, repeats, shared symbols, mixed lengths."""
    rng = random.Random(20261202)
    vocab = ['a1', 'b2', 'c3', 'd4', 'e5', 'f6', 'g7', 'h8', 'i9', 'j10']
    rows = []
    for i in range(48):
        events = []
        for _ in range(rng.randint(2, 7)):
            events.append(sorted(rng.sample(vocab, rng.randint(1, 3))))
        length = sum(len(e) for e in events)
        rows.append((f'p{i:03d}', events, length))
    # Hand-written cases the generator may miss.
    rows.append(('exact_two', [['a1'], ['b2']], 2))
    rows.append(('repeats', [['a1'], ['a1'], ['b2'], ['a1'], ['c3']], 5))
    rows.append(('disjoint', [['x1'], ['x2'], ['x3']], 3))
    return rows


class _StubResult:
    column_names = ['name', 'pattern_data', 'length']

    def __init__(self, rows):
        self.result_rows = rows


class _StubClickHouse:
    """Serves the whole corpus for any query.

    The recall bound may only remove candidates the scorer rejects, so serving
    every row (a superset of any bounded result) yields the same predictions.
    """

    def __init__(self, rows):
        self.rows = rows

    def query(self, query, parameters=None):
        return _StubResult(self.rows)


class _InProcessPool(concurrent.futures.ThreadPoolExecutor):
    """Stands in for ProcessPoolExecutor; records which function it was given."""

    submitted = []

    def __init__(self, max_workers=None):
        super().__init__(max_workers=max_workers)

    def submit(self, fn, /, *args, **kwargs):
        _InProcessPool.submitted.append(fn)
        return super().submit(fn, *args, **kwargs)


def _make_searcher(mode, threshold, matcher, monkeypatch, real_process_pool=False):
    difflib = matcher in ('difflib', 'process_difflib')
    pooled = matcher in ('process', 'process_difflib')
    monkeypatch.setenv('KATO_USE_FAST_MATCHING', 'false' if difflib else 'true')
    monkeypatch.setenv('KATO_USE_BLOOM_FILTER', 'false')
    monkeypatch.setenv('KATO_USE_REDIS_CACHE', 'false')
    monkeypatch.setattr(
        pattern_search, 'PROCESS_POOL_CANDIDATE_THRESHOLD', 1 if pooled else 0)
    if pooled and not real_process_pool:
        monkeypatch.setattr(concurrent.futures, 'ProcessPoolExecutor', _InProcessPool)
    config = SimpleNamespace(
        filter_pipeline=[],
        enable_filter_metrics=False,
        fuzzy_token_threshold=0.0,
    )
    return PatternSearcher(
        kb_id='test_golden',
        max_predictions=100,
        recall_threshold=threshold,
        session_config=config,
        clickhouse_client=_StubClickHouse(_corpus()),
        redis_client=None,
        use_token_matching=(mode == 'token'),
    )


def _round_floats(value):
    """Round every float to 12 significant digits, recursively.

    Python 3.12 made sum() of floats compensated, so a weighted sum can differ
    in its last bit between interpreters. The digests must pin what the
    searcher computes, not which Python summed it.
    """
    if isinstance(value, float):
        return float(f'{value:.12g}')
    if isinstance(value, dict):
        return {k: _round_floats(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_round_floats(v) for v in value]
    return value


def _digest(predictions):
    """{pattern name: digest of the whole prediction} for a prediction list.

    Keyed by name because the searcher's own order is by potential with
    arrival order breaking ties, and arrival order across pool workers is not
    stable. Floats are rounded first (see _round_floats).
    """
    out = {}
    for prediction in predictions:
        canonical = json.dumps(_round_floats(dict(prediction)), sort_keys=True, default=repr)
        out[prediction['name']] = hashlib.sha256(canonical.encode()).hexdigest()[:16]
    return out


async def _run(mode, threshold, matcher, stm, weights, monkeypatch, real_process_pool=False):
    if matcher in ('thread', 'process') and not pattern_search.RAPIDFUZZ_AVAILABLE:
        # Without RapidFuzz these matchers fall back to difflib, so their
        # golden digests (made with RapidFuzz) would fail for a reason the
        # mismatch report cannot name.
        pytest.skip('rapidfuzz is not installed; the fast-matcher cases need it')
    searcher = _make_searcher(mode, threshold, matcher, monkeypatch, real_process_pool)
    searcher.affinity_weights = weights
    state = [symbol for event in stm for symbol in event]
    predictions = await searcher.causalBeliefAsync(
        state, [], stm, MAX_WORKERS, BATCH_SIZE)
    return _digest(predictions)


def _describe_mismatch(got, want):
    changed = sorted(n for n in set(got) & set(want) if got[n] != want[n])
    return (f'added={sorted(set(got) - set(want))} '
            f'removed={sorted(set(want) - set(got))} changed={changed}')


def _case_id(matcher, mode, threshold, stm_name, weights_name):
    return f'{matcher}|{mode}|{threshold}|{stm_name}|{weights_name}'


CASES = [
    (matcher, mode, threshold, stm_name, weights_name)
    for matcher in MATCHERS
    for mode in MODES
    for threshold in THRESHOLDS
    for stm_name in STMS
    for weights_name in WEIGHTS
]


@pytest.fixture(scope='module')
def golden():
    if REGENERATE:
        data = {}
        yield data
        GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN_PATH.write_text(json.dumps(data, indent=1, sort_keys=True) + '\n')
        return
    yield json.loads(GOLDEN_PATH.read_text())


@pytest.mark.parametrize('matcher,mode,threshold,stm_name,weights_name', CASES)
async def test_matching_output_matches_golden(
        matcher, mode, threshold, stm_name, weights_name, golden, monkeypatch):
    _InProcessPool.submitted.clear()
    got = await _run(mode, threshold, matcher, STMS[stm_name], WEIGHTS[weights_name], monkeypatch)
    if matcher == 'process':
        # The case must really have gone through the process-pool worker.
        assert _InProcessPool.submitted
        assert set(_InProcessPool.submitted) == {pattern_search._process_batch_worker}
    key = _case_id(matcher, mode, threshold, stm_name, weights_name)
    if REGENERATE:
        golden[key] = got
        return
    assert key in golden, f'no golden entry for {key}; regenerate deliberately'
    assert got == golden[key], _describe_mismatch(got, golden[key])


@pytest.mark.skipif(REGENERATE, reason='the golden file is being rewritten')
def test_golden_cases_produce_predictions():
    """Guard against a golden file that only pins empty lists."""
    data = json.loads(GOLDEN_PATH.read_text())
    non_empty = [key for key, value in data.items() if value]
    assert len(non_empty) > len(data) // 2
    assert set(data) == {_case_id(*case) for case in CASES}


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('threshold', THRESHOLDS)
@pytest.mark.parametrize('stm_name', list(STMS))
@pytest.mark.parametrize('weights_name', list(WEIGHTS))
async def test_thread_and_process_matchers_agree(
        mode, threshold, stm_name, weights_name, monkeypatch):
    # The process-pool worker once dropped the affinity weights, so
    # weighted_similarity was None there and set under the thread pool.
    thread = await _run(mode, threshold, 'thread', STMS[stm_name], WEIGHTS[weights_name], monkeypatch)
    process = await _run(mode, threshold, 'process', STMS[stm_name], WEIGHTS[weights_name], monkeypatch)
    assert thread == process, _describe_mismatch(process, thread)


async def test_process_pool_worker_runs_in_a_real_process_pool(monkeypatch):
    """The worker must stay picklable; the in-process stand-in cannot show that."""
    stm = STMS['multi_symbol_events']
    thread = await _run('token', 0.1, 'thread', stm, None, monkeypatch)
    process = await _run('token', 0.1, 'process', stm, None, monkeypatch,
                         real_process_pool=True)
    assert thread
    assert process == thread


async def test_target_class_candidates_is_rejected(monkeypatch):
    """Restricting matching to named patterns is unsupported, and says so.

    Before, it raised only while the pattern cache was empty and otherwise
    matched just the named patterns. It must now raise either way, never turn
    into a silent full match.
    """
    searcher = _make_searcher('token', 0.1, 'thread', monkeypatch)
    searcher.assignNewlyLearnedToWorkers(0, 'exact_two', ['a1', 'b2'])
    assert searcher.patterns_count > 0
    with pytest.raises(RuntimeError, match='target_class_candidates'):
        await searcher.causalBeliefAsync(['a1', 'b2'], ['exact_two'], [['a1'], ['b2']])


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('stm_name', ['multi_symbol_events', 'repeated_symbols'])
async def test_process_pool_honours_difflib_setting(mode, stm_name, monkeypatch):
    """With KATO_USE_FAST_MATCHING false the process pool scores with difflib too.

    Its worker used to score with RapidFuzz whenever it was installed.
    """
    _InProcessPool.submitted.clear()
    process = await _run(mode, 0.1, 'process_difflib', STMS[stm_name], WEIGHTS['affinity'], monkeypatch)
    assert set(_InProcessPool.submitted) == {pattern_search._process_batch_worker}
    thread = await _run(mode, 0.1, 'difflib', STMS[stm_name], WEIGHTS['affinity'], monkeypatch)
    assert thread
    assert process == thread, _describe_mismatch(process, thread)


class _BatchFailure(Exception):
    pass


@pytest.mark.parametrize('matcher', ['thread', 'process', 'difflib'])
async def test_a_failing_batch_fails_the_request(matcher, monkeypatch):
    """One batch raising must fail the request, not drop that batch's patterns.

    The pools used to log the error and return the other batches' matches, so
    the request succeeded with predictions silently missing.
    """
    real_match_batch = pattern_search._match_batch

    def failing_match_batch(state, items, *args):
        if any(pattern_id == 'exact_two' for pattern_id, _ in items):
            raise _BatchFailure('batch holding exact_two failed')
        return real_match_batch(state, items, *args)

    _InProcessPool.submitted.clear()
    searcher = _make_searcher('token', 0.1, matcher, monkeypatch)
    monkeypatch.setattr(pattern_search, '_match_batch', failing_match_batch)
    stm = STMS['two_events']
    with pytest.raises(_BatchFailure, match='exact_two'):
        await searcher.causalBeliefAsync(['a1', 'b2'], [], stm, MAX_WORKERS, BATCH_SIZE)
    if matcher == 'process':
        assert set(_InProcessPool.submitted) == {pattern_search._process_batch_worker}


def test_collect_batch_results_cancels_unstarted_batches():
    """After the first failure, batches that have not started are not run."""
    failed = concurrent.futures.Future()
    failed.set_exception(_BatchFailure('boom'))
    pending = concurrent.futures.Future()
    with pytest.raises(_BatchFailure):
        pattern_search._collect_batch_results([failed, pending])
    assert pending.cancelled()


def test_collect_batch_results_merges_every_batch():
    futures = []
    for batch in (['a'], ['b', 'c'], []):
        future = concurrent.futures.Future()
        future.set_result(batch)
        futures.append(future)
    assert sorted(pattern_search._collect_batch_results(futures)) == ['a', 'b', 'c']
