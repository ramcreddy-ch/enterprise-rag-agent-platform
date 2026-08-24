locals {
  name_prefix = "enterprise-rag-${var.environment}"
}

module "iam" {
  source = "./modules/iam"

  name_prefix          = local.name_prefix
  environment          = var.environment
  oidc_provider_arn    = module.eks.oidc_provider_arn
  oidc_provider_url    = module.eks.oidc_provider_url
  service_account_name = "enterprise-rag-agent"
  namespace            = "enterprise-rag"
  secrets_arns         = module.secrets.secret_arns
}

module "eks" {
  source = "./modules/eks"

  name_prefix         = local.name_prefix
  cluster_version     = var.eks_cluster_version
  vpc_id              = var.vpc_id
  private_subnet_ids  = var.private_subnet_ids
  node_instance_types = var.eks_node_instance_types
  node_min_size       = var.eks_node_min_size
  node_max_size       = var.eks_node_max_size
  node_desired_size   = var.eks_node_desired_size
}

module "opensearch" {
  source = "./modules/opensearch"

  name_prefix         = local.name_prefix
  environment         = var.environment
  vpc_id              = var.vpc_id
  private_subnet_ids  = var.private_subnet_ids
  instance_type       = var.opensearch_instance_type
  instance_count      = var.opensearch_instance_count
  volume_size_gb      = var.opensearch_volume_size_gb
  allowed_sg_ids       = [module.eks.node_security_group_id]
}

module "rds" {
  source = "./modules/rds"

  name_prefix        = local.name_prefix
  environment        = var.environment
  vpc_id             = var.vpc_id
  private_subnet_ids = var.private_subnet_ids
  instance_class     = var.rds_instance_class
  allocated_storage  = var.rds_allocated_storage_gb
  multi_az           = var.rds_multi_az
  allowed_sg_ids     = [module.eks.node_security_group_id]
}

module "secrets" {
  source = "./modules/secrets"

  name_prefix       = local.name_prefix
  environment       = var.environment
  rds_endpoint      = module.rds.endpoint
  rds_secret_arn    = module.rds.master_password_secret_arn
  opensearch_domain = module.opensearch.endpoint
}
