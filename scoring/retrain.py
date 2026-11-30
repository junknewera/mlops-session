import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

import pandas as pd
from prometheus_client import CollectorRegistry, Gauge, push_to_gateway

from scoring.drift import monitor
from scoring.runtime import FEATURES, digest


def paths():
    return Path(os.getenv('MODELOPS_ROOT', 'reports/local/modelops'))


def window_seen_at(root, current_hash):
    state = root / 'last-window.json'
    previous = json.loads(state.read_text()) if state.exists() else {}
    if previous.get('current_sha256') == current_hash:
        return previous['observed_at']
    observed_at = time()
    with TemporaryDirectory(dir=root) as tmp:
        temp = Path(tmp) / state.name
        temp.write_text(json.dumps({'current_sha256': current_hash, 'observed_at': observed_at}) + '\n')
        temp.replace(state)
    return observed_at


def publish_metrics(summary, observed_at):
    gateway = os.getenv('PUSHGATEWAY_URL')
    if not gateway:
        return
    registry = CollectorRegistry()
    values = {'data_drift_share': summary['drift_share'], 'model_decay': summary['model_decay'],
              'concept_drift_signal': summary['concept_drift_signal'], 'drift_timestamp_seconds': time(),
              'drift_window_timestamp_seconds': observed_at}
    for key, value in values.items():
        if value is not None:
            Gauge(f'scoring_{key}', key, registry=registry).set(value)
    push_to_gateway(gateway, job='scoring-drift', registry=registry,
                    grouping_key={'environment': os.getenv('SCORING_ENV', 'staging')})


def inspect(force=False):
    root = paths()
    manifest = root / 'incoming.json'
    if not manifest.exists():
        return None
    version = json.loads(manifest.read_text())['snapshot']
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}', version):
        raise ValueError('invalid snapshot id')
    folder = root / 'snapshots' / version
    hashes = {name: digest(folder / f'{name}.csv') for name in ('train', 'eval', 'current')}
    observed_at = window_seen_at(root, hashes['current'])
    incumbent = Path(os.getenv('INCUMBENT_DIR', 'models/scoring-a'))
    state = root / 'last-approved.json'
    prior = json.loads(state.read_text()) if state.exists() else {}
    report = monitor(pd.read_csv(folder / 'eval.csv'), pd.read_csv(folder / 'current.csv'),
                     incumbent, root / 'drift' / version)
    publish_metrics(report, observed_at)
    alerts = any(report[k] for k in ('data_drift', 'concept_drift_signal', 'model_decay'))
    data_changed = prior.get('hashes', {}).get('train') != hashes['train']
    new_alert = alerts and prior.get('hashes', {}).get('current') != hashes['current']
    if not (force or data_changed or new_alert):
        return None
    return {'snapshot': version, 'hashes': hashes, 'incumbent': str(incumbent), 'drift': alerts}


def candidate(request):
    from scoring.train import train
    from scoring.validate import validate

    root = paths()
    folder = root / 'snapshots' / request['snapshot']
    for name, checksum in request['hashes'].items():
        if digest(folder / f'{name}.csv') != checksum:
            raise ValueError('snapshot changed during run')
    source, holdout = folder / 'train.csv', folder / 'eval.csv'
    train_x = pd.read_csv(source).loc[:, list(FEATURES)].drop_duplicates()
    test_x = pd.read_csv(holdout).loc[:, list(FEATURES)]
    if len(train_x.merge(test_x, on=list(FEATURES))) / len(test_x) > .01:
        raise ValueError('more than 1% of evaluation rows have an exact duplicate in train')
    releases = root / 'approved'
    releases.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=releases) as tmp:
        model = Path(tmp) / 'model'
        train(source, model, 73, 16)
        metrics = validate(model, holdout, Path(request['incumbent']))
        version = json.loads((model / 'metadata.json').read_text())['version']
        destination = releases / version
        (model / 'validation.json').write_text(json.dumps({'inputs': request, 'metrics': metrics}, indent=2))
        if not destination.exists():
            model.rename(destination)
    state = root / 'last-approved.json'
    temp = state.with_suffix('.tmp')
    temp.write_text(json.dumps({**request, 'version': version}, indent=2))
    temp.replace(state)
    return version
