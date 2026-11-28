import argparse
import json
import platform
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import numpy as np
import onnxruntime as ort
import pandas as pd
import torch

from scoring.runtime import matrix, open_model
from scoring.train import load_torch


def measure(run, x, workers, calls):
    def one(i):
        started = perf_counter()
        run(x[i % len(x)])
        return (perf_counter() - started) * 1000

    for i in range(100):
        one(i)
    with ThreadPoolExecutor(workers) as pool:
        start = perf_counter()
        ms = list(pool.map(one, range(calls)))
        seconds = perf_counter() - start
    return {'p50_ms': float(np.quantile(ms, .5)), 'p95_ms': float(np.quantile(ms, .95)),
            'p99_ms': float(np.quantile(ms, .99)), 'rows_s': calls * len(x[0]) / seconds}


def benchmark(args):
    torch.set_num_threads(args.threads)
    device = 'cuda' if args.gpu else 'cpu'
    provider = 'CUDAExecutionProvider' if args.gpu else 'CPUExecutionProvider'
    model = load_torch(args.model).to(device)

    def native(x):
        with torch.inference_mode():
            return model(torch.from_numpy(x).to(device)).sigmoid().cpu().numpy()

    runs = {'pytorch': native}
    for label in (['fp32'] if args.gpu else ['fp32', 'int8']):
        sess, _ = open_model(args.model, int8=label == 'int8', provider=provider, threads=args.threads)
        if args.gpu:
            sess.disable_fallback()
        runs[f'onnx_{label}'] = lambda x, sess=sess: sess.run(['probability'], {'features': x})
    data = matrix(pd.read_csv(args.data))
    results = []
    for batch in (1, 64, 256):
        batches = data[: len(data) // batch * batch].reshape(-1, batch, data.shape[1])
        for workers in (1, 4):
            for name, run in runs.items():
                results.append({'runtime': name, 'batch': batch, 'concurrency': workers,
                                **measure(run, batches, workers, args.calls)})
    cpuinfo = Path('/proc/cpuinfo')
    cpu = next((s.split(':', 1)[1].strip() for s in cpuinfo.read_text().splitlines()
                if s.startswith('model name')), platform.machine()) if cpuinfo.exists() else platform.machine()
    return {'cpu': cpu, 'gpu': torch.cuda.get_device_name() if args.gpu else None,
            'torch': torch.__version__, 'ort': ort.__version__, 'threads': args.threads,
            'calls_per_case': args.calls, 'results': results}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--model', type=Path, default=Path('models/scoring-a'))
    p.add_argument('--data', type=Path, default=Path('data/processed/test.csv'))
    p.add_argument('--threads', type=int, default=1)
    p.add_argument('--calls', type=int, default=2000)
    p.add_argument('--gpu', action='store_true')
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(benchmark(args), indent=2) + '\n')
