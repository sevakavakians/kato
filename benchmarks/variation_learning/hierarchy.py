"""What a node sends up: a second node learns what the first one returns for each chunk.

    python -m benchmarks.variation_learning.hierarchy OUT.json --source hdfs --data DIR
                                                      [--chunk 8] [--gate similarity:0.75] [--learn 1500] [--queries 200]

Every learned sequence is cut into chunks of `chunk` events. The lower node
learns each chunk through the gate and keeps every chunk, as the `variation`
arms of feedback.py do: a chunk is a **proto**, or a **variation** of the proto
the gate sent it to. The upper node learns, for each sequence, one pattern of
one event per chunk (at most GROUP chunks to a pattern). What that event holds
is the **scheme**:

    member                   the chunk's own name: what a node returns today
    family                   the name of the chunk's proto
    family+member            the proto's name and, for a variation, its own name
    family+difference        the proto's name and, for a variation, its stored difference as one symbol
    family+splices           the proto's name and one symbol for each splice of the stored difference
    family+items             the proto's name and one symbol for each item the difference drops or adds,
                             with its position
    family+changes           the proto's name and one symbol for each symbol the difference drops or adds,
                             without a position
    family+member+changes    `family+member` and the symbols of `family+changes`

`family` and `family+changes` do not say which chunk was learned: several
chunks give the same event. Every other scheme does, and the three that carry
the difference rebuild the chunk from the proto and the event alone. A
held-out sequence is then cut the same way. Its first chunks become events,
and the upper node is asked for the next one. How a held-out chunk, which the
lower node may never have learned, becomes an event is the **mode**:

    top1          the event of the stored chunk the lower node ranks first
    top5          the events of its first five, as one event: an ensemble
    recognized    what a learn would return: the chunk's own event if it is stored, else the proto the gate
                  sends it to with the chunk's own difference from that proto, else as top1

How the next chunk is read from the upper node's ensemble is the **read**:

    event     the top entry of `future_potentials`
    family    the entries added up by proto, then the top entry of the proto with the most

The answer is an event the upper node learned. It is read back as the stored
chunk that gives that event, the most learned one when there are several, and
compared with the chunk that followed. A result holds counts and no times.
"""

from __future__ import annotations

import argparse
import json
import sys

from benchmarks.ranking.generated import Rng
from benchmarks.variation_learning import delta, feedback, gates, real
from benchmarks.variation_learning.node import Node
from kato.representations.prediction import rank_predictions

SCHEMES = ('member', 'family', 'family+member', 'family+difference', 'family+splices', 'family+items',
           'family+changes', 'family+member+changes')
REBUILDING = ('family+difference', 'family+splices', 'family+items')     # the event alone rebuilds the chunk
MODES = ('top1', 'top5', 'recognized')
READS = ('event', 'family')
GROUP = 8
RECALL = 0.1
SEED = 20261228


def compact(value) -> str:
    return json.dumps(value, separators=(',', ':'))


def chunks_of(sequence: list, size: int) -> list:
    """The sequence in chunks of `size` events. A last chunk of fewer than two symbols is left out: no node learns it."""
    parts = [[list(event) for event in sequence[at:at + size]] for at in range(0, len(sequence), size)]
    if parts and sum(len(event) for event in parts[-1]) < 2:
        parts.pop()
    return parts


def components(made: list, scheme: str, base: list) -> list[str]:
    """The symbols a difference from the proto with items `base` becomes under a scheme."""
    if not made or scheme in ('member', 'family', 'family+member'):
        return []
    if scheme == 'family+difference':
        return ['D|' + compact(made)]
    if scheme == 'family+splices':
        return [f"S|{position}:{removed}:{compact(inserted)}" for position, removed, inserted in made]
    if scheme == 'family+items':
        out = []
        for position, removed, inserted in made:
            out += [f"R|{position + offset}|{compact(base[position + offset])}" for offset in range(removed)]
            out += [f"I|{position}.{order}|{compact(item)}" for order, item in enumerate(inserted)]
        return out
    # Position-free: which symbols went and which came, each once. An event boundary is not a symbol.
    changes = set()
    for position, removed, inserted in made:
        changes.update('-|' + item for item in base[position:position + removed] if item is not delta.BOUNDARY)
        changes.update('+|' + item for item in inserted if item is not delta.BOUNDARY)
    return sorted(changes)


