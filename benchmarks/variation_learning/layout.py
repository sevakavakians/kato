"""What a node's patterns take in ClickHouse, column by column, and what variations would take.

    python -m benchmarks.variation_learning.layout OUT.json --source hdfs --data DIR [--tutorials DIR]
                                                   [--learn 1000] [--gates a,b] [--jobs 2]

A node keeps every sequence, as a proto or as a variation of one (the
`variation` arms of feedback.py). Four tables of its patterns are written and
sized:

    every_pattern                every pattern as a row of `patterns_data`: the node as KATO stores it today
    protos                       the protos alone, as such rows
    variations_whole             the variations as rows of a second table: the proto's name, the variation's own
                                 name, its events, its length, its token set and count, and when it was stored
    variations_as_differences    the same rows with the difference from the proto (delta.py, the matcher's
                                 alignment, as JSON) in place of the events and of the token set

The bytes are ClickHouse's own. The rows go into MergeTree tables of an
in-process ClickHouse, each table is merged into one part, and the engine's
system tables are read for what each column takes. `patterns_data` is made by
the statements of config/clickhouse/init.sql themselves, indexes included, and
filled with the rows KATO's own writer prepares (ClickHouseWriter._prepare_row).
The second table is this module's: its rows are ordered by proto and then name,
so a family's members lie together.

The engine is the `chdb` package, which is not one of KATO's requirements and
which only a run of this module needs:

    pip install chdb

A result names the engine's version. No ClickHouse server is asked, so the
figures are those of that engine and not of a deployed server of another
version; SIZES below says how to read them on a server.

Each table is written three times, under three settings of its codecs:

    LZ4         no codec on a column, and `enable_adaptive_codec_selection = 0`: the engine's default codec for
                a part it writes below 100 MiB
    ZSTD(3)     `CODEC(ZSTD(3))` on every column: the engine's default codec for a part of 100 MiB or more
    adaptive    no codec on a column, and `enable_adaptive_codec_selection = 1`: a merge chooses a codec for each
                block of a column, which is this engine's default for a merged part

ClickHouse's reference for column codecs describes the default by a part's
size (https://clickhouse.com/docs/reference/statements/create/table/codec).

Every part is written wide (one file for each stream of a column), as a part of
10 MiB or more is, so that a table of a thousand rows is laid out as a large one.

The two times of a row are stand-ins: a result holds no time of a run. Pattern
number i, in the order the node first stored them, is given second i after a
fixed moment, in both of its time columns.

A result holds, for each table, its rows and {column: [uncompressed, LZ4,
ZSTD(3), adaptive]} in bytes of column data, and for each codec what the part
takes beside it (marks, primary index, skipping indexes). `layout_bytes` adds
tables up into a layout:

    today                   every_pattern
    whole                   protos, and variations_whole without its token set
    whole_with_token_set    protos, and variations_whole
    differences             protos, and variations_as_differences

The result also counts what a learn writes to Redis for a pattern beside its
frequency key: one member of a `symbol_to_patterns` set for each distinct symbol.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

from benchmarks.variation_learning import delta, feedback, hierarchy, naming
from kato.representations.pattern import Pattern
from kato.storage.clickhouse_writer import ClickHouseWriter

REPO = Path(__file__).resolve().parents[2]
SCHEMA = REPO / 'config' / 'clickhouse' / 'init.sql'
GATES = naming.SEQUENCE_GATES
TABLES = ('every_pattern', 'protos', 'variations_whole', 'variations_as_differences')
CODECS = ('LZ4', 'ZSTD(3)', 'adaptive')
LAYOUTS = ('today', 'whole', 'whole_with_token_set', 'differences')
# The tables a layout is made of, and the groups of columns it leaves out of one of them.
LAYOUT_TABLES = {'today': ('every_pattern',), 'whole': ('protos', 'variations_whole'),
                 'whole_with_token_set': ('protos', 'variations_whole'),
                 'differences': ('protos', 'variations_as_differences')}
LEFT_OUT = {('whole', 'variations_whole'): ('token_set',)}
KB_ID = 'node'
FIRST_SECOND = 1_600_000_000
# The columns of a row, by what they are for.
GROUPS = {
    'events': ('pattern_data', 'difference'),
    'token_set': ('token_set', 'token_count'),
    'minhash_and_lsh': ('minhash_sig', 'lsh_bands'),
    'names': ('name', 'proto'),
    'times': ('created_at', 'updated_at'),
    'other': ('kb_id', 'length', 'first_token', 'last_token'),
}
GROUP_OF = {column: group for group, columns in GROUPS.items() for column in columns}
# The table KATO's schema makes, and the two this module makes for variations.
PATTERNS = 'kato.patterns_data'
VARIATION_COLUMNS = {
    'variations_whole': "kb_id String, proto String, name String, pattern_data Array(Array(String)), "
                        "length UInt32, token_set Array(String), token_count UInt32, created_at DateTime",
    'variations_as_differences': "kb_id String, proto String, name String, difference String, length UInt32, "
                                 "created_at DateTime",
}
VARIATION_ENGINE = "ENGINE = MergeTree() PARTITION BY kb_id ORDER BY (kb_id, proto, name) SETTINGS index_granularity = 8192"
# What the system tables call the figures a result holds, for a reader who repeats them on a server.
SIZES = ("system.parts_columns: column_data_uncompressed_bytes, column_data_compressed_bytes; "
         "system.parts: bytes_on_disk, marks_bytes, primary_key_size, secondary_indices_compressed_bytes, "
         "secondary_indices_marks_bytes")
ENGINE_DEFAULTS = ('string_serialization_version', 'serialization_info_version', 'enable_adaptive_codec_selection')


def schema_statements() -> list[str]:
    """The statements of KATO's schema file, split as the repository's own applier splits them."""
    spec = importlib.util.spec_from_file_location('apply_clickhouse_schema',
                                                  REPO / 'scripts' / 'apply_clickhouse_schema.py')
    applier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(applier)
    return applier.split_statements(SCHEMA.read_text())


def need_engine() -> None:
    if importlib.util.find_spec('chdb') is None:
        raise RuntimeError("layout.py sizes its tables in an in-process ClickHouse, the chdb package: pip install chdb")


class Engine:
    """An in-process ClickHouse on a scratch folder, with KATO's schema applied."""

    def __init__(self, folder: str):
        need_engine()
        from chdb import session

        self.folder = folder
        self.session = session.Session(os.path.join(folder, 'store'))
        self.made = 0
        for statement in schema_statements():
            self.do(statement)

    def do(self, statement: str) -> None:
        self.session.query(statement)

    def ask(self, question: str) -> list:
        """The rows a query gives, with a 64-bit number as a number."""
        answer = self.session.query(question + " SETTINGS output_format_json_quote_64bit_integers = 0", 'JSON')
        return json.loads(answer.bytes().decode())['data']

    def describe(self) -> dict:
        defaults = {row['name']: row['value'] for row in self.ask(
            "SELECT name, value FROM system.merge_tree_settings WHERE name IN ("
            + ', '.join(f"'{name}'" for name in ENGINE_DEFAULTS) + ")")}
        return {'chdb': importlib.metadata.version('chdb'), 'clickhouse': self.ask("SELECT version() AS v")[0]['v'],
                'defaults': {name: defaults[name] for name in ENGINE_DEFAULTS}}

    def close(self) -> None:
        self.session.close()


