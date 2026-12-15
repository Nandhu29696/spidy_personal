# Offline checks of the configuration (ADR 0043): every provider is a mock, so
# no account is called and nothing is created. Every run is a plan, so the
# prevent_destroy guards never come into play. Run: terraform test

mock_provider "render" {
  override_during = plan
}
mock_provider "neon" {
  override_during = plan
}
mock_provider "supabase" {
  override_during = plan
  mock_data "supabase_apikeys" {
    defaults = {
      service_role_key = "mock-service-role-key"
    }
  }
}

variables {
  render_api_key   = "mock"
  render_owner_id  = "tea-mock"
  neon_api_key     = "mock"
  repo_url         = "https://github.com/example/spidy_personal"
  render_region    = "frankfurt"
  neon_region      = "aws-eu-central-1"
  gemini_api_key   = "mock"
  webauthn_rp_id   = "spidy-personal.onrender.com"
  webauthn_origins = "https://spidy-personal.onrender.com"
  spidy_data_key   = "test-only-data-key-0123456789abcdef0123"
  spidy_jwt_secret = "test-only-jwt-secret-0123456789abcdef01"
}

run "today_one_free_service_with_the_inline_worker" {
  command = plan

  assert {
    condition     = render_web_service.spidy.plan == "free" && render_web_service.spidy.env_vars["SPIDY_WORKER_MODE"].value == "inline"
    error_message = "The default must be the free web service with the inline worker."
  }
  assert {
    condition     = length(render_background_worker.worker) == 0 && length(supabase_project.storage) == 0
    error_message = "No paid worker and no Supabase project by default."
  }
  assert {
    condition     = !contains(keys(render_web_service.spidy.env_vars), "SPIDY_VOICE_ENABLED")
    error_message = "Personal voice must stay off (ADR 0025, D-V2)."
  }
  assert {
    condition     = render_web_service.spidy.env_vars["SPIDY_DATA_KEY"].value == var.spidy_data_key && render_web_service.spidy.env_vars["SPIDY_JWT_SECRET"].value == var.spidy_jwt_secret
    error_message = "The data key and JWT secret must be the values passed in, never generated: a new SPIDY_DATA_KEY would make encrypted fields unreadable."
  }
  assert {
    condition     = render_web_service.spidy.runtime_source.docker.auto_deploy == false
    error_message = "Deploys stay manual."
  }
}

run "supabase_storage_points_the_object_store_at_it" {
  command = plan

  variables {
    enable_supabase_storage    = true
    supabase_access_token      = "mock"
    supabase_organization_id   = "mock-org"
    supabase_region            = "eu-central-1"
    supabase_database_password = "mock-password-0123456789"
  }

  assert {
    condition     = render_web_service.spidy.env_vars["SPIDY_OBJECT_STORE"].value == "supabase"
    error_message = "With Supabase on, the object store must use it."
  }
  assert {
    condition     = contains(keys(render_web_service.spidy.env_vars), "SPIDY_SUPABASE_SERVICE_KEY") && contains(keys(render_web_service.spidy.env_vars), "SPIDY_SUPABASE_URL")
    error_message = "The object store needs the project's URL and service key (read from its API keys once the project exists)."
  }
}

run "a_separate_worker_shares_the_keys" {
  command = plan

  variables {
    separate_worker = true
  }

  assert {
    condition     = length(render_background_worker.worker) == 1 && render_web_service.spidy.env_vars["SPIDY_WORKER_MODE"].value == "off"
    error_message = "A separate worker turns the inline one off."
  }
  assert {
    condition     = render_background_worker.worker[0].env_vars["SPIDY_DATA_KEY"].value == render_web_service.spidy.env_vars["SPIDY_DATA_KEY"].value
    error_message = "Both services must use the same data key."
  }
}

run "a_short_data_key_is_refused" {
  command = plan

  variables {
    spidy_data_key = "too-short"
  }

  expect_failures = [var.spidy_data_key]
}
