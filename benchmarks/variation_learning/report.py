"""The pilot's notes, built from its result files.

    python -m benchmarks.variation_learning.report [RUN_DIR]

Reads the result files of RUN_DIR (benchmarks/results/variation_learning/pilot
unless given) and writes RUN_DIR/notes.md from notes_template.md. Every table
and every figure in the text is a `{{name}}` in the template, filled from a
result file: none is typed in. A statement the text makes about the results
("every arm that does not store is below `all`") is in `claims`, and the notes
are not built while one of them does not hold.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import textwrap
from pathlib import Path

from benchmarks.variation_learning import run, separation

TEMPLATE = Path(__file__).with_name('notes_template.md')
THRESHOLDS = (0.5, 0.65, 0.8, 0.9, 0.95)

# The gate values in the order the separation table lists them, with the words that name them.
VALUE_LABELS = (
    ('evidence_ratio_whole', "Evidence ratio, whole pattern"),
    ('similarity', "`similarity`"),
    ('information_similarity', "`similarity` with symbols counted by their bits"),
    ('odds_ratio', "`good_odds` over the STM's own evidence"),
    ('evidence_ratio', "Evidence ratio, `present` only"),
    ('bayesian_posterior', "`bayesian_posterior` of the top pattern"),
    ('one_minus_chance', "1 - `chance_posterior`"),
    ('information_dice', "Matched information, both sides"),
    ('information_coverage', "Matched information, share of the STM"),
)


# Two values in bits, which have no fixed thresholds: they are read only where a precision is asked for.
BIT_LABELS = (
    ('good_odds', "`good_odds` of the top pattern, in bits"),
    ('difference_bits_whole', "Cost of the difference, whole pattern, in bits"),
)
# STM lengths, in symbols, over which the values are compared.
LENGTHS = ((2, 10), (11, 30), (31, 60), (61, None))
BY_LENGTH = ('evidence_ratio_whole', 'similarity', 'information_similarity', 'good_odds')
SHORT = LENGTHS[0][1]


def load(run_dir: Path) -> dict:
    """The result files of one run: the cases, the separation records, and one feedback result for each seed."""
    record = json.loads((run_dir / 'run.json').read_text())
    seeds = record['settings']['feedback']['seeds']
    return {
        'record': record,
        'cases': json.loads((run_dir / 'cases.json').read_text()),
        'separation': separation.read(str(run_dir / 'separation.json.gz')),
        'feedback': [json.loads((run_dir / f'feedback_{seed}.json').read_text()) for seed in seeds],
    }


# ---------------------------------------------------------------------------------- formats

def percent(part: float, whole: float, digits: int = 0) -> str:
    return f"{100 * part / whole:.{digits}f}%"


def number(value: int) -> str:
    return f"{value:,}"


def label_of(threshold: float) -> str:
    """0.65 -> '065': how a threshold is written inside a figure's name."""
    return f"{round(threshold * 100):03d}"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def p_value(p: float) -> str:
    return "<0.001" if p < 0.0005 else f"{p:.3f}"


# ---------------------------------------------------------------------------------- separation

def fired(records: list, key: str, threshold: float) -> tuple[int, int]:
    """(sequences the gate fires on, those whose chosen pattern is a true variant) at one threshold."""
    hits = [record[key] for record in records if key in record and record[key][0] >= threshold]
    return len(hits), sum(1 for _value, true in hits if true)


def at_precision(records: list, key: str, percent_wanted: int):
    """The lowest threshold at which at least `percent_wanted` in a hundred fired sequences go to a true variant.

    Returns (threshold, fired, true), or None when no threshold reaches it. The
    lowest such threshold is the one that finds the most true variants.
    """
    scored = sorted((record[key] for record in records if key in record), key=lambda pair: -pair[0])
    best, count, true, at = None, 0, 0, 0
    while at < len(scored):
        value = scored[at][0]
        while at < len(scored) and scored[at][0] == value:
            count += 1
            true += bool(scored[at][1])
            at += 1
        if 100 * true >= percent_wanted * count:
            best = (value, count, true)
    return best


def with_bits(records: list) -> list:
    """The records with one more value: what the difference from the whole pattern costs, in bits.

    It is `W_self - (W - penalty x symbols outside)`, read back from the
    whole-pattern evidence ratio and the STM's own evidence. It is kept negative,
    so that a higher value is a closer pattern, as for every other value. The
    candidate is the whole-pattern evidence ratio's: for one STM, `W_self` is
    the same against every candidate.
    """
    out = []
    for record in records:
        if 'evidence_ratio_whole' in record:
            ratio, true = record['evidence_ratio_whole']
            record = {**record, 'difference_bits_whole': [-(1.0 - ratio) * record['self_evidence'], true]}
        out.append(record)
    return out


