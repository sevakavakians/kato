"""The design suite's notes, built from its result files.

    python -m benchmarks.variation_learning.report benchmarks/results/variation_learning/design

report.py's main reads the suite from run.json and comes here. As there, every
table and every figure in the text is a `{{name}}` in the template
(notes_design_template.md), a statement the text makes about the results is in
`claims`, and the notes are not built while one of them does not hold.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from benchmarks.variation_learning import feedback, guard, layout, real, run
from benchmarks.variation_learning.report import (
    _ITEM,
    SHORT_LABELS,
    SOURCE_LABELS,
    number,
    p_value,
    rewrap,
    table,
)

TEMPLATE = Path(__file__).with_name('notes_design_template.md')
TABLE_SOURCES = real.TABLES                    # a row ends in its outcome: the event a query asks for
GUARD_LABELS = {'count': "no guard", 'count+end': "`end`", 'count+wrong': "`wrong`", 'count+end+wrong': "both"}
PATH_LABELS = {'flat': "`flat`", 'bound': "`bound`", 'gated': "`gated`", 'top5': "`top5`", 'top1': "`top1`",
               'protos': "`protos`", 'protos+futures': "`protos+futures`"}


def load(run_dir: Path) -> dict:
    """The result files of the design suite, by experiment and data set.

    Where the real suite's results lie beside them (benchmarks/results/variation_learning/real), its record and
    its feedback results are loaded too: the two suites share arms, and `claims` checks that they agree on them.
    """
    record = json.loads((run_dir / 'run.json').read_text())
    sources = record['settings']['sources']
    out = {'record': record}
    for experiment in run.DESIGN_EXPERIMENTS:
        out[experiment] = {key: json.loads((run_dir / f'{experiment}_{key}.json').read_text()) for key in sources}
    real_dir = run_dir.parent / 'real'
    if (real_dir / 'run.json').exists():
        out['real_record'] = json.loads((real_dir / 'run.json').read_text())
        out['feedback'] = {key: json.loads((real_dir / f'feedback_{key}.json').read_text()) for key in sources}
    else:
        out['real_record'], out['feedback'] = None, {}
    return out


# ---------------------------------------------------------------------------------- arithmetic

def by_arm(result: dict) -> dict:
    return {arm['arm']: arm for arm in result['arms']}


def against(first: str, second: str) -> tuple[int, int, float]:
    """(gained, lost, p): the queries only the first, or only the second, of two nodes answered right."""
    gained = sum(1 for a, b in zip(first, second, strict=True) if a == '1' and b == '0')
    lost = sum(1 for a, b in zip(first, second, strict=True) if a == '0' and b == '1')
    return gained, lost, feedback.sign_test(gained, lost)


def pooled(results: dict, first: str, second: str, keys=None) -> tuple[int, int, float, int]:
    """(gained, lost, p, queries) of arm `first` against arm `second`, query by query over several data sets."""
    keys = list(results) if keys is None else keys
    one = ''.join(by_arm(results[key])[first]['right_each'] for key in keys)
    other = ''.join(by_arm(results[key])[second]['right_each'] for key in keys)
    return (*against(one, other), len(one))


def pair_text(gained: int, lost: int, p: float) -> str:
    return f"{gained}, {lost} ({p_value(p)})"


def share(part: float, whole: float, digits: int = 0) -> str:
    return f"{100 * part / whole:.{digits}f}%" if whole else "0%"


def change(right: int, base: int, queries: int) -> str:
    return f"{100 * (right - base) / queries:+.1f}"


def path_of(at: dict, path: str) -> dict:
    return next(entry for entry in at['paths'] if entry['path'] == path)


def at_recall(families: dict, recall: float) -> dict:
    return next(at for at in families['recalls'] if at['recall_threshold'] == recall)


# ---------------------------------------------------------------------------------- tables

def guard_tables(results: dict) -> dict:
    guards, settings = results['guard'], results['record']['settings']['guard']
    out = {}
    for gate in settings['gates']:
        rows = []
        for key, result in guards.items():
            arms, queries = by_arm(result), result['queries']
            base = arms['all']
            row = [SHORT_LABELS[key], f"{base['right']} of {queries}"]
            for mode in settings['modes']:
                arm = arms[f'{mode}:{gate}']
                p = against(arm['right_each'], base['right_each'])[2]
                row.append(f"{share(arm['patterns'], base['patterns'])}; {change(arm['right'], base['right'], queries)} "
                           f"({p_value(p)})")
            rows.append(row)
        out[f'table:guard:{gate}'] = table(
            ["Data set", "`all`: right"] + [f"{GUARD_LABELS[mode]}: patterns kept; points (p)" for mode in settings['modes']],
            rows)

    groups = (("All 9 data sets", list(guards)), ("The 2 tables", [key for key in guards if key in TABLE_SOURCES]),
              ("The 7 sequence data sets", [key for key in guards if key not in TABLE_SOURCES]))
    rows = []
    for gate in settings['gates']:
        for mode in settings['modes']:
            arm = f'{mode}:{gate}'
            row = [f"`{gate}`", GUARD_LABELS[mode]]
            for _label, keys in groups:
                patterns = sum(by_arm(guards[key])[arm]['patterns'] for key in keys)
                everything = sum(by_arm(guards[key])['all']['patterns'] for key in keys)
                gained, lost, p, _queries = pooled(guards, arm, 'all', keys)
                row.append(f"{share(patterns, everything)}; {pair_text(gained, lost, p)}")
            if mode == 'count':
                row.append("")
            else:
                gained, lost, p, _queries = pooled(guards, arm, guard.unguarded(arm), groups[1][1])
                row.append(pair_text(gained, lost, p))
            row.append(number(sum(by_arm(guards[key])[arm]['kept_by_end'] + by_arm(guards[key])[arm]['kept_by_wrong']
                                  for key in guards)))
            rows.append(row)
    out['table:guard_pooled'] = table(
        ["Gate", "Guard"] + [f"{label}: patterns kept; gained, lost against `all` (p)" for label, _keys in groups]
        + ["The 2 tables: gained, lost against no guard (p)", "Sequences a guard stored"], rows)
    return out


def online_tables(results: dict) -> dict:
    online, gates = results['online'], results['record']['settings']['online']['gates']
    rows = []
    for key, result in online.items():
        arms, length = by_arm(result), result['stream']
        base = arms['all']
        row = [SHORT_LABELS[key], str(length), f"{base['right']}; {number(base['patterns_after'])}",
               str(arms['all/frozen']['right'])]
        for gate in gates:
            counted, missed = arms[f'count:{gate}'], arms[f'count:{gate}/miss']
            row.append(f"{counted['right']}; {share(counted['patterns_after'], base['patterns_after'])}")
            row.append(f"{missed['right']}; {share(missed['patterns_after'], base['patterns_after'])}; "
                       f"{missed['stored_on_a_miss']}")
        rows.append(row)
    header = ["Data set", "Sequences in the stream", "`all`: right; patterns at the end", "`all/frozen`: right"]
    for gate in gates:
        header += [f"`count:{gate}`: right; patterns", "with `/miss`: right; patterns; stored on a miss"]
    out = {'table:online': table(header, rows)}

    rows = [["`all` against `all/frozen`", pair_text(*pooled(online, 'all', 'all/frozen')[:3])] + [""] * (len(gates) - 1)]
    for label, first, second in (("`count` against `all`", 'count:{gate}', 'all'),
                                 ("`count/miss` against `count`", 'count:{gate}/miss', 'count:{gate}'),
                                 ("`count/miss` against `all`", 'count:{gate}/miss', 'all')):
        rows.append([label] + [pair_text(*pooled(online, first.format(gate=gate), second.format(gate=gate))[:3])
                               for gate in gates])
    out['table:online_pooled'] = table(["Over the 9 data sets, query by query: gained, lost (p)"]
                                       + [f"`{gate}`" for gate in gates], rows)
    return out


def naming_tables(results: dict) -> dict:
    naming = results['naming']
    out = {}
    for level in ('sequences', 'chunks'):
        rows, reach = [], []
        for key, result in naming.items():
            for entry in result['levels']:
                if entry['level'] != level:
                    continue
                content, other = entry['content'], entry['difference']
                rows.append([
                    SHORT_LABELS[key], f"`{entry['gate']}`", number(content['learns']),
                    f"{number(content['matching_passes'])}; {number(other['matching_passes'])} "
                    f"({other['matching_passes'] / content['matching_passes']:.1f}x)",
                    f"{number(content['records'])}; {number(other['records'])}",
                    f"{other['sequences_held_more_than_once']}",
                    f"{other['stored_again_under_another_proto']}; {other['stored_again_whole']}"])
                passes = content['matching_passes']
                reach.append([
                    SHORT_LABELS[key], f"`{entry['gate']}`", number(passes), number(round(content['rows_asked'] / passes)),
                    f"{number(round(content['rows_under_recall'] / passes))} "
                    f"({share(content['rows_under_recall'], content['rows_asked'])})",
                    f"{content['rows_in_reach'] / passes:.1f} ({share(content['rows_in_reach'], content['rows_asked'], 1)})"])
        out[f'table:naming:{level}'] = table(
            ["Data set", "Gate", "Learns", "Matching passes: content name; proto's name and difference",
             "Records at the end: content; difference", "Sequences two records hold",
             "Learns that stored a held sequence again: under another proto; whole"], rows)
        out[f'table:reach:{level}'] = table(
            ["Data set", "Gate", "Matching passes", "Protos in the node, on average over the passes",
             "Rows KATO's recall bound returns for a prediction", "Rows within the gate's reach"], reach)
    return out


def search_tables(results: dict) -> dict:
    search, settings = results['search'], results['record']['settings']['search']
    out = {}
    for recall in settings['recall_thresholds']:
        rows = []
        for key, result in search.items():
            for families in result['gates']:
                at = at_recall(families, recall)
                flat = path_of(at, 'flat')
                row = [SHORT_LABELS[key], f"`{families['gate']}`", f"{families['protos']} + {families['variations']}",
                       f"{flat['right']}; {flat['read'] / result['queries']:.0f}"]
                for path in settings['paths'][1:]:
                    entry = path_of(at, path)
                    row.append(f"{entry['right']}; {entry['differs_from_flat']}; "
                               f"{share(entry['read'] + entry['rebuilt'], flat['read'])}")
                rows.append(row)
        out[f'table:search:{recall}'] = table(
            ["Data set", "Families formed through", "Protos + variations", "`flat`: right; patterns matched for a query"]
            + [f"{PATH_LABELS[path]}: right; answers that differ; matched" for path in settings['paths'][1:]], rows)

        rows = []
        for path in settings['paths']:
            row = [PATH_LABELS[path]]
            for gate in settings['gates']:
                one, flat_each, differs, matched, flat_matched, ensemble, flat_ensemble = '', '', 0, 0, 0, 0, 0
                for result in search.values():
                    families = next(entry for entry in result['gates'] if entry['gate'] == gate)
                    at = at_recall(families, recall)
                    entry, flat = path_of(at, path), path_of(at, 'flat')
                    one += entry['right_each']
                    flat_each += flat['right_each']
                    differs += entry['differs_from_flat']
                    matched += entry['read'] + entry['rebuilt']
                    flat_matched += flat['read']
                    ensemble += entry['ensemble']
                    flat_ensemble += flat['ensemble']
                gained, lost, p = against(one, flat_each)
                row += [f"{number(one.count('1'))} of {number(len(one))}", f"{differs}; {pair_text(gained, lost, p)}",
                        f"{share(matched, flat_matched)}; {share(ensemble, flat_ensemble)}"]
            rows.append(row)
        header = ["Path"]
        for gate in settings['gates']:
            header += [f"`{gate}`: right", "Answers that differ from `flat`'s; gained, lost (p)",
                       "Patterns matched; predictions in the ensemble, `flat` = 100%"]
        out[f'table:search_pooled:{recall}'] = table(header, rows)
    return out


# Where a codec's bytes are in a column's sizes: [uncompressed, LZ4, ZSTD(3), adaptive].
RAW = 0
LZ4, ZSTD, ADAPTIVE = (1 + layout.CODECS.index(codec) for codec in ('LZ4', 'ZSTD(3)', 'adaptive'))
GROUP_LABELS = {'events': "Events", 'token_set': "Token set", 'minhash_and_lsh': "MinHash and LSH",
                'names': "Names", 'times': "Times", 'other': "Other"}
NAME_BYTES = 40                                 # a pattern's name: the 40 hexadecimal digits of a SHA-1
ENOUGH = 150                                    # variations a family set needs before a mean for one is given
EVENTFUL = ('hdfs', 'bpi2012', 'sepsis')        # the data sets whose events take more bytes than their hashes


def total(groups: dict, codec: int) -> int:
    return sum(sizes[codec] for sizes in groups.values())


def every_pattern(result: dict) -> dict:
    """{group: sizes} of a data set's patterns as KATO stores them today: the same whatever the gate."""
    return layout.grouped(result['gates'][0]['tables']['every_pattern'])


