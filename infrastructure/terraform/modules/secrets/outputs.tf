output "secret_arns" {
  description = "All Secrets Manager ARNs the app's IAM role needs GetSecretValue on."
  value = [
    aws_secretsmanager_secret.anthropic_api_key.arn,
    aws_secretsmanager_secret.voyage_api_key.arn,
    aws_secretsmanager_secret.opensearch_app_credentials.arn,
    var.rds_secret_arn,
  ]
}
