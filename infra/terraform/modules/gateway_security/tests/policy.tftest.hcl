mock_provider "google" {}

variables {
  project_id  = "bodyvision-509616"
  environment = "dev"
}

run "public_routes_throttled_and_other_routes_denied" {
  # Apply against mock_provider only: resolve computed rule fields without GCP.
  command = apply

  assert {
    condition     = google_compute_security_policy.users.type == "CLOUD_ARMOR"
    error_message = "La politique doit être globale pour la Gateway globale."
  }
  assert {
    condition     = length(google_compute_security_policy.users.rule) == 3
    error_message = "Deux groupes publics limités et un refus par défaut sont requis."
  }
  assert {
    condition = alltrue([
      for rule in google_compute_security_policy.users.rule :
      rule.action == "throttle" &&
      rule.rate_limit_options[0].enforce_on_key == "IP" &&
      rule.rate_limit_options[0].conform_action == "allow" &&
      rule.rate_limit_options[0].exceed_action == "deny(429)" &&
      rule.rate_limit_options[0].rate_limit_threshold[0].interval_sec == 60
      if rule.priority < 2147483647
    ])
    error_message = "Les routes publiques doivent limiter par IP source et renvoyer 429."
  }
  assert {
    condition = alltrue([
      for rule in google_compute_security_policy.users.rule :
      rule.action == "deny(403)" && rule.match[0].config[0].src_ip_ranges == toset(["*"])
      if rule.priority == 2147483647
    ])
    error_message = "Le défaut ne doit jamais autoriser les routes privées ou techniques."
  }
  assert {
    condition = alltrue([
      for rule in google_compute_security_policy.users.rule :
      rule.match[0].expr[0].expression == "request.path == '/v1/auth' || request.path.startsWith('/v1/auth/')" &&
      rule.rate_limit_options[0].rate_limit_threshold[0].count == 30
      if rule.priority == 100
    ])
    error_message = "Les routes auth doivent avoir une borne de segment et une limite commune."
  }
  assert {
    condition = alltrue([
      for rule in google_compute_security_policy.users.rule :
      rule.match[0].expr[0].expression == "request.path == '/v1/users' || request.path.startsWith('/v1/users/')" &&
      rule.rate_limit_options[0].rate_limit_threshold[0].count == 300
      if rule.priority == 200
    ])
    error_message = "Les profils ne doivent pas être soumis à la même limite que la connexion."
  }
}

run "reject_non_integer_auth_limit" {
  command = plan
  variables { auth_requests_per_minute = 1.5 }
  expect_failures = [var.auth_requests_per_minute]
}

run "reject_disabled_users_limit" {
  command = plan
  variables { users_requests_per_minute = 0 }
  expect_failures = [var.users_requests_per_minute]
}
