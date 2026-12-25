# CompeteX AI — Phase 13 Activation 06: AWS Provisioning

**Status:** **`NOT EXECUTED` (`BLOCKED`)**

No AWS resources have been provisioned. Requires:
1. `aws` CLI v2 + `terraform >= 1.7` installed.
2. Active AWS IAM/STS session (staging account confirmed).
3. Real staging domain + ACM certificate ARN + Secrets Manager ARNs.
4. Explicit user approval of `bootstrap/` and `environments/staging/` Terraform plans and `~\$200/mo` spend.

Production remains strictly isolated (`10.42.0.0/16`) and must not be modified during staging activation.