def threshold_value(key: str, value: float) -> str:
    """A threshold as a bare number: bits for the values in bits, and `1 - x` for a share that close to 1."""
    if key == 'difference_bits_whole':
        return f"{-value:.1f}"
    if key == 'good_odds':
        return f"{value:.1f}"
    if value > 0.9995:
        return "1 - " + f"{1.0 - value:.0e}"
    return f"{value:.3f}"


def threshold_text(key: str, value: float) -> str:
    if key == 'difference_bits_whole':
        return f"at most {threshold_value(key, value)} bits"
    if key == 'good_odds':
        return f"from {threshold_value(key, value)} bits"
    return f"from {threshold_value(key, value)}"


def in_length(record: dict, low: int, high: int | None) -> bool:
    return record['symbols'] >= low and (high is None or record['symbols'] <= high)


def by_length(records: list, key: str, threshold: float) -> list[dict]:
    """For each range of STM lengths: the sequences with a true variant stored, those the gate sends to one,
    the sequences it fires on and those it sends to a different pattern."""
    out = []
    for low, high in LENGTHS:
        mine = [record for record in records if in_length(record, low, high)]
        hits = [record[key] for record in mine if key in record and record[key][0] >= threshold]
        out.append({'with_true': sum(1 for record in mine if record['has_true_variant']),
                    'found': sum(1 for _value, true in hits if true), 'fired': len(hits),
                    'wrong': sum(1 for _value, true in hits if not true)})
    return out


def either(records: list, first: str, second: str) -> tuple[int, int]:
    """(fired, true) when a sequence goes to `first`'s candidate if `first` reaches its threshold for a
    precision of 99%, and otherwise to `second`'s if `second` reaches its own."""
    one, two = at_precision(records, first, 99)[0], at_precision(records, second, 99)[0]
    count = true = 0
    for record in records:
        if first not in record:
            continue
        chosen = record[first] if record[first][0] >= one else record[second] if record[second][0] >= two else None
        if chosen is not None:
            count += 1
            true += bool(chosen[1])
    return count, true


def separation_tables(result: dict) -> dict:
    records = with_bits(result['records'])
    with_true = sum(1 for record in records if record['has_true_variant'])
    rows, precision_rows = [], []
    for key, label in VALUE_LABELS:
        cells = []
        for threshold in THRESHOLDS:
            count, true = fired(records, key, threshold)
            cells.append(f"{percent(count, len(records))}; {percent(true, count, 1) if count else '-'}; "
                         f"{percent(true, with_true, 1)}; {count - true}")
        rows.append([label] + cells)
    for key, label in VALUE_LABELS + BIT_LABELS:
        cells = []
        for wanted in (99, 95):
            found = at_precision(records, key, wanted)
            cells.append("not reached" if found is None else
                         f"{percent(found[2], with_true, 1)} ({threshold_text(key, found[0])})")
        precision_rows.append([label] + cells)

    labels = dict(VALUE_LABELS + BIT_LABELS)
    length_rows = []
    for key in BY_LENGTH:
        threshold = at_precision(records, key, 99)[0]
        length_rows.append([f"{labels[key]}, {threshold_text(key, threshold)}"] + [
            f"{percent(seen['found'], seen['with_true'])} of {seen['with_true']}; {seen['wrong']} of {seen['fired']}"
            for seen in by_length(records, key, threshold)])
    return {
        'table:separation': table(["Gate value"] + [f"{threshold:.2f}" for threshold in THRESHOLDS], rows),
        'table:separation_at_precision': table(
            ["Gate value", "True variants found at a precision of 99% (threshold)",
             "At a precision of 95% (threshold)"], precision_rows),
        'table:separation_by_length': table(
            ["Gate value, at its threshold for a precision of 99%"]
            + [f"STM of {low} to {high} symbols" if high else f"STM of {low} symbols or more"
               for low, high in LENGTHS], length_rows),
    }


