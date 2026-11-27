import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field, create_model

from scoring.runtime import FEATURES, THRESHOLD, open_model, probabilities

REQ = Counter('scoring_predictions_total', 'Prediction requests', ['variant', 'status'])
LAT = Histogram('scoring_prediction_seconds', 'Prediction duration', ['variant'],
                buckets=(.001, .005, .01, .025, .05, .1, .25, .5, 1, 2))
log = logging.getLogger('uvicorn.error')
limits = {'SEX': (1, 2), 'EDUCATION': (0, 6), 'MARRIAGE': (0, 3), 'AGE': (18, 100)}
Client = create_model('Client', __config__=ConfigDict(extra='forbid', allow_inf_nan=False), **{
    key: (int, Field(ge=limits[key][0], le=limits[key][1])) if key in limits
    else (int, Field(ge=-2, le=9)) if key in {f'PAY_{i}' for i in range(1, 7)}
    else (float, Field(ge=0, le=1e8)) if key.startswith('PAY_AMT')
    else (float, Field(gt=0, le=1e7)) if key == 'LIMIT_BAL'
    else (float, Field(ge=-1e8, le=1e8)) for key in FEATURES
})


class Application(BaseModel):
    application_id: str = Field(min_length=1, max_length=128)
    features: Client


def choose(key, percent):
    return 'b' if int.from_bytes(sha256(key.encode()).digest()[:8], 'big') % 100 < percent else 'a'


@asynccontextmanager
async def lifespan(app):
    percent = int(os.getenv('AB_PERCENT_B', '0'))
    if not 0 <= percent <= 100:
        raise ValueError('AB_PERCENT_B outside 0..100')
    opts = {'int8': os.getenv('MODEL_PRECISION', 'int8') == 'int8',
            'provider': os.getenv('ORT_PROVIDER', 'CPUExecutionProvider'),
            'threads': int(os.getenv('ORT_THREADS', '1'))}
    models = {'a': open_model(Path(os.getenv('MODEL_A', 'models/scoring-a')), **opts)}
    if percent:
        models['b'] = open_model(Path(os.getenv('MODEL_B', 'models/scoring-b')), **opts)
        if models['a'][1] == models['b'][1]:
            raise ValueError('A and B must be distinct versions')
    app.state.models, app.state.percent = models, percent
    app.state.token = os.getenv('SCORING_API_TOKEN', '')
    if os.getenv('REQUIRE_AUTH', '0') == '1' and not app.state.token:
        raise RuntimeError('SCORING_API_TOKEN must be configured')
    yield
    app.state.models = {}


app = FastAPI(title='Credit scoring', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.get('/ready')
def ready(request: Request):
    return {'models': {k: value[1] for k, value in request.app.state.models.items()}}


@app.get('/metrics')
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post('/predict')
def predict(body: Application, request: Request, authorization: str = Header(default='')):
    token = request.app.state.token
    if token and not hmac.compare_digest(authorization.encode(), f'Bearer {token}'.encode()):
        raise HTTPException(401, 'authorization required')
    variant = choose(body.application_id, request.app.state.percent)
    session, version = request.app.state.models[variant]
    status = 'ok'
    started = perf_counter()
    try:
        x = np.array([[getattr(body.features, f) for f in FEATURES]], dtype=np.float32)
        p = float(probabilities(session, x)[0])
        return {'default': int(p >= THRESHOLD), 'probability': p, 'variant': variant,
                'model_version': version}
    except Exception:
        status = 'error'
        return JSONResponse({'detail': 'inference failed'}, 503)
    finally:
        elapsed = perf_counter() - started
        REQ.labels(variant, status).inc()
        LAT.labels(variant).observe(elapsed)
        log.info(json.dumps({'event': 'prediction', 'variant': variant, 'version': version,
                             'status': status, 'duration_ms': round(elapsed * 1000, 3)}))
