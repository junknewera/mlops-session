import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from scoring.runtime import TARGET, digest, matrix, open_model, probabilities
from scoring.train import load_torch


def quality(y, p):
    return {'roc_auc': roc_auc_score(y, p), 'pr_auc_ap': average_precision_score(y, p),
            'brier': brier_score_loss(y, p)}


def validate(directory, source, incumbent=None):
    torch.set_num_threads(1)
    data = pd.read_csv(source)
    x, y = matrix(data), data[TARGET]
    meta = json.loads((directory / 'metadata.json').read_text())
    if meta['source_sha256'] == digest(source):
        raise ValueError('training and evaluation sets are identical')
    with torch.inference_mode():
        reference = load_torch(directory)(torch.from_numpy(x)).sigmoid().numpy()
    fp = probabilities(open_model(directory, int8=False)[0], x)
    quant = probabilities(open_model(directory)[0], x)
    np.testing.assert_allclose(fp, reference, rtol=1e-5, atol=1e-6)
    metrics = {'pytorch': quality(y, reference), 'onnx_fp32': quality(y, fp),
               'onnx_int8': quality(y, quant), 'rows': len(data),
               'fp32_max_error': float(np.abs(fp - reference).max()),
               'int8_p99_error': float(np.quantile(np.abs(quant - fp), .99)),
               'files_bytes': {p.name: p.stat().st_size for p in sorted(directory.glob('*.onnx'))}}
    if metrics['onnx_fp32']['roc_auc'] - metrics['onnx_int8']['roc_auc'] > .01 or metrics['int8_p99_error'] > .05:
        raise ValueError(f'INT8 regression: {metrics}')
    if metrics['onnx_int8']['roc_auc'] < .70:
        raise ValueError('minimum ROC-AUC not reached')
    if incumbent:
        baseline = quality(y, probabilities(open_model(incumbent)[0], x))
        metrics['incumbent'] = baseline
        if (baseline['roc_auc'] - metrics['onnx_int8']['roc_auc'] > .01
                or metrics['onnx_int8']['brier'] - baseline['brier'] > .01):
            raise ValueError('candidate regressed against incumbent')
    return metrics


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--model', type=Path, default=Path('models/scoring-a'))
    p.add_argument('--test', type=Path, default=Path('data/processed/test.csv'))
    p.add_argument('--incumbent', type=Path)
    p.add_argument('--out', type=Path)
    a = p.parse_args()
    report = json.dumps(validate(a.model, a.test, a.incumbent), indent=2) + '\n'
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(report)
    print(report, end='')
