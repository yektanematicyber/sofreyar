# Safreyar Backend Security & Bug Audit (`docs/BUGS.md`)

Audit scope: Full backend (`auth`, `users`, `pantry`, `ingredients`, `suggestions`, `recipes`, `shopping`, `notifications`, `health`, `rate_limiter`, `database`, `migrations`, `app/llm/`, configuration/secrets).

Audit date: 2026-12-20  
Branch: `feature/unify-backend`

---

## Summary

| Severity | Found | Fixed in Branch | Open / Documented |
|---|---:|---:|---:|
| Critical | 0 | 0 | 0 |
| High | 5 | 5 | 0 |
| Medium | 5 | 0 (documented / boundary-scoped) | 5 |
| Low | 3 | 0 (documented) | 3 |
| Known Sprint 2 Issues (Resolved) | 5 | 5 | 0 |

---

## High Findings (All Verified with Failing Test First & Fixed)

### BUG-001
- **Severity:** High
- **Status:** Fixed (`22ad02a`)
- **File & Line:** `app/routers/pantry.py:193-224`
- **Description:** `POST /pantry/{item_id}/scan-expiry` read the entire uploaded file into memory (`image.file.read()`) *before* checking the 5 MB limit (memory DoS), raised raw `HTTPException` without `error_code`, and re-raised unhandled `ValueError` / OCR exceptions as raw 500 errors (previously printing stack traces to stdout).
- **How to reproduce:** Upload a >5 MB file, a `text/plain` file, or corrupted bytes with `Content-Type: image/jpeg` to `POST /pantry/{id}/scan-expiry`.
- **Proposed & Applied Fix:** Read at most `5 * 1024 * 1024 + 1` bytes, raise `AppException` / `BadRequestException` with `INVALID_REQUEST` (400) / `PAYLOAD_TOO_LARGE` (413) / `OCR_PROCESSING_FAILED` (500), and catch `ValueError` as 400 without leaking tracebacks. Covered by `tests/test_audit_security.py::test_bug001_scan_expiry_bounded_read_and_safe_error_codes`.

### BUG-002
- **Severity:** High
- **Status:** Fixed (`8d5060e`)
- **File & Line:** `app/dependencies.py:17-61`, `app/rate_limiter.py:94-98`
- **Description:** Authentication failures (`401`) and IP-based rate-limit rejections (`429`) raised raw `HTTPException` without `error_code`, breaking the standardized `{"detail", "error_code"}` contract expected by API clients.
- **How to reproduce:** Call `GET /users/me` without an `Authorization` header or trigger 6 failed `POST /auth/login` attempts and inspect the response JSON for `error_code`.
- **Proposed & Applied Fix:** Raise `AppException(401, ..., error_code="UNAUTHORIZED")` in `app/dependencies.py` and `RateLimitExceededException` (`429`, `error_code="RATE_LIMIT_EXCEEDED"`) in `app/rate_limiter.py`. Covered by `tests/test_audit_security.py::test_bug002_auth_401_and_ip_rate_limit_429_include_error_code`.

### BUG-003
- **Severity:** High
- **Status:** Fixed (`ec6f95c`)
- **File & Line:** `app/rate_limiter.py:107-115`
- **Description:** `RateLimiter.__call__` unconditionally trusted the client-supplied `X-Forwarded-For` header. Any attacker could rotate `X-Forwarded-For` on every request to completely bypass IP rate limiting on `/auth/login`, `/auth/register`, `/auth/forgot-password`, and `/auth/reset-password`.
- **How to reproduce:** Send 6 `POST /auth/login` requests from the same client with distinct `X-Forwarded-For: 203.0.113.<n>` headers; all 6 return `401` instead of `429`.
- **Proposed & Applied Fix:** Gate `X-Forwarded-For` parsing behind explicit `TRUST_PROXY_HEADERS=true` (default `false`); otherwise key strictly on `request.client.host`. Covered by `tests/test_audit_security.py::test_bug003_spoofed_x_forwarded_for_cannot_bypass_rate_limit`.

### BUG-004
- **Severity:** High
- **Status:** Fixed (`576f623`)
- **File & Line:** `app/routers/auth.py:264-295`
- **Description:** `POST /auth/reset-password` checked `reset_record.used_at is None`, ran slow bcrypt hashing (~150 ms), and then set `used_at = now` without row-level locking. Two concurrent requests with the same reset token both observed `used_at is None` and both succeeded (`[200, 200]`), violating single-use token guarantees (TOCTOU race condition).
- **How to reproduce:** Dispatch two concurrent `POST /auth/reset-password` requests with the exact same valid reset token against PostgreSQL.
- **Proposed & Applied Fix:** Lock the matching `password_reset_tokens` row with `SELECT ... FOR UPDATE` (`with_for_update()`) inside the transaction so strictly one concurrent request claims the token and the second sees `used_at IS NOT NULL` and receives `400 INVALID_RESET_TOKEN`. Covered by `tests/test_audit_security.py::test_bug004_concurrent_reset_password_only_allows_one_claim`.

