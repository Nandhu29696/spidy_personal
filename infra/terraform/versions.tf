terraform {
  required_version = ">= 1.9.0"

  required_providers {
    render = {
      source  = "render-oss/render"
      version = "~> 1.9"
    }
    neon = {
      source  = "kislerdm/neon"
      version = "~> 0.18"
    }
    supabase = {
      source  = "supabase/supabase"
      version = "~> 1.12"
    }
  }
}
