locals {
  public_paths = {
    auth = {
      priority   = 100
      expression = "request.path == '/v1/auth' || request.path.startsWith('/v1/auth/')"
      count      = var.auth_requests_per_minute
    }
    users = {
      priority   = 200
      expression = "request.path == '/v1/users' || request.path.startsWith('/v1/users/')"
      count      = var.users_requests_per_minute
    }
  }
}

resource "google_compute_security_policy" "users" {
  project     = var.project_id
  name        = "bodyvision-${var.environment}-users-edge"
  description = "SCRUM-54 : routes publiques Utilisateurs et limites par IP."
  type        = "CLOUD_ARMOR"

  dynamic "rule" {
    for_each = local.public_paths
    content {
      action      = "throttle"
      priority    = rule.value.priority
      description = "${rule.key} : limite par IP source, sans faire confiance à X-Forwarded-For."
      match {
        expr {
          expression = rule.value.expression
        }
      }
      rate_limit_options {
        conform_action = "allow"
        exceed_action  = "deny(429)"
        enforce_on_key = "IP"
        rate_limit_threshold {
          count        = rule.value.count
          interval_sec = 60
        }
      }
    }
  }

  rule {
    action      = "deny(403)"
    priority    = 2147483647
    description = "Refuser toute route absente de la liste publique."
    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
  }
}

output "policy_name" {
  description = "Nom global à référencer dans GCPBackendPolicy."
  value       = google_compute_security_policy.users.name
}
