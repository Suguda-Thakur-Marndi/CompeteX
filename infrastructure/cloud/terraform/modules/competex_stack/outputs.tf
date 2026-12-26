output "alb_dns_name" {
  value = aws_lb.main.dns_name
}

output "vpc_id" {
  value = aws_vpc.main.id
}

output "rds_endpoint" {
  value     = aws_db_instance.postgres.endpoint
  sensitive = true
}

output "redis_primary_endpoint" {
  value     = aws_elasticache_replication_group.redis.primary_endpoint_address
  sensitive = true
}

output "backup_s3_bucket" {
  value = aws_s3_bucket.backups.id
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "api_service_name" {
  value = aws_ecs_service.api.name
}

output "worker_service_name" {
  value = aws_ecs_service.worker.name
}

output "frontend_service_name" {
  value = aws_ecs_service.frontend.name
}

output "migrate_task_family" {
  value = aws_ecs_task_definition.migrate.family
}

output "backend_ecr_repository_url" {
  value = aws_ecr_repository.backend.repository_url
}

output "frontend_ecr_repository_url" {
  value = aws_ecr_repository.frontend.repository_url
}

output "backup_kms_key_arn" {
  value = aws_kms_key.backups.arn
}

output "github_deploy_role_arn" {
  value = length(aws_iam_role.github_deploy) > 0 ? aws_iam_role.github_deploy[0].arn : ""
}

output "budget_configured" {
  value = length(aws_budgets_budget.monthly) > 0
}

output "budget_name" {
  value = length(aws_budgets_budget.monthly) > 0 ? aws_budgets_budget.monthly[0].name : ""
}

output "redis_user_group_id" {
  value = length(aws_elasticache_user_group.redis) > 0 ? aws_elasticache_user_group.redis[0].id : ""
}

output "redis_app_username" {
  value = var.enable_redis_iam_rbac ? var.redis_app_username : ""
}
