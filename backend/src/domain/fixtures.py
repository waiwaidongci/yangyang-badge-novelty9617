"""Simulate two approved slide-lock variants and incoming parts with shifted mechanics."""

from random import Random

from .settings import FIELDS

# 台架刻度示例：B-01 为原台，B-02 整体平移，B-03 与 B-02 有可接力的重叠标准件。
BENCH_OFFSETS = {
    'B-01': {'stroke_mm': 0.0, 'slide_force_n': 0.0, 'settle_ms': 0.0, 'guide_gap_mm': 0.0},
    'B-02': {'stroke_mm': 0.06, 'slide_force_n': -0.25, 'settle_ms': 1.5, 'guide_gap_mm': 0.0},
    'B-03': {'stroke_mm': 0.12, 'slide_force_n': -0.50, 'settle_ms': 3.0, 'guide_gap_mm': 0.0},
    'B-04': {'stroke_mm': 0.30, 'slide_force_n': 0.10, 'settle_ms': -2.0, 'guide_gap_mm': 0.02},
}
# B-04 没有配对记录，用于演示无路折回时转人工。
BENCH_ORDER = ('B-01', 'B-02', 'B-03', 'B-04')
BENCH_PAIRS = (('B-01', 'B-02'), ('B-02', 'B-03'), ('B-01', 'B-03'))


def _shifted(row, measure, origin):
    """Render a part's readings as seen on ``measure`` when it belongs on ``origin``."""
    if measure == origin:
        return row
    for field in ('stroke_mm', 'slide_force_n', 'settle_ms', 'guide_gap_mm'):
        row[field] = round(row[field] + BENCH_OFFSETS[measure][field] - BENCH_OFFSETS[origin][field], 3)
    return row


def demo_rows():
    rng = Random(261198)
    rows = []
    for split, lots, count in [('reference', 8, 12), ('calibration', 4, 12), ('pending', 2, 14)]:
        for i in range(lots):
            lot = f'{split[:3].upper()}-{i + 1:02d}'
            for j in range(count):
                variant = 'SLIM' if j % 2 == 0 else 'WIDE'
                wide = int(variant == 'WIDE')
                jig = rng.uniform(-1, 1)
                row = {'part_id': f'{lot}-{j + 1:02d}', 'bench_lot': lot,
                       'partition': split, 'clip_variant': variant,
                       'stroke_mm': round(3.2 + 2.2 * wide + .22 * jig + rng.gauss(0, .08), 3),
                       'slide_force_n': round(6 + 5 * wide + .8 * jig + rng.gauss(0, .3), 3),
                       'settle_ms': round(35 + 20 * wide - 4 * jig + rng.gauss(0, 2), 3),
                       'guide_gap_mm': round(.18 + .23 * wide + .05 * jig + rng.gauss(0, .015), 3)}
                if split == 'pending' and j == 3:
                    row['settle_ms'] += 40
                    row['slide_force_n'] -= 3
                if split == 'pending' and j == 9:
                    row['clip_variant'] = 'MINI'
                measure = 'B-01'
                if split == 'pending' and j == 5:
                    measure = 'B-03'          # 经 B-02 接力折回 B-01
                if split == 'pending' and j == 7:
                    measure = 'B-04'          # 无配对路线，转人工
                row['measure_bench'] = measure
                row['origin_bench'] = 'B-01'
                if measure != 'B-01':
                    _shifted(row, measure, 'B-01')
                rows.append(row)
    return rows


def demo_pair_rows():
    """Co-measured standards tying the benches together; B-04 is intentionally unpaired."""
    rng = Random(261199)
    rows = []
    for a, b in BENCH_PAIRS:
        for k in range(1, 3):
            truth = {field: round(base + rng.gauss(0, 0.01) * spread, 3) for field, base, spread in [
                ('stroke_mm', 5.4, 1.0), ('slide_force_n', 8.5, 20.0), ('settle_ms', 55.0, 1.0), ('guide_gap_mm', .30, 1.0)]}
            rows.append({'standard_id': f'STD-{a}-{b}-{k:02d}', 'bench_a': a, 'bench_b': b,
                         **{f'{field}_a': truth[field] for field in FIELDS},
                         **{f'{field}_b': round(truth[field] + BENCH_OFFSETS[b][field] - BENCH_OFFSETS[a][field], 3)
                            for field in FIELDS}})
    return rows
