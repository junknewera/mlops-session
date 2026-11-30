import argparse
import json
from pathlib import Path

import pandas as pd

from scoring.api import choose
from scoring.runtime import TARGET, digest, matrix, model_precision, open_model, request_probabilities
from scoring.validate import quality


def evaluate(source, percent_b):
    if not 0 < percent_b < 100:
        raise ValueError('both variants need traffic')
    data = pd.read_csv(source)
    variants = pd.Series([choose(f'uci-{i}', percent_b) for i in range(len(data))], index=data.index)
    precision = model_precision()
    groups = {}
    for variant in ('a', 'b'):
        group = data.loc[variants == variant]
        y = group[TARGET]
        if set(y.unique()) != {0, 1}:
            raise ValueError(f'variant {variant} needs both classes')
        session, version = open_model(Path(f'models/scoring-{variant}'), int8=precision == 'int8')
        scores = request_probabilities(session, matrix(group))
        groups[variant] = {'model_version': version, 'rows': len(group), 'defaults': int(y.sum()),
                           'default_rate': float(y.mean()), **quality(y, scores)}
    if groups['a']['model_version'] == groups['b']['model_version']:
        raise ValueError('A and B must be distinct versions')
    return {'data_sha256': digest(source), 'rows': len(data), 'percent_b': percent_b,
            'model_precision': precision, 'groups': groups}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=Path('data/processed/test.csv'))
    parser.add_argument('--percent-b', type=int, default=25)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evaluate(args.data, args.percent_b), indent=2) + '\n')