def rebuild(base: list, symbols: list[str]) -> list:
    """The items of a chunk, from the items of its proto and the difference symbols of its event."""
    for symbol in symbols:
        if symbol.startswith('D|'):
            return delta.apply_items(base, json.loads(symbol[2:]))
    splices = []
    for symbol in symbols:
        if symbol.startswith('S|'):
            position, removed, inserted = symbol[2:].split(':', 2)
            splices.append([int(position), int(removed), json.loads(inserted)])
    if splices:
        return delta.apply_items(base, sorted(splices, key=lambda splice: splice[0]))
    dropped = {int(symbol[2:].split('|', 1)[0]) for symbol in symbols if symbol.startswith('R|')}
    added: dict = {}
    for symbol in symbols:
        if symbol.startswith('I|'):
            place, item = symbol[2:].split('|', 1)
            position, order = place.split('.')
            added.setdefault(int(position), []).append((int(order), json.loads(item)))
    out = []
    for position in range(len(base) + 1):
        out += [item for _order, item in sorted(added.get(position, []), key=lambda pair: pair[0])]
        if position < len(base) and position not in dropped:
            out.append(base[position])
    return out


class Lower:
    """The lower node after learning: every chunk kept, each a proto or a variation of one."""

    def __init__(self, learned: feedback.Learned, gate_key: str, threshold: float) -> None:
        self.node, self.owner, self.protos = learned.node, learned.owner, learned.protos
        self.is_proto = set(learned.protos)
        self.gate_key, self.threshold = gate_key, threshold
        self._differences: dict = {}
        self._seen: dict = {}
        self._stands_for: dict = {}

    def proto_of(self, name: str) -> str:
        return self.owner.get(name, name)

    def difference(self, name: str) -> list:
        """A stored chunk's difference from its proto, from the matcher's alignment. Empty for a proto."""
        if name not in self._differences:
            proto = self.proto_of(name)
            self._differences[name] = [] if proto == name else delta.make(
                self.node.data[proto], self.node.data[name], 'blocks')
        return self._differences[name]

    def described(self, proto: str, made: list, scheme: str, name: str | None) -> list[str]:
        """The event for a chunk of `proto`'s family with the difference `made`, stored as `name` or not stored."""
        if scheme == 'member':
            return ['M|' + name]
        own = ['M|' + name] if name and name != proto and scheme in ('family+member', 'family+member+changes') else []
        kind = 'family+changes' if scheme == 'family+member+changes' else scheme
        return ['F|' + proto] + own + components(made, kind, delta.items(self.node.data[proto]))

    def event(self, name: str, scheme: str) -> list[str]:
        """What the lower node sends up for a chunk it holds."""
        return self.described(self.proto_of(name), self.difference(name), scheme, name)

    def read_back(self, event: list[str], scheme: str):
        """(proto, the chunk's events) an event of a learned upper pattern stands for: the stored chunk that
        gives this event, the most learned one when several do, the first by name among equals."""
        if scheme not in self._stands_for:
            index: dict = {}
            for name in sorted(self.node.data):
                key = tuple(sorted(self.event(name, scheme)))
                if key not in index or self.node.freq[name] > self.node.freq[index[key]]:
                    index[key] = name
            self._stands_for[scheme] = index
        name = self._stands_for[scheme][tuple(sorted(event))]
        return self.proto_of(name), self.node.data[name]

    def rebuilt(self, name: str, scheme: str) -> bool:
        """Whether a stored chunk's event alone, with its proto, gives the chunk back."""
        proto = self.proto_of(name)
        symbols = [symbol for symbol in self.event(name, scheme) if not symbol.startswith('F|')]
        return delta.events_of(rebuild(delta.items(self.node.data[proto]), symbols)) == self.node.data[name]

    def seen(self, chunk: list) -> dict:
        """How the lower node sees a chunk it is shown: its ranked stored chunks, and where the gate sends it."""
        key = compact(chunk)
        if key not in self._seen:
            node = self.node
            predictions, scores, stats, state = node.predict(chunk, recall=RECALL)
            ranked = [p['name'] for p in rank_predictions(predictions, 'potential', 5)]
            name = node.name_of(chunk)
            if name in node.data:
                proto, made = self.proto_of(name), self.difference(name)
            else:
                among = [p for p in predictions if p['name'] in self.is_proto]
                proto = gates.choose(among, scores, stats, state, self.gate_key, self.threshold) if among else None
                made = delta.make(node.data[proto], [sorted(event) for event in chunk], 'blocks') if proto else None
            self._seen[key] = {'ranked': ranked, 'stored': name if name in node.data else None,
                               'proto': proto, 'difference': made}
        return self._seen[key]

    def shown(self, chunk: list, scheme: str, mode: str) -> list[str]:
        """The event a held-out chunk becomes. Empty when the lower node has nothing to say about it."""
        seen = self.seen(chunk)
        if mode == 'top5':
            return sorted({symbol for name in seen['ranked'] for symbol in self.event(name, scheme)})
        if mode == 'recognized' and scheme != 'member':
            if seen['stored']:
                return self.event(seen['stored'], scheme)
            if seen['proto']:
                return self.described(seen['proto'], seen['difference'], scheme, None)
        return self.event(seen['ranked'][0], scheme) if seen['ranked'] else []


