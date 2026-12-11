output "web_url" {
  description = "The web service URL."
  value       = render_web_service.spidy.url
}

output "neon_host" {
  description = "Neon pooler host (the connection string itself is sensitive and only passed to Render)."
  value       = neon_project.spidy.database_host_pooler
}

output "supabase_storage_url" {
  description = "Supabase project URL, when storage is on."
  value       = var.enable_supabase_storage ? "https://${supabase_project.storage[0].id}.supabase.co" : null
}