def separation_figures(result: dict) -> dict:
    records = with_bits(result['records'])
    with_true = sum(1 for record in records if record['has_true_variant'])
    out = {'sep.library': number(result['library_patterns']), 'sep.learns': number(result['learns']),
           'sep.patterns': number(result['patterns']), 'sep.new': number(len(records)),
           'sep.with_true': number(with_true),
           'sep.no_candidates': number(sum(1 for record in records if not record['candidates']))}
    for key, _label in VALUE_LABELS:
        for threshold in THRESHOLDS:
            count, true = fired(records, key, threshold)
            at = label_of(threshold)
            out[f'sep.{key}.fires.{at}'] = percent(count, len(records))
            out[f'sep.{key}.precision.{at}'] = percent(true, count, 1) if count else '-'
            out[f'sep.{key}.recall.{at}'] = percent(true, with_true, 1)
            out[f'sep.{key}.wrong.{at}'] = number(count - true)
    for key, _label in VALUE_LABELS + BIT_LABELS:
        for wanted in (99, 95):
            found = at_precision(records, key, wanted)
            out[f'sep.{key}.recall_at_{wanted}'] = "none" if found is None else percent(found[2], with_true, 1)
            out[f'sep.{key}.threshold_at_{wanted}'] = "-" if found is None else threshold_text(key, found[0])
            out[f'sep.{key}.value_at_{wanted}'] = "-" if found is None else threshold_value(key, found[0])
    for key in BY_LENGTH:
        seen = by_length(records, key, at_precision(records, key, 99)[0])
        out[f'sep.{key}.short.found'] = percent(seen[0]['found'], seen[0]['with_true'])
        out[f'sep.{key}.short.wrong'] = str(seen[0]['wrong'])
        out[f'sep.{key}.longer.found'] = percent(sum(part['found'] for part in seen[1:]),
                                                 sum(part['with_true'] for part in seen[1:]), 1)
        out[f'sep.{key}.longer.wrong'] = str(sum(part['wrong'] for part in seen[1:]))
    short = by_length(records, 'similarity', 2.0)[0]
    out['sep.short.symbols'] = str(SHORT)
    out['sep.short.with_true'] = number(short['with_true'])
    out['sep.short.new'] = number(sum(1 for record in records if in_length(record, *LENGTHS[0])))
    out['sep.short.symbol_share'] = percent(
        sum(record['symbols'] for record in records if in_length(record, *LENGTHS[0])),
        sum(record['symbols'] for record in records))
    for first in ('evidence_ratio_whole', 'similarity'):
        count, true = either(records, 'good_odds', first)
        out[f'sep.either.{first}.precision'] = percent(true, count, 1)
        out[f'sep.either.{first}.recall'] = percent(true, with_true, 1)
    chance = [record['one_minus_chance'][0] for record in records if 'one_minus_chance' in record]
    out['sep.chance.values'] = number(len(chance))
    out['sep.chance.between'] = number(sum(1 for value in chance if 0.2 <= value < 0.8))
    wrong = [record['top_odds_similarity'] for record in records
             if 'one_minus_chance' in record and record['one_minus_chance'][0] >= 0.8
             and not record['one_minus_chance'][1]]
    out['sep.chance.wrong_similarity_median'] = f"{statistics.median(wrong):.2f}" if wrong else '-'
    fires = [fired(records, 'one_minus_chance', threshold)[0] for threshold in THRESHOLDS]
    out['sep.chance.fires_spread'] = f"{100 * (max(fires) - min(fires)) / len(records):.0f}"
    return out


# ---------------------------------------------------------------------------------- cases

# The controlled cases the notes show: a block of up to SWEEP_SHOWN replaced symbols, and these other differences.
SWEEP_SHOWN = 10
CASES_SHOWN = ('replaced_1_rare', 'replaced_1_common', 'replaced_2_rare', 'dropped_1', 'inserted_1_rare',
               'last_replaced_rare', 'first_half', 'second_half', 'shifted_3', 'followed_by_10')


def cases_tables(result: dict) -> dict:
    sweep = [[f"{row['replaced']} of {result['p']['symbols']}", f"{row['similarity']:.2f}",
              f"{row['good_odds']:.1f}", f"{row['bayesian_posterior']:.6f}", f"{row['one_minus_chance']:.6f}",
              f"{row['evidence_ratio']:.3f}"] for row in result['sweep'] if row['replaced'] <= SWEEP_SHOWN]
    shown = CASES_SHOWN
    by_key = {row['key']: row for row in result['rows']}
    rows = [[by_key[key]['label'], f"{by_key[key]['similarity']:.3f}",
             f"{by_key[key]['matches']} / {by_key[key]['missing']} / {by_key[key]['extras']}",
             f"{by_key[key]['bayesian_posterior']:.6f}", f"{by_key[key]['evidence_ratio']:.3f}",
             f"{by_key[key]['evidence_ratio_whole']:.3f}"] for key in shown]
    return {
        'table:sweep': table(["Symbols of P replaced", "`similarity`", "`good_odds` (bits)",
                              "`bayesian_posterior` of the top pattern", "1 - `chance_posterior`",
                              "Evidence ratio"], sweep),
        'table:cases': table(["The STM a learn would store", "`similarity`", "Matches / missing / extras",
                              "`bayesian_posterior` of the top pattern", "Evidence ratio",
                              "Evidence ratio, whole pattern"], rows),
    }


