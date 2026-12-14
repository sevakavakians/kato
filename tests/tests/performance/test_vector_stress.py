#!/usr/bin/env python3
"""
Stress tests for vector observations: timing is reported, correctness is asserted.

What KATO does with an observed vector (session default vector_event_mode
'neighbors_plus_self', vector_search_limit 3): the vectors of one observation
are summed into one percept vector, named VCTR|<hash>, and staged; its event
gets that name plus the names of its nearest stored vectors (cosine), at most
`vector_search_limit` of them. A learn stores the staged vectors in the node's
Qdrant collection, whose dimension is fixed by the first vector stored.
"""

import math
import os
import random
import statistics
import sys
import time

import pytest
import requests

# Add path for fixtures
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from fixtures.kato_fixtures import kato_fixture as kato_fixture  # the fixture, by name

from kato.config.session_config import DEFAULT_VECTOR_SEARCH_LIMIT

# Nearest stored vectors added to an observed vector's event.
SEARCH_LIMIT = DEFAULT_VECTOR_SEARCH_LIMIT


def generate_random_vector(dim: int = 4) -> list[float]:
    """Generate a random vector of specified dimensions"""
    return [random.random() for _ in range(dim)]


def timed(method, *args, **kwargs):
    """Time any method call and return (result, elapsed_time)"""
    start = time.time()
    result = method(*args, **kwargs)
    elapsed = time.time() - start
    return result, elapsed


def observe_vector(kato_fixture, vector: list[float], label: str):
    """Observe a vector with timing"""
    observation = {
        'strings': [label],
        'vectors': [vector],
        'emotives': {'confidence': random.random()}
    }
    return timed(kato_fixture.observe, observation)


def learn_model(kato_fixture):
    """Trigger learning with timing"""
    return timed(kato_fixture.learn)


def get_predictions(kato_fixture):
    """Get predictions with timing"""
    return timed(kato_fixture.get_predictions)


def vector_symbols(event: list[str]) -> list[str]:
    """The VCTR| symbols of one STM event."""
    return sorted(s for s in event if s.startswith('VCTR|'))


def bare(pattern_name: str) -> str:
    """A pattern name without its display prefix (learn returns PTRN|<hash>)."""
    return pattern_name.removeprefix('PTRN|')


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def only_event(kato_fixture) -> list[str]:
    """The single event in STM."""
    stm = kato_fixture.get_stm()
    assert len(stm) == 1, stm
    return stm[0]


def test_vector_performance(kato_fixture):
    """Vectors of several dimensions are observed, learned and searched."""
    print("\n1. PERFORMANCE TEST")
    print("=" * 50)

    # Test different vector sizes
    vector_sizes = [4, 16, 64, 128, 256]

    for size in vector_sizes:
        print(f"\nTesting {size}-dimensional vectors...")
        # A fresh node per size: a node's vectors share one dimension (its
        # Qdrant collection is created with the first one), and a vector of
        # another dimension is rejected with 400.
        kato_fixture.clear_all_memory()

        observe_times = []
        num_vectors = 50

        # Observe multiple vectors
        for i in range(num_vectors):
            vector = generate_random_vector(size)
            result, elapsed = observe_vector(kato_fixture, vector, f"vec_{size}_{i}")
            assert result['status'] == 'observed', result
            observe_times.append(elapsed)
        assert len(kato_fixture.get_stm()) == num_vectors

        # Learn model
        pattern_name, learn_time = learn_model(kato_fixture)
        assert pattern_name.startswith('PTRN|'), pattern_name

        # A new vector's event holds its own name and its nearest stored
        # vectors, all of which belong to the one learned pattern.
        kato_fixture.clear_stm()
        observe_vector(kato_fixture, generate_random_vector(size), "test")
        assert len(vector_symbols(only_event(kato_fixture))) == 1 + SEARCH_LIMIT
        predictions, predict_time = get_predictions(kato_fixture)
        assert {bare(p['name']) for p in predictions} <= {bare(pattern_name)}

        # Report results
        avg_observe = statistics.mean(observe_times)
        print(f"  Observe time: {avg_observe*1000:.2f}ms avg")
        print(f"  Learn time:   {learn_time*1000:.2f}ms")
        print(f"  Predict time: {predict_time*1000:.2f}ms")