### BUG-005
- **Severity:** High
- **Status:** Fixed (`52bd9a6`)
- **File & Line:** `app/schemas/pantry_item.py:29,57`, `app/schemas/shopping_list.py:20,37`
- **Description:** `quantity` fields only enforced `gt=0` without an upper bound or `allow_inf_nan=False`. Sending `1e20` to `POST /shopping-list` triggered an unhandled PostgreSQL `NumericValueOutOfRange` (`Numeric(10, 2)`) returning `500 DATABASE_ERROR`, and `"Infinity"` passed `gt=0` into `pantry_items`.
- **How to reproduce:** Send `POST /shopping-list` with `{"name": "برنج", "quantity": 1e20, "unit": "kg"}` or `POST /pantry` with `{"name": "شیر", "quantity": "Infinity", "unit": "l"}`.
- **Proposed & Applied Fix:** Enforce `gt=0, le=1_000_000, allow_inf_nan=False` on pantry and shopping-list create/update quantity fields. Covered by `tests/test_audit_security.py::test_bug005_huge_and_non_finite_quantities_rejected_with_422`.

---

## Medium Findings (Open — Documented with Proposed Fixes)

### BUG-006
- **Severity:** Medium
- **Status:** Open (outside allowed `app/main.py` edit boundary)
- **File & Line:** `app/main.py:41-47`
- **Description:** `CORSMiddleware` is configured with `allow_origins=["*"]` together with `allow_credentials=True`. Starlette reflects arbitrary `Origin` headers with credentials allowed, weakening cross-origin protection for browser clients.
- **How to reproduce:** Send any request with `Origin: https://evil.example` and inspect `Access-Control-Allow-Origin` and `Access-Control-Allow-Credentials` response headers.
- **Proposed Fix:** Load an explicit comma-separated `CORS_ALLOWED_ORIGINS` env variable (defaulting to local dev origins) and disable `allow_credentials` if wildcard `*` is used.

### BUG-007
- **Severity:** Medium
- **Status:** Open
- **File & Line:** `app/rate_limiter.py:77,137`
- **Description:** In-memory `RateLimiter.requests` and `UserRateLimiter.requests` dictionaries never prune expired keys when no Redis URL is configured. Under prolonged credential stuffing from rotating keys, memory usage grows unboundedly, and limits are not shared across multiple uvicorn workers.
- **How to reproduce:** Issue requests with thousands of distinct email values against `/auth/forgot-password` without `REDIS_URL` configured; inspect `len(forgot_rate_limiter.requests)`.
- **Proposed Fix:** Periodically evict keys whose timestamp lists become empty after cutoff filtering, and configure `REDIS_URL` for multi-worker deployments.

### BUG-008
- **Severity:** Medium
- **Status:** Open
- **File & Line:** `app/routers/auth.py:160`, `app/models/revoked_token.py`, `app/models/password_reset_token.py`
- **Description:** Expired rows in `revoked_tokens` and used/expired rows in `password_reset_tokens` are never purged, causing gradual table growth over time.
- **How to reproduce:** Call `/auth/logout` or `/auth/forgot-password` repeatedly and wait past `expires_at`; rows remain in both tables indefinitely.
- **Proposed Fix:** Add a scheduled maintenance task (`DELETE FROM revoked_tokens WHERE expires_at < NOW()` and `DELETE FROM password_reset_tokens WHERE expires_at < NOW()`).

### BUG-009
- **Severity:** Medium
- **Status:** Open
- **File & Line:** `app/auth.py:13-23`
- **Description:** `JWT_SECRET_KEY` is required (good), but its minimum entropy/length (e.g., `>= 32` bytes for HS256) and placeholder values (like `change-this-to-a-secure-random-secret-key`) are not rejected at startup.
- **How to reproduce:** Start the app with `JWT_SECRET_KEY=short`; startup succeeds with a weak signing secret.
- **Proposed Fix:** Validate `len(JWT_SECRET_KEY) >= 32` and reject known `.env.example` placeholder strings when `ENV=production`.

### BUG-010
- **Severity:** Medium
- **Status:** Open
- **File & Line:** `app/email_service.py:98-136`
- **Description:** `reset_token` and `username` are interpolated directly into HTML email templates without `html.escape()`. Currently mitigated by strict regex validation on `username` and URL-safe base64 on `reset_token`, but defense-in-depth escaping is missing.
- **How to reproduce:** Inspect `SMTPEmailSender.send_password_reset_email` and `send_username_reminder_email`.
- **Proposed Fix:** Wrap interpolated values with `html.escape(...)`.

---

## Low Findings (Open — Documented)

