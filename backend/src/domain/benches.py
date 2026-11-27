"""Fold readings taken on another bench back onto each part's origin-bench scale.

Pair records are co-measured standard parts.  For every bench pair we keep the
per-field median of ``high - low`` readings and expose both directions.  A part
is then routed across that undirected graph (relay allowed, revisiting a bench
is not).  If no route exists, or any two routes disagree by more than the field
tolerance, the part is handed to a person instead of being converted.

Every conversion carries a *basis* fingerprint of the pair records that could
affect the part (the union of the components holding the measuring and origin
benches).  Comparing an old result's basis with the current ledger tells the
review step which lots must be re-judged after a late pair record arrives.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field

import numpy as np

from .settings import BENCH_TOLERANCES, FIELDS, MAX_ROUTE_PATHS, MIN_PAIR_STANDARDS

_TOKEN = re.compile(r'(\d+)')


def bench_key(name):
    """Natural ordering key so ``B-2`` sorts before ``B-10``."""
    return tuple((0, int(part)) if part.isdigit() else (1, part.lower())
                 for part in _TOKEN.split(str(name)) if part)


def _canonical(a, b):
    return (a, b) if bench_key(a) <= bench_key(b) else (b, a)


def ledger_digest(pair_rows):
    """Stable fingerprint of the raw pair ledger, independent of import order."""
    payload = json.dumps(sorted(pair_rows, key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False)),
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Resolution:
    kind: str                      # same | converted | raw | manual
    path: tuple = ()
    offsets: dict = field(default_factory=dict)
    reason: str | None = None
    routes: int = 0
    basis: str = ''

    @property
    def ok(self):
        return self.kind in ('same', 'converted', 'raw')

    @property
    def needs_conversion(self):
        return self.kind == 'converted'

    @property
    def route_text(self):
        return '→'.join(self.path) if self.path else ''

    @property
    def status(self):
        return {'same': '同台', 'converted': '折回原台', 'raw': '未标注台架', 'manual': '待人工'}[self.kind]


class BenchLedger:
    def __init__(self, pair_rows=(), tolerances=None, max_routes=MAX_ROUTE_PATHS):
        self.tolerances = dict(tolerances or BENCH_TOLERANCES)
        self.max_routes = max_routes
        self.edges = {}
        self.standards = {}
        self._adjacency = {}
        self._routes = {}
        self._components = {}
        self._merge(pair_rows)

    # -- ledger construction -------------------------------------------------
    def _merge(self, pair_rows):
        grouped = {}
        for row in pair_rows:
            low, high = _canonical(row['bench_a'], row['bench_b'])
            reversed_pair = (row['bench_a'], row['bench_b']) != (low, high)
            differences = []
            for name in FIELDS:
                a, b = float(row[f'{name}_a']), float(row[f'{name}_b'])
                differences.append(a - b if reversed_pair else b - a)
            grouped.setdefault((low, high), []).append(differences)
        for pair, samples in grouped.items():
            if len(samples) < MIN_PAIR_STANDARDS:
                continue
            self.edges[pair] = {name: float(np.median([sample[index] for sample in samples]))
                                for index, name in enumerate(FIELDS)}
            self.standards[pair] = len(samples)
            self._adjacency.setdefault(pair[0], []).append(pair[1])
            self._adjacency.setdefault(pair[1], []).append(pair[0])
        for node, neighbours in self._adjacency.items():
            self._adjacency[node] = sorted(set(neighbours), key=bench_key)

    def pairs(self):
        ordered = sorted(self.edges, key=lambda pair: (bench_key(pair[0]), bench_key(pair[1])))
        return [{'bench_a': pair[0], 'bench_b': pair[1], 'standards': self.standards[pair], **self.edges[pair]}
                for pair in ordered]

    def digest(self):
        return hashlib.sha256(json.dumps(self.pairs(), ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    # -- routing graph -------------------------------------------------------
    def component(self, bench):
        if bench in self._components:
            return self._components[bench]
        seen, stack = set(), [bench]
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            stack.extend(self._adjacency.get(node, ()))
        self._components[bench] = seen
        return seen

    def _edge(self, source, target):
        if (source, target) in self.edges:
            return self.edges[(source, target)]
        pair = (target, source)
        if pair in self.edges:
            return {name: -value for name, value in self.edges[pair].items()}
        return None

    def _paths(self, start, end):
        key = (start, end)
        if key in self._routes:
            return self._routes[key]
        paths = []
        if start == end:
            paths.append((start,))
        else:
            stack, visited, overflow = [start], {start}, False

            def walk(node):
                nonlocal overflow
                if len(paths) > self.max_routes:
                    overflow = True
                    return
                if node == end:
                    paths.append(tuple(stack))
                    return
                for neighbour in self._adjacency.get(node, ()):  # already bench-ordered
                    if neighbour in visited:
                        continue
                    visited.add(neighbour)
                    stack.append(neighbour)
                    walk(neighbour)
                    stack.pop()
                    visited.discard(neighbour)

            walk(start)
            if overflow:
                paths = None
        self._routes[key] = paths
        return paths

    def basis(self, measure, origin):
        """Fingerprint the pair records that could affect this conversion."""
        if not measure or not origin:
            return ''
        if measure == origin:
            return ''
        benches = self.component(measure) | self.component(origin)
        relevant = [{'bench_a': pair[0], 'bench_b': pair[1], **self.edges[pair]}
                    for pair in sorted(self.edges, key=lambda pair: (bench_key(pair[0]), bench_key(pair[1])))
                    if pair[0] in benches or pair[1] in benches]
        return hashlib.sha256(json.dumps(relevant, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    # -- conversion ----------------------------------------------------------
    def resolve(self, measure, origin):
        if not measure and not origin:
            return Resolution('raw', reason='未标注台架，按原始读数')
        if not measure or not origin:
            return Resolution('manual', reason='缺少台架标注')
        if measure == origin:
            return Resolution('same', path=(origin,), offsets={name: 0.0 for name in FIELDS}, routes=1)
        basis = self.basis(measure, origin)
        paths = self._paths(measure, origin)
        if paths is None:
            return Resolution('manual', reason='换算路线过多，无法核对容差', basis=basis)
        if not paths:
            return Resolution('manual', reason='无路折回原台刻度', basis=basis)

        offsets = []
        for path in paths:
            total = {name: 0.0 for name in FIELDS}
            for source, target in zip(path, path[1:]):
                step = self._edge(source, target)
                if step is None:
                    break
                for name in FIELDS:
                    total[name] += step[name]
            else:
                offsets.append((path, total))

        exceeded = next((f'换算差超出容差:{name}' for name, tolerance in self.tolerances.items()
                         if max(item[1][name] for item in offsets) - min(item[1][name] for item in offsets) > tolerance),
                        None)
        if exceeded is not None:
            return Resolution('manual', reason=exceeded, routes=len(offsets), basis=basis)

        # Shortest route; equal length is decided by the bench-number order.
        chosen_path, chosen = min(offsets, key=lambda item: (len(item[0]), tuple(bench_key(bench) for bench in item[0])))
        return Resolution('converted', path=chosen_path, offsets=chosen, routes=len(offsets), basis=basis)


def convert_row(row, ledger):
    """Return ``(measurements, resolution)`` folded onto the origin bench."""
    resolved = ledger.resolve(row.get('measure_bench'), row.get('origin_bench'))
    values = {name: row[name] for name in FIELDS}
    if resolved.needs_conversion:
        for name in FIELDS:
            values[name] = float(row[name]) + resolved.offsets.get(name, 0.0)
    return values, resolved
