# SPIDY Personal infrastructure as code (ADR 0043). It describes what runs
# today: one Render web service (the API, the web app and the inline worker)
# and one Neon PostgreSQL project, plus an optional Supabase project whose
# Storage holds encrypted objects (ADR 0044).
#
# Written and validated only. Nothing here has been applied. The Render service
# and the Neon project already exist: import them before any apply (README.md),
# or Terraform would try to create second copies.

provider "render" {
  api_key                    = var.render_api_key
  owner_id                   = var.render_owner_id
  wait_for_deploy_completion = false
}

provider "neon" {
  api_key = var.neon_api_key
}

provider "supabase" {
  access_token = var.supabase_access_token
}

# --- Database: Neon -----------------------------------------------------------
resource "neon_project" "spidy" {
  name       = "spidy-personal"
  pg_version = 17
  region_id  = var.neon_region

  # Free plan limit; the restore drill (docs/ops/RESTORE_DRILL.md) covers the rest.
  history_retention_seconds = 21600

  branch {
    name          = "main"
    database_name = var.neon_database_name
    role_name     = var.neon_role_name
  }

  lifecycle {
    prevent_destroy = true # the production database
  }
}

# --- Object storage: Supabase (optional) --------------------------------------
resource "supabase_project" "storage" {
  count = var.enable_supabase_storage ? 1 : 0

  organization_id = var.supabase_organization_id
  name            = "spidy-personal-storage"
  region          = var.supabase_region
  # Write-only: the password is sent once and never kept in the Terraform state.
  database_password_wo         = var.supabase_database_password
  database_password_wo_version = 1

  lifecycle {
    prevent_destroy = true # holds encrypted voice and scan objects
  }
}

data "supabase_apikeys" "storage" {
  count       = var.enable_supabase_storage ? 1 : 0
  project_ref = supabase_project.storage[0].id
}

# --- App: Render ----------------------------------------------------------------
locals {
  # Settings shared by the web service and the optional worker.
  shared_env = merge(
    {
      SPIDY_ENVIRONMENT  = { value = "production" }
      SPIDY_DATABASE_URL = { value = neon_project.spidy.connection_uri_pooler }
      # ADR 0010: passed in from its backup, never generated (variables.tf).
      SPIDY_DATA_KEY            = { value = var.spidy_data_key }
      SPIDY_JWT_SECRET          = { value = var.spidy_jwt_secret }
      GEMINI_API_KEY            = { value = var.gemini_api_key }
      GEMINI_MODEL              = { value = "gemini-3.5-flash-lite" }
      GEMINI_FALLBACK_MODEL     = { value = "gemini-3-flash-preview" }
      SPIDY_NONCE_CACHE_BACKEND = { value = "memory" } # ADR 0029: one instance
      SPIDY_INTEGRITY_VERIFIER  = { value = "dev" }
      # ADR 0048: the public judge demo (synthetic data only, no sign-in), with low AI caps.
      SPIDY_DEPLOYMENT            = { value = "judge_demo" } # ADR 0053
      SPIDY_DEMO_MODE             = { value = "true" }
      EXPO_PUBLIC_SPIDY_DEMO      = { value = "1" }
      SPIDY_DEMO_HOURS            = { value = "24" }
      SPIDY_DEMO_STARTS_PER_HOUR  = { value = "5" }
      SPIDY_DEMO_MAX_RUNNING      = { value = "200" }
      SPIDY_AI_REQUESTS_PER_HOUR  = { value = "40" }
      SPIDY_AI_MONTHLY_ACTIONS    = { value = "50" }
      SPIDY_AI_MONTHLY_BUDGET_USD = { value = "0.30" }
      SPIDY_AI_DAILY_BUDGET_USD   = { value = "5" } # ADR 0069: the whole demo, per Dubai day
      SPIDY_WEBAUTHN_RP_ID        = { value = var.webauthn_rp_id }
      SPIDY_WEBAUTHN_ORIGINS      = { value = var.webauthn_origins }
      # Personal voice stays off (ADR 0025, D-V2): SPIDY_VOICE_ENABLED is not set.
    },
    var.enable_supabase_storage ? {
      SPIDY_OBJECT_STORE         = { value = "supabase" }
      SPIDY_SUPABASE_URL         = { value = "https://${supabase_project.storage[0].id}.supabase.co" }
      SPIDY_SUPABASE_SERVICE_KEY = { value = data.supabase_apikeys.storage[0].service_role_key }
    } : {},
  )
}

resource "render_web_service" "spidy" {
  name              = "spidy-personal"
  plan              = var.render_plan
  region            = var.render_region
  health_check_path = "/health"

  runtime_source = {
    docker = {
      repo_url        = var.repo_url
      branch          = var.repo_branch
      dockerfile_path = "./Dockerfile"
      context         = "."
      auto_deploy     = false # deploys stay manual
    }
  }

  env_vars = merge(local.shared_env, {
    # ADR 0012: inline unless a separate worker runs.
    SPIDY_WORKER_MODE = { value = var.separate_worker ? "off" : "inline" }
  })
}

resource "render_background_worker" "worker" {
  count = var.separate_worker ? 1 : 0

  name          = "spidy-personal-worker"
  plan          = var.worker_plan
  region        = var.render_region
  start_command = "python -m app.worker"

  runtime_source = {
    docker = {
      repo_url        = var.repo_url
      branch          = var.repo_branch
      dockerfile_path = "./Dockerfile"
      context         = "."
      auto_deploy     = false
    }
  }

  # Same settings as the web service, including the same data key and JWT secret.
  env_vars = local.shared_env
}
