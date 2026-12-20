# Safreyar Backend Spec Checklist Audit (Sprints 1–4)

**Audited commit:** `9c7932d` (`main`)
**Test baseline:** `124 passed, 1 skipped` (`test_live_postgres_integration_if_configured`, skipped when `TEST_DATABASE_URL` is unset), `0 failed`.

## Summary Counts

| Section | Total | ✅ Done | ⚠️ Partial | ❌ Missing |
|---|---:|---:|---:|---:|
| Sprint 1: Auth, Pantry, Ingredients, DB | 20 | 10 | 10 | 0 |
| Sprint 2: Meal Suggestions (Gemini) | 23 | 10 | 7 | 6 |
| Sprint 3: Shopping List | 10 | 10 | 0 | 0 |
| Sprint 4: Recovery, Profile, Health, Audit | 25 | 13 | 3 | 9 |
| Contract & Delivery | 4 | 1 | 3 | 0 |
| **Total** | **82** | **44** | **23** | **15** |

> **Global Note on Error Envelope:** The existing codebase (`app/main.py:50-89`), `API_CONTRACT.md`, all tests, and the Android client currently use `{"detail": "...", "error_code": "..."}` rather than `{"error": {"code": "...", "message": "..."}}`. Changing this envelope requires modifying `app/main.py` exception handlers and confirming breaking-change impact on the Android app.

---

