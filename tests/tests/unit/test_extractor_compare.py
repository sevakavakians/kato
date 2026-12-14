"""SequenceMatcher.compare() and its replace-range precondition.

pattern_search uses compare() to list a prediction's differing tokens.
_plain_replace checked its precondition with an assert, which `python -O`
strips and bandit (B101) flags; it is now an explicit ValueError. No services
needed: everything runs in process.
"""

import pytest

from kato.informatics.extractor import SequenceMatcher


def test_compare_lists_deletions_insertions_and_replacements():
    matcher = SequenceMatcher(a=['a', 'b', 'c', 'd'], b=['a', 'x', 'c', 'e', 'f'])

    assert list(matcher.compare()) == ['- b', '+ x', '- d', '+ e', '+ f']


def test_compare_of_equal_sequences_is_empty():
    assert list(SequenceMatcher(a=['a', 'b'], b=['a', 'b']).compare()) == []


@pytest.mark.parametrize('alo,ahi,blo,bhi', [(1, 1, 0, 1), (0, 1, 2, 2), (2, 1, 0, 1)])
def test_plain_replace_rejects_an_empty_range(alo, ahi, blo, bhi):
    matcher = SequenceMatcher(a=['a', 'b'], b=['c', 'd'])

    with pytest.raises(ValueError, match='non-empty ranges'):
        list(matcher._plain_replace(matcher.a, alo, ahi, matcher.b, blo, bhi))
