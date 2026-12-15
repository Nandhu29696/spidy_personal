# Terraform: SPIDY Personal infrastructure

Written for: whoever operates the SPIDY Personal deployment (today, the project owner).

This folder describes the infrastructure that runs SPIDY Personal (ADR 0043):

- **Render** runs one web service, `spidy-personal`. It serves the API and the web app and runs the inline worker (ADR 0012).
- **Neon** holds the PostgreSQL project.
- **Supabase**, optionally, provides a project whose Storage holds the encrypted voice and scan objects (ADR 0044). It is off by default.

**Status: written and checked offline only. It has never been applied.** The Render service and the Neon project already exist and were made by hand. Applying this configuration without importing them first would try to create second copies.

## What is checked

| Check | Command | Needs an account? |
|---|---|---|
| Formatting | `terraform fmt -check -recursive` | No |
| Syntax and types | `terraform init -backend=false` then `terraform validate` | No |
| Behaviour | `terraform test`: every provider is a mock (`tests/main.tftest.hcl`) | No |

`terraform test` proves four things:

- The default is the free web service with the inline worker, with no paid worker and no Supabase project.
- Personal voice stays off.
- `SPIDY_DATA_KEY` and `SPIDY_JWT_SECRET` are the values passed in, never generated. Switching Supabase on points the object store at it.
- A separate worker shares the same keys. A short data key is refused.

The CI job `terraform` runs all three checks. Install Terraform on D: (for example `D:/dev/terraform`), set `CHECKPOINT_DISABLE=1`, and set `TF_PLUGIN_CACHE_DIR` to a folder on D: as well.

## Before any `plan` or `apply` against the real accounts

1. **Secrets.** Never commit them. Use `terraform.tfvars` (git ignores it) or `TF_VAR_<name>` environment variables; the variable names are listed in `terraform.tfvars.example`.
   - `spidy_data_key` must be the **existing** `SPIDY_DATA_KEY`, taken from its backup (`docs/ops/DATA_KEY_RUNBOOK.md`, W73). A new key makes every encrypted field unreadable.
   - `spidy_jwt_secret` must be the existing secret too; a new one signs every device out.
2. **State.** The state file holds secrets, including the Neon connection string and the env var values. Keep it out of git; the `.gitignore` already excludes it. Before a team uses this, move the state to an encrypted remote backend with locking. The blueprint asks for locked remote state (§26.5).
3. **Match the existing resources.**
   - Set `render_region`, `neon_region`, `neon_database_name` and `neon_role_name` to what exists today.
   - `prevent_destroy` guards the Neon project and the Supabase project: a plan that would replace either one fails instead.
4. **Import, then plan:**

   ```
   terraform init
   terraform import render_web_service.spidy <srv-id>      # from the Render dashboard URL
   terraform import neon_project.spidy <neon-project-id>
   terraform plan
   ```

   Read the plan line by line, and apply nothing that replaces or destroys a resource.
5. **Env vars.** Terraform manages the whole set of env vars on the service. A variable set by hand in the dashboard, but absent from `main.tf`, would be removed. Today these are not in `main.tf`, and they are unset on Render by design:
   - `SPIDY_AUTH_DATABASE_URL` (ADR 0020);
   - `SPIDY_WORKER_DATABASE_URL` (ADR 0021);
   - `SPIDY_VOICE_ENABLED` (ADR 0025).

## Options

| Variable | Default | Effect |
|---|---|---|
| `enable_supabase_storage` | `false` | Creates a Supabase project on the free plan and sets `SPIDY_OBJECT_STORE=supabase`, `SPIDY_SUPABASE_URL` and `SPIDY_SUPABASE_SERVICE_KEY`. Objects are encrypted before upload, so Supabase holds ciphertext only (ADR 0044). The database password is write-only and never kept in state. |
| `separate_worker` | `false` | Adds a Render background worker running `python -m app.worker` and turns the inline worker off. Render background workers are **paid**. |

## Not here

The blueprint's target (§9, §26.5) is Azure UAE North through `azurerm`: Container Apps, a PostgreSQL flexible server, Redis, Blob and Key Vault. On 10 Dec 2026 the user decided to stay on Render and Neon, so that target is recorded as DIS-21. The local Kafka and the split services (ADR 0046) are not deployed: they run locally first.
