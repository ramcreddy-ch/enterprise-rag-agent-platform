terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "s3" {
    # Configured per-environment via -backend-config; intentionally not
    # hardcoded here so the same module tree serves dev/staging/prod.
    key     = "enterprise-rag-agent-platform/terraform.tfstate"
    encrypt = true
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "enterprise-rag-agent-platform"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