## Sprint 1: Auth, Pantry, Ingredients, Database

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S1-01 | FastAPI structure with `routers/`, `schemas/`, `models/`, `services/`, `tests/` | ✅ | `app/routers/`, `app/schemas/`, `app/models/`, `app/services/`, `tests/` | Complete 3-tier structure in place. |
| S1-02 | PostgreSQL connection from `DATABASE_URL`, SQLite for tests | ✅ | `app/database.py:10-18`, `tests/conftest.py:5,34-54` | Production reads `.env` `DATABASE_URL`; tests run isolated on SQLite in-memory with `PRAGMA foreign_keys=ON`. |
| S1-03 | Alembic configured; initial migration upgrades & downgrades cleanly on SQLite & PostgreSQL | ⚠️ | `alembic/env.py:1-58`, `alembic/versions/b9e46873d101_initial_schema.py:20-38`, `alembic/versions/fae8fef64966_replace_first_and_last_name_with_name.py:33-80` | `b9e46873d101` works, but full `upgrade head` on SQLite fails at `fae8fef64966` (`op.alter_column` without `batch_alter_table`, and PostgreSQL-specific `SPLIT_PART`/`POSITION` in downgrade). |
| S1-04 | Models `User`, `Ingredient`, `PantryItem` with FKs & `PantryItem.user_id` cascade | ⚠️ | `app/models/user.py:15-92`, `app/models/ingredient.py`, `app/models/pantry_item.py:18-22`, `alembic/versions/4f546f9876c1_add_ingredients_and_pantry.py:42` | `PantryItem.user_id` lacks DB-level `ondelete="CASCADE"` (currently compensated manually in `app/services/user_service.py:76`). |
| S1-05 | Unique constraints: `users.email` & `users.username` case-insensitive | ⚠️ | `app/models/user.py:23-35`, `app/routers/auth.py:50,66-70`, `app/services/user_service.py:35-55` | Case-insensitivity is enforced in app logic (`lower()` / `func.lower()`), but DB unique indexes are plain column indexes rather than functional `LOWER(...)` unique indexes. |
| S1-06 | `POST /auth/register` with `{name, username, email, password}`, bcrypt, returns `201 {access_token, user}` | ⚠️ | `app/routers/auth.py:47-105`, `app/schemas/auth.py:17-37`, `tests/test_auth.py::test_register_success` | Hashes with bcrypt & returns `201`, but `username` is optional (not required) and response returns `UserResponse` directly instead of `{access_token, user}` (breaking change for existing Android client if altered). |
| S1-07 | Registration errors: `409 USERNAME_TAKEN` & `409 EMAIL_TAKEN` as separate codes | ⚠️ | `app/routers/auth.py:57-70`, `app/exceptions.py:124-130` | `409 USERNAME_TAKEN` is implemented, but duplicate email raises plain `HTTPException(409)` without `error_code="EMAIL_TAKEN"`. |
| S1-08 | Username rules: 3–20 chars, lowercase English letters, digits, `_`, `.` | ✅ | `app/schemas/auth.py:6-14`, `tests/test_profile.py::test_username_update_validation_and_case_insensitive_conflict` | Regex `^[a-z0-9_.]{3,20}$` enforced on registration and username update. |
| S1-09 | `POST /auth/login` returns `{access_token, token_type}`; wrong creds → `401 INVALID_CREDENTIALS` same message | ⚠️ | `app/routers/auth.py:108-127`, `tests/test_auth.py::test_login_success`, `test_login_wrong_password` | Uses identical message for unknown email & wrong password, but raises plain `HTTPException(401)` without `error_code="INVALID_CREDENTIALS"`. |
| S1-10 | JWT with expiry; bad signature, expired token, deleted user rejected with `401` | ⚠️ | `app/auth.py:41-64`, `app/dependencies.py:14-60`, `tests/test_auth.py::test_get_current_user_with_invalid_token`, `tests/test_profile.py::test_delete_account_requires_password_and_cascades` | Implementation handles all 3 cases, but dedicated tests for expired JWT and tampered signature are missing. |
| S1-11 | Auth dependency used on every protected route | ✅ | `app/dependencies.py:14-60`, all protected routers (`auth.py`, `pantry.py`, `suggestions.py`, `recipes.py`, `shopping.py`, `notifications.py`, `users.py`) | Every protected endpoint depends on `get_current_user`. |
| S1-12 | `GET /users/me` returns `{id, name, username, email}` and never password hash | ✅ | `app/routers/users.py:40-42`, `app/schemas/user.py:9-16`, `tests/test_profile.py::test_profile_get_patch_name_and_never_returns_password_hash` | Verified `hashed_password` and `password` absent from response. |
| S1-13 | Repeatable seed script for base ingredients | ✅ | `app/seed.py:7-160` | Seeds 105 Persian ingredients idempotently by skipping existing names. |
| S1-14 | `GET /ingredients?q=&limit=` autocomplete normalizing Persian/Arabic letters, ZWNJ, spaces | ⚠️ | `app/routers/ingredients.py:12-24`, `tests/test_ingredients.py` | Route is `/ingredients/search` (not `/ingredients`), and uses raw `ILIKE` without Persian/Arabic/ZWNJ/space normalization. |
| S1-15 | `GET /pantry` returns only current user's items | ✅ | `app/routers/pantry.py:46-69`, `tests/test_pantry.py::test_list_pantry_items`, `test_user_cannot_access_another_users_item` | Filtered strictly by `PantryItem.user_id == current_user.id`. |
| S1-16 | `POST /pantry` with `{name, quantity, unit, expiry_date?}`, `unit` in `g, kg, ml, l, piece`, returns `201` | ⚠️ | `app/routers/pantry.py:26-43`, `app/schemas/pantry_item.py:8-12`, `tests/test_pantry.py::test_create_pantry_item` | Returns `201`, but takes `ingredient_id` (not `name`) and `unit: str` does not enforce `g, kg, ml, l, piece` (note: Android `PantryRequestDto` sends `ingredient_id`). |
| S1-17 | `PATCH /pantry/{id}` & `DELETE /pantry/{id}` (`204`); other user's id → `404` | ✅ | `app/routers/pantry.py:72-116`, `tests/test_pantry.py::test_update_pantry_item`, `test_delete_pantry_item`, `test_user_cannot_access_another_users_item` | Enforced via `get_user_item` filtering by `user_id`. |
| S1-18 | `quantity` Numeric or validated `> 0`; `expiry_date` `YYYY-MM-DD` | ✅ | `app/schemas/pantry_item.py:10-18` | `quantity: float = Field(gt=0)` and `expiry_date: date | None` validated by Pydantic V2. |
| S1-19 | Swagger shows every endpoint and error code | ⚠️ | `app/main.py:34-99` | All active endpoints appear in `/docs`, but per-route error codes (`responses={...}`) are not documented in OpenAPI specs and error schema is `{"detail", "error_code"}`. |
| S1-20 | Pytest covers register, login, pantry CRUD, cross-user access | ✅ | `tests/test_auth.py`, `tests/test_pantry.py` | Full coverage passing. |

