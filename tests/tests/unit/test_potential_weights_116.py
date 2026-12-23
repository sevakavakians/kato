"""Backlog item 116 (DECISION-103): a session sets its own `potential` weights.

`potential`, the default ranking key, adds eleven terms, each times a weight
fitted once offline (POTENTIAL_WEIGHTS). A session's `potential_weights` now
replaces those weights for its own predictions: a list of eleven finite
numbers in POTENTIAL_TERMS order. Unset, the fitted weights apply and every
score is what it was.
"""

import math

import pytest

from kato.config.configuration_service import ConfigurationService
from kato.config.session_config import POTENTIAL_TERMS, SessionConfiguration, config_value_errors
from kato.informatics.prediction_metrics import (
    POTENTIAL_WEIGHTS,
    NodeStatistics,
    Observation,
    potential,
    potential_terms,
    score_ensemble,
)

SYMBOL_TABLE = {
    'a': {'name': 'a', 'frequency': 4, 'pattern_member_frequency': 2},
    'b': {'name': 'b', 'frequency': 1, 'pattern_member_frequency': 1},
    'c': {'name': 'c', 'frequency': 1, 'pattern_member_frequency': 1},
    'x': {'name': 'x', 'frequency': 3, 'pattern_member_frequency': 1},
    'y': {'name': 'y', 'frequency': 3, 'pattern_member_frequency': 1},
}
STM = [['a'], ['b']]
DEFAULTS = list(POTENTIAL_WEIGHTS.values())


def _node():
    return NodeStatistics(SYMBOL_TABLE, total_symbol_occurrences=12, total_pattern_frequency=4, pattern_count=2)


def _axy():
    return {
        'name': 'axy', 'frequency': 3,
        'matches': ['a'], 'missing': [[]], 'extras': [[], ['b']],
        'past': [], 'present': [['a']], 'future': [['x'], ['y']],
        'fragmentation': 0.0, 'snr': 1 / 3, 'fuzzy_matches': [],
    }


def _abc():
    return {
        'name': 'abc', 'frequency': 1,
        'matches': ['a', 'b'], 'missing': [[], []], 'extras': [[], []],
        'past': [], 'present': [['a'], ['b']], 'future': [['c']],
        'fragmentation': 0.0, 'snr': 1.0, 'fuzzy_matches': [],
    }


def test_the_terms_are_named_in_the_order_the_weights_are_added():
    assert tuple(POTENTIAL_WEIGHTS) == POTENTIAL_TERMS
    stats = _node()
    assert tuple(potential_terms(_axy(), Observation(STM, stats), stats)) == POTENTIAL_TERMS


def test_no_weights_is_the_fitted_weights_exactly():
    stats = _node()
    obs = Observation(STM, stats)
    assert potential(_axy(), obs, stats) == potential(_axy(), obs, stats, DEFAULTS)


def test_a_session_weight_multiplies_its_term():
    stats = _node()
    obs = Observation(STM, stats)
    terms = potential_terms(_axy(), obs, stats)
    only_frequency = [0.0] * len(POTENTIAL_TERMS)
    only_frequency[POTENTIAL_TERMS.index('log_frequency')] = 2.0
    assert potential(_axy(), obs, stats, only_frequency) == 2.0 * terms['log_frequency']
    assert potential(_axy(), obs, stats, [0.0] * len(POTENTIAL_TERMS)) == 0.0


def test_doubling_every_weight_doubles_potential_exactly():
    stats = _node()
    obs = Observation(STM, stats)
    doubled = [2.0 * w for w in DEFAULTS]
    assert potential(_axy(), obs, stats, doubled) == 2.0 * potential(_axy(), obs, stats)


def test_score_ensemble_uses_the_session_weights_and_they_change_the_ranking():
    stats = _node()
    obs = Observation(STM, stats)
    fitted = [_abc(), _axy()]
    score_ensemble(fitted, obs, stats)
    by_fitted = sorted(fitted, key=lambda p: -p['potential'])
    assert by_fitted[0]['name'] == 'abc', "with the fitted weights the exact match ranks first"

    only_frequency = [0.0] * len(POTENTIAL_TERMS)
    only_frequency[POTENTIAL_TERMS.index('log_frequency')] = 1.0
    weighted = [_abc(), _axy()]
    score_ensemble(weighted, obs, stats, potential_weights=only_frequency)
    assert {p['name']: p['potential'] for p in weighted} == {'abc': 0.0, 'axy': math.log(3)}
    assert sorted(weighted, key=lambda p: -p['potential'])[0]['name'] == 'axy'


def test_the_bayesian_scores_do_not_depend_on_the_weights():
    stats = _node()
    obs = Observation(STM, stats)
    fitted, weighted = [_abc(), _axy()], [_abc(), _axy()]
    a = score_ensemble(fitted, obs, stats)
    b = score_ensemble(weighted, obs, stats, potential_weights=[0.0] * len(POTENTIAL_TERMS))
    for key in ('bayesian_prior', 'bayesian_likelihood', 'good_odds', 'bayesian_posterior'):
        assert [p[key] for p in fitted] == [p[key] for p in weighted], key
    assert a.chance_posterior == b.chance_posterior


def test_the_next_event_figures_follow_the_weights():
    """future_potentials, ends_here and predictive_information are a softmax of
    potential over the candidates, so a session's weights shape them too: with
    every weight 0 every candidate has the same share."""
    stats = _node()
    obs = Observation(STM, stats)
    weighted = [_abc(), _axy()]
    scores = score_ensemble(weighted, obs, stats, potential_weights=[0.0] * len(POTENTIAL_TERMS))
    assert scores.ends_here == 0.0
    assert {tuple(f['next_event']): f['probability'] for f in scores.future_potentials} == {
        ('c',): 0.5, ('x',): 0.5}
    fitted = [_abc(), _axy()]
    assert score_ensemble(fitted, obs, stats).future_potentials != scores.future_potentials


@pytest.mark.parametrize('weights', [DEFAULTS, [0] * 11, [1, -2.5, 0, 3, 4, 5, 6, 7, 8, 9, 10]])
def test_eleven_finite_numbers_are_accepted(weights):
    assert config_value_errors({'potential_weights': weights}) == {}
    assert SessionConfiguration(potential_weights=weights).validate()


@pytest.mark.parametrize('weights', [
    [1.0] * 10, [1.0] * 12, [], 'snr', {'snr': 1.0}, 1.0,
    [1.0] * 10 + ['1'], [1.0] * 10 + [True], [1.0] * 10 + [math.nan], [1.0] * 10 + [math.inf],
    [1.0] * 10 + [None], [1.0] * 10 + [[1.0]],
])
def test_anything_else_is_refused_naming_the_key_and_the_terms(weights):
    errors = config_value_errors({'potential_weights': weights})
    assert set(errors) == {'potential_weights'}
    assert '11 finite numbers' in errors['potential_weights']
    assert ', '.join(POTENTIAL_TERMS) in errors['potential_weights']


def test_none_means_the_fitted_weights():
    assert config_value_errors({'potential_weights': None}) == {}


def test_the_effective_configuration_shows_the_fitted_weights_by_default():
    defaults = ConfigurationService.__new__(ConfigurationService).get_default_configuration()
    assert defaults['potential_weights'] == DEFAULTS
    own = SessionConfiguration(potential_weights=[0.0] * 11)
    assert own.get_effective_config(defaults)['potential_weights'] == [0.0] * 11
    assert SessionConfiguration().get_effective_config(defaults)['potential_weights'] == DEFAULTS
