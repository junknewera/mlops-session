# Кредитный скоринг: доставка и развёртывание модели

Итоговый проект по дисциплине «Автоматизация процессов доставки и развертывания моделей машинного обучения». Это продолжение проекта `automatization`. Код первого трека сохранился в истории Git. [Инструкция к первому треку](docs/previous-project.md)

Нейросеть оценивает риск дефолта по кредитной карте в следующем месяце. Для обучения используется [открытый набор UCI](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients). Это учебный сервис. Он не предназначен для принятия кредитных решений или обработки реальных заявок.

## Запуск без облака

Нужны Python 3.13, Git и Docker Compose.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements-observability.txt
pip install 'dvc==3.67.1' requests xlrd great-expectations pyyaml pytest httpx

dvc repro scoring
python -m scoring.validate
python -m scoring.validate --model models/scoring-b --incumbent models/scoring-a
python -m pytest -q checks

docker compose up --build
```

DVC скачает данные UCI, подготовит выборки и обучит версии A и B. Старая модель XGBoost не переобучается. Форма откроется на `http://localhost:8080`. В Compose 25% идентификаторов заявок попадают к версии B. Повторный запрос с тем же идентификатором идёт к той же версии, пока настройки эксперимента не меняются.

```bash
curl --fail-with-body http://localhost:8080/api/predict \
  -H 'Content-Type: application/json' -d @frontend/example.json
mkdir -p reports/local
python scripts/http_bench.py --out reports/local/benchmark-http.json
```

## Где что лежит

| Пункт ТЗ | Файлы |
|---|---|
| Обучение, ONNX, INT8 и замеры | [`scoring/`](scoring/), [отчёт](docs/benchmark.md) |
| Yandex Cloud и remote state | [`infrastructure/`](infrastructure/), [порядок запуска](docs/cloud.md) |
| Docker и Kubernetes | [`deploy/docker/`](deploy/docker/), [`deploy/k8s/`](deploy/k8s/) |
| GitHub Actions | [сборка и сканирование](.github/workflows/delivery.yml), [деплой и контроль](.github/workflows/environment.yml) |
| Метрики, логи и алерты | [`deploy/monitoring/`](deploy/monitoring/), [runbook](docs/runbook.md) |
| Дрейф, A/B и переобучение | [инструкция](docs/modelops.md), [Airflow DAG](deploy/airflow/scoring_dag.py) |

## Границы проверки

Обе версии модели обучились локально и прошли проверку ONNX FP32 и INT8. В Google Colab сравнили инференс на CPU и NVIDIA Tesla T4. В нагрузочном тесте через frontend сервис обработал 6 984 запроса без ошибок.

В Docker Compose запустили DAG Airflow через `airflow dags test`. Принудительный запуск зарегистрировал кандидата. Повтор со старым снимком пропустил обучение, а новый снимок с искусственным сдвигом запустил его. [Результаты Airflow](reports/airflow-run.json)

Прошли пять тестов нового API, `terraform validate` и `helm lint`. Планы Terraform с имитацией провайдера прошли для кластеров с CPU и с CPU/GPU.

GitHub Actions проверяет Helm-релиз в одноразовом Kubernetes-кластере. Alertmanager отправил тестовое уведомление на локальный webhook.

Для запуска на компьютере облачные ключи не нужны. На стенде Yandex Cloud предстоит проверить S3 backend, деплой и доставку алертов в рабочий канал.
