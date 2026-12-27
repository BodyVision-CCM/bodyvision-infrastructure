module "gateway_security" {
  count  = var.enable_gateway_security ? 1 : 0
  source = "../../modules/gateway_security"

  project_id                = var.project_id
  environment               = var.environment
  auth_requests_per_minute  = var.gateway_auth_requests_per_minute
  users_requests_per_minute = var.gateway_users_requests_per_minute
}

output "gateway_security_policy_name" {
  description = "Politique à fournir au renderer de la Gateway ; null tant que désactivée."
  value       = try(module.gateway_security[0].policy_name, null)
}
