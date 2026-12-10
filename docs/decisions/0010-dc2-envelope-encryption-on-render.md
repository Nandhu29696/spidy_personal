# 0010. DC2 envelope encryption, with the key on Render

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "stay on Render and Neon, continue with encryption".
- **Phase:** 1
- **Follow-up:** the key backup and rotation procedure named under Consequences is ADR 0026.

## Context

The Phase 1 gate needs "no DC2 value readable in a database dump" (§24.4, §25.5). The blueprint's design (§10.4, §12.6):

- each household has a data key (DEK), wrapped by a product key in Key Vault;
- each value is stored as `<field>_enc` (AES-256-GCM) plus `<field>_hmac` for exact lookups;
- the scope is document numbers and non-user contact data.

Its target `personal.documents` table keeps `expiry_date` as a plain, indexed date, because the planner sorts and filters on it.

The user chose to stay on Render and Neon, so there is no Key Vault.

## Decision

1. **What is encrypted:**
   - `employee_documents.number` becomes `number_enc` (AES-256-GCM), `number_hmac` (HMAC-SHA-256 of household id and the normalised number) and `number_last4`;
   - `employees.phone` becomes `phone_enc`.
   The plaintext columns are **dropped** (migration `0005`).
   Dates stay plain, as in the blueprint's target table. That is a known gap against the gate's wording "numbers and dates"; see Consequences.
2. **Key hierarchy:**
   - one master secret, `SPIDY_DATA_KEY`, from the environment;
   - HKDF-SHA-256 derives two separate keys from it: the key-encryption key (KEK) and the lookup HMAC key;
   - each household gets a random 256-bit DEK, stored only wrapped (AES-256-GCM under the KEK, bound to the household id) in `companies.dek_wrapped`, with `dek_key_version = local-v1`.
3. **Binding.** Each ciphertext's associated data is household id + field name. A value copied into another household or another column fails to decrypt. Layout: version byte, 12-byte nonce, ciphertext and tag.
4. **One path in and out.** `app/household/sensitive.py` is the only code that reads or writes these fields. Plaintext exists only in memory, for:
   - the detail view;
   - the member list;
   - the export the owner approved.
   Lists show `number_last4` only. Model tools never see these values (DC4).
5. **Key storage on Render.** `render.yaml` generates `SPIDY_DATA_KEY` once (`generateValue`). The app refuses to start in production with the development placeholder (`check_data_key`). The key provider runs the same check, so migrations are covered too.
6. **Swappable provider.** `LocalKeyProvider` has two methods (`wrap`/`unwrap`, `hmac_key`). A Key Vault provider can replace it without changing the stored format, apart from `dek_key_version`.
7. **The migration encrypts existing rows.** On PostgreSQL it lifts FORCE RLS on the three tables only within its own transaction, because FORCE also hides rows from the owner that runs it. Its downgrade decrypts back into plaintext columns with the same key.

## Consequences

- **Losing `SPIDY_DATA_KEY` loses every encrypted value.** There is no Key Vault backup. The data is synthetic today, so the demo can be re-seeded. Before real data, the key needs a recorded backup and a rotation procedure (a new key version and re-wrapping the DEKs).
- **Crypto-shredding is possible:** deleting a household's `dek_wrapped` makes its encrypted fields unreadable. Member and account deletion (PM-15, PM-19) should use it.
- **Expiry dates are still plaintext.** If counsel or the gate requires dates to be encrypted too, the planner must decrypt per household in the application, and the date index goes away. That needs a decision before real data.
- **The existing Render service needs `SPIDY_DATA_KEY` before its next deploy.** `generateValue` applies when the Blueprint creates the variable. If the service already exists, add the variable in the Render dashboard (any random value of 32+ characters) before deploying. Without it the app refuses to start, and no data is touched. Auto-deploy is off.
- Tests: `backend/tests/test_fieldcrypt.py`, including a check that dumps every table and finds no plaintext number or phone.