def cases_figures(result: dict) -> dict:
    out = {'cases.node.patterns': number(result['node']['patterns']),
           'cases.node.learns': number(result['node']['learns']),
           'cases.p.symbols': str(result['p']['symbols']), 'cases.p.frequency': str(result['p']['frequency']),
           'cases.bits.rare': f"{result['replacement_bits']['rare']:.1f}",
           'cases.bits.common': f"{result['replacement_bits']['common']:.1f}",
           'cases.bits.mean_match': f"{result['p']['mean_match_bits']:.1f}",
           'cases.bits.lowest': f"{result['node']['match_bits_lowest']:.1f}",
           'cases.bits.highest': f"{result['node']['match_bits_highest']:.1f}"}
    for row in result['sweep']:
        out[f"sweep.posterior.{row['replaced']}"] = f"{row['bayesian_posterior']:.3f}"
        out[f"sweep.odds.{row['replaced']}"] = f"{row['good_odds']:.0f}"
        out[f"sweep.ratio.{row['replaced']}"] = f"{row['evidence_ratio']:.2f}"
        out[f"sweep.similarity.{row['replaced']}"] = f"{row['similarity']:.2f}"
    for row in result['rows']:
        out[f"case.{row['key']}.ratio"] = f"{row['evidence_ratio']:.3f}"
        out[f"case.{row['key']}.whole"] = f"{row['evidence_ratio_whole']:.3f}"
        out[f"case.{row['key']}.similarity"] = f"{row['similarity']:.3f}"
    split = {entry['pattern']: entry for entry in result['equal_split']}
    for who in ('P', 'twin'):
        out[f'split.{who}.posterior'] = f"{split[who]['bayesian_posterior']:.4f}"
        out[f'split.{who}.ratio'] = f"{split[who]['evidence_ratio']:.3f}"
    out['miss.matcher'] = str(result['alignment_miss']['matcher_matches'])
    out['miss.lcs'] = str(result['alignment_miss']['longest_common_subsequence'])
    return out


# ---------------------------------------------------------------------------------- feedback

def arms_of(result: dict) -> dict:
    return {arm['arm']: arm for arm in result['arms']}


def lossy(arm: str) -> bool:
    """An arm on the plain stream that does not store the STM when its gate fires."""
    return arm.startswith(('count:', 'drop:'))


def variation_arms(result: dict) -> list[dict]:
    return [arm for arm in result['arms'] if arm['arm'].startswith('variation:')]


def node_share(arm: dict) -> tuple[float, float]:
    """A variation arm's node with its variations as deltas, as a share of it stored whole: (JSON bytes, symbols).

    The deltas are those of KATO's own matcher, which a KATO that stored variations would have at hand.
    """
    made = arm['delta']['blocks']
    return ((arm['protos_json_bytes'] + made['json_bytes'])
            / (arm['protos_json_bytes'] + arm['variations_whole_json_bytes']),
            (arm['protos_symbols'] + made['symbols_written'])
            / (arm['protos_symbols'] + arm['variations_whole_symbols']))


def feedback_tables(results: list) -> dict:
    first = results[0]
    order = [arm['arm'] for arm in first['arms'] if not arm['arm'].startswith('variation:')]
    order.append('variation:evidence_ratio_whole:0.65')
    header = ["Arm"]
    for index in range(len(results)):
        header += [f"Seed {index + 1}: patterns stored whole", f"Seed {index + 1}: share right",
                   f"Seed {index + 1}: gained, lost (p)"]
    rows = []
    for name in order:
        cells = [f"`{name}`"]
        for result in results:
            arms = arms_of(result)
            arm, base = arms[name], arms['all']
            stored = arm['protos'] if name.startswith('variation:') else arm['patterns']
            cells += [f"{stored} ({percent(stored, base['patterns'])})", f"{arm['right'] / result['queries']:.3f}",
                      "-" if name == 'all' else f"{arm['gained']}, {arm['lost']} ({p_value(arm['sign_test_p'])})"]
        rows.append(cells)
    out = {'table:accuracy': table(header, rows)}

    rows = []
    for index, result in enumerate(results):
        for arm in variation_arms(result):
            lcs, blocks, bases = arm['delta']['lcs'], arm['delta']['blocks'], arm['delta_json_bytes_by_base']
            json_share, symbol_share = node_share(arm)
            rows.append([
                str(index + 1), f"`{arm['arm'].split(':', 1)[1]}`", f"{arm['protos']} + {arm['variations']}",
                str(arm['largest_family']),
                f"{percent(blocks['json_bytes'], arm['variations_whole_json_bytes'], 1)}; "
                f"{percent(blocks['symbols_written'], arm['variations_whole_symbols'], 1)}",
                f"{100 * json_share:.1f}%; {100 * symbol_share:.1f}%",
                f"{number(blocks['json_bytes'])} / {number(lcs['json_bytes'])}",
                f"{number(bases['first_learned'])} / {number(bases['most_learned'])} / {number(bases['medoid'])}"])
    out['table:storage'] = table(
        ["Seed", "Gate", "Protos + variations", "Largest family",
         "Deltas as a share of the variations stored whole: JSON bytes; symbols written",
         "Node with deltas as a share of the node stored whole: JSON bytes; symbols",
         "Delta bytes: matcher's alignment / LCS",
         "Delta bytes by base, LCS: first learned / most learned / medoid"],
        rows)

    rows = []
    for index, result in enumerate(results):
        arms = arms_of(result)
        for name in ('variation:evidence_ratio:0.65', 'variation:evidence_ratio_whole:0.65'):
            for recall, seen in arms[name]['selection'].items():
                family_rows = seen['family_bound_proto_rows'] + seen['family_bound_variation_rows']
                rows.append([
                    str(index + 1), f"`{name.split(':', 1)[1]}`", recall, str(seen['patterns_in_node']),
                    f"{seen['rows_today']:.0f}",
                    f"{seen['candidates']:.0f} ({seen['candidates_that_are_protos']:.0f})",
                    f"{seen['family_bound_proto_rows']:.0f} + {seen['family_bound_variation_rows']:.0f}"
                    f" = {family_rows:.0f}",
                    f"{seen['proto_gated_candidates']:.0f}; "
                    f"{seen['answers_proto_gated_differing_from_full']} of {seen['queries']}; "
                    f"{seen['right_proto_gated']}, against {seen['right_full']}"])
    out['table:selection'] = table(
        ["Seed", "Gate", "`recall_threshold`", "Patterns in the node", "Rows KATO's recall bound returns today",
         "Candidates the matcher keeps (protos among them)", "Family bound: proto rows + variation rows",
         "Proto-gated: candidates kept; top answers changed; right, against the full set"], rows)
    return out


