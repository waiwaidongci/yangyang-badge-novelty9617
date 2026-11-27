import hashlib
import json

from sqlalchemy import select

from src.domain.project import normalize_pairs, normalize_rows
from src.domain.settings import DATASET_HEADERS, PAIR_COLUMNS
from src.models.dataset import Dataset
from src.services.audit import record
from src.utils.csv_files import read_rows


def overview(dataset):
    return {'id': dataset.id, 'name': dataset.name, 'checksum': dataset.checksum,
            'count': len(dataset.rows), 'pair_count': len(dataset.pair_rows or [])}


def list_datasets(session):
    return [overview(dataset) for dataset in session.scalars(select(Dataset).order_by(Dataset.id.desc()))]


def get_dataset(session, dataset_id):
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise LookupError('找不到来源台账')
    return dataset


def _checksum(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()


def add_dataset(session, name, rows, owner, pair_rows=()):
    normalized = normalize_rows(rows)
    normalized_pairs = normalize_pairs(list(pair_rows))
    dataset = Dataset(name=name, rows=normalized, checksum=_checksum(normalized),
                      pair_rows=normalized_pairs, pair_checksum=_checksum(normalized_pairs) if normalized_pairs else '',
                      created_by=owner)
    session.add(dataset)
    session.flush()
    return dataset


def import_dataset(session, payload, owner):
    pair_rows = read_rows(payload.pair_csv, PAIR_COLUMNS) if payload.pair_csv.strip() else []
    dataset = add_dataset(session, payload.name, read_rows(payload.csv, DATASET_HEADERS), owner, pair_rows)
    record(session, 'dataset.imported', dataset.id, owner)
    session.commit()
    return overview(dataset)