def variation_bytes(families: dict, codec: int) -> dict:
    """What one variation takes on average under `codec`, in each way of storing it."""
    tables_, variations = families['tables'], families['variations']
    if not variations:
        return {}
    whole = layout.grouped(tables_['variations_whole'])
    return {
        'today': (total(layout.grouped(tables_['every_pattern']), codec)
                  - total(layout.grouped(tables_['protos']), codec)) / variations,
        'whole': (total(whole, codec) - whole['token_set'][codec]) / variations,
        'token_set': whole['token_set'][codec] / variations,
        'difference': total(layout.grouped(tables_['variations_as_differences']), codec) / variations,
        'name': tables_['variations_whole']['columns']['name'][codec] / variations,
        'proto': tables_['variations_whole']['columns']['proto'][codec] / variations,
    }


def layout_tables(results: dict) -> dict:
    layouts = results['layout']
    out = {}
    for label, codec in (('lz4', LZ4), ('zstd', ZSTD)):
        rows = []
        for key, result in layouts.items():
            today, patterns = every_pattern(result), result['gates'][0]['patterns']
            stored = total(today, codec)
            rows.append([SHORT_LABELS[key], number(patterns), number(total(today, RAW)), number(stored),
                         f"{stored / patterns:.0f}"] + [share(today[group][codec], stored) for group in GROUP_LABELS])
        out[f'table:layout_today:{label}'] = table(
            ["Data set", "Patterns", "Bytes uncompressed", "Bytes stored", "For one pattern"]
            + [f"{text}: share" for text in GROUP_LABELS.values()], rows)

    rows = []
    for key, result in layouts.items():
        today, patterns = every_pattern(result), result['gates'][0]['patterns']
        names = result['gates'][0]['tables']['every_pattern']['columns']['name']
        rows.append([SHORT_LABELS[key]] + [f"{total(today, codec) / patterns:.0f}" for codec in (LZ4, ZSTD, ADAPTIVE)]
                    + [f"{names[codec] / patterns:.1f}" for codec in (LZ4, ZSTD, ADAPTIVE)])
    out['table:layout_codecs'] = table(
        ["Data set", "One pattern: `LZ4`", "`ZSTD(3)`", "`adaptive`", "Its name: `LZ4`", "`ZSTD(3)`", "`adaptive`"], rows)

    rows, members = [], []
    for key, result in layouts.items():
        for families in result['gates']:
            tables_ = families['tables']
            sizes = {name: {codec: total(layout.layout_bytes(tables_, name), codec) for codec in (LZ4, ZSTD)}
                     for name in layout.LAYOUTS}
            row = [SHORT_LABELS[key], f"`{families['gate']}`", f"{families['protos']} + {families['variations']}"]
            for codec in (LZ4, ZSTD):
                each = variation_bytes(families, codec) if families['variations'] >= ENOUGH else {}
                row += [number(sizes['today'][codec]),
                        ' / '.join(share(sizes[name][codec], sizes['today'][codec]) for name in layout.LAYOUTS[1:]),
                        ' / '.join(f"{each[name]:.0f}" for name in ('today', 'whole', 'token_set', 'difference'))
                        if each else ""]
            rows.append(row)
            held = families['symbol_set_members']
            everything = held['protos'] + held['variations']
            members.append([SHORT_LABELS[key], f"`{families['gate']}`", number(everything),
                            f"{number(held['variations'])} ({share(held['variations'], everything)})",
                            number(NAME_BYTES * everything), number(sizes['today'][LZ4]),
                            number(sizes['today'][ZSTD])])
    header = ["Data set", "Families formed through", "Protos + variations"]
    for codec in ('LZ4', 'ZSTD(3)'):
        header += [f"`{codec}`: `today`, bytes", "`whole` / `whole_with_token_set` / `differences`, as shares of `today`",
                   "One variation: as a pattern today / whole / its token set / as a difference"]
    out['table:layout'] = table(header, rows)
    out['table:layout_redis'] = table(
        ["Data set", "Families formed through", "Members of the `symbol_to_patterns` sets",
         "Of them, a variation's name (share)", "Bytes of the names in the sets, 40 each",
         "The node's column data in ClickHouse: `LZ4`", "`ZSTD(3)`"], members)
    return out


