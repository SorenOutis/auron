# Auron — Phase 9 Production Readiness & Release Checklist

## 1. Security & Access Control
- Public registration (`/api/auth/register`) creates `student` accounts only (`extra="forbid"` rejects `role`/`status` fields).
- Email verification tokens and password reset tokens are stored strictly as SHA-256 hashes in `auth_tokens` with expiry and single-use `used_at` tracking.
- Password resets and account suspensions increment `users.token_version`, revoking all active session cookies immediately.
- Provider credentials (`/api/providers*`) and platform operations (`/api/admin/*`) are restricted to `AdminUser`. Students execute workflows via platform-managed admin providers without ever seeing API keys.
- All user-owned resources (projects, library sources, project sources, literature matrix, documents, versions, chunks, statistics analyses, defense sessions) enforce ownership and return `404` for cross-account IDs.
- Document uploads enforce a 10 MB size cap, allowlisted extensions (`.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.xlsx`), magic-byte signature validation, and server-generated UUID filenames under `AURON_STORAGE_DIR` outside the public web root.
- Retrieved document passages are wrapped in `<untrusted_evidence_data>` delimiters via `wrap_untrusted_evidence()`.

## 2. Production Environment Checklist
- Set `AURON_ENV=production` (enables `Secure` HttpOnly cookies and fail-fast secret checks).
- Provide strong, unique secrets: `AURON_SECRET_KEY` (Fernet key), `AURON_JWT_SECRET`, `AURON_ADMIN_PASSWORD_HASH`, and `POSTGRES_PASSWORD`.
- Serve behind HTTPS with nginx overwriting `X-Forwarded-For` (`$remote_addr`) or properly configured `real_ip` directives.
- Set `PUBLIC_BASE_URL` to the production HTTPS origin for verification and reset links.
- Configure `AURON_DAILY_TOKEN_CAP` and `AURON_STORAGE_DIR` (mounted on a persistent private volume or S3-compatible bucket).
- Replace `LogEmailSender` with a verified SMTP/API email adapter before opening public registration.

## 3. Backup & Restore Procedure
```bash
# PostgreSQL backup
pg_dump -Fc -U "$AURON_DB_USER" -d "$AURON_DB_NAME" > "auron-$(date -u +%Y%m%d).dump"

# PostgreSQL restore (into clean target DB)
pg_restore --clean --if-exists -U "$AURON_DB_USER" -d "$AURON_DB_NAME" auron-YYYYMMDD.dump

# Private uploads volume backup
tar -czf "auron-uploads-$(date -u +%Y%m%d).tar.gz" -C /path/to/data uploads
```
Always back up `AURON_SECRET_KEY` separately in a secure secret manager; losing it prevents decrypting stored provider credentials.

## 4. Release Gate Verification
- [x] Alembic migrations `0001_initial` → `0016_statistics_and_defense` apply cleanly on PostgreSQL 17.
- [x] All backend offline, integration, and coverage floor checks pass in CI.
- [x] Frontend Vitest, TypeScript (`tsc -b`), and Vite production build pass in CI.
- [x] Docker image build & Compose E2E smoke test pass in CI.
- [ ] Configure real SMTP/transactional email provider before public student launch.
- [ ] Conduct legal/privacy review (Philippine Data Privacy Act / minor consent if applicable) and staging restore drill.