def spread(values, form) -> tuple[str, str]:
    values = list(values)
    return form(min(values)), form(max(values))


def feedback_figures(results: list) -> dict:
    out = {'fb.library': number(results[0]['library_patterns']), 'fb.queries': number(results[0]['queries']),
           'fb.noise': str(results[0]['noise_percent'])}
    below_all, fewer, within, total = [], [], 0, 0
    for index, result in enumerate(results):
        seed = str(index + 1)
        arms = arms_of(result)
        base = arms['all']
        out[f'fb.seed.{seed}'] = str(result['seed'])
        out[f'fb.learns.{seed}'] = number(result['learns'])
        for name, arm in arms.items():
            out[f'fb.right.{name}.{seed}'] = f"{arm['right'] / result['queries']:.3f}"
            out[f'fb.patterns.{name}.{seed}'] = number(arm['patterns'])
            if name != 'all':
                out[f'fb.p.{name}.{seed}'] = p_value(arm['sign_test_p'])
                out[f'fb.points.{name}.{seed}'] = f"{abs(100 * (arm['right'] - base['right']) / result['queries']):.1f}"
        points = [100 * (base['right'] - arm['right']) / result['queries'] for name, arm in arms.items() if lossy(name)]
        out[f'fb.lossy.below.min.{seed}'], out[f'fb.lossy.below.max.{seed}'] = spread(points, "{:.1f}".format)
        below_all += points
        fewer += [100 * (1 - arm['patterns'] / base['patterns']) for name, arm in arms.items() if lossy(name)]
        within += sum(1 for name, arm in arms.items() if lossy(name) and arm['sign_test_p'] > 0.1)
        total += sum(1 for name in arms if lossy(name))
    out['fb.lossy.below.min'], out['fb.lossy.below.max'] = spread(below_all, "{:.1f}".format)
    out['fb.lossy.fewer.min'], out['fb.lossy.fewer.max'] = spread(fewer, "{:.0f}%".format)
    out['fb.lossy.arms'] = str(total // len(results))
    out['fb.lossy.differences'] = str(total)
    out['fb.lossy.within_chance'] = str(within)

    varied = [(index, arm) for index, result in enumerate(results) for arm in variation_arms(result)]
    out['fb.variation.arms'] = str(len(varied) // len(results))
    out['fb.variation.differing'] = str(sum(arm['answers_differing_from_all'] for _index, arm in varied))
    out['fb.variation.answers'] = number(sum(results[index]['queries'] for index, _arm in varied))

    # Sizes. `loose` are the gates at 0.5 and 0.65, `strict` those at 0.8.
    def threshold(arm):
        return float(arm['arm'].rsplit(':', 1)[1])

    loose = [arm for _index, arm in varied if threshold(arm) < 0.8]
    strict = [arm for _index, arm in varied if threshold(arm) >= 0.8]
    for name, group in (('loose', loose), ('strict', strict)):
        out[f'st.{name}.json.min'], out[f'st.{name}.json.max'] = spread(
            (node_share(arm)[0] for arm in group), "{:.0%}".format)
        out[f'st.{name}.symbols.min'], out[f'st.{name}.symbols.max'] = spread(
            (node_share(arm)[1] for arm in group), "{:.0%}".format)
        out[f'st.{name}.protos.min'], out[f'st.{name}.protos.max'] = spread(
            (arm['protos'] / arm['patterns'] for arm in group), "{:.0%}".format)
    everyone = [arm for _index, arm in varied]
    out['st.largest.min'], out['st.largest.max'] = spread((arm['largest_family'] for arm in everyone), str)
    out['st.alone.min'], out['st.alone.max'] = spread(
        (arm['protos_without_variations'] / arm['protos'] for arm in everyone), "{:.0%}".format)
    out['st.variations'] = number(sum(arm['variations'] for arm in everyone))
    out['st.rebuilds'] = number(2 * sum(arm['variations'] for arm in everyone))
    out['st.alignment.spread'] = "{:.1f}%".format(max(
        100 * abs(arm['delta']['blocks']['json_bytes'] - arm['delta']['lcs']['json_bytes'])
        / arm['delta']['lcs']['json_bytes'] for arm in everyone))
    out['st.alignment.blocks_smaller'] = str(sum(
        1 for arm in everyone if arm['delta']['blocks']['json_bytes'] < arm['delta']['lcs']['json_bytes']))
    out['st.alignment.arms'] = str(len(everyone))
    for index in range(len(results)):
        mine = [arm for at, arm in varied if at == index]
        out[f'st.medoid.smaller.min.{index + 1}'], out[f'st.medoid.smaller.max.{index + 1}'] = spread(
            (1 - arm['delta_json_bytes_by_base']['medoid'] / arm['delta_json_bytes_by_base']['first_learned']
             for arm in mine), "{:.0%}".format)
    for gate in ('evidence_ratio', 'evidence_ratio_whole'):
        mine = [arm for arm in everyone if arm['arm'].split(':')[1] == gate]
        change = [arm['delta_json_bytes_by_base']['most_learned'] / arm['delta_json_bytes_by_base']['first_learned'] - 1
                  for arm in mine]
        out[f'st.most.{gate}.min'], out[f'st.most.{gate}.max'] = spread(change, "{:+.0%}".format)
        out[f'st.contiguous.{gate}.min'], out[f'st.contiguous.{gate}.max'] = spread(
            (arm['variations_that_are_a_contiguous_part_of_their_proto'] / arm['variations'] for arm in mine),
            "{:.0%}".format)

    # Selection.
    for recall in ('0.1', '0.3'):
        at = label_of(float(recall))
        seen = [arm['selection'][recall] for arm in everyone]
        out[f'sel.today.share.min.{at}'], out[f'sel.today.share.max.{at}'] = spread(
            (s['rows_today'] / s['patterns_in_node'] for s in seen), "{:.0%}".format)
        out[f'sel.candidates.share.min.{at}'], out[f'sel.candidates.share.max.{at}'] = spread(
            (s['candidates'] / s['patterns_in_node'] for s in seen), "{:.0%}".format)
        out[f'sel.today.rows.min.{at}'], out[f'sel.today.rows.max.{at}'] = spread(
            (s['rows_today'] for s in seen), "{:.0f}".format)
        out[f'sel.family.rows.min.{at}'], out[f'sel.family.rows.max.{at}'] = spread(
            (s['family_bound_proto_rows'] + s['family_bound_variation_rows'] for s in seen), "{:.0f}".format)
        out[f'sel.gated.changed.min.{at}'], out[f'sel.gated.changed.max.{at}'] = spread(
            (s['answers_proto_gated_differing_from_full'] for s in seen), str)
        out[f'sel.gated.changed.share.min.{at}'], out[f'sel.gated.changed.share.max.{at}'] = spread(
            (s['answers_proto_gated_differing_from_full'] / s['queries'] for s in seen), "{:.1%}".format)
        out[f'sel.gated.weight.min.{at}'], out[f'sel.gated.weight.max.{at}'] = spread(
            (s['weight_kept'] for s in seen), "{:.1%}".format)
    out['two.future'] = "{:.1e}".format(max(arm['two_level_sum_max_abs_difference']['future_potentials']
                                            for arm in everyone))
    out['two.chance'] = "{:.1e}".format(max(arm['two_level_sum_max_abs_difference']['chance_posterior']
                                            for arm in everyone))
    return out


# ---------------------------------------------------------------------------------- claims

def claims(results: dict) -> list[tuple[str, bool]]:
    """What the notes say about the results in words, each with whether the result files bear it out."""
    cases, records, runs = results['cases'], results['separation']['records'], results['feedback']
    with_true = sum(1 for record in records if record['has_true_variant'])
    out = []

    shown = [row for row in cases['sweep'] if row['replaced'] <= SWEEP_SHOWN] + [
        row for row in cases['rows'] if row['key'] in CASES_SHOWN]
    out.append(("in every controlled case the notes show, the pattern with the highest `good_odds` is P",
                all(row['top_is_p'] for row in shown)))
    out.append(("the two posterior values of a controlled case agree to three decimals",
                all(f"{row['bayesian_posterior']:.3f}" == f"{row['one_minus_chance']:.3f}" for row in shown)))
    out.append(("either half of P scores 1 on the evidence ratio of `present` only",
                all(abs(row['evidence_ratio'] - 1.0) < 1e-9 for row in cases['rows']
                    if row['key'] in ('first_half', 'second_half'))))
    out.append(("P and its twin share the posterior of an STM both explain equally",
                all(abs(entry['bayesian_posterior'] - 0.5) < 1e-6 for entry in cases['equal_split']
                    if entry['pattern'] in ('P', 'twin'))))
    out.append(("the matcher finds fewer matches than the longest common subsequence in the recorded case",
                cases['alignment_miss']['matcher_matches'] < cases['alignment_miss']['longest_common_subsequence']))

    def wrong(key, threshold):
        count, true = fired(records, key, threshold)
        return count - true

    def recall(key, threshold):
        return fired(records, key, threshold)[1] / with_true

    out.append(("the whole-pattern evidence ratio sends no sequence to a different pattern at 0.95",
                wrong('evidence_ratio_whole', 0.95) == 0))
    out.append(("matched information without the penalty sends more sequences to a different pattern than "
                "`similarity` at every threshold",
                all(wrong(key, threshold) > wrong('similarity', threshold)
                    for key in ('information_dice', 'information_coverage') for threshold in THRESHOLDS)))
    out.append(("`good_odds` over the STM's own evidence finds fewer true variants than the whole-pattern "
                "evidence ratio at every threshold",
                all(recall('odds_ratio', threshold) < recall('evidence_ratio_whole', threshold)
                    for threshold in THRESHOLDS)))
    out.append(("1 - `chance_posterior` reaches a precision of 95% only above 0.99999",
                at_precision(records, 'one_minus_chance', 95)[0] > 0.99999))
    out.append(("the evidence ratio of `present` only and matched information without the penalty never reach "
                "a precision of 95%",
                all(at_precision(records, key, 95) is None
                    for key in ('evidence_ratio', 'information_dice', 'information_coverage'))))
    bits = with_bits(records)
    out.append(("a fixed number of bits of difference finds under a twentieth of the true variants at a "
                "precision of 95%", at_precision(bits, 'difference_bits_whole', 95)[2] < with_true / 20))
    lengths = {key: by_length(records, key, at_precision(records, key, 99)[0]) for key in BY_LENGTH}
    out.append(("at a precision of 99%, `similarity` and the whole-pattern evidence ratio send no STM of more "
                f"than {SHORT} symbols to a different pattern",
                all(part['wrong'] == 0 for key in ('similarity', 'evidence_ratio_whole')
                    for part in lengths[key][1:])))
    out.append((f"at a precision of 99%, every value finds fewer of the true variants of STMs of up to {SHORT} "
                "symbols than of longer ones",
                all(seen[0]['found'] / seen[0]['with_true'] < part['found'] / part['with_true']
                    for seen in lengths.values() for part in seen[1:])))
    out.append((f"`good_odds` in bits finds fewer true variants of STMs of up to {SHORT} symbols than any share",
                all(lengths['good_odds'][0]['found'] < lengths[key][0]['found']
                    for key in BY_LENGTH if key != 'good_odds')))
    out.append((f"`good_odds` in bits finds at least as many true variants of STMs of more than {SHORT} symbols "
                "as any share",
                all(sum(part['found'] for part in lengths['good_odds'][1:]) >= sum(part['found'] for part in seen[1:])
                    for seen in lengths.values())))

    def found_at_99(key):
        return at_precision(records, key, 99)[2]

    out.append(("at a precision of 99%, `similarity` finds more true variants than the whole-pattern evidence "
                "ratio, and counting symbols by their bits does not find more than `similarity`",
                found_at_99('similarity') > found_at_99('evidence_ratio_whole')
                and found_at_99('information_similarity') <= found_at_99('similarity')))
    posterior = [fired(records, 'bayesian_posterior', threshold) for threshold in THRESHOLDS]
    out.append(("`bayesian_posterior` keeps a precision of 93% to 95% at every threshold while it finds fewer "
                "and fewer true variants",
                all(0.93 <= true / count <= 0.95 for count, true in posterior)
                and all(later[1] < earlier[1] for earlier, later in zip(posterior, posterior[1:], strict=False))))
    for first in ('similarity', 'evidence_ratio_whole'):
        count, true = either(records, 'good_odds', first)
        alone = at_precision(records, first, 99)
        out.append((f"`good_odds` joined with `{first}` finds more true variants than `{first}` alone, with more "
                    "sequences sent to a different pattern",
                    true > alone[2] and count - true > alone[1] - alone[2]))

    for index, result in enumerate(runs):
        arms = arms_of(result)
        base = arms['all']
        out.append((f"seed {index + 1}: every arm on the plain stream that does not store the STM is below `all`",
                    all(arm['right'] < base['right'] for name, arm in arms.items() if lossy(name))))
        out.append((f"seed {index + 1}: every variation arm holds `all`'s patterns and gives `all`'s answers",
                    all(arm['patterns'] == base['patterns'] and arm['answers_differing_from_all'] == 0
                        and arm['stored_symbols'] == base['stored_symbols'] for arm in variation_arms(result))))
        out.append((f"seed {index + 1}: the family bound returns more rows than today's bound at 0.1",
                    all(arm['selection']['0.1']['family_bound_proto_rows']
                        + arm['selection']['0.1']['family_bound_variation_rows']
                        > arm['selection']['0.1']['rows_today'] for arm in variation_arms(result))))
        out.append((f"seed {index + 1}: deltas from the medoid are smaller than from the first learned member",
                    all(arm['delta_json_bytes_by_base']['medoid'] < arm['delta_json_bytes_by_base']['first_learned']
                        for arm in variation_arms(result))))
        out.append((f"seed {index + 1}: the longest common subsequence writes out no more symbols than the "
                    "matcher's alignment, in no fewer splices",
                    all(arm['delta']['lcs']['symbols_written'] <= arm['delta']['blocks']['symbols_written']
                        and arm['delta']['lcs']['splices'] >= arm['delta']['blocks']['splices']
                        for arm in variation_arms(result))))
        out.append((f"seed {index + 1}: `cleanfirst_count` is above the same gate on the plain stream",
                    arms['cleanfirst_count:evidence_ratio:0.65']['right']
                    > arms['count:evidence_ratio:0.65']['right']))
        for gate in ('evidence_ratio',):
            arms_by = {float(arm['arm'].rsplit(':', 1)[1]): arm for arm in variation_arms(result)
                       if arm['arm'].split(':')[1] == gate}
            out.append((f"seed {index + 1}: a stricter threshold leaves more of the node stored whole",
                        node_share(arms_by[0.5])[0] < node_share(arms_by[0.65])[0] < node_share(arms_by[0.8])[0]))
    out.append(("`oracle` is below `all` on seed 1 and above it on seed 2",
                arms_of(runs[0])['oracle']['right'] < arms_of(runs[0])['all']['right']
                and arms_of(runs[1])['oracle']['right'] > arms_of(runs[1])['all']['right']))
    orders = [sorted((name for name in arms_of(result) if lossy(name)),
                     key=lambda name, arms=arms_of(result): (-arms[name]['right'], name)) for result in runs]
    out.append(("the arms that do not store the STM come in a different order on each seed",
                len({tuple(order) for order in orders}) == len(orders)))
    return out


# ---------------------------------------------------------------------------------- the notes

def fill(results: dict) -> dict:
    values = {}
    values.update(cases_tables(results['cases']))
    values.update(cases_figures(results['cases']))
    values.update(separation_tables(results['separation']))
    values.update(separation_figures(results['separation']))
    values.update(feedback_tables(results['feedback']))
    values.update(feedback_figures(results['feedback']))
    return values


WIDTH = 110
_ITEM = re.compile(r"^(\s*)(- |\d+\. )")


def rewrap(text: str) -> str:
    """The text with its paragraphs and list items filled to WIDTH again.

    A figure is rarely as long as the name it replaces, so a filled template
    has ragged lines. Tables, code blocks and headings are left as they are.
    """
    out, block, fenced = [], [], False

    def flush() -> None:
        if not block:
            return
        item = _ITEM.match(block[0])
        first = item.group(0) if item else ''
        rest = ' ' * len(first)
        words = ' '.join(line.strip() for line in block)[len(first.strip()):].strip() if item else \
            ' '.join(line.strip() for line in block)
        lines = textwrap.wrap(words, WIDTH, initial_indent=first, subsequent_indent=rest,
                              break_long_words=False, break_on_hyphens=False)
        for line in lines[1:]:
            if _ITEM.match(line) or line.lstrip().startswith(('#', '|', '```', '>')):
                raise ValueError(f"a wrapped line would be read as markup: {line!r}")
        out.extend(lines)
        block.clear()

    for line in text.split('\n'):
        if line.startswith('```'):
            flush()
            fenced = not fenced
            out.append(line)
        elif fenced or not line.strip() or line.startswith(('|', '#')):
            flush()
            out.append(line)
        elif _ITEM.match(line):
            flush()
            block.append(line)
        else:
            block.append(line)
    flush()
    return '\n'.join(out)


def build(run_dir: Path, template: str | None = None) -> str:
    """The notes of the run in `run_dir`, as text."""
    results = load(run_dir)
    stale = [name for name in run.result_files(results['record']['settings']['feedback']['seeds'])
             if run.digest(run_dir / name) != results['record']['results'][name]]
    if stale:
        raise ValueError(f"run.json does not describe these result files: {', '.join(stale)}")
    failed = [statement for statement, holds in claims(results) if not holds]
    if failed:
        raise ValueError("the notes say what the results do not: " + "; ".join(failed))
    values = fill(results)
    text = TEMPLATE.read_text() if template is None else template

    def put(match) -> str:
        name = match.group(1)
        if name not in values:
            raise KeyError(f"the template asks for {name!r}, which no result gives")
        return values[name]

    return rewrap(re.sub(r"\{\{([^{}]+)\}\}", put, text))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('run_dir', nargs='?', type=Path, default=run.PILOT)
    arguments = parser.parse_args(argv)
    (arguments.run_dir / 'notes.md').write_text(build(arguments.run_dir))
    sys.stderr.write(f"{arguments.run_dir / 'notes.md'} written\n")


if __name__ == '__main__':
    main()