def data_table(results: dict) -> dict:
    rows = []
    for key in results['record']['settings']['sources']:
        guarded, followed = results['guard'][key], results['online'][key]
        base = by_arm(guarded)['all']
        chunks = next((entry['content']['learns'] for entry in results['naming'][key]['levels']
                       if entry['level'] == 'chunks'), None)
        rows.append([SOURCE_LABELS[key], number(base['learns']), number(base['patterns']), str(guarded['queries']),
                     str(followed['stream']), "" if chunks is None else number(chunks)])
    return {'table:design_data': table(
        ["Data set", "Sequences learned", "Patterns in `all`", "Queries", "Held-out sequences in the stream",
         "Chunks of 8 events"], rows)}


def tables(results: dict) -> dict:
    return {**data_table(results), **guard_tables(results), **online_tables(results), **naming_tables(results),
            **search_tables(results), **layout_tables(results)}


# ---------------------------------------------------------------------------------- figures and claims



def said(p: float) -> str:
    """A p value as words: "p = 0.625" or "p < 0.001"."""
    text = p_value(p)
    return "p < " + text[1:] if text.startswith('<') else "p = " + text


def put_pair(out: dict, stem: str, gained: int, lost: int, p: float) -> None:
    out[f'{stem}.gained'], out[f'{stem}.lost'], out[f'{stem}.pt'] = str(gained), str(lost), said(p)