def read_answer(lower: Lower, scores, scheme: str, read: str):
    """(proto, chunk events) the upper node's ensemble names as the next chunk, or None."""
    entries = scores.future_potentials if scores else []
    if not entries:
        return None
    decoded = [(entry['probability'], *lower.read_back(entry['next_event'], scheme)) for entry in entries]
    if read == 'event':
        return decoded[0][1], decoded[0][2]
    totals: dict = {}
    for probability, proto, _content in decoded:
        totals[proto] = totals.get(proto, 0.0) + probability
    best = max(totals, key=lambda proto: (totals[proto], proto))
    return next((proto, content) for _probability, proto, content in decoded if proto == best)


def closeness(one: list, other: list) -> float:
    """Twice the longest common subsequence of two chunks' items over their lengths together: 1 for equal chunks."""
    a, b = delta.items(one), delta.items(other)
    return 1.0 - delta.distance(a, b) / (len(a) + len(b)) if a or b else 1.0


def run(key: str, data, tutorials=None, chunk: int = 8, gate: str = 'similarity:0.75', learn_cap: int = 1500,
        queries: int = 200, log=None) -> dict:
    """The experiment on one real data set of real.py."""
    source = real.load(key, data, tutorials, learn_cap, 0)
    return {'experiment': 'hierarchy', 'source': key, 'learn_cap': learn_cap,
            **run_source(source, chunk, gate, queries, log)}