def test_vector_scalability(kato_fixture):
    """Nearest-neighbour search keeps working as a node's vectors grow to 860."""
    print("\n2. SCALABILITY TEST")
    print("=" * 50)

    # Clear memory
    kato_fixture.clear_all_memory()

    vector_counts = [10, 50, 100, 200, 500]
    vector_dim = 16
    learned = set()

    for count in vector_counts:
        print(f"\nTesting with {count} vectors...")
        kato_fixture.clear_stm()

        start_batch = time.time()

        # Observe batch of vectors
        for i in range(count):
            vector = generate_random_vector(vector_dim)
            result, _ = observe_vector(kato_fixture, vector, f"batch_{count}_{i}")
            assert result['status'] == 'observed', result

        batch_time = time.time() - start_batch
        assert len(kato_fixture.get_stm()) == count

        # Learn and measure
        pattern_name, learn_time = learn_model(kato_fixture)
        assert pattern_name.startswith('PTRN|'), pattern_name
        assert bare(pattern_name) not in learned, "random batches must learn distinct patterns"
        learned.add(bare(pattern_name))

        # Test search performance
        search_times = []
        for _ in range(10):
            kato_fixture.clear_stm()
            test_vector = generate_random_vector(vector_dim)
            observe_vector(kato_fixture, test_vector, "search_test")
            assert len(vector_symbols(only_event(kato_fixture))) == 1 + SEARCH_LIMIT
            predictions, search_time = get_predictions(kato_fixture)
            assert {bare(p['name']) for p in predictions} <= learned
            search_times.append(search_time)

        avg_search = statistics.mean(search_times)

        print(f"  Total observe time: {batch_time:.2f}s")
        print(f"  Learn time:         {learn_time:.2f}s")
        print(f"  Avg search time:    {avg_search*1000:.2f}ms")
        print(f"  Vectors/second:     {count/batch_time:.1f}")


def test_vector_accuracy(kato_fixture):
    """An observed vector's event names exactly its nearest stored vectors (cosine)."""
    print("\n3. ACCURACY TEST")
    print("=" * 50)

    # Clear memory
    kato_fixture.clear_all_memory()

    # Create known vectors with specific patterns
    base_vectors = [
        ([1, 0, 0, 0], "x_axis"),
        ([0, 1, 0, 0], "y_axis"),
        ([0, 0, 1, 0], "z_axis"),
        ([0, 0, 0, 1], "w_axis"),
        ([1, 1, 0, 0], "xy_plane"),
        ([0, 1, 1, 0], "yz_plane"),
        ([1, 0, 0, 1], "xw_plane"),
    ]

    print("\nObserving base vectors...")
    for vector, label in base_vectors:
        result, _ = observe_vector(kato_fixture, vector, label)
        assert result['status'] == 'observed', result

    # Nothing is stored yet, so each event is just its vector's name and label.
    name_of = {}
    for event, (_, label) in zip(kato_fixture.get_stm(), base_vectors, strict=True):
        (name,) = vector_symbols(event)
        assert event == [name, label]
        name_of[label] = name
    assert len(set(name_of.values())) == len(base_vectors)

    pattern_name, _ = learn_model(kato_fixture)
    assert pattern_name.startswith('PTRN|'), pattern_name

    # Test similar vectors
    test_cases = [
        ([0.9, 0.1, 0, 0], "x_axis"),      # Should match x_axis
        ([0.1, 0.9, 0.1, 0], "y_axis"),    # Should match y_axis
        ([0.7, 0.7, 0, 0], "xy_plane"),    # Should match xy_plane
    ]

    print("\nTesting similarity matching...")
    for test_vector, expected in test_cases:
        ranked = sorted(base_vectors, key=lambda vl, tv=test_vector: -cosine(tv, vl[0]))
        assert ranked[0][1] == expected
        nearest = {name_of[label] for _, label in ranked[:SEARCH_LIMIT]}

        kato_fixture.clear_stm()
        observe_vector(kato_fixture, test_vector, "test")
        event = only_event(kato_fixture)
        symbols = set(vector_symbols(event))

        # Its own name plus exactly the SEARCH_LIMIT nearest base vectors.
        assert len(symbols) == 1 + SEARCH_LIMIT, event
        assert nearest <= symbols, f"{test_vector}: expected neighbours {nearest}, event {event}"
        assert 'test' in event

        predictions, _ = get_predictions(kato_fixture)
        assert bare(pattern_name) in [bare(p['name']) for p in predictions]
        print(f"  ✓ {test_vector[:2]}... nearest is {expected}")


def test_vector_persistence(kato_fixture):
    """Patterns learned in successive cycles stay stored and distinct."""
    print("\n4. PERSISTENCE TEST")
    print("=" * 50)

    # Clear memory
    kato_fixture.clear_all_memory()

    models_created = []
    vectors_per_cycle = 10
    num_cycles = 5

    print(f"\nRunning {num_cycles} learning cycles...")

    for cycle in range(num_cycles):
        print(f"\nCycle {cycle + 1}:")

        # Add new vectors
        for i in range(vectors_per_cycle):
            vector = generate_random_vector(8)
            result, _ = observe_vector(kato_fixture, vector, f"cycle_{cycle}_vec_{i}")
            assert result['status'] == 'observed', result

        # Learn model
        pattern_name, learn_time = learn_model(kato_fixture)
        assert pattern_name.startswith('PTRN|'), pattern_name
        models_created.append(pattern_name)
        print(f"  Created model: {pattern_name[:30]}...")
        print(f"  Learn time: {learn_time*1000:.2f}ms")

        # Clear short-term memory for next cycle
        kato_fixture.clear_short_term_memory()

    assert len(set(models_created)) == num_cycles, "every cycle must learn a distinct pattern"

    # Every pattern is still stored after the later cycles, learned once, with
    # one event per observed vector.
    for name in models_created:
        stored = kato_fixture.get_pattern(name)
        assert stored is not None, f"{name} is no longer stored"
        pattern = stored['pattern']
        assert len(pattern['pattern_data']) == vectors_per_cycle, pattern
        assert pattern['frequency'] == 1, pattern


