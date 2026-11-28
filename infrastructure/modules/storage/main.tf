variable "bucket" { type = string }
variable "folder_id" { type = string }
resource "yandex_storage_bucket" "artifacts" {
  bucket    = var.bucket
  folder_id = var.folder_id
  versioning { enabled = true }
}
output "bucket" { value = yandex_storage_bucket.artifacts.bucket }
