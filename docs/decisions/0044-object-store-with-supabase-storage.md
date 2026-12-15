# 0044. An object store with a Supabase Storage driver; objects encrypted before upload

- **Status:** Accepted (11 Dec 2026). The user's request of 11 Dec 2026, which chose Supabase for storage only: Neon stays the database, and only free tiers are used. Tracker item W76. It also gives W52 (blob storage for scans) a driver to use.
- **Phase:** 1 (foundation). Blueprint references: §9 (Blob storage in UAE North), §12.6 (encryption), §10.9 (erasure).

## Context

- Personal voice keeps encrypted objects: consent clips and takes (ADR 0041, ADR 0042). The only store was a local folder, which a Render free service loses on every deploy, because its disk is ephemeral.
- The blueprint's store is Azure Blob in UAE North, behind Key Vault. The user stays on Render and Neon, and asked for Supabase.

## Decision

1. **Two layers.**
   - `app/core/objects.py` holds raw object backends. A backend stores bytes under a key and knows nothing else: put, get, exists, delete, delete a prefix.
   - `app/voice/store.py` keeps the encryption: `EncryptedStore` seals each object with the owner's voice key before the backend sees it. The scheme is unchanged from ADR 0041: AES-256-GCM with the object's key as associated data.
   - Whoever runs the backend holds ciphertext only. The keys stay wrapped by `SPIDY_DATA_KEY` in the database.
2. **Backends.**
   - `LocalBackend` is the previous folder behaviour, still refusing a folder inside the repository.
   - `SupabaseBackend` uses Supabase Storage over its REST API (`/storage/v1`) with the project's service key:
     - the bucket (`SPIDY_SUPABASE_BUCKET`, default `spidy-objects`) is created **private** on first use, and a bucket found public is refused;
     - uploads overwrite (`x-upsert`);
     - deleting a prefix walks the listing page by page, because Storage has no recursive delete;
     - a legacy `service_role` JWT is sent as `apikey` and as a bearer token, a new `sb_secret_` key as `apikey` only;
     - an http URL is refused, except for a local test server.
3. **Choosing a backend.** `SPIDY_OBJECT_STORE` is `local` (the default, using the folder `SPIDY_VOICE_STORE_DIR`) or `supabase` (`SPIDY_SUPABASE_URL`, `SPIDY_SUPABASE_SERVICE_KEY`). Terraform sets the three Supabase variables when `enable_supabase_storage` is on (ADR 0043).
4. **Failing closed.**
   - If the store cannot be reached or refuses a request, the route answers `503 object_store_unavailable` and commits nothing. A consent whose clip was not stored leaves no record.
   - A half-configured Supabase setting (no key) is `503 voice_store_unconfigured`, as no store is.
   - Error messages carry the HTTP status, never the key or the body.
5. **All store calls are async** now: withdrawal, take deletion, the L3 voice deletion and the account purge (ADR 0032) await them. Erasing many takes is one batch delete.

## Consequences

- **What it gives.** With Supabase on, voice objects survive Render deploys, and the account purge erases them from Supabase.
- **Not yet run against Supabase.** The driver is tested against an in-process fake of the Storage routes (`tests/test_object_store.py`): pagination, a private bucket, an outage, an error status, a wrong key, and the voice flow end to end. It has not been run against a real Supabase project. That needs a free project and its service key from the user.
- **Update, 11 Dec 2026: run against the user's Supabase project.** The user put the project's URL, secret key and bucket name in `backend/.env`, under Supabase's own names (`SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_S3_BUCKET_NAME`), which the settings now accept as well as ours. With `SPIDY_OBJECT_STORE` unset, the store is Supabase when the URL and key are both set, else local. The named bucket did not exist; the driver created it private. A synthetic object was stored, read back, found, and deleted with its prefix; the bucket was left empty. The project's other bucket `spidy-personal` is public, so the driver would refuse it. Tests are pinned to the local store, whatever `.env` says.
- **Region.** Supabase has no UAE region, so the objects would sit abroad, encrypted, with their keys held on Render, which is itself outside the UAE. This is DIS-22. It is acceptable only while the data is synthetic (the data gate, W59).
- **Document scans** (W52) can use the same backends. Keeping scan photos is still not built: the consent "Keep document photos" stays "Not available yet".
