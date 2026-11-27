"""Assemble reference, calibration, and pending steps for a worker run."""

from .benches import BenchLedger, convert_row, ledger_digest
from .calibration import calibrate
from .novelty import fit_models
from .fixtures import demo_pair_rows, demo_rows
from .records import normalize_pairs, normalize_rows
from .reports import build_report, queue
from .settings import SPEC, parse_options

__all__ = ['SPEC', 'analyze', 'ledger_digest', 'demo_rows', 'demo_pair_rows', 'normalize_rows', 'normalize_pairs']


def analyze(rows, settings, pair_rows=None):
    nu, quantile = parse_options(settings)
    validated = normalize_rows(rows)
    ledger = BenchLedger(normalize_pairs(pair_rows or []))
    conversions, folded = {}, []
    for row in validated:
        measurements, resolved = convert_row(row, ledger)
        conversions[row['part_id']] = resolved
        folded.append(dict(row, **measurements))
    models = fit_models([row for row in folded if row['partition'] == 'reference'], nu)
    thresholds, diagnostic = calibrate([row for row in folded if row['partition'] == 'calibration'], models, quantile)
    items = queue([row for row in folded if row['partition'] == 'pending'], models, thresholds, conversions)
    return build_report(items, diagnostic, models, thresholds, quantile, ledger)