def spread(values, form) -> tuple[str, str]:
    values = list(values)
    return form(min(values)), form(max(values))


def groups_of(results: dict) -> dict:
    """The data sets by kind: a table's row ends in its outcome, the event every query on it asks for."""
    keys = list(results['guard'])
    return {'all': keys, 'tables': [key for key in keys if key in TABLE_SOURCES],
            'sequences': [key for key in keys if key not in TABLE_SOURCES]}


def kept_share(guards: dict, arm: str, keys) -> float:
    return sum(by_arm(guards[key])[arm]['patterns'] for key in keys) / sum(
        by_arm(guards[key])['all']['patterns'] for key in keys)


STRICTER = ('count+wrong:evidence_ratio_whole:0.5', 'count:evidence_ratio_whole:0.65')


def guard_figures(results: dict) -> dict:
    guards, settings, groups = results['guard'], results['record']['settings']['guard'], groups_of(results)
    out = {f'guard.queries.{name}': number(sum(guards[key]['queries'] for key in keys)) for name, keys in groups.items()}
    out['guard.learns'] = number(sum(by_arm(guards[key])['all']['learns'] for key in groups['all']))
    for gate in settings['gates']:
        for mode in settings['modes']:
            arm = f'{mode}:{gate}'
            for name, keys in groups.items():
                stem = f'guard.{name}.{arm}'
                out[f'{stem}.kept'] = f"{kept_share(guards, arm, keys):.0%}"
                put_pair(out, stem, *pooled(guards, arm, 'all', keys)[:3])
                if mode != 'count':
                    put_pair(out, f'{stem}.vs', *pooled(guards, arm, guard.unguarded(arm), keys)[:3])
            out[f'guard.stored.{arm}'] = number(sum(by_arm(guards[key])[arm]['kept_by_end']
                                                    + by_arm(guards[key])[arm]['kept_by_wrong'] for key in groups['all']))
            out[f'guard.fires.{arm}'] = number(sum(by_arm(guards[key])[arm]['fires'] for key in groups['all']))
    for key in groups['all']:
        arms = by_arm(guards[key])
        out[f'guard.{key}.queries'] = str(guards[key]['queries'])
        for arm, entry in arms.items():
            out[f'guard.{key}.{arm}.right'] = str(entry['right'])
            if arm != 'all':
                put_pair(out, f'guard.{key}.{arm}', *against(entry['right_each'], arms['all']['right_each']))
    put_pair(out, 'guard.stricter', *pooled(guards, *STRICTER)[:3])
    for index, arm in enumerate(STRICTER):
        out[f'guard.stricter.{index}.kept'] = f"{kept_share(guards, arm, groups['all']):.0%}"
    return out


def online_figures(results: dict) -> dict:
    online, gates = results['online'], results['record']['settings']['online']['gates']
    keys = list(online)
    out = {'online.queries': number(sum(online[key]['stream'] for key in keys)),
           'online.stream': str(results['record']['settings']['online']['stream'])}
    put_pair(out, 'online.all.frozen', *pooled(online, 'all', 'all/frozen')[:3])
    everything = sum(by_arm(online[key])['all']['patterns_after'] for key in keys)
    for gate in gates:
        counted, missed = f'count:{gate}', f'count:{gate}/miss'
        put_pair(out, f'online.{gate}.count.all', *pooled(online, counted, 'all')[:3])
        put_pair(out, f'online.{gate}.miss.count', *pooled(online, missed, counted)[:3])
        put_pair(out, f'online.{gate}.miss.all', *pooled(online, missed, 'all')[:3])
        for name, arm in (('count', counted), ('miss', missed)):
            out[f'online.{gate}.{name}.patterns'] = share(sum(by_arm(online[key])[arm]['patterns_after'] for key in keys),
                                                          everything)
        out[f'online.{gate}.stored_on_a_miss'] = number(sum(by_arm(online[key])[missed]['stored_on_a_miss'] for key in keys))
    return out


