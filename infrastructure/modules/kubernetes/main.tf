variable "name" { type = string }
variable "folder_id" { type = string }
variable "zone" { type = string }
variable "network_id" { type = string }
variable "subnet_id" { type = string }
variable "security_group_id" { type = string }
variable "kubernetes_version" { type = string }
variable "gpu_platform" { type = string }
variable "gpu_resources" {
  type = object({
    cores  = number
    memory = number
  })
}
variable "gpu_count" { type = number }

resource "yandex_iam_service_account" "cluster" { name = "${var.name}-cluster" }
resource "yandex_iam_service_account" "nodes" { name = "${var.name}-nodes" }
resource "yandex_resourcemanager_folder_iam_member" "cluster" {
  for_each  = toset(["k8s.clusters.agent", "vpc.publicAdmin", "kms.keys.encrypterDecrypter", "load-balancer.admin"])
  folder_id = var.folder_id
  role      = each.value
  member    = "serviceAccount:${yandex_iam_service_account.cluster.id}"
}
resource "yandex_resourcemanager_folder_iam_member" "pull" {
  folder_id = var.folder_id
  role      = "container-registry.images.puller"
  member    = "serviceAccount:${yandex_iam_service_account.nodes.id}"
}
resource "yandex_kms_symmetric_key" "cluster" {
  name              = "${var.name}-secrets"
  default_algorithm = "AES_256"
  rotation_period   = "8760h"
}
resource "yandex_kubernetes_cluster" "main" {
  name                    = var.name
  network_id              = var.network_id
  cluster_ipv4_ranges     = ["10.96.0.0/16"]
  service_ipv4_range      = "10.112.0.0/16"
  service_account_id      = yandex_iam_service_account.cluster.id
  node_service_account_id = yandex_iam_service_account.nodes.id
  network_policy_provider = "CALICO"
  release_channel         = "REGULAR"
  master {
    version            = var.kubernetes_version
    public_ip          = true
    security_group_ids = [var.security_group_id]
    zonal {
      zone      = var.zone
      subnet_id = var.subnet_id
    }
  }
  kms_provider { key_id = yandex_kms_symmetric_key.cluster.id }
  depends_on = [yandex_resourcemanager_folder_iam_member.cluster, yandex_resourcemanager_folder_iam_member.pull]
}
resource "yandex_kubernetes_node_group" "nodes" {
  for_each   = toset(var.gpu_count > 0 ? ["cpu", "gpu"] : ["cpu"])
  cluster_id = yandex_kubernetes_cluster.main.id
  name       = "${var.name}-${each.key}"
  version    = var.kubernetes_version
  node_labels = {
    workload = each.key
  }
  node_taints = each.key == "gpu" ? ["workload=gpu:NoSchedule"] : []
  allocation_policy {
    location { zone = var.zone }
  }
  instance_template {
    platform_id = each.key == "gpu" ? var.gpu_platform : "standard-v3"
    network_interface {
      nat                = false
      subnet_ids         = [var.subnet_id]
      security_group_ids = [var.security_group_id]
    }
    resources {
      cores  = each.key == "gpu" ? var.gpu_resources.cores : 4
      memory = each.key == "gpu" ? var.gpu_resources.memory : 8
      gpus   = each.key == "gpu" ? 1 : null
    }
    boot_disk {
      type = "network-ssd"
      size = 64
    }
  }
  scale_policy {
    fixed_scale { size = each.key == "gpu" ? var.gpu_count : 2 }
  }
}
output "cluster_id" { value = yandex_kubernetes_cluster.main.id }
