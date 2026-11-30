FROM apache/airflow:3.1.8-python3.12
WORKDIR /opt/airflow/project
# Airflow управляет собственными версиями FastAPI и Uvicorn.
# Kubernetes-провайдер в образе Airflow требует cryptography ниже 46.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu \
    'apache-airflow==3.1.8' 'torch==2.8.0+cpu' 'onnx==1.19.1' 'onnxruntime==1.23.2' \
    'numpy==2.2.6' 'pandas==2.3.3' 'scikit-learn==1.7.2' 'evidently==0.7.20' \
    'cryptography<46' prometheus-client && pip check
COPY --chown=airflow:root scoring/ scoring/
COPY --chown=airflow:root deploy/airflow/scoring_dag.py /opt/airflow/dags/
ENV PYTHONPATH=/opt/airflow/project MODELOPS_ROOT=/opt/modelops INCUMBENT_DIR=/opt/modelops/incumbent
USER 50000:0
