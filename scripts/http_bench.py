import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


def load(url, workers, seconds):
    sample = json.loads(Path('frontend/example.json').read_text())
    headers = {'Content-Type': 'application/json'}
    if os.getenv('SCORING_API_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['SCORING_API_TOKEN']
    end = time.monotonic() + seconds

    def worker(index):
        delays, errors = [], 0
        while time.monotonic() < end:
            body = {**sample, 'application_id': f'benchmark-{index}-{len(delays) + errors}'}
            start = time.perf_counter()
            try:
                with urlopen(Request(url, data=json.dumps(body).encode(), headers=headers), timeout=3) as res:
                    assert 0 <= json.load(res)['probability'] <= 1
                delays.append((time.perf_counter() - start) * 1000)
            except (URLError, TimeoutError, ValueError, KeyError, AssertionError):
                errors += 1
        return delays, errors

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(worker, range(workers)))
    ms = sorted(v for delays, _ in results for v in delays)
    errors = sum(e for _, e in results)
    return {'concurrency': workers, 'seconds': seconds, 'ok': len(ms), 'errors': errors,
            'requests_s': round(len(ms) / seconds, 2),
            **{f'p{p}_ms': round(ms[(len(ms) - 1) * p // 100], 3) if ms else None for p in [50, 95, 99]}}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--url', default='http://localhost:8080/api/predict')
    p.add_argument('--seconds', type=int, default=10)
    p.add_argument('--concurrency', type=int, nargs='+', default=[1, 4, 16])
    p.add_argument('--out', type=Path)
    a = p.parse_args()
    result = [load(a.url, n, a.seconds) for n in a.concurrency]
    report = json.dumps(result, indent=2) + '\n'
    if a.out:
        a.out.write_text(report)
    print(report, end='')
    if any(r['errors'] or not r['ok'] for r in result):
        raise SystemExit(1)
