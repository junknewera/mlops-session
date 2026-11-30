import argparse
import json
from pathlib import Path

import pandas as pd
from evidently import DataDefinition, Dataset, Report
from evidently.presets import DataDriftPreset

from scoring.runtime import FEATURES, TARGET, matrix, model_precision, open_model, request_probabilities
from scoring.validate import quality


def window(frame, session):
    x = matrix(frame)
    scores = request_probabilities(session, x)
    tab = frame.loc[:, list(FEATURES)].copy()
    tab['score'] = scores
    return tab, scores


def labeled(frame, scores):
    if TARGET not in frame:
        return None
    mask = frame[TARGET].notna().to_numpy()
    y = frame.loc[mask, TARGET]
    if not set(y.unique()) <= {0, 1}:
        raise ValueError('expected binary labels')
    if len(y) < 200 or len(set(y)) != 2:
        return None
    stats = quality(y, scores[mask])
    groups = pd.DataFrame({'target': y.to_numpy(), 'score': scores[mask]})
    groups['bucket'] = pd.cut(groups.score, [0, .15, .30, .50, 1], include_lowest=True)
    return {'rows': len(y), 'label_coverage': float(mask.mean()), 'quality': stats,
            'buckets': [(int(len(g)), float(g.target.mean())) if len(g) else (0, 0)
                        for _, g in groups.groupby('bucket', observed=False)]}


def monitor(reference, current, model, out):
    if min(len(reference), len(current)) < 200:
        raise ValueError('need at least 200 rows per window')
    precision = model_precision()
    session, version = open_model(model, int8=precision == 'int8')
    ref, rp = window(reference, session)
    cur, cp = window(current, session)
    categorical = ['SEX', 'EDUCATION', 'MARRIAGE', *(f'PAY_{i}' for i in range(1, 7))]
    definition = DataDefinition(numerical_columns=[c for c in ref if c not in categorical],
                                categorical_columns=categorical)
    snapshot = Report([DataDriftPreset(drift_share=.25)]).run(
        Dataset.from_pandas(cur, data_definition=definition),
        Dataset.from_pandas(ref, data_definition=definition))
    payload = snapshot.dict()
    entry = next(m for m in payload['metrics'] if 'share' in m.get('value', {}))
    share = entry['value']['share']
    a, b = labeled(reference, rp), labeled(current, cp)
    d = {'model_version': version, 'model_precision': precision, 'current_rows': len(cur), 'drift_share': share,
         'data_drift': share >= .25, 'baseline': a, 'current': b,
         'model_decay': None, 'concept_drift_signal': None}
    if a and b and min(a['label_coverage'], b['label_coverage']) >= .8:
        d['roc_auc_drop'] = a['quality']['roc_auc'] - b['quality']['roc_auc']
        d['model_decay'] = bool(d['roc_auc_drop'] > .03 or b['quality']['brier'] - a['quality']['brier'] > .02)
        # Скрининг условной частоты дефолта. Сигнал требует проверки по сегментам.
        shifts = [abs(p - q) for (n, p), (m, q) in zip(a['buckets'], b['buckets']) if min(n, m) >= 100]
        d['concept_drift_signal'] = max(shifts) > .10 if shifts else None
    out.mkdir(parents=True, exist_ok=True)
    snapshot.save_html(str(out / 'drift.html'))
    tmp = out / 'summary.tmp'
    tmp.write_text(json.dumps(d, indent=2) + '\n')
    tmp.replace(out / 'summary.json')
    return d


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--reference', type=Path, required=True)
    p.add_argument('--current', type=Path, required=True)
    p.add_argument('--model', type=Path, default=Path('models/scoring-a'))
    p.add_argument('--out', type=Path, default=Path('reports/local/drift'))
    args = p.parse_args()
    print(json.dumps(monitor(pd.read_csv(args.reference), pd.read_csv(args.current),
                             args.model, args.out), indent=2))
