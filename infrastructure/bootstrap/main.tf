terraform {
  required_version = ">= 1.10, < 2"
  required_providers {
    yandex = { source = "yandex-cloud/yandex", version = "= 0.253.0" }
  }
}
variable "folder_id" { type = string }
variable "state_bucket" { type = string }
provider "yandex" { folder_id = var.folder_id }
resource "yandex_storage_bucket" "state" {
  bucket    = var.state_bucket
  folder_id = var.folder_id
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
}
