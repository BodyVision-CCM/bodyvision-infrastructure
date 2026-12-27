variable "project_id" {
  type        = string
  description = "Projet du backend Gateway et de sa politique globale."
}

variable "environment" {
  type        = string
  description = "Environnement de la politique."

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "L'environnement doit être dev ou prod."
  }
}

variable "auth_requests_per_minute" {
  type        = number
  description = "Requêtes /v1/auth par IP et par minute, toutes routes auth confondues."
  default     = 30

  validation {
    condition     = var.auth_requests_per_minute >= 1 && var.auth_requests_per_minute <= 10000 && floor(var.auth_requests_per_minute) == var.auth_requests_per_minute
    error_message = "La limite auth doit être un entier de 1 à 10000."
  }
}

variable "users_requests_per_minute" {
  type        = number
  description = "Requêtes /v1/users par IP et par minute."
  default     = 300

  validation {
    condition     = var.users_requests_per_minute >= 1 && var.users_requests_per_minute <= 10000 && floor(var.users_requests_per_minute) == var.users_requests_per_minute
    error_message = "La limite users doit être un entier de 1 à 10000."
  }
}
