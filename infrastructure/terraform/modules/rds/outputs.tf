output "endpoint" {
  value = aws_db_instance.this.address
}

output "master_password_secret_arn" {
  value = aws_secretsmanager_secret.master_password.arn
}

output "security_group_id" {
  value = aws_security_group.rds.id
}
