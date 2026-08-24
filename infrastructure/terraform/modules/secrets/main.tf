# Application-facing secrets, consumed by the pod via the External Secrets
# pattern referenced in infrastructure/helm/.../templates/secret.yaml.
# The RDS master password itself lives in its own secret (module.rds); this
# module holds the app-level credentials the FastAPI service reads directly
# (LLM API key, embedding provider key, OpenSearch app-user credentials).

resource "aws_secretsmanager_secret" "anthropic_api_key" {
  name = "${var.name_prefix}-anthropic-api-key"
}

resource "aws_secretsmanager_secret" "voyage_api_key" {
  name = "${var.name_prefix}-voyage-api-key"
}

resource "aws_secretsmanager_secret" "opensearch_app_credentials" {
  name = "${var.name_prefix}-opensearch-app-credentials"
}

resource "aws_secretsmanager_secret_version" "opensearch_app_credentials" {
  secret_id = aws_secretsmanager_secret.opensearch_app_credentials.id
  secret_string = jsonencode({
    host     = var.opensearch_domain
    username = "rag_app"
    # password value is set out-of-band via a rotation Lambda / manual
    # bootstrap, not committed to Terraform state as a literal.
  })

  lifecycle {
    ignore_changes = [secret_string]
  }
}