def written(engine: Engine, table: str, rows: list, codec: str) -> tuple[dict, dict]:
    """Write `rows` to a new table laid out as `table`, merge it into one part, and read what it takes.

    ({column: [uncompressed, stored]}, what the part takes beside its column data), in bytes.
    """
    name = f'sized_{engine.made}'
    engine.made += 1
    made = f'kato.{name}'
    if table in VARIATION_COLUMNS:
        engine.do(f"CREATE TABLE {made} ({VARIATION_COLUMNS[table]}) {VARIATION_ENGINE}")
    else:
        engine.do(f"CREATE TABLE {made} AS {PATTERNS}")
    engine.do(f"ALTER TABLE {made} MODIFY SETTING min_bytes_for_wide_part = 0, min_rows_for_wide_part = 0, "
              f"enable_adaptive_codec_selection = {int(codec == 'adaptive')}")
    columns = engine.ask(f"SELECT name, type FROM system.columns WHERE database = 'kato' AND table = '{name}' "
                         f"ORDER BY position")
    if codec not in ('LZ4', 'adaptive'):
        for column in columns:
            engine.do(f"ALTER TABLE {made} MODIFY COLUMN {column['name']} CODEC({codec})")

    given = sorted(({column['name']: row[column['name']] for column in columns} for row in rows),
                   key=lambda row: row['name'])
    path = os.path.join(engine.folder, f'{name}.jsonl')
    with open(path, 'w') as out:
        for row in given:
            out.write(json.dumps(row, ensure_ascii=False))
            out.write('\n')
    structure = ', '.join(f"{column['name']} {column['type']}" for column in columns).replace("'", "\\'")
    engine.do(f"INSERT INTO {made} SELECT * FROM file('{path}', 'JSONEachRow', '{structure}')")
    engine.do(f"OPTIMIZE TABLE {made} FINAL")

    read = ', '.join(f"toUnixTimestamp({column['name']}) AS {column['name']}" if column['type'] == 'DateTime'
                     else column['name'] for column in columns)
    if engine.ask(f"SELECT {read} FROM {made} ORDER BY name") != given:
        raise ValueError(f"{table} under {codec}: the engine does not give back the rows it was given")
    parts = engine.ask(
        "SELECT part_type, rows, bytes_on_disk, data_compressed_bytes, marks_bytes, primary_key_size, "
        "secondary_indices_compressed_bytes, secondary_indices_marks_bytes "
        f"FROM system.parts WHERE database = 'kato' AND table = '{name}' AND active")
    if len(parts) != 1 or parts[0]['part_type'] != 'Wide' or parts[0]['rows'] != len(rows):
        raise ValueError(f"{table} under {codec}: expected one wide part of {len(rows)} rows, found {parts}")
    part = parts[0]
    sizes = {row['column']: [row['raw'], row['held']] for row in engine.ask(
        "SELECT column, column_data_uncompressed_bytes AS raw, column_data_compressed_bytes AS held "
        f"FROM system.parts_columns WHERE database = 'kato' AND table = '{name}' AND active ORDER BY column_position")}
    if sum(held for _raw, held in sizes.values()) != part['data_compressed_bytes']:
        raise ValueError(f"{table} under {codec}: the columns do not add up to the part's data")
    engine.do(f"DROP TABLE {made} SYNC")
    os.remove(path)
    return sizes, {'bytes_on_disk': part['bytes_on_disk'], 'marks': part['marks_bytes'],
                   'primary_index': part['primary_key_size'],
                   'skipping_indexes': part['secondary_indices_compressed_bytes']
                   + part['secondary_indices_marks_bytes']}


