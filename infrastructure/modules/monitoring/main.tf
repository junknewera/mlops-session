variable "name" { type = string }
variable "folder_id" { type = string }
resource "yandex_logging_group" "operations" {
  name             = "${var.name}-operations"
  folder_id        = var.folder_id
  retention_period = "168h"
}
output "console_url" { value = "https://monitoring.yandex.cloud/folders/${var.folder_id}" }
output "log_group_id" { value = yandex_logging_group.operations.id }
