# Inputs. Secrets are marked sensitive and are never committed: pass them as
# TF_VAR_<name> environment variables or in a terraform.tfvars that git ignores.

# --- Provider credentials -----------------------------------------------------
variable "render_api_key" {
  description = "Render API key (Account settings > API keys)."
  type        = string
  sensitive   = true
}

variable "render_owner_id" {
  description = "Render workspace (owner) id, for example tea-xxxx or usr-xxxx."
  type        = string
}

variable "neon_api_key" {
  description = "Neon API key."
  type        = string
  sensitive   = true
}

variable "supabase_access_token" {
  description = "Supabase personal access token (only used when enable_supabase_storage is true)."
  type        = string
  sensitive   = true
  default     = ""
}

variable "supabase_organization_id" {
  description = "Supabase organization slug or id for the storage project."
  type        = string
  default     = ""
}

# --- Where things run ---------------------------------------------------------
variable "repo_url" {
  description = "Git repository Render builds from, for example https://github.com/<you>/spidy_personal."
  type        = string
}

variable "repo_branch" {
  description = "Branch Render deploys."
  type        = string
  default     = "main"
}

variable "render_region" {
  description = "Render region: frankfurt, ohio, oregon, singapore or virginia. Must match the existing service when importing it."
  type        = string
}

variable "render_plan" {
  description = "Render plan for the web service. The live demo uses the free plan."
  type        = string
  default     = "free"
}

variable "neon_database_name" {
  description = "Database name in the Neon project. Must match the existing one when importing."
  type        = string
  default     = "spidy_personal"
}

variable "neon_role_name" {
  description = "Owner role of that database. Must match the existing one when importing."
  type        = string
  default     = "spidy_personal_owner"
}

variable "neon_region" {
  description = "Neon region id, for example aws-eu-central-1. Must match the existing project when importing it."
  type        = string
}

variable "supabase_region" {
  description = "Supabase region for the storage project, for example eu-central-1."
  type        = string
  default     = ""
}

# --- Feature switches ---------------------------------------------------------
variable "enable_supabase_storage" {
  description = "Create a Supabase project and point the object store at it (ADR 0044). Off keeps the local store."
  type        = bool
  default     = false
}

variable "supabase_database_password" {
  ephemeral   = true
  description = "Password for the Supabase project's own database (SPIDY uses only its Storage)."
  type        = string
  sensitive   = true
  default     = ""
}

variable "separate_worker" {
  description = "Run the job worker as its own Render background worker. Background workers are not on Render's free plan, so this is off: the worker runs inside the web service (ADR 0012)."
  type        = bool
  default     = false
}

variable "worker_plan" {
  description = "Render plan for the separate worker (paid)."
  type        = string
  default     = "starter"
}

# --- App secrets --------------------------------------------------------------
# Passed in, never generated: the live service already has these values, and a
# new SPIDY_DATA_KEY would make every encrypted field unreadable (ADR 0010).
# Use the backup of the Render key (docs/ops/DATA_KEY_RUNBOOK.md, W73).
variable "spidy_data_key" {
  description = "The existing SPIDY_DATA_KEY, from its backup. Never a new one."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.spidy_data_key) >= 32
    error_message = "SPIDY_DATA_KEY must be at least 32 characters."
  }
}

variable "spidy_jwt_secret" {
  description = "The existing SPIDY_JWT_SECRET. A new one signs every device out."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.spidy_jwt_secret) >= 32
    error_message = "SPIDY_JWT_SECRET must be at least 32 characters."
  }
}

# --- App settings -------------------------------------------------------------
variable "gemini_api_key" {
  description = "Gemini API key for the agent."
  type        = string
  sensitive   = true
}

variable "webauthn_rp_id" {
  description = "Passkey relying-party id: the service host name, for example spidy-personal.onrender.com."
  type        = string
}

variable "webauthn_origins" {
  description = "Passkey origins: the service https URL."
  type        = string
}
