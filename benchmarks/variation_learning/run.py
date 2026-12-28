"""The pilot, start to finish: every experiment, then `run.json`.

    python -m benchmarks.variation_learning.run [--out DIR] [--jobs 2] [--fresh]

It writes into DIR (benchmarks/results/variation_learning/pilot unless given):

    cases.json              controlled cases (cases.py)
    separation.json.gz      true variants against different patterns (separation.py)
    feedback_<seed>.json    every arm on one stream, once for each seed (feedback.py)
    run.json                what was run, on which code, and a digest of each result file

A result file that is already there is kept, so a run that was stopped goes on
where it stopped. `--fresh` runs everything again. Afterwards

    python -m benchmarks.variation_learning.report

builds notes.md from the result files.

The whole run takes about three quarters of an hour on two cores. Nothing is
downloaded and no service is asked.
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
from benchmarks.variation_learning import cases, feedback, separation

REPO = Path(__file__).resolve().parents[2]
PILOT = REPO / 'benchmarks' / 'results' / 'variation_learning' / 'pilot'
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


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', type=Path, default=PILOT)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--fresh', action='store_true', help="run everything again")
    arguments = parser.parse_args(argv)
    out = arguments.out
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
