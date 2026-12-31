"""A whole run, start to finish: every experiment of a suite, then `run.json`.

    python -m benchmarks.variation_learning.run [--out DIR] [--jobs 2] [--fresh]
    python -m benchmarks.variation_learning.run --suite real --data DIR --tutorials DIR
    python -m benchmarks.variation_learning.run --suite design --data DIR --tutorials DIR

The `pilot` suite is generated data. It writes into benchmarks/results/variation_learning/pilot:

    cases.json              controlled cases (cases.py)
    separation.json.gz      true variants against different patterns (separation.py)
    feedback_<seed>.json    every arm on one stream, once for each seed (feedback.py)
    run.json                what was run, on which code, and a digest of each result file

The `real` suite is nine public data sets (real.py). It writes into benchmarks/results/variation_learning/real:

    feedback_<data set>.json            every arm of feedback.REAL_ARMS on one data set
    order_<data set>.json               one data set learned in two orders (order.py)
    hierarchy_<data set>_<gate>.json    the two-node experiment (hierarchy.py) on one data set under one gate
    run.json                            as above, with the files the data was read from

The `design` suite asks, on the same nine data sets, what a design of the feature has to know. It writes into
benchmarks/results/variation_learning/design:

    guard_<data set>.json     guards on a gate that does not store (guard.py)
    online_<data set>.json    learning that goes on while the node answers (online.py)
    naming_<data set>.json    what a learn costs under each of two names for a variation (naming.py)
    search_<data set>.json    what a prediction reads, matches and answers through the protos (search.py)
    layout_<data set>.json    what a pattern takes in ClickHouse column by column, and a variation would (layout.py)
    run.json                  as above

`--data` holds one folder for each of the ranking benchmark's seven data sets,
which that benchmark's code downloads there and checks against its pins.
`--tutorials` is a checkout of kato-tutorials, for the two tables.

A result file that is already there is kept, so a run that was stopped goes on
where it stopped. `--fresh` runs everything again. Afterwards

    python -m benchmarks.variation_learning.report [DIR]

builds notes.md from the result files.

The pilot takes about three quarters of an hour on two cores, the real suite
about three hours and the design suite about one. No service is asked. The
pilot downloads nothing. The layout experiment of the design suite sizes its
tables in an in-process ClickHouse, the chdb package, which is not one of
KATO's requirements: `pip install chdb` before a run that has to make a
layout_<data set>.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

import rapidfuzz

import kato
from benchmarks.ranking import datasets
from benchmarks.variation_learning import (
    cases,
    feedback,
    guard,
    hierarchy,
    layout,
    naming,
    online,
    order,
    real,
    search,
    separation,
)

REPO = Path(__file__).resolve().parents[2]
PILOT = REPO / 'benchmarks' / 'results' / 'variation_learning' / 'pilot'
REAL = REPO / 'benchmarks' / 'results' / 'variation_learning' / 'real'
DESIGN = REPO / 'benchmarks' / 'results' / 'variation_learning' / 'design'
REAL_LEARN = 1000
REAL_QUERIES = 200
# The data sets whose sequences are long enough to cut into chunks, and the gates the lower node learns through.
HIERARCHY_SOURCES = ('bpi2012', 'hdfs', 'unix', 'sepsis', 'wikitext', 'bach')
HIERARCHY_GATES = ('similarity:0.75', 'evidence_ratio_whole:0.5')
HIERARCHY_CHUNK = 8
DESIGN_EXPERIMENTS = ('guard', 'online', 'naming', 'search', 'layout')
SEEDS = (20261228, 20270101)
SEPARATION_PATTERNS = 600
FEEDBACK_PATTERNS = 300
NOISE_PERCENT = 5


def result_files(seeds=SEEDS) -> list[str]:
    return ['cases.json', 'separation.json.gz'] + [f'feedback_{seed}.json' for seed in seeds]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(value, path: Path) -> None:
    with open(path, 'w') as out:
        json.dump(value, out, indent=1)
        out.write('\n')


def _git(*arguments) -> str | None:
    try:
        done = subprocess.run(['git', '-C', str(REPO), *arguments], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return done.stdout.strip()


def code() -> dict:
    """Which KATO the results were computed with.

    `tree` is git's hash of the kato/ folder of the commit that was checked out
    (`head`). It names the engine's code whatever else a commit changes, the
    harness included. `unchanged` says the working copy of kato/ was that tree
    when the run was made.
    """
    status = _git('status', '--porcelain', '--', 'kato')
    return {'version': kato.__version__, 'head': _git('rev-parse', 'HEAD'), 'tree': _git('rev-parse', 'HEAD:kato'),
            'unchanged': None if status is None else status == ''}


def record(out: Path, seeds=SEEDS) -> dict:
    return {
        'benchmark': 'variation_learning', 'suite': 'pilot',
        'kato': code(),
        'client': {'python': platform.python_version(), 'rapidfuzz': rapidfuzz.__version__,
                   'platform': platform.platform()},
        'settings': {
            'noise_percent': NOISE_PERCENT,
            'cases': {'seed': cases.SEED, 'library_patterns': cases.PATTERNS, 'p_symbols': cases.LENGTH},
            'separation': {'seed': separation.SEED, 'library_patterns': SEPARATION_PATTERNS,
                           'recall_threshold': separation.RECALL},
            'feedback': {'seeds': list(seeds), 'library_patterns': FEEDBACK_PATTERNS, 'queries': feedback.QUERIES,
                         'recall_threshold': feedback.RECALL, 'selection_recall_thresholds':
                         list(feedback.SELECTION_RECALLS), 'arms': list(feedback.ARMS)},
        },
        'results': {name: digest(out / name) for name in result_files(seeds)},
    }


def hierarchy_file(key: str, gate: str) -> str:
    return f"hierarchy_{key}_{gate.replace(':', '_')}.json"


def real_files() -> list[str]:
    return [f'feedback_{key}.json' for key in real.SOURCES] + [f'order_{key}.json' for key in real.SOURCES] + [
        hierarchy_file(key, gate) for gate in HIERARCHY_GATES for key in HIERARCHY_SOURCES]


def data_read(data: Path, tutorials: Path) -> dict:
    """The files the real suite read: each with its SHA-256, and the commit of the kato-tutorials checkout."""
    files = {key: {download.filename: digest(Path(data) / key / download.filename)
                   for download in datasets.DATASETS[key].downloads} for key in real.SEQUENCES}
    for key in real.TABLES:
        relative = real.TABLE_FILES[key][0]
        files[key] = {relative: digest(Path(tutorials) / relative)}
    try:
        commit = subprocess.run(['git', '-C', str(tutorials), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {'files': files, 'kato_tutorials_commit': commit}


def record_real(out: Path, data: Path, tutorials: Path) -> dict:
    return {
        'benchmark': 'variation_learning', 'suite': 'real',
        'kato': code(),
        'client': {'python': platform.python_version(), 'rapidfuzz': rapidfuzz.__version__,
                   'platform': platform.platform()},
        'settings': {
            'learn_cap': REAL_LEARN, 'queries': REAL_QUERIES,
            'feedback': {'sources': list(real.SOURCES), 'arms': list(feedback.REAL_ARMS),
                         'recall_threshold': feedback.RECALL},
            'order': {'sources': list(real.SOURCES), 'arms': list(order.ARMS)},
            'hierarchy': {'sources': list(HIERARCHY_SOURCES), 'gates': list(HIERARCHY_GATES),
                          'chunk': HIERARCHY_CHUNK, 'group': hierarchy.GROUP, 'schemes': list(hierarchy.SCHEMES),
                          'modes': list(hierarchy.MODES), 'recall_threshold': hierarchy.RECALL},
        },
        'data': data_read(data, tutorials),
        'results': {name: digest(out / name) for name in real_files()},
    }


def design_files() -> list[str]:
    return [f'{experiment}_{key}.json' for experiment in DESIGN_EXPERIMENTS for key in real.SOURCES]


def record_design(out: Path, data: Path, tutorials: Path) -> dict:
    return {
        'benchmark': 'variation_learning', 'suite': 'design',
        'kato': code(),
        'client': {'python': platform.python_version(), 'rapidfuzz': rapidfuzz.__version__,
                   'platform': platform.platform()},
        'settings': {
            'learn_cap': REAL_LEARN, 'queries': REAL_QUERIES, 'sources': list(real.SOURCES),
            'recall_threshold': feedback.RECALL,
            'guard': {'arms': list(guard.ARMS), 'gates': list(guard.GATES), 'modes': list(guard.MODES)},
            'online': {'stream': online.STREAM, 'gates': list(online.GATES), 'arms': online.arms_of()},
            'naming': {'sequence_gates': list(naming.SEQUENCE_GATES), 'chunk_gates': list(naming.CHUNK_GATES),
                       'chunk': HIERARCHY_CHUNK, 'chunk_sources': list(HIERARCHY_SOURCES),
                       'namings': list(naming.NAMINGS)},
            'search': {'gates': list(search.GATES), 'recall_thresholds': list(search.RECALLS),
                       'paths': list(search.PATHS)},
            # The engine that sized the tables is named in each layout_<data set>.json.
            'layout': {'gates': list(layout.GATES), 'tables': list(layout.TABLES), 'layouts': list(layout.LAYOUTS),
                       'codecs': list(layout.CODECS), 'first_second': layout.FIRST_SECOND,
                       'schema': {str(layout.SCHEMA.relative_to(REPO)): digest(layout.SCHEMA)}},
        },
        'data': data_read(data, tutorials),
        'results': {name: digest(out / name) for name in design_files()},
    }


def run_design(out: Path, data: Path, tutorials: Path, jobs: int, wanted, log) -> None:
    for key in real.SOURCES:
        name = f'guard_{key}.json'
        if wanted(name):
            write_json(guard.run(key, data, tutorials, REAL_LEARN, REAL_QUERIES, guard.ARMS, jobs, log), out / name)
        name = f'online_{key}.json'
        if wanted(name):
            write_json(online.run(key, data, tutorials, REAL_LEARN, online.STREAM, online.GATES, jobs, log), out / name)
        name = f'naming_{key}.json'
        if wanted(name):
            write_json(naming.run(key, data, tutorials, REAL_LEARN, HIERARCHY_CHUNK, key in HIERARCHY_SOURCES,
                                  naming.SEQUENCE_GATES, naming.CHUNK_GATES, jobs, log), out / name)
        name = f'search_{key}.json'
        if wanted(name):
            write_json(search.run(key, data, tutorials, REAL_LEARN, REAL_QUERIES, search.GATES, search.RECALLS,
                                  jobs, log), out / name)
        name = f'layout_{key}.json'
        if wanted(name):
            write_json(layout.run(key, data, tutorials, REAL_LEARN, layout.GATES, jobs, log), out / name)
    write_json(record_design(out, data, tutorials), out / 'run.json')


def run_real(out: Path, data: Path, tutorials: Path, jobs: int, wanted, log) -> None:
    for key in real.SOURCES:
        name = f'feedback_{key}.json'
        if wanted(name):
            write_json(feedback.run_real(key, data, tutorials, REAL_LEARN, REAL_QUERIES, feedback.REAL_ARMS,
                                         jobs, log), out / name)
    for key in real.SOURCES:
        name = f'order_{key}.json'
        if wanted(name):
            write_json(order.run(key, data, tutorials, REAL_LEARN, REAL_QUERIES, order.ARMS, log), out / name)
    for gate in HIERARCHY_GATES:
        for key in HIERARCHY_SOURCES:
            name = hierarchy_file(key, gate)
            if wanted(name):
                write_json(hierarchy.run(key, data, None, HIERARCHY_CHUNK, gate, REAL_LEARN, REAL_QUERIES, log),
                           out / name)
    write_json(record_real(out, data, tutorials), out / 'run.json')


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--suite', choices=('pilot', 'real', 'design'), default='pilot')
    parser.add_argument('--out', type=Path, default=None)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--fresh', action='store_true', help="run everything again")
    parser.add_argument('--data', type=Path, default=None, help="real and design: one folder of downloads per data set")
    parser.add_argument('--tutorials', type=Path, default=None, help="real and design: a checkout of kato-tutorials")
    arguments = parser.parse_args(argv)
    out = arguments.out or {'pilot': PILOT, 'real': REAL, 'design': DESIGN}[arguments.suite]
    out.mkdir(parents=True, exist_ok=True)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    def wanted(name: str) -> bool:
        if arguments.fresh or not (out / name).exists():
            log(f"{name}: running")
            return True
        log(f"{name}: kept")
        return False

    if arguments.suite in ('real', 'design'):
        if arguments.data is None or arguments.tutorials is None:
            parser.error(f"the {arguments.suite} suite needs --data and --tutorials")
        run_suite = run_real if arguments.suite == 'real' else run_design
        run_suite(out, arguments.data, arguments.tutorials, arguments.jobs, wanted, log)
        log(f"run.json written in {out}")
        return

    if wanted('cases.json'):
        write_json(cases.run(), out / 'cases.json')
    if wanted('separation.json.gz'):
        separation.write(separation.run(SEPARATION_PATTERNS, NOISE_PERCENT, separation.SEED, log),
                         str(out / 'separation.json.gz'))
    for seed in SEEDS:
        name = f'feedback_{seed}.json'
        if wanted(name):
            write_json(feedback.run(FEEDBACK_PATTERNS, NOISE_PERCENT, seed, feedback.ARMS, feedback.QUERIES,
                                    arguments.jobs, log), out / name)
    write_json(record(out), out / 'run.json')
    log(f"run.json written in {out}")


if __name__ == '__main__':
    main()
