"""The difference that turns one pattern into another: splices on its items.

A pattern is laid out as a flat list of **items**: its symbols in order, with
`None` standing for the boundary between two events. A symbol is a string, so
`None` cannot be mistaken for one, and no symbol has to be reserved.

    [['a', 'b'], ['c']]   ->   ['a', 'b', None, 'c']

A **splice** is `[position, removed, inserted]`: at `position` in the base's
items, drop `removed` items and put the `inserted` items in their place. A
delta is a list of splices in rising position, none overlapping. Applying it
is one pass of copying.

The direction is from the pattern that is stored whole (the base) to the one
that is not: the base is what a reader holds, so only this direction can
rebuild the other pattern.

Two alignments give the splices:

    blocks   KATO's own SequenceMatcher (kato.informatics.extractor), the matcher's alignment.
             Its opcodes with the `equal` entries left out are the delta.
    lcs      a longest common subsequence (RapidFuzz), which is never longer.

Both are exact: `apply(base, delta)` is the other pattern, whatever the
alignment. They differ only in size.
"""

from __future__ import annotations

import json

from rapidfuzz.distance import Indel, LCSseq

from kato.informatics.extractor import SequenceMatcher

BOUNDARY = None
ALIGNMENTS = ('blocks', 'lcs')


def items(events) -> list:
    """A pattern's events as flat items, `BOUNDARY` between events."""
    out = []
    for index, event in enumerate(events):
        if index:
            out.append(BOUNDARY)
        out.extend(event)
    return out


def events_of(flat) -> list[list[str]]:
    """The events a list of items stands for."""
    events, current = [], []
    for item in flat:
        if item is BOUNDARY:
            events.append(current)
            current = []
        else:
            current.append(item)
    events.append(current)
    return events


def _coded(*sequences) -> list[list[int]]:
    """The sequences with each distinct item as a small integer, numbered in order of first appearance.

    RapidFuzz compares the hash of an item that is not a string or a number.
    Integers hash to themselves, so the alignment cannot depend on Python's
    per-process string hashing or on a collision.
    """
    codes: dict = {}
    return [[codes.setdefault(item, len(codes)) for item in sequence] for sequence in sequences]


def from_blocks(base: list, other: list) -> list:
    """The delta from KATO's SequenceMatcher: its opcodes without the `equal` entries."""
    matcher = SequenceMatcher()
    matcher.set_seq1(base)
    matcher.set_seq2(other)
    return [[i1, i2 - i1, other[j1:j2]] for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != 'equal']


def from_lcs(base: list, other: list) -> list:
    """The delta from a longest common subsequence. Operations that touch are one splice."""
    coded_base, coded_other = _coded(base, other)
    out: list = []
    for op in LCSseq.opcodes(coded_base, coded_other):
        if op.tag == 'equal':
            continue
        inserted = other[op.dest_start:op.dest_end]
        if out and out[-1][0] + out[-1][1] == op.src_start:
            out[-1][1] += op.src_end - op.src_start
            out[-1][2] = out[-1][2] + inserted
        else:
            out.append([op.src_start, op.src_end - op.src_start, inserted])
    return out


def make(base_events, other_events, alignment: str = 'blocks') -> list:
    """The delta that turns `base_events` into `other_events`."""
    if alignment not in ALIGNMENTS:
        raise ValueError(f"unknown alignment {alignment!r}: one of {', '.join(ALIGNMENTS)}")
    build = from_blocks if alignment == 'blocks' else from_lcs
    return build(items(base_events), items(other_events))


def apply_items(base: list, delta: list) -> list:
    """`base` with every splice of `delta` applied."""
    out, at = [], 0
    for position, removed, inserted in delta:
        if position < at:
            raise ValueError("splices overlap or are out of order")
        out.extend(base[at:position])
        out.extend(inserted)
        at = position + removed
    if at > len(base):
        raise ValueError("a splice runs past the end of the base")
    out.extend(base[at:])
    return out


def apply(base_events, delta: list) -> list[list[str]]:
    """The events `delta` turns `base_events` into."""
    return events_of(apply_items(items(base_events), delta))


def json_bytes(value) -> int:
    """Bytes of `value` as compact JSON: the size a pattern or a delta is counted at."""
    return len(json.dumps(value, separators=(',', ':')))


def cost(delta: list) -> tuple[int, int]:
    """(splices, symbols written out). A boundary inside an insert is not a symbol."""
    return len(delta), sum(1 for _, _, inserted in delta for item in inserted if item is not BOUNDARY)


def distance(base: list, other: list) -> int:
    """Items to drop plus items to add to turn one item list into the other, at the fewest."""
    coded_base, coded_other = _coded(base, other)
    return Indel.distance(coded_base, coded_other)
