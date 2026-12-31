"""A run's notes, built from its result files.

    python -m benchmarks.variation_learning.report [RUN_DIR]

Reads the result files of RUN_DIR (benchmarks/results/variation_learning/pilot
unless given) and writes RUN_DIR/notes.md from the template of the run's suite:
notes_template.md for the pilot, notes_real_template.md for the real suite, and
for the design suite notes_design_template.md, which report_design.py fills.
Every table and every figure in the text is a `{{name}}` in the template,
filled from a result file: none is typed in. A statement the text makes about
the results ("every arm that does not store is below `all`") is in `claims`,
and the notes are not built while one of them does not hold.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import textwrap
from pathlib import Path

from benchmarks.variation_learning import feedback, hierarchy, run, separation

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


# ---------------------------------------------------------------------------------- the real suite

REAL_TEMPLATE = Path(__file__).with_name('notes_real_template.md')
SOURCE_LABELS = {
    'hdfs': "HDFS server logs", 'msnbc': "msnbc click streams", 'wikitext': "WikiText-2 sentences",
    'bpi2012': "BPI 2012 loan applications", 'sepsis': "Sepsis hospital pathways", 'bach': "Bach chorales",
    'unix': "UNIX shell sessions", 'credit': "Credit default (table)", 'churn': "Customer churn (table)",
}
SEQUENCE_IS = {
    'hdfs': "The log events of one HDFS block", 'msnbc': "The page categories of one visit",
    'wikitext': "The tokens of one sentence", 'bpi2012': "The steps of one loan application",
    'sepsis': "The steps of one patient's stay", 'bach': "The chords of one chorale",
    'unix': "The commands of one shell session", 'credit': "One cardholder: 23 fields, then default or not",
    'churn': "One telephone customer: 19 fields, then left or stayed",
}
SHORT_LABELS = {
    'hdfs': "HDFS", 'msnbc': "msnbc", 'wikitext': "WikiText-2", 'bpi2012': "BPI 2012", 'sepsis': "Sepsis",
    'bach': "Bach", 'unix': "UNIX", 'credit': "Credit", 'churn': "Churn",
}
MAIN_VARIATION = 'variation:similarity:0.8'
COSTLY = ('hdfs', 'credit')            # the data sets on which an arm that does not store lost answers beyond chance
BASELINE = ('member', 'top1')          # what a node sends up today


def load_real(run_dir: Path) -> dict:
    """The result files of the real suite: one feedback result for each data set, and the two-node results by
    (data set, gate)."""
    record = json.loads((run_dir / 'run.json').read_text())
    settings = record['settings']
    return {
        'record': record,
        'feedback': {key: json.loads((run_dir / f'feedback_{key}.json').read_text())
                     for key in settings['feedback']['sources']},
        'order': {key: json.loads((run_dir / f'order_{key}.json').read_text())
                  for key in settings['order']['sources']},
        'hierarchy': {(key, gate): json.loads((run_dir / run.hierarchy_file(key, gate)).read_text())
                      for gate in settings['hierarchy']['gates'] for key in settings['hierarchy']['sources']},
    }


def points(arm: dict, base: dict, queries: int) -> float:
    return 100 * (arm['right'] - base['right']) / queries


def cell_of(result: dict, scheme: str, mode: str) -> dict:
    return next(cell for cell in result['cells'] if cell['scheme'] == scheme and cell['mode'] == mode)


def cells_of(schemes) -> list[tuple[str, str]]:
    """Every (scheme, mode) the two-node experiment runs, in the order of its tables."""
    return [(scheme, mode) for scheme in schemes for mode in hierarchy.MODES
            if (scheme, mode) != ('member', 'recognized')]


def paired(results: list, scheme: str, mode: str, new_only: bool = False) -> dict:
    """A cell against what a node sends up today, query by query, over several results.

    gained and lost: the queries only this cell, or only the baseline, answers with the exact chunk.
    closer and less_close: the queries whose answer is closer to the chunk that followed, or less close.
    closeness_change: the mean closeness of this cell's answers less the baseline's.
    With `new_only`, among the queries with a context chunk the lower node does not hold.
    """
    out = {'queries': 0, 'gained': 0, 'lost': 0, 'closer': 0, 'less_close': 0}
    change = 0
    for result in results:
        base, cell = cell_of(result, *BASELINE), cell_of(result, scheme, mode)
        rows = zip(result['new_context_each'], base['exact_each'], cell['exact_each'],
                   base['closeness_each'].split(), cell['closeness_each'].split(), strict=True)
        for new, base_exact, exact, base_close, close in rows:
            if new_only and new != '1':
                continue
            out['queries'] += 1
            out['gained'] += exact > base_exact
            out['lost'] += exact < base_exact
            out['closer'] += int(close) > int(base_close)
            out['less_close'] += int(close) < int(base_close)
            change += int(close) - int(base_close)
    out['closeness_change'] = change / 10000 / out['queries'] if out['queries'] else 0.0
    out['p_exact'] = feedback.sign_test(out['gained'], out['lost'])
    out['p_closeness'] = feedback.sign_test(out['closer'], out['less_close'])
    return out


def pair_text(first: int, second: int, p: float) -> str:
    return f"{first}, {second} ({p_value(p)})"


def real_tables(results: dict) -> dict:
    feedbacks, hierarchies = results['feedback'], results['hierarchy']
    settings = results['record']['settings']
    lossy_arms = [arm for arm in settings['feedback']['arms'] if lossy(arm)]

    rows = []
    for key, result in feedbacks.items():
        base = arms_of(result)['all']
        rows.append([SOURCE_LABELS[key], SEQUENCE_IS[key], number(result['learns']), number(base['patterns']),
                     str(result['queries']), f"{base['right'] / result['queries']:.3f}"])
    out = {'table:real_data': table(
        ["Data set", "One sequence is", "Sequences learned", "Patterns in `all`", "Queries", "`all`: share right"],
        rows)}

    rows = []
    for key, result in feedbacks.items():
        arms, queries = arms_of(result), result['queries']
        base = arms['all']
        rows.append([SHORT_LABELS[key]] + [
            f"{percent(arms[arm]['patterns'], base['patterns'])}; {points(arms[arm], base, queries):+.1f} "
            f"({p_value(arms[arm]['sign_test_p'])})" for arm in lossy_arms])
    totals = ["**All, query by query**"]
    for arm in lossy_arms:
        gained = sum(arms_of(result)[arm]['gained'] for result in feedbacks.values())
        lost = sum(arms_of(result)[arm]['lost'] for result in feedbacks.values())
        asked = sum(result['queries'] for result in feedbacks.values())
        totals.append(f"gained {gained}, lost {lost}: {100 * (gained - lost) / asked:+.1f} "
                      f"({p_value(feedback.sign_test(gained, lost))})")
    out['table:real_answers'] = table(["Data set"] + [f"`{arm}`" for arm in lossy_arms], rows + [totals])

    rows = []
    for key, result in feedbacks.items():
        for arm in variation_arms(result):
            bases = arm['delta_json_bytes_by_base']
            json_share, symbol_share = node_share(arm)
            rows.append([SOURCE_LABELS[key], f"`{arm['arm'].split(':', 1)[1]}`", f"{arm['protos']} + {arm['variations']}",
                         str(arm['largest_family']), f"{100 * json_share:.1f}%; {100 * symbol_share:.1f}%",
                         f"{number(bases['first_learned'])} / {number(bases['most_learned'])} / {number(bases['medoid'])}",
                         f"{arm['answers_differing_from_all']} of {result['queries']}"])
    out['table:real_sizes'] = table(
        ["Data set", "Gate", "Protos + variations", "Largest family",
         "Node with deltas as a share of the node stored whole: JSON bytes; symbols",
         "Delta bytes by base, LCS: first learned / most learned / medoid", "Answers that differ from `all`"], rows)

    rows = []
    for key, result in feedbacks.items():
        arm = arms_of(result)[MAIN_VARIATION]
        near, far = arm['selection']['0.1'], arm['selection']['0.3']
        rows.append([SOURCE_LABELS[key], number(near['patterns_in_node']),
                     f"{near['rows_today']:.0f} ({percent(near['rows_today'], near['patterns_in_node'])})",
                     f"{near['candidates']:.0f} ({percent(near['candidates'], near['patterns_in_node'])})",
                     f"{near['family_bound_proto_rows'] + near['family_bound_variation_rows']:.0f}",
                     f"{near['answers_proto_gated_differing_from_full']} of {near['queries']}",
                     f"{far['answers_proto_gated_differing_from_full']} of {far['queries']}"])
    out['table:real_selection'] = table(
        ["Data set", "Patterns in the node", "Rows KATO's recall bound returns today", "Candidates the matcher keeps",
         "Rows a family bound returns", "Proto-gated: top answers changed at 0.1", "At 0.3"], rows)

    counting = [arm for arm in settings['order']['arms'] if lossy(arm)]
    keeping = [arm for arm in settings['order']['arms'] if arm.startswith('variation:')]
    rows = []
    for key, result in results['order'].items():
        arms = arms_of(result)
        cells = [SHORT_LABELS[key]]
        for arm in counting:
            done = arms[arm]
            cells += [f"{done['patterns'][0]}; {done['patterns'][1]}; {done['patterns_in_both']}",
                      f"{done['answers_differing']} of {done['queries']}"]
        for arm in keeping:
            done = arms[arm]
            cells.append(f"{done['protos'][0]}; {done['protos'][1]}; {done['protos_in_both']}")
        rows.append(cells)
    out['table:real_order'] = table(
        ["Data set"] + [text for arm in counting for text in (
            f"`{arm}`: patterns forwards; backwards; in both", "Top answers that differ")]
        + [f"`{arm}`: protos forwards; backwards; in both" for arm in keeping], rows)

    rows = []
    for (key, gate), result in hierarchies.items():
        rows.append([SOURCE_LABELS[key], f"`{gate}`", number(result['chunk_instances']), number(result['chunks']),
                     f"{number(result['protos'])} + {number(result['variations'])}",
                     percent(result['instances_that_are_variations'], result['chunk_instances']),
                     f"{result['splices_per_variation']:.1f}; {result['items_per_variation']:.1f}; "
                     f"{result['changes_per_variation']:.1f}",
                     f"{result['queries']}; {result['targets_stored']}; {result['queries_with_a_new_context_chunk']}"])
    out['table:hierarchy_lower'] = table(
        ["Data set", "Gate", "Chunks learned", "Distinct chunks", "Protos + variations",
         "Chunks learned that are variations", "In a variation's difference: splices; items; changes",
         "Queries; whose next chunk the lower node holds; with a context chunk it does not hold"], rows)

    schemes, sources = settings['hierarchy']['schemes'], settings['hierarchy']['sources']
    for index, gate in enumerate(settings['hierarchy']['gates'], 1):
        of_gate = [hierarchies[(key, gate)] for key in sources]
        rows = []
        for scheme, mode in cells_of(schemes):
            rows.append([f"`{scheme}`", f"`{mode}`"] + [
                f"{cell_of(result, scheme, mode)['event']['exact']}; "
                f"{cell_of(result, scheme, mode)['event']['closeness'] / result['queries']:.3f}" for result in of_gate])
        out[f'table:hierarchy_answers:{index}'] = table(
            ["Scheme", "Mode"] + [f"{SHORT_LABELS[key]} ({hierarchies[(key, gate)]['queries']})" for key in sources], rows)

        rows = []
        for scheme, mode in cells_of(schemes):
            if (scheme, mode) == BASELINE:
                continue
            whole, new = paired(of_gate, scheme, mode), paired(of_gate, scheme, mode, new_only=True)
            rows.append([f"`{scheme}`", f"`{mode}`",
                         pair_text(whole['gained'], whole['lost'], whole['p_exact']),
                         pair_text(whole['closer'], whole['less_close'], whole['p_closeness']),
                         f"{whole['closeness_change']:+.3f}",
                         pair_text(new['gained'], new['lost'], new['p_exact']),
                         pair_text(new['closer'], new['less_close'], new['p_closeness']),
                         f"{new['closeness_change']:+.3f}"])
        whole, new = paired(of_gate, *BASELINE), paired(of_gate, *BASELINE, new_only=True)
        out[f'table:hierarchy_paired:{index}'] = table(
            ["Scheme", "Mode", f"All {number(whole['queries'])} queries: exact gained, lost (p)", "Closer, less close (p)",
             "Mean closeness, change",
             f"The {number(new['queries'])} with a context chunk the lower node does not hold: exact gained, lost (p)",
             "Closer, less close (p)", "Mean closeness, change"], rows)

    rows = []
    for scheme in schemes[1:]:
        cells = [f"`{scheme}`"]
        for gate in settings['hierarchy']['gates']:
            of_gate = [hierarchies[(key, gate)] for key in sources]
            symbols = spread((result['upper'][scheme]['symbols'] / result['upper']['member']['symbols']
                              for result in of_gate), "{:.1f}".format)
            candidates = spread((cell_of(result, scheme, 'top1')['candidates_each']
                                 / cell_of(result, 'member', 'top1')['candidates_each'] for result in of_gate
                                 if cell_of(result, 'member', 'top1')['candidates_each']), "{:.1f}".format)
            stands = spread((result['chunks_an_event_stands_for'][scheme] for result in of_gate), "{:.1f}".format)
            cells += [f"{symbols[0]} to {symbols[1]}", f"{candidates[0]} to {candidates[1]}", f"{stands[0]} to {stands[1]}"]
        rows.append(cells)
    out['table:hierarchy_cost'] = table(
        ["Scheme"] + [f"`{gate}`: {what}" for gate in settings['hierarchy']['gates']
                      for what in ("symbols in the upper node, `member` = 1", "candidates for a query, `member` = 1",
                                   "stored chunks one event stands for")], rows)
    return out


def real_figures(results: dict) -> dict:
    feedbacks, hierarchies = results['feedback'], results['hierarchy']
    settings = results['record']['settings']
    out = {'real.learn_cap': number(settings['learn_cap']), 'real.queries': str(settings['queries']),
           'real.sources': str(len(feedbacks)), 'hier.sources': str(len(settings['hierarchy']['sources'])),
           'hier.chunk': str(settings['hierarchy']['chunk']), 'hier.group': str(settings['hierarchy']['group']),
           'hier.results': str(len(hierarchies))}

    # Not storing: every (data set, arm) against `all`.
    pairs = [(key, name, arm, arms_of(result)['all'], result['queries'])
             for key, result in feedbacks.items() for name, arm in arms_of(result).items() if lossy(name)]
    out['real.lossy.pairs'] = str(len(pairs))
    out['real.lossy.below'] = str(sum(1 for _k, _n, arm, base, _q in pairs if arm['right'] < base['right']))
    out['real.lossy.level'] = str(sum(1 for _k, _n, arm, base, _q in pairs if arm['right'] == base['right']))
    out['real.lossy.above'] = str(sum(1 for _k, _n, arm, base, _q in pairs if arm['right'] > base['right']))
    out['real.lossy.significant_below'] = str(sum(
        1 for _k, _n, arm, base, _q in pairs if arm['right'] < base['right'] and arm['sign_test_p'] < 0.05))
    out['real.lossy.significant_above'] = str(sum(
        1 for _k, _n, arm, base, _q in pairs if arm['right'] > base['right'] and arm['sign_test_p'] < 0.05))
    changes = [points(arm, base, queries) for _k, _n, arm, base, queries in pairs]
    out['real.lossy.points.min'], out['real.lossy.points.max'] = spread(changes, "{:+.1f}".format)
    out['real.lossy.points.mean'] = f"{sum(changes) / len(changes):+.1f}"
    out['real.lossy.kept.min'], out['real.lossy.kept.max'] = spread(
        (arm['patterns'] / base['patterns'] for _k, _n, arm, base, _q in pairs), "{:.0%}".format)
    for arm_name in settings['feedback']['arms']:
        if not lossy(arm_name):
            continue
        mine = [(arm, base, queries) for _k, name, arm, base, queries in pairs if name == arm_name]
        stem = f'real.arm.{arm_name}'
        out[f'{stem}.points.min'], out[f'{stem}.points.max'] = spread(
            (points(arm, base, queries) for arm, base, queries in mine), "{:+.1f}".format)
        out[f'{stem}.kept.min'], out[f'{stem}.kept.max'] = spread(
            (arm['patterns'] / base['patterns'] for arm, base, _q in mine), "{:.0%}".format)
        out[f'{stem}.left.max'] = f"{max(1 - arm['patterns'] / base['patterns'] for arm, base, _q in mine):.0%}"
        gained, lost = sum(arm['gained'] for arm, _base, _q in mine), sum(arm['lost'] for arm, _base, _q in mine)
        out[f'{stem}.gained'], out[f'{stem}.lost'] = str(gained), str(lost)
        out[f'{stem}.p'] = p_value(feedback.sign_test(gained, lost))
        out[f'{stem}.queries'] = number(sum(queries for _arm, _base, queries in mine))
        out[f'{stem}.points'] = f"{100 * (gained - lost) / sum(queries for _arm, _base, queries in mine):+.1f}"
        out[f'{stem}.significant'] = str(sum(1 for arm, _base, _q in mine if arm['sign_test_p'] < 0.05))
        out[f'{stem}.significant_below'] = str(sum(
            1 for arm, base, _q in mine if arm['sign_test_p'] < 0.05 and arm['right'] < base['right']))
    for key in feedbacks:
        mine = [points(arm, base, queries) for k, _n, arm, base, queries in pairs if k == key]
        out[f'real.lossy.points.min.{key}'], out[f'real.lossy.points.max.{key}'] = spread(mine, "{:+.1f}".format)
        out[f'real.right.all.{key}'] = f"{arms_of(feedbacks[key])['all']['right'] / feedbacks[key]['queries']:.3f}"
    for group, keys in (('sequences', [k for k in feedbacks if k not in ('credit', 'churn')]),
                        ('tables', [k for k in feedbacks if k in ('credit', 'churn')])):
        mine = [points(arm, base, queries) for k, _n, arm, base, queries in pairs if k in keys]
        out[f'real.lossy.points.mean.{group}'] = f"{sum(mine) / len(mine):+.1f}"
        out[f'real.lossy.below.{group}'] = str(sum(1 for value in mine if value < 0))
        out[f'real.lossy.pairs.{group}'] = str(len(mine))

    out['real.main_variation'] = MAIN_VARIATION
    out['real.patterns.max'] = number(max(arms_of(result)['all']['patterns'] for result in feedbacks.values()))
    for key, result in feedbacks.items():
        out[f'real.learns.{key}'], out[f'real.queries.{key}'] = number(result['learns']), str(result['queries'])
        out[f'real.patterns.{key}'] = number(arms_of(result)['all']['patterns'])
        for name, arm in arms_of(result).items():
            if lossy(name):
                out[f'real.kept.{key}.{name}'] = percent(arm['patterns'], arms_of(result)['all']['patterns'])
                out[f'real.left.{key}.{name}'] = percent(arms_of(result)['all']['patterns'] - arm['patterns'],
                                                         arms_of(result)['all']['patterns'])
                out[f'real.points.{key}.{name}'] = f"{points(arm, arms_of(result)['all'], result['queries']):+.1f}"
                out[f'real.p.{key}.{name}'] = p_value(arm['sign_test_p'])

    varied = [(key, arm, result['queries']) for key, result in feedbacks.items() for arm in variation_arms(result)]
    out['real.variation.arms'] = str(len(varied))
    out['real.variation.differing'] = str(sum(arm['answers_differing_from_all'] for _key, arm, _q in varied))
    out['real.variation.answers'] = number(sum(queries for _key, _arm, queries in varied))
    out['real.variation.rebuilt'] = number(sum(arm['variations'] for _key, arm, _q in varied))
    out['real.variation.json.min'], out['real.variation.json.max'] = spread(
        (node_share(arm)[0] for _key, arm, _q in varied), "{:.0%}".format)
    out['real.variation.protos.min'], out['real.variation.protos.max'] = spread(
        (arm['protos'] / arm['patterns'] for _key, arm, _q in varied), "{:.0%}".format)
    for key, arm, _queries in varied:
        gate = arm['arm'].split(':', 1)[1]
        out[f'real.json.{key}.{gate}'] = f"{node_share(arm)[0]:.0%}"
        out[f'real.protos.{key}.{gate}'] = f"{arm['protos'] / arm['patterns']:.0%}"
    # Which member the differences are taken from: the arms that have variations at all.
    based = [arm['delta_json_bytes_by_base'] for _key, arm, _q in varied if arm['variations']]
    out['real.bases.arms'] = str(len(based))
    for other in ('most_learned', 'medoid'):
        out[f'real.bases.{other}.smaller'] = str(sum(1 for bases in based if bases[other] < bases['first_learned']))
        out[f'real.bases.{other}.larger'] = str(sum(1 for bases in based if bases[other] > bases['first_learned']))
        out[f'real.bases.{other}.min'], out[f'real.bases.{other}.max'] = spread(
            (bases[other] / bases['first_learned'] - 1 for bases in based), "{:+.0%}".format)
    out['real.blocks.smaller'] = str(sum(
        1 for _key, arm, _q in varied
        if arm['variations'] and arm['delta']['blocks']['json_bytes'] < arm['delta']['lcs']['json_bytes']))
    out['real.blocks.unequal'] = str(sum(
        1 for _key, arm, _q in varied
        if arm['variations'] and arm['delta']['blocks']['json_bytes'] != arm['delta']['lcs']['json_bytes']))
    out['real.blocks.larger'] = str(sum(
        1 for _key, arm, _q in varied
        if arm['variations'] and arm['delta']['blocks']['json_bytes'] > arm['delta']['lcs']['json_bytes']))
    main = [arms_of(result)[MAIN_VARIATION]['selection']['0.1'] for result in feedbacks.values()]
    out['real.candidates.share.min'], out['real.candidates.share.max'] = spread(
        (seen['candidates'] / seen['patterns_in_node'] for seen in main), "{:.0%}".format)
    out['real.family_bound.more'] = str(sum(
        1 for seen in main
        if seen['family_bound_proto_rows'] + seen['family_bound_variation_rows'] > seen['rows_today']))
    out['real.gated.changed.min'], out['real.gated.changed.max'] = spread(
        (seen['answers_proto_gated_differing_from_full'] for seen in main), str)
    out['real.gated.changed.far.max'] = str(max(
        arms_of(result)[MAIN_VARIATION]['selection']['0.3']['answers_proto_gated_differing_from_full']
        for result in feedbacks.values()))
    out['real.sources.other'] = str(len(feedbacks) - len(COSTLY))

    # The same sequences in two orders.
    ordered = [(key, arm) for key, result in results['order'].items() for arm in result['arms']]
    counted = [(key, arm) for key, arm in ordered if lossy(arm['arm'])]
    fired = [(key, arm) for key, arm in counted if min(arm['patterns']) < arms_of(results['order'][key])['all']['patterns'][0]]
    out['order.counting.pairs'] = str(len(counted))
    out['order.counting.fired'] = str(len(fired))
    out['order.counting.differ'] = str(sum(1 for _key, arm in fired if not arm['identical']))
    out['order.shared.min'], out['order.shared.max'] = spread(
        (arm['patterns_in_both'] / min(arm['patterns']) for _key, arm in fired), "{:.0%}".format)
    out['order.answers.min'], out['order.answers.max'] = spread(
        (arm['answers_differing'] / arm['queries'] for _key, arm in fired), "{:.0%}".format)
    most = max((arm for _key, arm in fired), key=lambda arm: arm['answers_differing'] / arm['queries'])
    out['order.answers.most'] = f"{most['answers_differing']} of {most['queries']}"
    out['order.answers.total'] = number(sum(arm['answers_differing'] for _key, arm in fired))
    out['order.answers.asked'] = number(sum(arm['queries'] for _key, arm in fired))
    kept = [(key, arm) for key, arm in ordered if arm['arm'].startswith('variation:') and arm['protos'][0] < arm['patterns'][0]]
    out['order.protos.shared.min'], out['order.protos.shared.max'] = spread(
        (arm['protos_in_both'] / min(arm['protos']) for _key, arm in kept), "{:.0%}".format)
    for key, result in results['order'].items():
        for arm in result['arms']:
            stem = f"order.{key}.{arm['arm']}"
            out[f'{stem}.forwards'], out[f'{stem}.backwards'] = (number(count) for count in arm['patterns'])
            out[f'{stem}.both'] = number(arm['patterns_in_both'])
            out[f'{stem}.answers'] = str(arm['answers_differing'])

    # The two-node experiment.
    schemes, sources = settings['hierarchy']['schemes'], settings['hierarchy']['sources']
    out['hier.schemes'] = str(len(schemes))
    out['hier.gates'] = str(len(settings['hierarchy']['gates']))
    out['hier.rebuilt'] = number(sum(count for result in hierarchies.values()
                                     for count in result['rebuilt_from_the_event'].values()))
    out['hier.variations'] = number(sum(result['variations'] for result in hierarchies.values()))
    new = [result['queries_with_a_new_context_chunk'] / result['queries'] for result in hierarchies.values()]
    out['hier.new.min'], out['hier.new.max'] = spread(new, "{:.0%}".format)
    out['hier.comparisons'] = str(4 * (len(cells_of(schemes)) - 1) * len(settings['hierarchy']['gates']))
    out['hier.chunks.max'] = number(max(result['chunks'] for result in hierarchies.values()))
    for gate_index, gate in enumerate(settings['hierarchy']['gates'], 1):
        of_gate = [hierarchies[(key, gate)] for key in sources]
        out[f'hier.gate.{gate_index}'] = gate
        for key in sources:
            result = hierarchies[(key, gate)]
            stem = f'hier.{gate_index}.{key}'
            out[f'{stem}.variation_share'] = percent(result['instances_that_are_variations'], result['chunk_instances'])
            out[f'{stem}.chunks'], out[f'{stem}.variations'] = number(result['chunks']), number(result['variations'])
            out[f'{stem}.new'] = percent(result['queries_with_a_new_context_chunk'], result['queries'])
            out[f'{stem}.stored_targets'] = percent(result['targets_stored'], result['queries'])
        out[f'hier.{gate_index}.splices.min'], out[f'hier.{gate_index}.splices.max'] = spread(
            (result['splices_per_variation'] for result in of_gate if result['variations']), "{:.1f}".format)
        out[f'hier.{gate_index}.items.min'], out[f'hier.{gate_index}.items.max'] = spread(
            (result['items_per_variation'] for result in of_gate if result['variations']), "{:.1f}".format)
        out[f'hier.{gate_index}.stands.family.min'], out[f'hier.{gate_index}.stands.family.max'] = spread(
            (result['chunks_an_event_stands_for']['family'] for result in of_gate), "{:.1f}".format)
        out[f'hier.{gate_index}.stands.changes.min'], out[f'hier.{gate_index}.stands.changes.max'] = spread(
            (result['chunks_an_event_stands_for']['family+changes'] for result in of_gate), "{:.2f}".format)
        out[f'hier.queries.{gate_index}'] = number(sum(result['queries'] for result in of_gate))
        out[f'hier.new.{gate_index}'] = number(sum(result['queries_with_a_new_context_chunk'] for result in of_gate))
        for scheme, mode in cells_of(schemes):
            exact = sum(cell_of(result, scheme, mode)['event']['exact'] for result in of_gate)
            out[f'hier.exact.{gate_index}.{scheme}.{mode}'] = number(exact)
            if (scheme, mode) == BASELINE:
                continue
            for name, tally in (('all', paired(of_gate, scheme, mode)), ('new', paired(of_gate, scheme, mode, True))):
                stem = f'hier.{name}.{gate_index}.{scheme}.{mode}'
                out[f'{stem}.gained'], out[f'{stem}.lost'] = str(tally['gained']), str(tally['lost'])
                out[f'{stem}.p'] = p_value(tally['p_exact'])
                out[f'{stem}.closer'], out[f'{stem}.less_close'] = str(tally['closer']), str(tally['less_close'])
                out[f'{stem}.p_closeness'] = p_value(tally['p_closeness'])
                out[f'{stem}.change'] = f"{tally['closeness_change']:+.3f}"
        for scheme in schemes[1:]:
            out[f'hier.symbols.{gate_index}.{scheme}.min'], out[f'hier.symbols.{gate_index}.{scheme}.max'] = spread(
                (result['upper'][scheme]['symbols'] / result['upper']['member']['symbols'] for result in of_gate),
                "{:.1f}".format)
            out[f'hier.candidates.{gate_index}.{scheme}.min'], out[f'hier.candidates.{gate_index}.{scheme}.max'] = spread(
                (cell_of(result, scheme, 'top1')['candidates_each'] / cell_of(result, 'member', 'top1')['candidates_each']
                 for result in of_gate if cell_of(result, 'member', 'top1')['candidates_each']), "{:.1f}".format)
    # A p value as words: "p = 0.625" or "p < 0.001".
    for name in list(out):
        said = "p < " + out[name][1:] if out[name].startswith('<') else "p = " + out[name]
        if name.endswith('.p'):
            out[name + 't'] = said
        elif name.endswith('.p_closeness'):
            out[name[:-len('.p_closeness')] + '.pt_closeness'] = said
        elif name.startswith('real.p.'):
            out['real.pt.' + name[len('real.p.'):]] = said
    return out


def real_claims(results: dict) -> list[tuple[str, bool]]:
    feedbacks, hierarchies = results['feedback'], results['hierarchy']
    out = []
    varied = [(key, arm, arms_of(result)['all']) for key, result in feedbacks.items() for arm in variation_arms(result)]
    out.append(("on real data every variation arm holds `all`'s patterns and gives `all`'s answers",
                all(arm['patterns'] == base['patterns'] and arm['answers_differing_from_all'] == 0
                    and arm['right'] == base['right'] for _key, arm, base in varied)))
    for key, result in results['order'].items():
        for arm in result['arms']:
            if not lossy(arm['arm']):
                out.append((f"{key}, {arm['arm']}: both orders leave the same patterns, frequencies and answers",
                            arm['identical'] and arm['answers_differing'] == 0 and arm['right'][0] == arm['right'][1]))
        forwards = {arm['arm']: arm['patterns'][0] for arm in result['arms']}
        stored = arms_of(feedbacks[key])
        out.append((f"{key}: learned forwards, each arm leaves the patterns it left in the feedback experiment",
                    all(forwards[name] == stored[name]['patterns'] for name in forwards)))
    for (key, gate), result in hierarchies.items():
        out.append((f"{key}, {gate}: every variation is rebuilt from its proto and its event alone",
                    all(count == result['variations'] for count in result['rebuilt_from_the_event'].values())))
    gates = results['record']['settings']['hierarchy']['gates']
    sources = results['record']['settings']['hierarchy']['sources']
    for key in sources:
        cells = [cell_of(hierarchies[(key, gate)], *BASELINE) for gate in gates]
        out.append((f"{key}: what a node sends up today gives the same answers whatever gate the lower node learned through",
                    all(cell['exact_each'] == cells[0]['exact_each'] and cell['closeness_each'] == cells[0]['closeness_each']
                        for cell in cells)))

    # Section 2: what the text says about the arms that do not store.
    out.append(("count:similarity:0.9: no data set differs from `all` with p below 0.05",
                all(arms_of(result)['count:similarity:0.9']['sign_test_p'] >= 0.05 for result in feedbacks.values())))
    out.append((f"apart from {' and '.join(COSTLY)}, no arm that does not store differs from `all` with p below 0.05",
                all(arm['sign_test_p'] >= 0.05 for key, result in feedbacks.items() if key not in COSTLY
                    for arm in result['arms'] if lossy(arm['arm']))))
    fired = [arm for result in results['order'].values() for arm in result['arms']
             if lossy(arm['arm']) and min(arm['patterns']) < arms_of(result)['all']['patterns'][0]]
    out.append(("learned backwards, a node that does not store near copies differs wherever its gate left something out",
                bool(fired) and all(not arm['identical'] for arm in fired)))

    # Section 4.4: what the text says about each scheme against `member`, under every gate.
    def against(scheme, mode, new_only=False):
        return [paired([hierarchies[(key, gate)] for key in sources], scheme, mode, new_only) for gate in gates]

    out.append(("the proto's name alone loses exact answers under every gate",
                all(tally['lost'] > tally['gained'] and tally['p_exact'] < 0.05 for tally in against('family', 'top1'))))
    for scheme in ('family+member', 'family+difference', 'family+splices', 'family+items', 'family+member+changes'):
        out.append((f"{scheme} under top1 gives `member`'s exact answers within chance under every gate",
                    all(tally['p_exact'] >= 0.05 for tally in against(scheme, 'top1'))))
        out.append((f"{scheme} under top1 is not closer than `member` under every gate, on the queries new to the lower node",
                    not all(tally['closer'] > tally['less_close'] and tally['p_closeness'] < 0.05
                            for tally in against(scheme, 'top1', new_only=True))))
    out.append(("without positions and without the member's name, the difference in parts loses exact answers under every gate",
                all(tally['lost'] > tally['gained'] and tally['p_exact'] < 0.05
                    for tally in against('family+changes', 'top1'))))
    for scheme in ('family+member', 'family+difference'):
        out.append((f"{scheme} under recognized is not closer than `member` under any gate",
                    all(tally['closer'] <= tally['less_close'] for tally in against(scheme, 'recognized'))))
    schemes = results['record']['settings']['hierarchy']['schemes']
    out.append(("an ensemble loses exact answers under every scheme and every gate",
                all(tally['lost'] > tally['gained'] for scheme in schemes for tally in against(scheme, 'top5'))))
    out.append(("`member` as an ensemble loses exact answers beyond chance",
                all(tally['p_exact'] < 0.05 for tally in against('member', 'top5'))))
    out.append(("`member` as an ensemble is closer beyond chance on the queries new to the lower node",
                all(tally['closer'] > tally['less_close'] and tally['p_closeness'] < 0.05
                    for tally in against('member', 'top5', new_only=True))))
    out.append(("an ensemble leans closer on the queries new to the lower node under every scheme and every gate",
                all(tally['closer'] > tally['less_close'] for scheme in schemes
                    for tally in against(scheme, 'top5', new_only=True))))
    return out


def build_real(run_dir: Path, template: str | None = None) -> str:
    """The notes of the real suite in `run_dir`, as text."""
    results = load_real(run_dir)
    stale = [name for name in run.real_files() if run.digest(run_dir / name) != results['record']['results'][name]]
    if stale:
        raise ValueError(f"run.json does not describe these result files: {', '.join(stale)}")
    failed = [statement for statement, holds in real_claims(results) if not holds]
    if failed:
        raise ValueError("the notes say what the results do not: " + "; ".join(failed))
    values = {**real_tables(results), **real_figures(results)}
    text = REAL_TEMPLATE.read_text() if template is None else template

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
    suite = json.loads((arguments.run_dir / 'run.json').read_text())['suite']
    if suite == 'design':
        # Imported here: report_design imports this module.
        from benchmarks.variation_learning import report_design

        text = report_design.build(arguments.run_dir)
    else:
        text = build_real(arguments.run_dir) if suite == 'real' else build(arguments.run_dir)
    (arguments.run_dir / 'notes.md').write_text(text)
    sys.stderr.write(f"{arguments.run_dir / 'notes.md'} written\n")


if __name__ == '__main__':
    main()
