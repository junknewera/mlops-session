import json
import os
from hashlib import sha256

import numpy as np
import onnxruntime as ort

FEATURES = ('LIMIT_BAL', 'SEX', 'EDUCATION', 'MARRIAGE', 'AGE',
            *(f'PAY_{i}' for i in range(1, 7)),
            *(f'BILL_AMT{i}' for i in range(1, 7)),
            *(f'PAY_AMT{i}' for i in range(1, 7)))
TARGET = 'default'
THRESHOLD = 0.5


def model_precision():
    precision = os.getenv('MODEL_PRECISION', 'fp32')
    if precision not in {'fp32', 'int8'}:
        raise ValueError('MODEL_PRECISION must be fp32 or int8')
    return precision


def matrix(frame):
    x = frame.loc[:, list(FEATURES)].to_numpy(dtype=np.float32, copy=True)
    if not np.isfinite(x).all():
        raise ValueError('non-finite features')
    return x


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def open_model(directory, *, int8=True, provider='CPUExecutionProvider', threads=1):
    if provider not in ort.get_available_providers():
        raise RuntimeError(f'provider unavailable: {provider}')
    name = 'model-int8.onnx' if int8 else 'model.onnx'
    meta = json.loads((directory / 'metadata.json').read_text())
    path = directory / name
    if meta['features'] != list(FEATURES) or meta['files'][name] != digest(path):
        raise ValueError(f'model manifest mismatch: {path}')
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path), sess_options=opts, providers=[provider])
    if session.get_providers()[0] != provider:
        raise RuntimeError(f'could not initialize {provider}')
    return session, meta['version']


def probabilities(session, x):
    y = session.run(['probability'], {'features': x})[0].reshape(-1)
    if not np.isfinite(y).all() or (y < 0).any() or (y > 1).any():
        raise ValueError('invalid model output')
    return y


def request_probabilities(session, x):
    # API принимает по одной заявке, а динамический INT8 зависит от состава пакета.
    return np.fromiter((probabilities(session, row[None, :])[0] for row in x),
                       dtype=np.float32, count=len(x))
