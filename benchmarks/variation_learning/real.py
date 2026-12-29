"""Real data for the study: nine public data sets, as sequences a node can learn.

Seven are the ranking benchmark's (benchmarks/ranking/datasets.py), fetched and
checked against their pins by that benchmark's own code:

    hdfs       server logs: the events of one HDFS block
    msnbc      click streams: the page categories of one visit
    wikitext   text: the tokens of one sentence
    bpi2012    a loan application process: the steps of one case
    sepsis     hospital pathways: the steps of one patient
    bach       music: the chords of one chorale
    unix       shell sessions: the commands of one session

Two are tables, read from a checkout of https://github.com/sevakavakians/kato-tutorials:

    credit     Default of Credit Card Clients (UCI, CC BY 4.0): one cardholder
    churn      telephone customers who left or stayed: one customer

A row of a table is learned as one pattern of two events: every field of the
row as a symbol, then the outcome. A number becomes the quartile it falls in
among the learned rows. So a table tests what the sequences cannot: events of
many symbols, and near copies that differ in the one symbol that matters.

Nothing is drawn at random. A cap takes sequences at even steps through a data
set, and a query takes its place in a held-out sequence from a SplitMix64
stream, as the ranking benchmark's generator does.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from benchmarks.ranking import datasets
from benchmarks.ranking.generated import Rng

SEQUENCES = ('hdfs', 'msnbc', 'wikitext', 'bpi2012', 'sepsis', 'bach', 'unix')
TABLES = ('credit', 'churn')
SOURCES = SEQUENCES + TABLES
STM_EVENTS = 5
SEED = 20261228

# Where each table is in a checkout of kato-tutorials, its outcome column, the columns left out
# (a row number, a telephone number), and the columns that are kept as they are and not cut into quartiles.
TABLE_FILES = {
    'credit': ('lessons/03-encoding-is-the-model/data/default_of_credit_card_clients.csv',
               'default payment next month', ('ID',),
               ('SEX', 'EDUCATION', 'MARRIAGE', 'PAY_0', 'PAY_2', 'PAY_3', 'PAY_4', 'PAY_5', 'PAY_6')),
    'churn': ('data/churn.csv', 'Churn?', ('Phone',),
              ('State', 'Area Code', "Int'l Plan", 'VMail Plan', 'CustServ Calls')),
}


@dataclass(frozen=True)
class Source:
    """What an experiment learns and what it asks."""
    name: str
    learn: list            # sequences, each a list of events
    held_out: list         # sequences that were not learned
    queries: list          # [(STM events, the event that followed)]


def evenly(items: list, count: int) -> list:
    """`count` of the items, at even steps from the first; all of them when there are no more."""
    if count >= len(items):
        return list(items)
    return [items[index * len(items) // count] for index in range(count)]


def sequence_queries(held_out: list, count: int, seed: int = SEED) -> list:
    """One query from each of `count` held-out sequences: STM_EVENTS events, and the event that followed them."""
    rng = Rng(seed)
    long_enough = [sequence for sequence in held_out if len(sequence) > STM_EVENTS]
    out = []
    for sequence in evenly(long_enough, count):
        at = STM_EVENTS + rng.below(len(sequence) - STM_EVENTS)
        out.append(([list(event) for event in sequence[at - STM_EVENTS:at]], sorted(sequence[at])))
    return out


def quartile_edges(values: list) -> list:
    """The values that cut a column into four groups of equal size, as far as its repeats allow."""
    ordered = sorted(values)
    return sorted({ordered[len(ordered) * part // 4] for part in (1, 2, 3)})


def read_table(key: str, tutorials: Path) -> tuple[list, list]:
    """(learned rows, held-out rows) of a table, each row `[[its fields as symbols], [its outcome]]`.

    Row j is held out when j % 10 is 9. The quartiles are those of the learned rows.
    """
    relative, outcome, left_out, as_is = TABLE_FILES[key]
    with open(Path(tutorials) / relative, newline='') as stream:
        rows = list(csv.DictReader(stream))
    fields = [name for name in rows[0] if name != outcome and name not in left_out]
    learned = [row for index, row in enumerate(rows) if index % 10 != 9]
    edges = {name: quartile_edges([float(row[name]) for row in learned]) for name in fields if name not in as_is}

    def symbol(name: str, value: str) -> str:
        if name in as_is:
            return f"{name}|{value.strip()}"
        return f"{name}|q{1 + sum(1 for edge in edges[name] if float(value) >= edge)}"

    def pattern(row: dict) -> list:
        return [[symbol(name, row[name]) for name in fields], [f"{outcome}|{row[outcome].strip().rstrip('.')}"]]

    return ([pattern(row) for row in learned],
            [pattern(row) for index, row in enumerate(rows) if index % 10 == 9])


def load(key: str, data: Path, tutorials: Path | None = None, learn_cap: int = 1500, queries: int = 200) -> Source:
    """One data set, cut to at most `learn_cap` learned sequences and `queries` queries."""
    if key in SEQUENCES:
        split = datasets.DATASETS[key].read(Path(data) / key, log=lambda *arguments: None)
        learn = [[list(event) for event in sequence] for sequence in evenly(split.learn, learn_cap)]
        return Source(key, learn, split.held_out, sequence_queries(split.held_out, queries))
    if key in TABLES:
        if tutorials is None:
            raise ValueError(f"{key} is read from a checkout of kato-tutorials: give its folder")
        learned, held_out = read_table(key, Path(tutorials))
        asked = [([row[0]], sorted(row[1])) for row in evenly(held_out, queries)]
        return Source(key, evenly(learned, learn_cap), held_out, asked)
    raise ValueError(f"unknown data set {key!r}: one of {', '.join(SOURCES)}")
