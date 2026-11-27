"""Convert CSV values into finite measurements and enforce whole-lot splits."""

import math
import re

from .settings import BENCH_COLUMNS, COLUMNS, FIELDS, PAIR_COLUMNS, PARTITIONS


def label(raw, field):
    if not isinstance(raw, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,39}', raw):
        raise ValueError(f'{field} 应为 1–40 位字母、数字或编号符号')
    return raw


def bounded(raw, bounds, field, part_id):
    try:
        if isinstance(raw, bool):
            raise ValueError
        point = float(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(f'{part_id} 的 {field} 必须填写数字') from error
    if not math.isfinite(point) or not bounds[0] <= point <= bounds[1]:
        raise ValueError(f'{part_id} 的 {field} 超出仪器量程')
    return point if point else 0.0


def optional_bench(row, column, part_id):
    raw = row.get(column)
    if raw is None or isinstance(raw, str) and not raw.strip():
        return None
    return label(raw.strip(), f'{part_id} 的 {column}')


def normalize_rows(rows):
    records, ids, splits = [], set(), {}
    bench_columns = set(BENCH_COLUMNS)
    for i, row in enumerate(rows, 1):
        if set(row) - bench_columns != set(COLUMNS):
            raise ValueError(f'第 {i} 行与测力台账列不一致')
        part_id = label(row['part_id'], 'part_id')
        lot = label(row['bench_lot'], 'bench_lot')
        series = label(row['clip_variant'], 'clip_variant')
        split = row['partition']
        if split not in PARTITIONS or splits.setdefault(lot, split) != split:
            raise ValueError(f'{lot} 的分区无效或同批跨分区')
        if part_id in ids:
            raise ValueError(f'重复扣件编号 {part_id}')
        ids.add(part_id)
        measurements = {field: bounded(row[field], bounds, field, part_id) for field, bounds in FIELDS.items()}
        records.append({'part_id': part_id, 'bench_lot': lot, 'partition': split,
                        'clip_variant': series, **measurements,
                        'measure_bench': optional_bench(row, 'measure_bench', part_id),
                        'origin_bench': optional_bench(row, 'origin_bench', part_id)})
    if not records:
        raise ValueError('扣件台账没有记录')
    return records


def normalize_pairs(rows):
    pairs, standard_ids = [], set()
    for i, row in enumerate(rows, 1):
        if set(row) != set(PAIR_COLUMNS):
            raise ValueError(f'第 {i} 行与标准件配对列不一致')
        standard_id = label(row['standard_id'], 'standard_id')
        if standard_id in standard_ids:
            raise ValueError(f'重复标准件编号 {standard_id}')
        standard_ids.add(standard_id)
        bench_a = label(row['bench_a'], 'bench_a')
        bench_b = label(row['bench_b'], 'bench_b')
        if bench_a == bench_b:
            raise ValueError(f'{standard_id} 的配对台架不能相同')
        measurements = {}
        for field, bounds in FIELDS.items():
            for suffix in ('a', 'b'):
                measurements[f'{field}_{suffix}'] = bounded(
                    row[f'{field}_{suffix}'], bounds, f'{field}_{suffix}', standard_id)
        pairs.append({'standard_id': standard_id, 'bench_a': bench_a, 'bench_b': bench_b, **measurements})
    return pairs