def run_source(source, chunk: int = 8, gate: str = 'similarity:0.75', queries: int = 200, log=None) -> dict:
    """The experiment on what `source.learn` and `source.held_out` hold."""
    gate_key, threshold = gate.split(':')
    threshold = float(threshold)

    cut = [chunks_of(sequence, chunk) for sequence in source.learn]
    learned = feedback.learn_stream(f'variation:{gate}', None, [(None, part) for parts in cut for part in parts])
    lower = Lower(learned, gate_key, threshold)
    node = lower.node
    names = [[node.name_of(part) for part in parts] for parts in cut]
    if log:
        log(f"lower node: {len(node.data)} chunks, {len(lower.protos)} protos")

    upper = {scheme: Node() for scheme in SCHEMES}
    for sequence_names in names:
        for at in range(0, len(sequence_names), GROUP):
            group = sequence_names[at:at + GROUP]
            for scheme in SCHEMES:
                upper[scheme].learn([lower.event(name, scheme) for name in group])

    # One query from each held-out sequence of two chunks or more: its first chunks, and the chunk that followed.
    rng = Rng(SEED)
    asked = []
    held = [parts[:GROUP] for parts in (chunks_of(sequence, chunk) for sequence in source.held_out) if len(parts) >= 2]
    for parts in real.evenly(held, queries):
        at = 1 + rng.below(len(parts) - 1)
        asked.append((parts[:at], [sorted(event) for event in parts[at]]))
    if log:
        log(f"{len(asked)} queries")

    variations = [name for name in node.data if name in lower.owner]
    described = {
        'chunk_instances': sum(len(parts) for parts in cut), 'chunks': len(node.data), 'protos': len(lower.protos),
        'variations': len(variations),
        'instances_that_are_variations': sum(node.freq[name] for name in variations),
        'splices_per_variation': sum(len(lower.difference(name)) for name in variations) / max(len(variations), 1),
        'items_per_variation': sum(removed + len(inserted) for name in variations
                                   for _position, removed, inserted in lower.difference(name))
        / max(len(variations), 1),
        'changes_per_variation': sum(len(lower.event(name, 'family+changes')) - 1 for name in variations)
        / max(len(variations), 1),
        'rebuilt_from_the_event': {scheme: sum(lower.rebuilt(name, scheme) for name in variations)
                                   for scheme in REBUILDING},
        'chunks_an_event_stands_for': {
            scheme: len(node.data) / len({tuple(sorted(lower.event(name, scheme))) for name in node.data})
            for scheme in SCHEMES},
        'upper': {scheme: {'patterns': len(upper[scheme].data),
                           'symbols': sum(len(flat) for flat in upper[scheme].flat.values()),
                           'distinct_symbols': len(upper[scheme].sym_freq)} for scheme in SCHEMES},
    }

    target_seen = [lower.seen(target) for _context, target in asked]
    described['queries'] = len(asked)
    described['targets_stored'] = sum(1 for seen in target_seen if seen['stored'])
    described['targets_with_a_proto'] = sum(1 for seen in target_seen if seen['proto'])
    new_context = [any(not lower.seen(part)['stored'] for part in context) for context, _target in asked]
    described['queries_with_a_new_context_chunk'] = sum(new_context)
    described['new_context_each'] = ''.join('1' if new else '0' for new in new_context)

    cells = []
    for scheme in SCHEMES:
        for mode in MODES:
            if mode == 'recognized' and scheme == 'member':
                continue
            # `new_context` counts, for the `event` read, the queries with a context chunk the lower node does not hold.
            tally = {read: {'answered': 0, 'exact': 0, 'first_event': 0, 'closeness': 0.0, 'family': 0}
                     for read in (*READS, 'new_context')}
            # One entry for each query, for the `event` read, so that two cells can be compared query by query:
            # whether the answer was the chunk, and its closeness in ten-thousandths. No answer counts as 0.
            exact_each, closeness_each = [], []
            candidates = 0
            for (context, target), seen, new in zip(asked, target_seen, new_context, strict=True):
                stm = [event for event in (lower.shown(part, scheme, mode) for part in context) if event]
                predictions, scores, _stats, _state = upper[scheme].predict(stm, recall=RECALL) if stm else ([], None, None, None)
                candidates += len(predictions)
                for read in READS:
                    answer = read_answer(lower, scores, scheme, read)
                    exact, first, close = False, False, 0.0
                    if answer is not None:
                        proto, content = answer
                        exact, first, close = content == target, content[0] == target[0], closeness(content, target)
                        for count in [tally[read]] + ([tally['new_context']] if new and read == 'event' else []):
                            count['answered'] += 1
                            count['exact'] += exact
                            count['first_event'] += first
                            count['closeness'] += close
                            count['family'] += seen['proto'] is not None and proto == seen['proto']
                    if read == 'event':
                        exact_each.append('1' if exact else '0')
                        closeness_each.append(str(round(10000 * close)))
            cells.append({'scheme': scheme, 'mode': mode, 'candidates_each': candidates / max(len(asked), 1), **tally,
                          'exact_each': ''.join(exact_each), 'closeness_each': ' '.join(closeness_each)})
            if log:
                log(f"{scheme} {mode}: exact {tally['event']['exact']}, family read {tally['family']['exact']}")
    return {'chunk': chunk, 'group': GROUP, 'gate': gate, 'recall_threshold': RECALL, **described, 'cells': cells}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--chunk', type=int, default=8)
    parser.add_argument('--gate', default='similarity:0.75')
    parser.add_argument('--learn', type=int, default=1500)
    parser.add_argument('--queries', type=int, default=200)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.chunk, arguments.gate,
                 arguments.learn, arguments.queries, log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