### BUG-011
- **Severity:** Low
- **Status:** Open (outside allowed `app/main.py` edit boundary)
- **File & Line:** `app/main.py:23`
- **Description:** Startup lifespan invokes `Base.metadata.create_all(bind=engine)`, which can silently create tables outside Alembic migration control in production.
- **How to reproduce:** Start uvicorn against an empty PostgreSQL database without running `alembic upgrade head`; tables appear without an `alembic_version` stamp.
- **Proposed Fix:** Remove `Base.metadata.create_all` from production lifespan and rely exclusively on `alembic upgrade head`.

### BUG-012
- **Severity:** Low
- **Status:** Open (historical, non-blocking)
- **File & Line:** `alembic/versions/fae8fef64966_replace_first_and_last_name_with_name.py`
- **Description:** Legacy already-applied Alembic migration uses `op.alter_column`, which is PostgreSQL-specific and not runnable on SQLite. Since the backend is now unified on PostgreSQL only (both production and tests), this no longer impacts any supported environment; per migration policy, already-applied revisions are never edited.

### BUG-013
- **Severity:** Low
- **Status:** Open (by design for expiry batches)
- **File & Line:** `app/models/pantry_item.py:24-27`
- **Description:** `pantry_items.quantity` uses SQL `Float` instead of `Numeric(10, 2)`, and `(user_id, ingredient_id)` has no unique constraint (allowing multiple batches of the same ingredient with separate expiry dates).
- **Proposed Fix:** Keep multiple batches per expiry date if desired; consider a future migration to `Numeric(10, 2)` if exact decimal arithmetic is needed.

---

## Previously Reported Known Sprint 2 Issues (Now Resolved)

All five previously reported Sprint 2 issues have been resolved on `feature/unify-backend`:

1. **Missing double-tap lock on `/suggestions`** — **Resolved (`ef95f39`)** in `app/routers/suggestions.py` via ref-counted per-`(user_id, cache_hash)` `asyncio.Lock` with post-lock cache re-check.
2. **Rate limit checked before cache lookup** — **Resolved (`ef95f39`)** in `app/routers/suggestions.py`; cache lookup now runs before `suggestions_rate_limiter.check()`, so cache hits never consume quota.
3. **Duplicate timeouts and transport retries in Gemini client** — **Resolved (`2b7b929`)** in `app/llm/gemini_client.py`; single `httpx.Timeout`, `AsyncHTTPTransport(retries=0)`, and `ConnectError` transport retry removed.
4. **Missing overall deadline on `/suggestions`** — **Resolved (`ef95f39`)** in `app/routers/suggestions.py`; overall `43.0`s deadline (`SUGGESTIONS_OVERALL_DEADLINE_SECONDS`) mapped to `504 LLM_TIMEOUT`.
5. **Missing prompt-injection protection** — **Resolved (`6df4848`)** in `app/llm/prompts.py`; pantry items serialized as JSON inside `<PANTRY_DATA_JSON>...</PANTRY_DATA_JSON>`, stripped of control characters, truncated to 60 characters, and explicitly marked as untrusted data in `SYSTEM_PROMPT`.

---

## Authorization (IDOR) Verification Matrix

All **14** endpoints accepting a resource ID are verified in `tests/test_audit_security.py::test_idor_every_id_route_returns_404_for_other_user` to strictly filter by `current_user.id` and return `404`:

- `PATCH /pantry/{item_id}` → `404 PANTRY_ITEM_NOT_FOUND`
- `DELETE /pantry/{item_id}` → `404 PANTRY_ITEM_NOT_FOUND`
- `POST /pantry/{item_id}/scan-expiry` → `404 PANTRY_ITEM_NOT_FOUND`
- `POST /suggestions` (`pantry_item_ids`) → `404 PANTRY_ITEM_NOT_FOUND`
- `GET /recipes/{recipe_id}` → `404 RECIPE_NOT_FOUND`
- `GET /recipes/{recipe_id}/pdf` → `404 RECIPE_NOT_FOUND`
- `POST /shopping-list/from-recipe` → `404 RECIPE_NOT_FOUND`
- `PATCH /shopping-list/{item_id}` → `404 SHOPPING_ITEM_NOT_FOUND`
- `DELETE /shopping-list/{item_id}` → `404 SHOPPING_ITEM_NOT_FOUND`
- `PATCH /notifications/{notification_id}/read` → `404 NOTIFICATION_NOT_FOUND`
- `DELETE /users/me/allergies/{allergy_id}` → `404 ALLERGY_NOT_FOUND`
- `POST /users/me/saved-recipes` → `404 RECIPE_NOT_FOUND`
- `DELETE /users/me/saved-recipes/{recipe_id}` → `404 SAVED_RECIPE_NOT_FOUND`
- `GET /health/meal-plans/{plan_id}` → `404 MEAL_PLAN_NOT_FOUND`
