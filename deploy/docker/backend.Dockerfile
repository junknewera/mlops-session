# syntax=docker/dockerfile:1.7
FROM python:3.13-slim AS artifacts
WORKDIR /app
ARG DVC_SOURCE=local
ARG DVC_REMOTE
RUN pip install --no-cache-dir 'dvc[s3]==3.67.1'
COPY .dvc/config .dvc/config
COPY dvc.yaml dvc.lock ./
COPY models/ models/
RUN --mount=type=secret,id=aws,target=/run/secrets/aws \
    if [ "$DVC_SOURCE" = remote ]; then \
      test -n "$DVC_REMOTE" && test -f /run/secrets/aws && \
      dvc config --local core.no_scm true && \
      dvc remote add -d --local release "$DVC_REMOTE" && \
      dvc remote modify --local release endpointurl https://storage.yandexcloud.net && \
      AWS_SHARED_CREDENTIALS_FILE=/run/secrets/aws dvc pull --no-run-cache scoring; \
    else test "$DVC_SOURCE" = local; fi && \
    for slot in a b; do mkdir -p /release/scoring-$slot && \
      cp models/scoring-$slot/metadata.json models/scoring-$slot/model*.onnx /release/scoring-$slot/ || exit 1; done

FROM python:3.13-slim AS deps
WORKDIR /app
COPY requirements-serving.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements-serving.txt

FROM python:3.13-slim
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade libzstd1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip
COPY --from=deps /install /usr/local
COPY --from=artifacts /release models/
COPY scoring/ scoring/
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "scoring.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