---

## Sprint 2: Meal Suggestions (Gemini)

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S2-01 | `app/llm/interface.py` defines models, exceptions, `LLMService.generate_recipes` returning 3 recipes | ⚠️ | `app/llm/interface.py:7-51` | All types/exceptions exist, but contract intentionally allows 1–3 validated recipes (adaptive fallback) rather than strictly 3. |
| S2-02 | `FakeLLMService` returns 3 valid Persian recipes | ✅ | `app/llm/fake.py:799-902`, `tests/llm/test_contract.py::test_fake_llm_service_returns_three_recipes` | Passes shared validator and returns 3 Persian recipes when pantry allows. |
| S2-03 | `get_llm_service()` reads `LLM_MODE=fake|real`; `real` returns Gemini | ✅ | `app/llm/factory.py:21-60`, `tests/llm/test_contract.py::test_factory_returns_fake_by_default`, `test_factory_returns_real_when_configured` | Gemini is the sole real provider. |
| S2-04 | Gemini client reads key, model, timeout from env; no hardcoded key; `.env.example` updated | ✅ | `app/llm/config.py:5-33`, `app/llm/gemini_client.py:152-160`, `.env.example:29-35` | Uses `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_BASE_URL`, `LLM_TIMEOUT_SECONDS`. |
| S2-05 | No hidden SDK retries and single timeout mechanism | ⚠️ | `app/llm/gemini_client.py:95-99,200-245` | Uses raw `httpx.AsyncClient` (no SDK retries), **but** has both `httpx.Timeout` AND `asyncio.wait_for` (duplicate timeouts), plus a transport retry on `ConnectError`. |
| S2-06 | Prompt sorts items by soonest expiry; days-until-expiry computed in Python | ✅ | `app/llm/prompts.py:102-135`, `tests/llm/test_gemini_client.py::test_build_user_prompt_prioritizes_expiry` | Deterministic Python date diff and sort. |
| S2-07 | Pantry names passed as JSON inside explicit delimiters, max 60 chars, control chars stripped; system prompt states data-not-instructions | ❌ | `app/llm/prompts.py:36-159` | Pantry items are interpolated as plain bullet text without JSON delimiters, 60-char truncation, control-char stripping, or prompt-injection guard. |
| S2-08 | Pydantic validation for exactly 3 recipes; one retry then `LLMInvalidResponse` | ⚠️ | `app/llm/gemini_client.py:44-75,456-565`, `tests/llm/test_gemini_client.py::test_gemini_malformed_json_retry_succeeds`, `test_gemini_two_failures_raises_llm_invalid_response` | Pydantic validation + 1 retry + `LLMInvalidResponse` work, but accepts 1–3 recipes instead of strictly 3. |
| S2-09 | Truncated output (`finishReason == MAX_TOKENS`) triggers retry & rejects truncated JSON | ✅ | `app/llm/gemini_client.py:474-478,517-520`, `tests/llm/test_gemini_client.py::test_gemini_max_tokens_triggers_retry_and_never_accepts_truncated_json` | Verified with unit test. |
| S2-10 | Logs contain token counts & latency only, never raw responses or user ingredients | ✅ | `app/llm/gemini_client.py:404-412`, `app/llm/telemetry.py:47-74`, `tests/llm/test_gemini_client.py::test_gemini_telemetry_logging_and_free_vs_paid_tier_pricing` | Telemetry logs only metadata/tokens/latency. |
| S2-11 | `POST /suggestions` with `{meal_type?, servings?}` defaults `lunch` and `2`, `servings` 1..8 | ⚠️ | `app/schemas/recipe.py:9-20` | `meal_type` has no default `"lunch"` (required), and `servings` has `gt=0` without upper bound `le=8`. |
| S2-12 | Request body accepts `pantry_item_ids?` and `refresh?`; both in `API_CONTRACT.md` | ⚠️ | `app/schemas/recipe.py:21-30`, `API_CONTRACT.md:286-378` | `refresh` exists in schema (`exclude_titles` too), but `pantry_item_ids` is missing and neither is documented in `API_CONTRACT.md`. |
| S2-13 | Only current user's pantry read; empty selection returns `400 EMPTY_PANTRY` | ✅ | `app/routers/suggestions.py:72-97`, `tests/test_suggestions.py::test_suggestions_empty_pantry_returns_400`, `test_suggestions_user_isolation` | Also filters expired items deterministically. |
| S2-14 | Recipes stored in `recipes` (`payload` JSON) and `suggestion_cache` used | ⚠️ | `app/models/recipe.py:15-50`, `app/services/recipe_cache.py:31-202` | Recipes are stored with JSON/JSONB fields and `cache_hash` on `recipes`, rather than a separate `suggestion_cache` table. |
| S2-15 | Cache key hashes sorted items, meal type, servings; 24h TTL; `refresh: true` skips cache | ✅ | `app/services/recipe_cache.py:31-85,130-158`, `app/routers/suggestions.py:112-130`, `tests/test_suggestions.py::test_recipe_cache_hit_on_identical_request`, `test_suggestions_refresh_and_exclude_titles_bypasses_cache_and_varies_results` | Deterministic SHA-256 hash including model, prompt version, rules version, quantities, units, and expiry dates. |
| S2-16 | Cache hits do NOT consume rate-limit quota (limit checked right before real LLM call) | ❌ | `app/routers/suggestions.py:69,120-150` | `suggestions_rate_limiter.check(current_user.id)` runs at line 69 **before** cache lookup at line 123. |
| S2-17 | Double-tap protection: per-`(user, key)` lock with cache re-check inside lock | ❌ | `app/routers/suggestions.py:111-225` | No per-`(user, cache_hash)` async lock; concurrent identical requests invoke Gemini twice. |
| S2-18 | Overall deadline ~43s around LLM call mapped to `504 LLM_TIMEOUT` | ❌ | `app/routers/suggestions.py:155-170`, `app/llm/config.py:21-25` | Default timeout is `60s` per attempt with no overall ~43s deadline across initial + retry attempt. |
| S2-19 | Single timeout (client level), no `asyncio.wait_for` wrapping already-timed-out client call | ❌ | `app/llm/gemini_client.py:97,211-218` | Both `httpx.Timeout` and `asyncio.wait_for` are active simultaneously. |
| S2-20 | Rate limit: 10 real calls/hour/user configurable; `429 RATE_LIMIT_EXCEEDED` + `Retry-After` | ⚠️ | `app/rate_limiter.py:128-197`, `tests/test_suggestions.py::test_suggestions_rate_limiter_blocks_excess` | Returns `429 RATE_LIMIT_EXCEEDED` + `Retry-After`, but default window is `60`s instead of `3600`s (1 hour) and counts cache hits (S2-16). |
| S2-21 | Error codes match contract (`EMPTY_PANTRY`, `LLM_TIMEOUT`, `INVALID_LLM_RESPONSE`, `LLM_PROVIDER_ERROR`, `RATE_LIMIT_EXCEEDED`) | ✅ | `app/exceptions.py:21-75`, `tests/test_suggestions.py:315-420,717-747` | All 5 error codes implemented and verified. |
| S2-22 | `GET /recipes/{id}` owner only; `404 RECIPE_NOT_FOUND` otherwise | ✅ | `app/routers/recipes.py:21-54`, `tests/test_suggestions.py::test_recipe_ownership_isolation`, `test_recipe_not_found` | Strictly filtered by `Recipe.user_id == current_user.id`. |
| S2-23 | Prompt-injection and concurrency tests exist and pass with `FakeLLMService` | ❌ | `tests/` | No prompt-injection or concurrent double-tap tests exist yet. |