def sized(engine: Engine, table: str, rows: list) -> dict:
    """{'rows', 'columns': {column: [uncompressed, LZ4, ZSTD(3), adaptive]}, 'part': {codec: ...}} of a table."""
    out = {'rows': len(rows), 'columns': {}, 'part': {}}
    if not rows:
        return out
    for codec in CODECS:
        sizes, part = written(engine, table, rows, codec)
        for column, (raw, held) in sizes.items():
            entry = out['columns'].setdefault(column, [raw])
            if entry[0] != raw:
                raise ValueError(f"{table}: {column} is not the same uncompressed under {codec}")
            entry.append(held)
        out['part'][codec] = part
    return out


def grouped(table: dict, left_out=()) -> dict:
    """{group of columns: [uncompressed, LZ4, ZSTD(3), adaptive]} of one table of a result."""
    out = {group: [0] * (1 + len(CODECS)) for group in GROUPS}
    for column, sizes in table['columns'].items():
        if GROUP_OF[column] not in left_out:
            out[GROUP_OF[column]] = [a + b for a, b in zip(out[GROUP_OF[column]], sizes, strict=True)]
    return out


def layout_bytes(tables: dict, layout: str) -> dict:
    """{group of columns: [uncompressed, LZ4, ZSTD(3), adaptive]} of a layout: its tables added up."""
    out = {group: [0] * (1 + len(CODECS)) for group in GROUPS}
    for table in LAYOUT_TABLES[layout]:
        for group, sizes in grouped(tables[table], LEFT_OUT.get((layout, table), ())).items():
            out[group] = [a + b for a, b in zip(out[group], sizes, strict=True)]
    return out


