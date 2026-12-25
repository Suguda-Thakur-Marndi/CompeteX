# CompeteX AI — Production Environment Terraform Root (Multi-AZ, Deletion Protection, Autoscaling)
# Do NOT apply without explicit change-approval ticket and verified staging sign-off.

terraform {
  required_version = ">= 1.7.0"
  backend "s3" {
    encrypt = true
  }
}

provider "aws" {
  region = var.aws_region
}

variable "aws_region" { type = string }
variable "domain_name" { type = string }
variable "acm_certificate_arn" { type = string }
variable "backend_image" { type = string }
variable "frontend_image" { type = string }
variable "cors_origins" { type = string }
variable "secrets_arn" { type = string }
variable "redis_auth_token_secret_arn" { type = string }
variable "budget_alert_email" {
  type    = string
  default = ""
}

module "production_stack" {
  source                      = "../../modules/competex_stack"
  environment                 = "production"
  aws_region                  = var.aws_region
  vpc_cidr                    = "10.42.0.0/16"
  domain_name                 = var.domain_name
  acm_certificate_arn         = var.acm_certificate_arn
  backend_image               = var.backend_image
  frontend_image              = var.frontend_image
  web_concurrency             = 4
  api_cpu                     = 2048
  api_memory                  = 4096
  api_desired_count           = 2
  api_min_count               = 2
  api_max_count               = 10
  worker_cpu                  = 2048
  worker_memory               = 4096
  worker_desired_count        = 2
  db_instance_class           = "db.r6g.large"
  db_allocated_storage_gb     = 200
  db_multi_az                 = true
  db_backup_retention_days    = 30
  db_deletion_protection      = true
  redis_node_type             = "cache.r6g.large"
  redis_num_cache_nodes       = 2
  backup_retention_days       = 30
  cors_origins                = var.cors_origins
  secrets_arn                 = var.secrets_arn
  redis_auth_token_secret_arn = var.redis_auth_token_secret_arn
  monthly_budget_limit_usd    = 1200
  budget_alert_email          = var.budget_alert_email
}
