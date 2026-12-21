variable "region" {
  description = "Région AWS (Paris)"
  type        = string
  default     = "eu-west-3"
}
variable "env" {
  type    = string
  default = "prod"
}
variable "cluster_version" {
  type    = string
  default = "1.31"
}
variable "node_instance_types" {
  description = "Instances des nœuds EKS (Graviton : moins cher à performance égale)"
  type        = list(string)
  default     = ["t4g.large"]
}
