output "eks_cluster_name" {
  value = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "opensearch_endpoint" {
  value = module.opensearch.endpoint
}

output "rds_endpoint" {
  value     = module.rds.endpoint
  sensitive = true
}

output "app_iam_role_arn" {
  description = "IRSA role ARN for the enterprise-rag-agent ServiceAccount."
  value       = module.iam.app_role_arn
}

output "secrets_manager_arns" {
  value = module.secrets.secret_arns
}
