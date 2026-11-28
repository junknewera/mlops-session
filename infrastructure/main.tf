terraform {
  required_version = ">= 1.10, < 2"
  required_providers {
    yandex = { source = "yandex-cloud/yandex", version = "= 0.253.0" }
  }
  backend "s3" {}
}

provider "yandex" {
  folder_id = var.folder_id
  zone      = var.zone
}

module "vpc" {
  source    = "./modules/vpc"
  name      = var.name
  zone      = var.zone
  api_cidrs = var.api_cidrs
}

module "kubernetes" {
  source             = "./modules/kubernetes"
  name               = var.name
  folder_id          = var.folder_id
  network_id         = module.vpc.network_id
  subnet_id          = module.vpc.subnet_id
  security_group_id  = module.vpc.security_group_id
  zone               = var.zone
  kubernetes_version = var.kubernetes_version
  gpu_platform       = var.gpu_platform
  gpu_resources      = var.gpu_resources
  gpu_count          = var.gpu_count
}

module "storage" {
  source    = "./modules/storage"
  bucket    = var.artifact_bucket
  folder_id = var.folder_id
}

module "monitoring" {
  source    = "./modules/monitoring"
  name      = var.name
  folder_id = var.folder_id
}

output "cluster_id" { value = module.kubernetes.cluster_id }
output "artifact_bucket" { value = module.storage.bucket }
output "monitoring_url" { value = module.monitoring.console_url }
