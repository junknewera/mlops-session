import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scoring.api import app, choose


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv('AB_PERCENT_B', '25')
    monkeypatch.setenv('REQUIRE_AUTH', '1')
    monkeypatch.setenv('SCORING_API_TOKEN', 'test-only')
    with TestClient(app) as client:
        yield client


@pytest.fixture
def payload():
    return json.loads(Path('frontend/example.json').read_text())


@pytest.mark.parametrize('variant', ['a', 'b'])
def test_persistent_assignment(api, payload, variant):
    payload['application_id'] = next(str(i) for i in range(100) if choose(str(i), 25) == variant)
    headers = {'Authorization': 'Bearer test-only'}
    versions = api.get('/ready').json()['models']
    first = api.post('/predict', json=payload, headers=headers)
    assert first.status_code == 200
    out = first.json()
    assert out['variant'] == variant and out['model_version'] == versions[variant]
    assert 0 <= out['probability'] <= 1
    assert api.post('/predict', json=payload, headers=headers).json() == out
    assert 'scoring_prediction_seconds_bucket' in api.get('/metrics').text


def test_bad_token(api, payload):
    assert api.post('/predict', json=payload).status_code == 401


def test_invalid_input(api, payload):
    del payload['features']['AGE']
    assert api.post('/predict', json=payload, headers={'Authorization': 'Bearer test-only'}).status_code == 422


def test_requires_configured_secret(monkeypatch):
    monkeypatch.setenv('REQUIRE_AUTH', '1')
    monkeypatch.delenv('SCORING_API_TOKEN', raising=False)
    with pytest.raises(RuntimeError, match='SCORING_API_TOKEN'), TestClient(app):
        pass
