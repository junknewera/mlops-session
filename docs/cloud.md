# Развёртывание в Yandex Cloud

Ingress принимает HTTPS-запросы. Frontend передаёт запрос скоринга через ClusterIP-сервис в API. При старте API загружает ONNX из образа и считает прогнозы по этой копии модели. Helm запускает по две реплики и старается распределить их по узлам. Terraform использует одну зону. Для работы при её отказе понадобятся региональный master, узлы в нескольких зонах и отказоустойчивое хранилище мониторинга.

## Перед запуском

- В Yandex Cloud нужны каталог, права для Terraform, квоты на Managed Kubernetes и VM. По умолчанию `gpu_count` равен нулю. Для одной A100 на `gpu-standard-v3` задано 28 vCPU и 119 ГБ RAM. Перед включением GPU-группы проверь квоту и доступность платформы в выбранной зоне. Если меняешь `gpu_platform`, укажи подходящие `cores` и `memory` в `gpu_resources`.
- Для Terraform используй локальный профиль `yc` и передай токен через `YC_TOKEN`. Для S3 backend нужны отдельные статические S3-ключи с доступом к бакету состояния. Храни их в профиле AWS или в переменных окружения. Не клади ключи в Git или в файл конфигурации backend.
- В GitHub создай environments `staging` и `production`. У каждого свой `KUBE_CONFIG`, ограниченный целевым namespace. Для production включи подтверждение релиза. Если Kubernetes API доступен только с доверенных IP, используй runner с фиксированным адресом. Задай его метку через `DEPLOY_RUNNER`. Не открывай API всему интернету ради Actions.

## Terraform

1. В `infrastructure/bootstrap` создай приватный бакет состояния. Выполни `terraform init`, `terraform plan` и после проверки `terraform apply` с `folder_id` и `state_bucket`. Храни bootstrap state отдельно. Эта команда создаёт облачные ресурсы.
2. В `infrastructure` сделай рабочие копии `example.tfvars.example` и `backend.example.hcl`. Для staging и production выбери разные имена ресурсов и ключи S3 state. Проверь версию Kubernetes по каталогу облака и добавь в `api_cidrs` доверенные адреса администраторов и deployment runner. Установку провайдера из РФ можно настроить через `TF_CLI_CONFIG_FILE` и `terraform.rc.example`.
3. Запусти `terraform init -backend-config=staging.backend.hcl`, затем `terraform plan -var-file=staging.tfvars`. После просмотра плана можно применять. Проверь поддержку файловой блокировки S3 при инициализации backend и не отключай блокировку для параллельных операций со state.
4. Получи kubeconfig через `yc managed-kubernetes cluster get-credentials <cluster-id> --external`. Административный kubeconfig не передавай в GitHub. Для CI выдай отдельной учётной записи права на Helm release и ресурсы приложения в нужном namespace.

## Kubernetes и выпуск

Подготовь namespaces `scoring-staging` и `scoring-production` и по Secret `scoring-auth` с ключом `token` в каждом. Используй секрет из менеджера секретов. Установи Traefik у себя в кластере, если нужен Ingress. Для TLS создай Secret `scoring-tls` с сертификатом на рабочий домен, либо настрой выдачу через cert-manager. Без `SCORING_HOST` Ingress не создаётся. Если GHCR закрыт, создай Secret для чтения образов и укажи его имя через `IMAGE_PULL_SECRET`.

```bash
helm lint deploy/k8s
scripts/release.sh scoring-staging \
  --set-string images.api=ghcr.io/your-org/repo/scoring-api@sha256:REPLACE \
  --set-string images.frontend=ghcr.io/your-org/repo/scoring-frontend@sha256:REPLACE
```

Когда ручной выпуск прошёл, установи переменную репозитория `ENABLE_DEPLOY` в `true`. Actions соберёт образы, прогонит проверки и отправит в GHCR. В staging и production уходит один и тот же digest. Production ждёт проверки staging и подтверждения в GitHub. При сбое rolling update Helm откатывает релиз, при сбое smoke test скрипт возвращает предыдущую ревизию.

## DVC и мониторинг

CI по умолчанию воспроизводит модели на открытых данных. Для сборки строго из проверенных артефактов можно загрузить их через `dvc push scoring` в приватный бакет. Для GitHub Actions задай переменную репозитория `DVC_REMOTE` и секрет `DVC_AWS_CREDENTIALS` в формате AWS shared credentials с профилем `default`. На защищённой ветке `main` сборка возьмёт артефакты из бакета по `dvc.lock` вместо переобучения. Для ручной Docker-сборки используй `DVC_SOURCE=remote`, `DVC_REMOTE=s3://<bucket>/<prefix>` и BuildKit secret `--secret id=aws,src=<temporary-credentials-file>`. Данные обучения и DVC не попадают в итоговый образ API.

После установки кластера запусти `deploy/monitoring/install.sh`. Grafana и Loki доступны внутри кластера. Логи API собирает Alloy и передаёт в Loki. Terraform создаёт отдельную группу Cloud Logging.

Для уведомлений подготовь `alertmanager.yaml` с маршрутом и получателем. Путь к этому файлу передай в команду создания Secret. [Формат конфигурации Alertmanager](https://prometheus-operator.dev/docs/developer/alerting/)

```bash
kubectl create namespace monitoring
kubectl -n monitoring create secret generic scoring-alertmanager \
  --from-file=alertmanager.yaml=/secure/path/alertmanager.yaml
ALERTMANAGER_CONFIG_SECRET=scoring-alertmanager deploy/monitoring/install.sh
```

Перед включением production настрой доступ к Grafana и проверь сбор метрик, поступление логов и доставку тестового уведомления.