def naming_levels(results: dict, level: str) -> list[tuple[str, dict]]:
    return [(key, entry) for key, result in results['naming'].items() for entry in result['levels']
            if entry['level'] == level]


def naming_figures(results: dict) -> dict:
    out = {}
    for level in ('sequences', 'chunks'):
        entries = naming_levels(results, level)
        out[f'naming.{level}.ratio.min'], out[f'naming.{level}.ratio.max'] = spread(
            (entry['difference']['matching_passes'] / entry['content']['matching_passes'] for _key, entry in entries),
            "{:.1f}".format)
        out[f'naming.{level}.twice'] = number(sum(entry['difference']['sequences_held_more_than_once']
                                                  for _key, entry in entries))
        out[f'naming.{level}.twice.most'] = str(max(entry['difference']['sequences_held_more_than_once']
                                                    for _key, entry in entries))
        asked = sum(entry['content']['rows_asked'] for _key, entry in entries)
        out[f'naming.{level}.reach'] = share(sum(entry['content']['rows_in_reach'] for _key, entry in entries), asked, 1)
        out[f'naming.{level}.recall'] = share(sum(entry['content']['rows_under_recall'] for _key, entry in entries), asked)
        out[f'naming.{level}.reach.min'], out[f'naming.{level}.reach.max'] = spread(
            (entry['content']['rows_in_reach'] / entry['content']['rows_asked'] for _key, entry in entries),
            "{:.0%}".format)
        out[f'naming.{level}.recall.min'], out[f'naming.{level}.recall.max'] = spread(
            (entry['content']['rows_under_recall'] / entry['content']['rows_asked'] for _key, entry in entries),
            "{:.0%}".format)
        for gate in sorted({entry['gate'] for _key, entry in entries}):
            of_gate = [entry for _key, entry in entries if entry['gate'] == gate]
            content = sum(entry['content']['matching_passes'] for entry in of_gate)
            other = sum(entry['difference']['matching_passes'] for entry in of_gate)
            stem = f'naming.{level}.{gate}'
            out[f'{stem}.learns'] = number(sum(entry['content']['learns'] for entry in of_gate))
            out[f'{stem}.content'], out[f'{stem}.difference'] = number(content), number(other)
            out[f'{stem}.ratio'] = f"{other / content:.2f}"
    out['naming.chunk'] = str(results['record']['settings']['naming']['chunk'])
    return out


def search_pooled(results: dict, recall: float, gate: str, path: str) -> dict:
    """One path over every data set: its answers against `flat`'s, and what it matched."""
    one, flat_each, differs, matched, flat_matched = '', '', 0, 0, 0
    for result in results['search'].values():
        at = at_recall(next(entry for entry in result['gates'] if entry['gate'] == gate), recall)
        entry, flat = path_of(at, path), path_of(at, 'flat')
        one += entry['right_each']
        flat_each += flat['right_each']
        differs += entry['differs_from_flat']
        matched += entry['read'] + entry['rebuilt']
        flat_matched += flat['read']
    return {'pair': against(one, flat_each), 'differs': differs, 'matched': matched / flat_matched,
            'queries': len(one)}


def search_figures(results: dict) -> dict:
    settings = results['record']['settings']['search']
    out = {}
    for recall in settings['recall_thresholds']:
        for gate in settings['gates']:
            for path in settings['paths'][1:]:
                tally, stem = search_pooled(results, recall, gate, path), f'search.{recall}.{gate}.{path}'
                put_pair(out, stem, *tally['pair'])
                out[f'{stem}.differs'], out[f'{stem}.matched'] = str(tally['differs']), f"{tally['matched']:.0%}"
                out['search.queries'] = number(tally['queries'])
            shares = [(path_of(at_recall(families, recall), 'top5')['read'] + path_of(at_recall(families, recall), 'top5')['rebuilt'])
                      / path_of(at_recall(families, recall), 'flat')['read']
                      for result in results['search'].values() for families in result['gates']
                      if families['gate'] == gate and path_of(at_recall(families, recall), 'flat')['read']]
            out[f'search.{recall}.{gate}.top5.matched.min'], out[f'search.{recall}.{gate}.top5.matched.max'] = spread(
                shares, "{:.0%}".format)
    low, similar = settings['recall_thresholds'][0], settings['gates'][0]
    out['search.protos.matched.min'], out['search.protos.matched.max'] = spread(
        protos_matched(results, low, similar).values(), "{:.0%}".format)
    return out


def hash_bytes(families: dict, codec: int) -> tuple[float, float]:
    """(what a proto's MinHash and LSH columns take, what a variation's add to `patterns_data`), in bytes each."""
    protos = layout.grouped(families['tables']['protos'])['minhash_and_lsh'][codec]
    everything = layout.grouped(families['tables']['every_pattern'])['minhash_and_lsh'][codec]
    return protos / families['protos'], (everything - protos) / families['variations']


