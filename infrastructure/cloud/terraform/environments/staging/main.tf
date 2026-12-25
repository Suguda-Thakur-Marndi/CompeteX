# CompeteX AI — Staging Environment Terraform Root
# Requires remote encrypted S3 backend configured via -backend-config before apply.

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
variable "route53_zone_id" {
  type    = string
  default = ""
}
variable "github_repository" {
  type    = string
  default = ""
}
variable "create_github_oidc_provider" {
  type    = bool
  default = false
}
variable "github_oidc_provider_arn" {
  type    = string
  default = ""
}
variable "alert_sns_topic_arn" {
  type    = string
  default = ""
}

module "staging_stack" {
  source                      = "../../modules/competex_stack"
  environment                 = "staging"
  aws_region                  = var.aws_region
  vpc_cidr                    = "10.41.0.0/16"
  domain_name                 = var.domain_name
  acm_certificate_arn         = var.acm_certificate_arn
  route53_zone_id             = var.route53_zone_id
  backend_image               = var.backend_image
  frontend_image              = var.frontend_image
  web_concurrency             = 2
  api_desired_count           = 1
  api_min_count               = 1
  api_max_count               = 3
  worker_desired_count        = 1
  db_instance_class           = "db.t4g.small"
  db_multi_az                 = false
  db_backup_retention_days    = 7
  db_deletion_protection      = false
  redis_node_type             = "cache.t4g.micro"
  redis_num_cache_nodes       = 1
  backup_retention_days       = 14
  cors_origins                = var.cors_origins
  secrets_arn                 = var.secrets_arn
  redis_auth_token_secret_arn = var.redis_auth_token_secret_arn
  github_repository           = var.github_repository
  create_github_oidc_provider = var.create_github_oidc_provider
  github_oidc_provider_arn    = var.github_oidc_provider_arn
  alert_sns_topic_arn         = var.alert_sns_topic_arn
  monthly_budget_limit_usd    = 250
  budget_alert_email          = var.budget_alert_email
}