def pattern_row(events: list, second: int) -> dict:
    """The row KATO's writer prepares for a pattern, with the stand-in `second` as its two times."""
    row = ClickHouseWriter._prepare_row(SimpleNamespace(kb_id=KB_ID), Pattern(events))
    row['minhash_sig'] = [int(value) for value in row['minhash_sig']]
    row['lsh_bands'] = [int(value) for value in row['lsh_bands']]
    row['created_at'] = row['updated_at'] = second
    return row


def rows_of(node, owner: dict) -> tuple[dict, list]:
    """({name: its row of `patterns_data`}, the variations' rows of the second table) of a node of families."""
    rows = {name: pattern_row(node.data[name], FIRST_SECOND + index) for index, name in enumerate(node.data)}
    variations = [{'kb_id': KB_ID, 'proto': owner[name], 'name': name, 'pattern_data': node.data[name],
                   'difference': hierarchy.compact(delta.make(node.data[owner[name]], node.data[name], 'blocks')),
                   'length': rows[name]['length'], 'token_set': rows[name]['token_set'],
                   'token_count': rows[name]['token_count'], 'created_at': rows[name]['created_at']}
                  for name in sorted(owner, key=lambda name: (owner[name], name))]
    return rows, variations


def run_gate(job) -> dict:
    gate, spec = job
    _made, occurrences, _queries = feedback.source_of(spec, 0)
    learned = feedback.learn_stream(f'variation:{gate}', None, occurrences, bounded=True)
    node, owner = learned.node, learned.owner
    rows, variations = rows_of(node, owner)
    members = {name: len(rows[name]['token_set']) for name in node.data}
    with tempfile.TemporaryDirectory() as folder:
        engine = Engine(folder)
        try:
            described = engine.describe()
            tables = {'every_pattern': sized(engine, 'every_pattern', list(rows.values())),
                      'protos': sized(engine, 'protos', [rows[name] for name in sorted(learned.protos)]),
                      'variations_whole': sized(engine, 'variations_whole', variations),
                      'variations_as_differences': sized(engine, 'variations_as_differences', variations)}
        finally:
            engine.close()
    return {
        'gate': gate, 'patterns': len(node.data), 'protos': len(learned.protos), 'variations': len(owner),
        'engine': described, 'tables': tables,
        'symbol_set_members': {'protos': sum(members[name] for name in learned.protos),
                               'variations': sum(members[name] for name in owner)},
        'symbols': {'protos': sum(len(node.flat[name]) for name in learned.protos),
                    'variations': sum(len(node.flat[name]) for name in owner)},
    }


def run(key: str, data, tutorials=None, learn_cap: int = 1000, gates=GATES, jobs: int = 2, log=None) -> dict:
    """The tables of one real data set of real.py, for each gate its families were formed through."""
    need_engine()
    spec = ('real', key, str(data), None if tutorials is None else str(tutorials), learn_cap)
    feedback.source_of(spec, 0)               # read once here, so that forked workers find the data already read
    jobs_to_run = [(gate, spec) for gate in gates]
    if jobs > 1:
        with Pool(jobs) as pool:
            results = pool.map(run_gate, jobs_to_run)
    else:
        results = [run_gate(job) for job in jobs_to_run]
    engines = [result.pop('engine') for result in results]
    if any(engine != engines[0] for engine in engines):
        raise ValueError(f"the gates were sized by different engines: {engines}")
    if log:
        for result in results:
            log(f"{result['gate']}: LZ4 bytes " + ', '.join(
                f"{layout} {sum(sizes[1] for sizes in layout_bytes(result['tables'], layout).values())}"
                for layout in LAYOUTS))
    return {'experiment': 'layout', 'source': key, 'learn_cap': learn_cap, 'engine': engines[0],
            'codecs': list(CODECS), 'first_second': FIRST_SECOND, 'gates': results}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--learn', type=int, default=1000)
    parser.add_argument('--gates', default=','.join(GATES))
    parser.add_argument('--jobs', type=int, default=2)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.learn, arguments.gates.split(','),
                 arguments.jobs, log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
