variable "name" { type = string }
variable "folder_id" { type = string }
variable "artifact_bucket" { type = string }
variable "zone" { type = string }
variable "api_cidrs" {
  type = list(string)
  validation {
    condition     = length(var.api_cidrs) > 0 && alltrue([for c in var.api_cidrs : can(cidrhost(c, 0)) && !endswith(c, "/0")])
    error_message = "Use explicit trusted CIDRs (admin and deployment runner)."
  }
}
variable "kubernetes_version" { type = string }
variable "gpu_platform" {
  type    = string
  default = "gpu-standard-v3"
}
variable "gpu_resources" {
  type = object({
    cores  = number
    memory = number
  })
  default = {
    cores  = 28
    memory = 119
  }
}
variable "gpu_count" {
  type    = number
  default = 0
}