def protos_matched(results: dict, recall: float, gate: str) -> dict:
    """{data set: the patterns `protos` matched as a share of `flat`'s}, where `flat` matched any."""
    out = {}
    for key, result in results['search'].items():
        at = at_recall(next(entry for entry in result['gates'] if entry['gate'] == gate), recall)
        if path_of(at, 'flat')['read']:
            out[key] = (path_of(at, 'protos')['read'] + path_of(at, 'protos')['rebuilt']) / path_of(at, 'flat')['read']
    return out


def layout_figures(results: dict) -> dict:
    layouts = results['layout']
    engine = next(iter(layouts.values()))['engine']
    out = {'layout.engine.chdb': engine['chdb'], 'layout.engine.clickhouse': engine['clickhouse'],
           'layout.engine.strings': engine['defaults']['string_serialization_version'],
           'layout.enough': str(ENOUGH), 'layout.name_bytes': str(NAME_BYTES)}
    for label, codec in (('lz4', LZ4), ('zstd', ZSTD), ('adaptive', ADAPTIVE)):
        each, hashes, names, a_name = [], [], [], []
        for result in layouts.values():
            today, patterns = every_pattern(result), result['gates'][0]['patterns']
            stored = total(today, codec)
            each.append(stored / patterns)
            hashes.append(today['minhash_and_lsh'][codec] / stored)
            names.append(today['names'][codec] / stored)
            a_name.append(today['names'][codec] / patterns)
        out[f'layout.{label}.pattern.min'], out[f'layout.{label}.pattern.max'] = spread(each, "{:.0f}".format)
        out[f'layout.{label}.hashes.min'], out[f'layout.{label}.hashes.max'] = spread(hashes, "{:.0%}".format)
        out[f'layout.{label}.hashes.most'] = str(sum(1 for value in hashes if value >= 0.5))
        out[f'layout.{label}.names.min'], out[f'layout.{label}.names.max'] = spread(names, "{:.0%}".format)
        out[f'layout.{label}.name.min'], out[f'layout.{label}.name.max'] = spread(a_name, "{:.0f}".format)
        measured = [variation_bytes(families, codec) for result in layouts.values() for families in result['gates']
                    if families['variations'] >= ENOUGH]
        for name in ('today', 'whole', 'token_set', 'difference', 'name'):
            out[f'layout.{label}.variation.{name}.min'], out[f'layout.{label}.variation.{name}.max'] = spread(
                (entry[name] for entry in measured), "{:.0f}".format)
        out[f'layout.{label}.variation.fewer'] = f"{max(entry['whole'] - entry['difference'] for entry in measured):.0f}"
        out[f'layout.{label}.variation.more'] = f"{max(entry['difference'] - entry['whole'] for entry in measured):.1f}"
        out['layout.measured'] = str(len(measured))
        out[f'layout.{label}.of_lz4.min'], out[f'layout.{label}.of_lz4.max'] = spread(
            (total(every_pattern(result), codec) / total(every_pattern(result), LZ4) for result in layouts.values()),
            "{:.0%}".format)
        for name in layout.LAYOUTS[1:]:
            out[f'layout.{label}.{name}.min'], out[f'layout.{label}.{name}.max'] = spread(
                (total(layout.layout_bytes(families['tables'], name), codec)
                 / total(layout.layout_bytes(families['tables'], 'today'), codec)
                 for result in layouts.values() for families in result['gates']), "{:.0%}".format)
    for label, codec in (('lz4', LZ4), ('zstd', ZSTD)):
        proto, variation = hash_bytes(layouts['hdfs']['gates'][0], codec)
        out[f'layout.{label}.hdfs.hashes.proto'], out[f'layout.{label}.hdfs.hashes.variation'] = (
            f"{proto:.0f}", f"{variation:.0f}")
    out['layout.family_sets'] = str(sum(len(result['gates']) for result in layouts.values()))
    out['layout.eventful'] = str(len(EVENTFUL))
    for key in EVENTFUL:
        (families,) = [entry for entry in layouts[key]['gates'] if entry['gate'] == layout.GATES[0]]
        for label, codec in (('lz4', LZ4), ('zstd', ZSTD)):
            each = variation_bytes(families, codec)
            for name in ('today', 'whole', 'difference'):
                out[f'layout.{label}.{key}.{name}'] = f"{each[name]:.0f}"
    ratios, shares = [], []
    for result in layouts.values():
        for families in result['gates']:
            held = families['symbol_set_members']
            everything = held['protos'] + held['variations']
            ratios.append(NAME_BYTES * everything / total(layout.grouped(families['tables']['every_pattern']), LZ4))
            shares.append(held['variations'] / everything)
    out['layout.redis.ratio.min'], out['layout.redis.ratio.max'] = spread(ratios, "{:.1f}".format)
    out['layout.redis.variations.min'], out['layout.redis.variations.max'] = spread(shares, "{:.0%}".format)
    return out


def figures(results: dict) -> dict:
    settings = results['record']['settings']
    return {'design.sources': str(len(settings['sources'])), 'design.learn_cap': number(settings['learn_cap']),
            'design.queries': str(settings['queries']), 'design.recall': str(settings['recall_threshold']),
            **guard_figures(results), **online_figures(results), **naming_figures(results),
            **search_figures(results), **layout_figures(results)}


