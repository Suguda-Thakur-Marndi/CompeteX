variable "environment" {
  type        = string
  description = "Deployment environment name (staging or production)."
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be either 'staging' or 'production'."
  }
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "competex"
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "domain_name" {
  type        = string
  description = "Fully-qualified domain served via ALB HTTPS listener (e.g. staging.competex.example.com)."
}

variable "acm_certificate_arn" {
  type        = string
  description = "ARN of an issued ACM TLS certificate covering domain_name."
}

variable "backend_image" {
  type        = string
  description = "Immutable ECR image URI with tag for backend API and dedicated worker."
}

variable "frontend_image" {
  type        = string
  description = "Immutable ECR image URI with tag for frontend Nginx runtime."
}

variable "web_concurrency" {
  type    = number
  default = 2
}

variable "api_cpu" {
  type    = number
  default = 1024
}

variable "api_memory" {
  type    = number
  default = 2048
}

variable "api_desired_count" {
  type    = number
  default = 2
}

variable "api_min_count" {
  type    = number
  default = 2
}

variable "api_max_count" {
  type    = number
  default = 6
}

variable "worker_cpu" {
  type    = number
  default = 1024
}

variable "worker_memory" {
  type    = number
  default = 2048
}

variable "worker_desired_count" {
  type    = number
  default = 1
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 50
}

variable "db_multi_az" {
  type    = bool
  default = false
}

variable "db_backup_retention_days" {
  type    = number
  default = 14
}

variable "db_deletion_protection" {
  type    = bool
  default = true
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "redis_num_cache_nodes" {
  type    = number
  default = 1
}

variable "cors_origins" {
  type        = string
  description = "Explicit HTTPS CORS origins list."
}

variable "backup_retention_days" {
  type    = number
  default = 30
}

variable "secrets_arn" {
  type        = string
  description = "AWS Secrets Manager ARN containing runtime secret JSON keys (never stored in Terraform state)."
}

variable "redis_auth_token_secret_arn" {
  type        = string
  description = "AWS Secrets Manager ARN holding the ElastiCache AUTH token."
}

variable "route53_zone_id" {
  type        = string
  default     = ""
  description = "Optional Route 53 Hosted Zone ID to create alias record pointing domain_name to ALB."
}

variable "frontend_cpu" {
  type    = number
  default = 256
}

variable "frontend_memory" {
  type    = number
  default = 512
}

variable "frontend_desired_count" {
  type    = number
  default = 1
}

variable "github_repository" {
  type        = string
  default     = ""
  description = "GitHub repository in 'owner/repo' format for OIDC deploy IAM trust policy."
}

variable "create_github_oidc_provider" {
  type    = bool
  default = false
}

variable "github_oidc_provider_arn" {
  type        = string
  default     = ""
  description = "Existing IAM OIDC provider ARN for token.actions.githubusercontent.com."
}

variable "alert_sns_topic_arn" {
  type        = string
  default     = ""
  description = "Optional SNS topic ARN for CloudWatch infrastructure and TLS expiry alarms."
}

variable "sentry_dsn_secret_key" {
  type        = string
  default     = "SENTRY_DSN"
  description = "Key name inside the AWS Secrets Manager JSON bundle holding optional Sentry DSN."
}

variable "kms_key_rotation_enabled" {
  type    = bool
  default = true
}

variable "monthly_budget_limit_usd" {
  type        = number
  default     = 250
  description = "Monthly AWS Budgets ceiling in USD for this environment."
  validation {
    condition     = var.monthly_budget_limit_usd > 0
    error_message = "monthly_budget_limit_usd must be greater than 0."
  }
}

variable "budget_alert_email" {
  type        = string
  default     = ""
  description = "Optional explicitly configured email destination for 50%/80%/100% AWS Budget alerts."
  validation {
    condition     = var.budget_alert_email == "" || can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.budget_alert_email))
    error_message = "budget_alert_email must be empty or a valid email address."
  }
}

variable "enable_redis_iam_rbac" {
  type        = bool
  default     = true
  description = "Attach least-privilege ElastiCache Redis 7 IAM RBAC user group (zero passwords in Terraform state)."
}

variable "redis_app_username" {
  type        = string
  default     = "competex_app"
  description = "Least-privilege Redis ACL username authenticated via AWS IAM."
  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_-]{2,39}$", var.redis_app_username)) && lower(var.redis_app_username) != "default"
    error_message = "redis_app_username must be 3-40 chars, start with a letter, and must not be 'default'."
  }
}

variable "enable_sentry_dsn_secret" {
  type        = bool
  default     = false
  description = "When true, injects SENTRY_DSN from AWS Secrets Manager into API and Worker ECS task definitions."
}
