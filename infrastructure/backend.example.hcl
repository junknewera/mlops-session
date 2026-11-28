bucket                      = "your-private-state-bucket"
key                         = "credit-scoring/staging.tfstate"
region                      = "ru-central1"
endpoints                   = { s3 = "https://storage.yandexcloud.net" }
use_path_style              = true
skip_credentials_validation = true
skip_region_validation      = true
skip_requesting_account_id  = true
skip_metadata_api_check     = true
skip_s3_checksum            = true
use_lockfile                = true