@pytest.mark.parametrize('label,vectors', [
    ('zero_vector', [[0.0] * 10]),
    ('large_vector', [[0.5] * 1000]),
    ('negative_vector', [[-1.0, 0.5, -0.5, 1.0]]),
    ('multi_vector', [[1, 0, 0], [0, 1, 0], [0, 0, 1]]),
])
def test_vector_edge_cases(kato_fixture, label, vectors):
    """Unusual but valid vectors are observed as one VCTR symbol and learned."""
    kato_fixture.clear_all_memory()

    result = kato_fixture.observe({'strings': [label], 'vectors': vectors, 'emotives': {}})
    assert result['status'] == 'observed', result

    # The first vector on a node has no stored neighbours: its event is its own
    # name and the label. Several vectors in one observation are one vector.
    event = only_event(kato_fixture)
    (name,) = vector_symbols(event)
    assert event == [name, label]

    assert kato_fixture.learn().startswith('PTRN|')

    # Observed again, it is found stored under the same name.
    kato_fixture.clear_stm()
    kato_fixture.observe({'strings': [label], 'vectors': vectors, 'emotives': {}})
    assert only_event(kato_fixture) == [name, label]


def test_vectors_in_one_observation_are_summed(kato_fixture):
    """Several vectors in one observation are their sum: the same VCTR name."""
    kato_fixture.clear_all_memory()

    kato_fixture.observe({'strings': ['parts'], 'vectors': [[1, 0, 0], [0, 1, 0], [0, 0, 1]], 'emotives': {}})
    kato_fixture.observe({'strings': ['sum'], 'vectors': [[1, 1, 1]], 'emotives': {}})

    parts, total = kato_fixture.get_stm()
    assert vector_symbols(parts) == vector_symbols(total)


def test_vector_of_another_dimension_is_rejected(kato_fixture):
    """Once a node has stored vectors, a vector of another dimension is a 400."""
    kato_fixture.clear_all_memory()

    kato_fixture.observe({'strings': ['four'], 'vectors': [[1.0, 0.0, 0.0, 0.0]], 'emotives': {}})
    kato_fixture.observe({'strings': ['more'], 'vectors': [[0.0, 1.0, 0.0, 0.0]], 'emotives': {}})
    assert kato_fixture.learn().startswith('PTRN|')

    with pytest.raises(requests.HTTPError) as exc_info:
        kato_fixture.observe({'strings': ['big'], 'vectors': [[0.5] * 1000], 'emotives': {}})

    response = exc_info.value.response
    assert response.status_code == 400
    detail = response.json()['detail']
    assert detail['error'] == 'VectorDimensionError'
    assert (detail['expected_dimension'], detail['actual_dimension']) == (4, 1000)


@pytest.mark.xfail(strict=True, reason=(
    "Backlog item 84: an empty vector is accepted (200) and, once learned, locks "
    "the node's vector dimension at 0, so every later vector on the node is "
    "refused. Intended: refused at observe with a 400."))
def test_empty_vector_is_rejected(kato_fixture):
    kato_fixture.clear_all_memory()

    with pytest.raises(requests.HTTPError) as exc_info:
        kato_fixture.observe({'strings': ['empty'], 'vectors': [[]], 'emotives': {}})

    assert exc_info.value.response.status_code == 400


@pytest.mark.xfail(strict=True, reason=(
    "Backlog item 85: before a node's first learn, vectors of different dimensions "
    "are all accepted, and the learn then stores only those of the first "
    "dimension, silently. Intended: the second dimension is refused at observe "
    "with a 400, as it is once the node has stored vectors."))
def test_second_dimension_before_first_learn_is_rejected(kato_fixture):
    kato_fixture.clear_all_memory()

    kato_fixture.observe({'strings': ['four'], 'vectors': [[1.0, 0.0, 0.0, 0.0]], 'emotives': {}})
    with pytest.raises(requests.HTTPError) as exc_info:
        kato_fixture.observe({'strings': ['ten'], 'vectors': [[0.1] * 10], 'emotives': {}})

    assert exc_info.value.response.status_code == 400
