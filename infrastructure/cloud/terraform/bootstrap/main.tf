# CompeteX AI — Terraform Remote State Bootstrap (S3 + DynamoDB Locking + KMS)
# Apply ONCE manually with admin credentials before running staging/production roots.
# Do NOT apply without explicit authorization from the AWS account owner.

terraform {
  required_version = ">= 1.7.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.75"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "state_bucket_name" {
  type        = string
  description = "Globally unique S3 bucket name for encrypted Terraform remote state."
}

variable "lock_table_name" {
  type    = string
  default = "competex-terraform-locks"
}

resource "aws_kms_key" "tfstate" {
  description             = "KMS key for CompeteX AI Terraform remote state encryption"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  tags = {
    Project   = "competex"
    ManagedBy = "terraform-bootstrap"
    Phase     = "phase13"
  }
}

resource "aws_s3_bucket" "tfstate" {
  bucket = var.state_bucket_name
  lifecycle {
    prevent_destroy = true
  }
  tags = {
    Project   = "competex"
    ManagedBy = "terraform-bootstrap"
    Phase     = "phase13"
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket                  = aws_s3_bucket.tfstate.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.tfstate.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_policy" "tfstate_https_only" {
  bucket = aws_s3_bucket.tfstate.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.tfstate.arn, "${aws_s3_bucket.tfstate.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_dynamodb_table" "tflock" {
  name         = var.lock_table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "LockID"
  attribute {
    name = "LockID"
    type = "S"
  }
  server_side_encryption {
    enabled     = true
    kms_key_arn = aws_kms_key.tfstate.arn
  }
  point_in_time_recovery {
    enabled = true
  }
  tags = {
    Project   = "competex"
    ManagedBy = "terraform-bootstrap"
    Phase     = "phase13"
  }
}

output "state_bucket_name" {
  value = aws_s3_bucket.tfstate.id
}

output "lock_table_name" {
  value = aws_dynamodb_table.tflock.name
}

output "state_kms_key_arn" {
  value = aws_kms_key.tfstate.arn
}
