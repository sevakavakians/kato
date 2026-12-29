"""A whole run, start to finish: every experiment of a suite, then `run.json`.

    python -m benchmarks.variation_learning.run [--out DIR] [--jobs 2] [--fresh]
    python -m benchmarks.variation_learning.run --suite real --data DIR --tutorials DIR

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

`--data` holds one folder for each of the ranking benchmark's seven data sets,
which that benchmark's code downloads there and checks against its pins.
`--tutorials` is a checkout of kato-tutorials, for the two tables.

A result file that is already there is kept, so a run that was stopped goes on
where it stopped. `--fresh` runs everything again. Afterwards

    python -m benchmarks.variation_learning.report [DIR]

builds notes.md from the result files.

The pilot takes about three quarters of an hour on two cores and the real suite
about three hours. No service is asked. The pilot downloads nothing.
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
from benchmarks.variation_learning import cases, feedback, hierarchy, order, real, separation

REPO = Path(__file__).resolve().parents[2]
PILOT = REPO / 'benchmarks' / 'results' / 'variation_learning' / 'pilot'
REAL = REPO / 'benchmarks' / 'results' / 'variation_learning' / 'real'
REAL_LEARN = 1000
REAL_QUERIES = 200
# The data sets whose sequences are long enough to cut into chunks, and the gates the lower node learns through.
HIERARCHY_SOURCES = ('bpi2012', 'hdfs', 'unix', 'sepsis', 'wikitext', 'bach')
HIERARCHY_GATES = ('similarity:0.75', 'evidence_ratio_whole:0.5')
HIERARCHY_CHUNK = 8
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
    parser.add_argument('--suite', choices=('pilot', 'real'), default='pilot')
    parser.add_argument('--out', type=Path, default=None)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--fresh', action='store_true', help="run everything again")
    parser.add_argument('--data', type=Path, default=None, help="real suite: one folder of downloads per data set")
    parser.add_argument('--tutorials', type=Path, default=None, help="real suite: a checkout of kato-tutorials")
    arguments = parser.parse_args(argv)
    out = arguments.out or (PILOT if arguments.suite == 'pilot' else REAL)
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

    if arguments.suite == 'real':
        if arguments.data is None or arguments.tutorials is None:
            parser.error("the real suite needs --data and --tutorials")
        run_real(out, arguments.data, arguments.tutorials, arguments.jobs, wanted, log)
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