---

## Sprint 3: Shopping List

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S3-01 | `shopping_items` table (`user_id` cascade, `normalized_name`, `quantity` Numeric, `unit`, `is_checked`, `source_recipe_id` `SET NULL`, timestamps) + migration w/ downgrade | ✅ | `app/models/shopping_item.py:18-61`, `alembic/versions/c3a1d8e4f902_add_shopping_items_table.py:21-71` | Complete with downgrade. |
| S3-02 | `UNIQUE(user_id, normalized_name)` mapped to `409 SHOPPING_ITEM_EXISTS` | ✅ | `app/models/shopping_item.py:55-60`, `app/services/shopping_service.py:76-80,117-121`, `tests/test_shopping_list.py::test_normalization_and_duplicate_conflicts` | Verified for create and rename conflicts. |
| S3-03 | `GET /shopping-list?include_checked=` (default true), unchecked first | ✅ | `app/routers/shopping.py:37-44`, `app/services/shopping_service.py:25-39`, `tests/test_shopping_list.py::test_create_list_ordering_and_update_shopping_items` | Ordered by `is_checked ASC, created_at ASC, id ASC`. |
| S3-04 | `POST /shopping-list` `{name, quantity?, unit?}` `201`; quantity requires unit or both null | ✅ | `app/routers/shopping.py:47-54`, `app/schemas/shopping_list.py:18-32`, `tests/test_shopping_list.py::test_quantity_unit_pairing_validation` | Validated on both create and patch. |
| S3-05 | `PATCH /shopping-list/{id}` changes only sent fields; `404` for other users | ✅ | `app/routers/shopping.py:114-122`, `app/services/shopping_service.py:85-123`, `tests/test_shopping_list.py::test_user_cannot_access_another_users_shopping_items` | Uses `model_dump(exclude_unset=True)`. |
| S3-06 | `DELETE /shopping-list/{id}` (`204`) & `DELETE /shopping-list/checked` (`{deleted}`) | ✅ | `app/routers/shopping.py:104-132`, `tests/test_shopping_list.py::test_delete_single_and_delete_checked` | Verified. |
| S3-07 | `POST /shopping-list/from-recipe` `{recipe_id}`, missing only, `{added, skipped}`, 1 tx, `404 RECIPE_NOT_FOUND`, no LLM | ✅ | `app/routers/shopping.py:57-65`, `app/services/shopping_service.py:151-210`, `tests/test_shopping_list.py::test_from_recipe_adds_missing_skips_existing_and_checks_ownership` | Single transaction, zero LLM calls. |
| S3-08 | Normalization tests cover Arabic/Persian, ZWNJ, spaces, Latin case | ✅ | `tests/test_shopping_list.py:150-186` | All 4 normalization dimensions tested. |
| S3-09 | Deleting a recipe sets `source_recipe_id` to null and keeps item | ✅ | `tests/test_shopping_list.py::test_deleting_recipe_sets_source_recipe_id_to_null` | Verified with SQLite `PRAGMA foreign_keys=ON`. |
| S3-10 | Pytest covers all of S3-01..S3-09 | ✅ | `tests/test_shopping_list.py` | All 9 tests passing. |

