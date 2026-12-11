# 0043. Terraform for Render, Neon and Supabase, written and tested offline

- **Status:** Accepted (11 Dec 2026). Asked by the user on 11 Dec 2026 ("need to implement these": RAG, a vector database, Supabase, Kafka, Terraform, microservices). The user then chose: write and plan only, no apply; free tiers only; Supabase for storage only, Neon stays the database.
- **Phase:** 1 (foundation). Blueprint references: §9 and §26.5 (IaC: Terraform `azurerm`, one root module per stage, remote locked state), §12.11 (backup).

## Context

- The deployment is described by `render.yaml` and the Render and Neon dashboards. No code describes the Neon project, and nothing checks that the Render settings match what the code expects.
- The blueprint's target is Terraform on Azure UAE North. On 10 Dec 2026 the user decided to stay on Render and Neon, so `azurerm` does not apply. The Terraform idea still does: one reviewed file for what runs.
- The Render service and the Neon project already exist. A careless `apply` could create copies of them, or replace the database. A Render-generated `SPIDY_DATA_KEY` would make every encrypted field unreadable.

## Decision

1. **Where.** `infra/terraform/`, with three providers, each pinned:
   - `render-oss/render ~> 1.9`;
   - `kislerdm/neon ~> 0.18`;
   - `supabase/supabase ~> 1.12`.

   The lock file is committed. The providers' resource schemas were read with `terraform providers schema`, not written from memory.
2. **What it describes is what runs today:**
   - one Render web service on the free plan, with the inline worker;
   - the Neon project on PostgreSQL 17, with its database and owner role named by variables so they can match the existing ones;
   - the env vars of `render.yaml`.

   Two options are off by default:
   - a Supabase project for object storage (ADR 0044);
   - a separate background worker, which is a paid plan on Render.
3. **No generated secrets.**
   - `SPIDY_DATA_KEY` and `SPIDY_JWT_SECRET` are sensitive variables that must be at least 32 characters long. They must be the existing values from their backups (W73). `render.yaml`'s `generateValue` is not copied.
   - The Supabase database password is write-only, so it never reaches the state.
4. **Guards:**
   - `prevent_destroy` on the Neon project and the Supabase project;
   - `auto_deploy = false`;
   - personal voice stays off (D-V2).
5. **Checks, none of which need an account:**
   - `terraform fmt -check`;
   - `terraform validate`;
   - `terraform test` with mocked providers (`tests/main.tftest.hcl`, 4 runs, all as plans). A plan cannot destroy anything, so the `prevent_destroy` guards never come into play in the tests.

   The CI job `terraform` runs them.
6. **Not applied.**
   - Nothing was planned against or applied to a real account.
   - The README gives the order for doing so: import the existing service and project, plan, then read the plan line by line.
   - It also notes that Terraform owns the whole set of env vars, and names the ones set by hand.
7. **State** stays local and ignored by git. The README asks for an encrypted remote backend with locking before anyone else uses it. That is the blueprint's "remote state in a locked storage container", not yet in place.

## Consequences

- **A reviewable record of the deployment exists**, checked on every CI run, and turning on Supabase or a separate worker is one variable. It cannot drift from the real accounts unnoticed only once someone runs `plan` with real credentials: that is the user's step.
- **It names settings that land later:** `SPIDY_OBJECT_STORE`, `SPIDY_SUPABASE_URL` and `SPIDY_SUPABASE_SERVICE_KEY` come with ADR 0044. They are only set when `enable_supabase_storage` is true.
- **DIS-21** records the difference from the blueprint: Terraform for Render, Neon and Supabase, not `azurerm`, and local state, not remote.
- **Not described here:**
  - Kafka and the split services (ADR 0046) run locally first, by the user's choice.
  - A Redis for the shared state (W74) is a new Render service; it can be added here when the user wants it.