def claims(results: dict) -> list[tuple[str, bool]]:
    guards, settings, groups = results['guard'], results['record']['settings'], groups_of(results)
    out = []

    # What the suites share: the same data, and the same node for the same arm.
    real_record = results.get('real_record')
    if real_record is not None:
        out.append(("the design suite read the files the real suite read", real_record['data'] == results['record']['data']))
        for key, result in results['feedback'].items():
            stored, here = by_arm(result), by_arm(guards[key])
            for arm in here:
                if arm in stored:
                    out.append((f"{key}, {arm}: the node of the real suite, by its patterns and its answers",
                                (stored[arm]['patterns'], stored[arm]['right']) == (here[arm]['patterns'], here[arm]['right'])))

    # Section 2: guards.
    for gate in settings['guard']['gates']:
        for mode in settings['guard']['modes'][1:]:
            arm = f'{mode}:{gate}'
            gained, lost, p, _queries = pooled(guards, arm, guard.unguarded(arm), groups['tables'])
            out.append((f"{arm}: on the two tables it does not differ from the gate alone with p below 0.05", p >= 0.05))
            out.append((f"{arm}: it keeps at least the patterns the gate alone keeps, on every data set",
                        all(by_arm(guards[key])[arm]['patterns'] >= by_arm(guards[key])[guard.unguarded(arm)]['patterns']
                            for key in groups['all'])))
            gained, lost, p, _queries = pooled(guards, arm, guard.unguarded(arm), groups['all'])
            out.append((f"{arm}: over every data set it does not differ from the gate alone with p below 0.05", p >= 0.05))
    credit = by_arm(guards['credit'])
    out.append(("on the credit table no guarded arm answers as many queries right as `all`",
                all(entry['right'] < credit['all']['right'] for arm, entry in credit.items() if arm != 'all')))
    gained, lost, p, _queries = pooled(guards, *STRICTER)
    out.append(("a guard at the looser threshold is not ahead of the stricter threshold without one", gained <= lost))
    out.append(("the two keep patterns within five points of each other",
                abs(kept_share(guards, STRICTER[0], groups['all']) - kept_share(guards, STRICTER[1], groups['all'])) < 0.05))

    # Section 3: learning that goes on.
    online, (first, second) = results['online'], settings['online']['gates']
    gained, lost, p, _queries = pooled(online, 'all', 'all/frozen')
    out.append(("a node that goes on learning answers more queries right than one that stopped", gained > lost and p < 0.05))
    gained, lost, p, _queries = pooled(online, f'count:{first}/miss', f'count:{first}')
    out.append((f"{first}: storing on a wrong answer wins answers back beyond chance", gained > lost and p < 0.05))
    gained, lost, p, _queries = pooled(online, f'count:{first}/miss', 'all')
    out.append((f"{first}: with it the node is still behind `all` beyond chance", gained < lost and p < 0.05))
    gained, lost, p, _queries = pooled(online, f'count:{second}/miss', f'count:{second}')
    out.append((f"{second}: storing on a wrong answer changes nothing beyond chance", p >= 0.05))
    gained, lost, p, _queries = pooled(online, f'count:{second}', 'all')
    out.append((f"{second}: the gate alone is within chance of `all`", p >= 0.05))
    for gate in (first, second):
        out.append((f"{gate}: storing on a wrong answer leaves more patterns than the gate alone, and fewer than `all`",
                    all(by_arm(result)[f'count:{gate}']['patterns_after'] <= by_arm(result)[f'count:{gate}/miss']['patterns_after']
                        <= by_arm(result)['all']['patterns_after'] for result in online.values())))

    # Section 4: names and the gate's reach.
    for level in ('sequences', 'chunks'):
        for key, entry in naming_levels(results, level):
            content, other = entry['content'], entry['difference']
            label = f"{key}, {level}, {entry['gate']}"
            out.append((f"{label}: a content name costs one matching pass for each distinct sequence",
                        content['matching_passes'] == content['records'] == content['sequences']))
            out.append((f"{label}: the other name never costs fewer passes", other['matching_passes'] >= content['matching_passes']))
            out.append((f"{label}: both namings hold every sequence", content['sequences'] == other['sequences']))
            out.append((f"{label}: a content name holds no sequence twice", content['sequences_held_more_than_once'] == 0))
            out.append((f"{label}: the gate's reach is within the recall bound's rows",
                        content['rows_in_reach'] <= content['rows_under_recall'] <= content['rows_asked']))

    # Section 5: a prediction through the protos.
    low, high = settings['search']['recall_thresholds']
    similar, evidence = settings['search']['gates']
    for recall in (low, high):
        for gate in (similar, evidence):
            tally = search_pooled(results, recall, gate, 'bound')
            out.append((f"{gate} at {recall}: the bound through the protos gives `flat`'s answers and matches no fewer patterns",
                        tally['differs'] == 0 and tally['matched'] >= 1))
    tally = search_pooled(results, low, similar, 'gated')
    out.append((f"{similar} at {low}: opening every candidate's family saves less than two patterns in a hundred",
                tally['matched'] > 0.98))
    for gate in (similar, evidence):
        tally = search_pooled(results, low, gate, 'top5')
        out.append((f"{gate} at {low}: the best five families give answers within chance of `flat`'s", tally['pair'][2] >= 0.05))
    tally = search_pooled(results, low, similar, 'protos')
    out.append((f"{similar} at {low}: the protos alone lose answers beyond chance",
                tally['pair'][0] < tally['pair'][1] and tally['pair'][2] < 0.05))
    tally = search_pooled(results, low, similar, 'protos+futures')
    out.append((f"{similar} at {low}: the members' next events do not bring them back",
                tally['pair'][0] < tally['pair'][1] and tally['pair'][2] < 0.05))
    tally = search_pooled(results, high, similar, 'gated')
    out.append((f"{similar} at {high}: opening every candidate's family loses answers beyond chance",
                tally['pair'][0] < tally['pair'][1] and tally['pair'][2] < 0.05))
    tally = search_pooled(results, high, similar, 'top1')
    out.append((f"{similar} at {high}: the best family alone loses answers beyond chance",
                tally['pair'][0] < tally['pair'][1] and tally['pair'][2] < 0.05))
    matched = protos_matched(results, low, similar)
    out.append(("on the HDFS logs the protos alone are about a tenth of what `flat` matched", 0.08 <= matched['hdfs'] <= 0.12))
    out.append(("on WikiText-2, the UNIX sessions and the churn table they are nine tenths or more",
                all(matched[key] >= 0.9 for key in ('wikitext', 'unix', 'churn'))))
    out.append(("nowhere else are they nine tenths or more",
                all(value < 0.9 for key, value in matched.items() if key not in ('wikitext', 'unix', 'churn', 'bach'))))

    # Section 6: what is stored.
    layouts = results['layout']
    engines = [result['engine'] for result in layouts.values()]
    out.append(("one engine sized every data set", all(engine == engines[0] for engine in engines)))
    for key, result in layouts.items():
        first_gate = result['gates'][0]['tables']['every_pattern']
        out.append((f"{key}: the node as it is stored today is the same whatever the gate",
                    all(families['tables']['every_pattern'] == first_gate for families in result['gates'])))
        out.append((f"{key}: a name takes fewer bytes under ZSTD(3) than under LZ4",
                    first_gate['columns']['name'][ZSTD] < first_gate['columns']['name'][LZ4]))
        today = every_pattern(result)
        out.append((f"{key}: the node takes fewer bytes under ZSTD(3) than under LZ4", total(today, ZSTD) < total(today, LZ4)))
        out.append((f"{key}: its events take more bytes than its hashes under LZ4, or it is not one of {EVENTFUL}",
                    (today['events'][LZ4] > today['minhash_and_lsh'][LZ4]) == (key in EVENTFUL)))
        out.append((f"{key}: under LZ4 the largest part of a pattern is its events if it is one of {EVENTFUL}, "
                    f"and its hashes if not",
                    max(today, key=lambda group: today[group][LZ4]) == ('events' if key in EVENTFUL else 'minhash_and_lsh')))
        for families in result['gates']:
            if families['variations'] < ENOUGH:
                continue
            each = variation_bytes(families, LZ4)
            out.append((f"{key}, {families['gate']}: under LZ4 a variation in a table of its own takes fewer bytes "
                        f"than as a pattern today", each['whole'] < each['today']))
            for codec, label in ((LZ4, 'LZ4'), (ZSTD, 'ZSTD(3)')):
                each = variation_bytes(families, codec)
                out.append((f"{key}, {families['gate']}, {label}: as a difference a variation takes less than two "
                            f"bytes more than whole", each['difference'] < each['whole'] + 2))
    measured = [variation_bytes(families, ZSTD) for result in layouts.values() for families in result['gates']
                if families['variations'] >= ENOUGH]
    out.append(("under ZSTD(3) a table of its own does not take fewer bytes for every family set",
                any(entry['whole'] >= entry['today'] for entry in measured)))
    out.append(("this engine chooses codecs adaptively unless told otherwise",
                engines[0]['defaults']['enable_adaptive_codec_selection'] == '1'))
    clicks = layouts['msnbc']['gates'][0]
    out.append(("on the click streams a difference saves nothing under either codec",
                clicks['variations'] >= ENOUGH and all(
                    variation_bytes(clicks, codec)['difference'] >= variation_bytes(clicks, codec)['whole']
                    for codec in (LZ4, ZSTD))))
    smallest = min(((total(layout.layout_bytes(families['tables'], 'differences'), LZ4)
                     / total(layout.layout_bytes(families['tables'], 'today'), LZ4), key, families)
                    for key, result in layouts.items() for families in result['gates']), key=lambda entry: entry[0])
    out.append(("differences save most where the events are most of a pattern and most patterns are variations",
                smallest[1] in EVENTFUL and smallest[2]['variations'] > smallest[2]['protos']))
    for label, codec in (('LZ4', LZ4), ('ZSTD(3)', ZSTD)):
        proto, variation = hash_bytes(layouts['hdfs']['gates'][0], codec)
        out.append((f"HDFS, {label}: a variation's hash columns add less than a fifth of what a proto's take",
                    variation < proto / 5))
    return out


def build(run_dir: Path, template: str | None = None) -> str:
    """The notes of the design suite in `run_dir`, as text."""
    results = load(run_dir)
    stale = [name for name in run.design_files() if run.digest(run_dir / name) != results['record']['results'][name]]
    if stale:
        raise ValueError(f"run.json does not describe these result files: {', '.join(stale)}")
    failed = [statement for statement, holds in claims(results) if not holds]
    if failed:
        raise ValueError("the notes say what the results do not: " + "; ".join(failed))
    values = {**tables(results), **figures(results)}
    text = TEMPLATE.read_text() if template is None else template

    def put(match) -> str:
        name = match.group(1)
        if name not in values:
            raise KeyError(f"the template asks for {name!r}, which no result gives")
        return values[name]

    filled = []
    for line in text.split('\n'):
        said = re.sub(r"\{\{([^{}]+)\}\}", put, line)
        # "135. No guard ..." at the start of a line is a list item to a reader of markdown.
        if _ITEM.match(said) and not _ITEM.match(line):
            raise ValueError(f"a figure at the start of a line would be read as a list item: {said!r}")
        filled.append(said)
    return rewrap('\n'.join(filled))