---

## Sprint 4: Home, Profile, Account Recovery, Health, Audit

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S4-01 | `POST /auth/forgot-password` generic `200` regardless of email existence | ✅ | `app/routers/auth.py:173-199`, `tests/test_account_recovery.py::test_forgot_password_identical_response_and_hashed_storage` | Identical response body for registered and unknown emails. |
| S4-02 | Reset token random, stored only as SHA-256 hash, 30m TTL, single-use, never returned | ✅ | `app/auth.py:16-18,67-74`, `app/models/password_reset_token.py`, `tests/test_account_recovery.py`, `tests/test_auth.py::test_reset_password_cannot_reuse_token` | Verified no token in HTTP response or logs. |
| S4-03 | `POST /auth/reset-password`, invalid/expired/used → `400 INVALID_RESET_TOKEN`, same password rules | ✅ | `app/routers/auth.py:202-243`, `app/schemas/auth.py:66-68`, `tests/test_account_recovery.py::test_reset_password_expired_token_rejected`, `tests/test_auth.py::test_reset_password_invalid_token`, `test_reset_password_short_password` | Also revokes all active JWT sessions via `token_version`. |
| S4-04 | `POST /auth/forgot-username` generic `200`, emailed, never in response | ✅ | `app/routers/auth.py:246-263`, `tests/test_account_recovery.py::test_forgot_username_generic_response_and_no_leak` | Verified. |
| S4-05 | `EmailSender` interface with `Fake` for tests | ✅ | `app/email_service.py:18-55,140-146`, `tests/conftest.py:72-91` | Zero real email calls in tests. |
| S4-06 | Rate limit on recovery endpoints per email and per IP | ✅ | `app/rate_limiter.py:80-118`, `app/routers/auth.py:175-182,205-230,248-255`, `tests/test_account_recovery.py::test_recovery_rate_limit_per_email_across_different_ips` | Verified across different `X-Forwarded-For` IPs for the same email. |
| S4-07 | `PATCH /users/me` changes `name` only | ✅ | `app/routers/users.py:45-51`, `app/schemas/user.py:19-30`, `tests/test_profile.py::test_profile_get_patch_name_and_never_returns_password_hash` | `extra="forbid"` rejects other fields. |
| S4-08 | `PATCH /users/me/username` validation & `409 USERNAME_TAKEN` | ✅ | `app/routers/users.py:54-60`, `app/services/user_service.py:35-55`, `tests/test_profile.py::test_username_update_validation_and_case_insensitive_conflict` | Verified. |
| S4-09 | `POST /users/me/password`, wrong current password → `400 INVALID_CREDENTIALS` | ✅ | `app/routers/users.py:63-70`, `app/services/user_service.py:58-68`, `tests/test_profile.py::test_change_password_and_session_invalidation` | Verified. |
| S4-10 | `DELETE /users/me` with password confirmation; cascades to pantry, recipes, shopping list, health data, saved recipes | ⚠️ | `app/routers/users.py:73-79`, `app/services/user_service.py:71-78`, `tests/test_profile.py::test_delete_account_requires_password_and_cascades` | Works for all existing tables; health tables (`user_health_profiles`, `meal_plans`) not created yet. |
| S4-11 | `POST /auth/logout` revokes current token | ✅ | `app/routers/auth.py:130-163`, `app/dependencies.py:38-45`, `tests/test_account_recovery.py::test_logout_revokes_only_current_token` | Revokes current `jti` without invalidating other sessions. |
| S4-12 | `user_allergies` table + `GET/POST/DELETE /users/me/allergies/{id}`; duplicate normalized → `409` | ✅ | `app/models/user_allergy.py`, `app/routers/users.py:82-104`, `tests/test_profile.py::test_allergies_normalization_double_submit_and_idor` | Verified. |
| S4-13 | `saved_recipes` table (`UNIQUE(user_id, recipe_id)`) + `GET/POST/DELETE`; other user's recipe → `404` | ✅ | `app/models/saved_recipe.py`, `app/routers/users.py:107-129`, `tests/test_profile.py::test_saved_recipes_ownership_double_submit_and_delete` | Verified. |
| S4-14 | `GET/PATCH /users/me/notification-preferences` (`expiry_alert_enabled`, `days_before_expiry` 1..7 default 3) | ✅ | `app/models/notification_preference.py`, `app/routers/users.py:132-157`, `tests/test_profile.py::test_notification_preferences_defaults_and_validation` | Preferences only; no sending logic. |
| S4-15 | `user_health_profiles` table (cascade) with height 100–250, weight 30–300, enums | ❌ | — | Not implemented yet (`feature/health`). |
| S4-16 | `GET /health/profile` & `PUT /health/profile` with clear `400` errors | ❌ | — | Not implemented yet (`feature/health`). |
| S4-17 | `GET /health/bmi` formula, 1-decimal rounding, boundaries 18.5/25/30, `404 HEALTH_PROFILE_MISSING` | ❌ | — | Not implemented yet (`feature/health`). |
| S4-18 | `POST /health/meal-plan` via Gemini `LLMService`, allergies in prompt, fixed Pydantic schema, 1 retry | ❌ | — | Not implemented yet (`feature/health`). |
| S4-19 | `meal_plans` table + `GET /health/meal-plans` & `GET /health/meal-plans/{id}` (404 if not owned) | ❌ | — | Not implemented yet (`feature/health`). |
| S4-20 | Every meal-plan response includes fixed Persian disclaimer | ❌ | — | Not implemented yet (`feature/health`). |
| S4-21 | Meal-plan rate limit (e.g. 3/day/user, configurable) | ❌ | — | Not implemented yet (`feature/health`). |
| S4-22 | `docs/BUGS.md` full security & quality audit report | ❌ | — | Not created yet (`fix/backend-audit`). |
| S4-23 | IDOR tests for every route taking an id | ⚠️ | `tests/test_pantry.py`, `test_suggestions.py`, `test_shopping_list.py`, `test_notifications.py`, `test_profile.py` | Missing IDOR tests for `/pantry/{item_id}/scan-expiry` and upcoming `/health/meal-plans/{id}`. |
| S4-24 | Every critical/high bug has failing test then fix in its own commit | ❌ | — | Pending `fix/backend-audit`. |
| S4-25 | Known Sprint 2 issues (S2-16, S2-17, S2-18, S2-19, S2-09) verified & fixed | ⚠️ | `app/llm/gemini_client.py`, `app/routers/suggestions.py` | S2-09 is done; S2-16, S2-17, S2-18, S2-19 remain open. |

---

## Contract & Delivery

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| C-01 | `API_CONTRACT.md` documents every endpoint & new error codes | ⚠️ | `API_CONTRACT.md:1-695` | Missing Account Recovery updates, Users/Profile, Health/BMI/Meal Plans, `refresh`/`pantry_item_ids`, and new error codes (`INVALID_RESET_TOKEN`, `HEALTH_PROFILE_MISSING`, `USERNAME_TAKEN`, `EMAIL_TAKEN`). |
| C-02 | Swagger matches contract | ⚠️ | `app/main.py:34-99` | Missing Health endpoints and OpenAPI error-code response definitions. |
| C-03 | Full pytest suite passes (report count + skipped) | ✅ | `pytest tests/` → `124 passed, 1 skipped, 0 failed` | `test_live_postgres_integration_if_configured` skipped when `TEST_DATABASE_URL` is not set. |
| C-04 | Branches in order: `feature/sprint1-audit`, `feature/sprint2-fixes`, `feature/shopping-list`, `feature/account-recovery`, `feature/profile`, `feature/health`, `fix/backend-audit` | ⚠️ | `git branch -a` | `feature/account-recovery` & `feature/profile` merged into `main`; Sprint 3 shopping list already on `main` (`4648929`); remaining branches not yet created. |
