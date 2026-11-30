"""Локальный пример входного пакета Airflow на открытых данных UCI."""
import json
import shutil
from pathlib import Path

import pandas as pd

root = Path('reports/local/modelops')
snapshot = root / 'snapshots/uci-demo'
snapshot.mkdir(parents=True, exist_ok=True)
shutil.copyfile('data/processed/train.csv', snapshot / 'train.csv')
test = pd.read_csv('data/processed/test.csv')
ref = test.sample(frac=.5, random_state=3)
ref.to_csv(snapshot / 'eval.csv', index=False)
test.drop(ref.index).to_csv(snapshot / 'current.csv', index=False)
shutil.copytree('models/scoring-a', root / 'incumbent', dirs_exist_ok=True)
tmp = root / 'incoming.tmp'
tmp.write_text(json.dumps({'snapshot': 'uci-demo'}) + '\n')
tmp.replace(root / 'incoming.json')
