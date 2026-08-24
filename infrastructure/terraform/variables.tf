variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment name (dev | staging | production)."
  type        = string
  default     = "dev"
}

variable "vpc_id" {
  description = "VPC ID to deploy into."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnet IDs for EKS nodes, OpenSearch, and RDS."
  type        = list(string)
}

variable "eks_cluster_version" {
  description = "Kubernetes version for the EKS control plane."
  type        = string
  default     = "1.30"
}

variable "eks_node_instance_types" {
  description = "Instance types for the EKS managed node group."
  type        = list(string)
  default     = ["m6i.large"]
}

variable "eks_node_min_size" {
  type    = number
  default = 2
}

variable "eks_node_max_size" {
  type    = number
  default = 8
}

variable "eks_node_desired_size" {
  type    = number
  default = 3
}

variable "opensearch_instance_type" {
  description = "OpenSearch data node instance type."
  type        = string
  default     = "r6g.large.search"
}

variable "opensearch_instance_count" {
  type    = number
  default = 3
}

variable "opensearch_volume_size_gb" {
  type    = number
  default = 200
}

variable "rds_instance_class" {
  description = "RDS instance class for the checkpointer/audit-log Postgres database."
  type        = string
  default     = "db.r6g.large"
}

variable "rds_allocated_storage_gb" {
  type    = number
  default = 100
}

variable "rds_multi_az" {
  type    = bool
  default = true
}
