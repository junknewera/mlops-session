variable "name" { type = string }
variable "zone" { type = string }
variable "api_cidrs" { type = list(string) }

resource "yandex_vpc_network" "main" { name = var.name }
resource "yandex_vpc_gateway" "nat" {
  name = "${var.name}-nat"
  shared_egress_gateway {}
}
resource "yandex_vpc_route_table" "main" {
  network_id = yandex_vpc_network.main.id
  static_route {
    destination_prefix = "0.0.0.0/0"
    gateway_id         = yandex_vpc_gateway.nat.id
  }
}
resource "yandex_vpc_subnet" "main" {
  name           = var.name
  zone           = var.zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.60.0.0/24"]
  route_table_id = yandex_vpc_route_table.main.id
}
resource "yandex_vpc_security_group" "main" {
  name       = "${var.name}-k8s"
  network_id = yandex_vpc_network.main.id
  ingress {
    protocol          = "ANY"
    predefined_target = "self_security_group"
  }
  ingress {
    protocol          = "TCP"
    predefined_target = "loadbalancer_healthchecks"
    from_port         = 0
    to_port           = 65535
  }
  ingress {
    protocol       = "TCP"
    port           = 443
    v4_cidr_blocks = var.api_cidrs
  }
  ingress {
    protocol       = "TCP"
    port           = 6443
    v4_cidr_blocks = var.api_cidrs
  }
  ingress {
    protocol       = "TCP"
    from_port      = 30000
    to_port        = 32767
    v4_cidr_blocks = var.api_cidrs
  }
  ingress {
    protocol       = "ANY"
    v4_cidr_blocks = ["10.96.0.0/16", "10.112.0.0/16"]
  }
  egress {
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
}
output "network_id" { value = yandex_vpc_network.main.id }
output "subnet_id" { value = yandex_vpc_subnet.main.id }
output "security_group_id" { value = yandex_vpc_security_group.main.id }
