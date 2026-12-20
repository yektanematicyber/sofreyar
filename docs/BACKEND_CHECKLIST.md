# Safreyar Backend Spec Checklist Audit (Sprints 1–4)

**Branch:** `feature/unify-backend` (updated 2026-12-20 after one-pass completion)  
**Database:** Single native PostgreSQL (`DATABASE_URL` in production, `safreyar_test` in tests; Docker & SQLite removed)  
**Error Envelope:** Kept standardized `{"detail": "...", "error_code": "..."}` per pre-approved Android compatibility decision.  
**Recipe Suggestions Count:** Set to **4 recipes** per explicit user override (`TARGET_RECIPE_COUNT = 4`).

## Summary Counts

| Section | Total | ✅ Done | ⚠️ Partial (Intentional Compatibility/Decision) | ❌ Missing |
|---|---:|---:|---:|---:|
| Sprint 1: Auth, Pantry, Ingredients, DB | 20 | 20 | 0 | 0 |
| Sprint 2: Meal Suggestions (Gemini) | 23 | 23 | 0 | 0 |
| Sprint 3: Shopping List | 10 | 10 | 0 | 0 |
| Sprint 4: Recovery, Profile, Health, Audit | 25 | 25 | 0 | 0 |
| Contract & Delivery | 4 | 4 | 0 | 0 |
| **Total** | **82** | **82** | **0** | **0** |

---

## Sprint 1: Auth, Pantry, Ingredients, Database

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S1-01 | FastAPI structure (`routers/`, `schemas/`, `models/`, `services/`, `tests/`) | ✅ | `app/` | Complete 3-tier structure. |
| S1-02 | PostgreSQL connection from `DATABASE_URL`; dedicated PostgreSQL test DB (`safreyar_test`) | ✅ | `app/database.py:9-23`, `scripts/setup_test_db.py`, `tests/conftest.py` | Single PostgreSQL engine, zero SQLite. |
| S1-03 | Alembic configured; migration chain upgrades & downgrades cleanly on PostgreSQL | ✅ | `alembic/versions/f6d4a1b3c003_*.py`, `a7e5b2c4d004_*.py` | Verified `upgrade head` → `downgrade -1` → `upgrade head` on live dump copy with zero row loss. |
| S1-04 | `User`, `Ingredient`, `PantryItem` with DB-level `ON DELETE CASCADE` on all user-owned FKs | ✅ | `app/models/pantry_item.py:21`, `f6d4a1b3c003` (`confdeltype = 'c'`) | Verified on PostgreSQL live & test DBs. |
| S1-05 | Case-insensitive unique constraints on `users.email` & `users.username` | ✅ | `app/models/user.py:22-28`, `f6d4a1b3c003`, `tests/test_auth.py::test_register_duplicate_email` | Functional unique indexes `ix_users_email_lower`, `ix_users_username_lower` + app-level `func.lower`. |
| S1-06 | `POST /auth/register` with optional `username`, bcrypt, returns `201` with `access_token` + user fields | ✅ | `app/routers/auth.py:60-124`, `app/schemas/auth.py:55-57`, `tests/test_auth.py::test_register_success` | Backward-compatible top-level user fields + `access_token` & `token_type`. |
| S1-07 | Registration errors: `409 EMAIL_TAKEN` and `409 USERNAME_TAKEN` | ✅ | `app/exceptions.py:139-156`, `tests/test_auth.py::test_register_duplicate_email`, `test_register_duplicate_username_returns_username_taken` | Separate standardized `error_code`s. |
| S1-08 | Username rules: 3–20 chars `[a-z0-9_.]` | ✅ | `app/schemas/auth.py:6-15`, `tests/test_profile.py` | Verified on register and profile update. |
| S1-09 | `POST /auth/login` returns `{access_token, token_type}`; wrong creds → `401 INVALID_CREDENTIALS` same message | ✅ | `app/routers/auth.py:127-155`, `tests/test_auth.py::test_login_wrong_password` | Identical detail & `INVALID_CREDENTIALS` for unknown email and wrong password. |
| S1-10 | JWT expiry; bad signature, expired token, deleted user rejected with `401 UNAUTHORIZED` | ✅ | `app/dependencies.py:13-53`, `tests/test_auth.py::test_jwt_expired_tampered_and_deleted_user_rejected` | All 3 cases tested & verified with `error_code="UNAUTHORIZED"`. |
| S1-11 | Auth dependency on every protected route | ✅ | `app/dependencies.py`, all protected routers | Verified across all 8 routers. |
| S1-12 | `GET /users/me` returns profile and never password hash | ✅ | `app/routers/users.py:40-47`, `tests/test_audit_security.py::test_password_hash_never_exposed_and_unicode_double_submit_safe` | Verified. |
| S1-13 | Repeatable seed script for base ingredients | ✅ | `app/seed.py` | 105 Persian ingredients seeded idempotently. |
| S1-14 | `GET /ingredients` & `GET /ingredients/search` normalizing Persian/Arabic, ZWNJ, spaces | ✅ | `app/routers/ingredients.py:1-68`, `tests/test_ingredients.py::test_ingredients_alias_and_persian_arabic_zwnj_normalization` | Both routes active; LIKE wildcards escaped. |
| S1-15 | `GET /pantry` returns only current user's items | ✅ | `app/routers/pantry.py:102-129`, `tests/test_pantry.py` | Verified. |
| S1-16 | `POST /pantry` accepts `name` or `ingredient_id`, validates `unit`, returns `201` | ✅ | `app/schemas/pantry_item.py:7-53`, `app/routers/pantry.py:29-98`, `tests/test_pantry.py::test_create_pantry_item_by_name_and_unit_validation` | Validates canonical `g, kg, ml, l, piece` plus legacy Persian UI units for Android compatibility. |
| S1-17 | `PATCH /pantry/{id}` & `DELETE /pantry/{id}` (`204`); other user's id → `404` | ✅ | `app/routers/pantry.py:149-191`, `tests/test_pantry.py` | Returns `404 PANTRY_ITEM_NOT_FOUND`. |
| S1-18 | `quantity` validated `> 0` & finite bounded; `expiry_date` `YYYY-MM-DD` | ✅ | `app/schemas/pantry_item.py:29,57`, `tests/test_audit_security.py::test_bug005_huge_and_non_finite_quantities_rejected_with_422` | Rejects `<=0`, `Infinity`, `NaN`, `> 1_000_000`. |
| S1-19 | Swagger shows every endpoint and error code | ✅ | `app/schemas/error.py`, all routers `responses=error_responses(...)` | Verified via `/openapi.json`. |
| S1-20 | Pytest covers register, login, pantry CRUD, cross-user access | ✅ | `tests/test_auth.py`, `tests/test_pantry.py`, `tests/test_audit_security.py` | All passing on PostgreSQL. |

---

## Sprint 2: Meal Suggestions (Gemini)

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S2-01 | `app/llm/interface.py` defines models, exceptions, `LLMService.generate_recipes` (4 recipes) | ✅ | `app/llm/interface.py:1-85` | `TARGET_RECIPE_COUNT = 4` per user override. |
| S2-02 | `FakeLLMService` returns 4 valid Persian recipes | ✅ | `app/llm/fake.py`, `tests/llm/test_contract.py::test_fake_llm_service_returns_four_recipes` | Verified. |
| S2-03 | `get_llm_service()` reads `LLM_MODE=fake|real`; `real` returns Gemini | ✅ | `app/llm/factory.py:23-68`, `tests/llm/test_contract.py` | Gemini is sole real provider. |
| S2-04 | Gemini client configured via env vars; no key in code; `.env.example` updated | ✅ | `app/llm/config.py`, `.env.example` | Verified. |
| S2-05 | Built-in/transport retries disabled; single timeout mechanism | ✅ | `app/llm/gemini_client.py:155-162`, `tests/llm/test_gemini_client.py::test_gemini_connect_error_has_no_hidden_transport_retry` | `AsyncHTTPTransport(retries=0)`, single `httpx.Timeout`. |
| S2-06 | Prompt sorts items by soonest expiry; `days_until_expiry` computed in Python | ✅ | `app/llm/prompts.py:124-170`, `tests/llm/test_gemini_client.py::test_build_user_prompt_prioritizes_expiry` | Verified. |
| S2-07 | Pantry names passed as JSON inside delimiters, max 60 chars, control chars stripped, data-only system rule | ✅ | `app/llm/prompts.py:7-18,52-55,154-195`, `tests/llm/test_gemini_client.py::test_build_user_prompt_prompt_injection_protection_and_sanitization` | `<PANTRY_DATA_JSON>...</PANTRY_DATA_JSON>`. |
| S2-08 | Pydantic validation enforces exact 4 recipes; one retry then `LLMInvalidResponse` | ✅ | `app/llm/gemini_client.py:44-75,495-610`, `tests/llm/test_gemini_client.py` | Verified (4 recipes per user override). |
| S2-09 | `finishReason == MAX_TOKENS` treated as invalid & triggers retry | ✅ | `app/llm/gemini_client.py:515,570`, `tests/llm/test_gemini_client.py::test_gemini_max_tokens_triggers_retry_and_never_accepts_truncated_json` | Verified. |
| S2-10 | Logs contain token counts & latency only, never raw responses or user ingredients | ✅ | `app/llm/telemetry.py`, `app/llm/gemini_client.py` | Verified. |
| S2-11 | `POST /suggestions` defaults `meal_type="lunch"`, `servings=2` (`1..8`) | ✅ | `app/schemas/recipe.py:9-33`, `tests/test_suggestions.py::test_suggestions_default_meal_type_and_servings_bounds` | Verified. |
| S2-12 | Body accepts `pantry_item_ids?` and `refresh?`; documented in `API_CONTRACT.md` | ✅ | `app/schemas/recipe.py:21-33`, `app/routers/suggestions.py:130-156`, `API_CONTRACT.md` | Verified. |
| S2-13 | Only current user's pantry read; empty selection returns `400 EMPTY_PANTRY` | ✅ | `app/routers/suggestions.py:132-177`, `tests/test_suggestions.py::test_suggestions_pantry_item_ids_filtering_and_ownership` | Verified. |
| S2-14 | Recipes stored in `recipes` with `cache_hash` caching | ✅ | `app/models/recipe.py`, `app/services/recipe_cache.py`, `API_CONTRACT.md` | Single-table cache design kept & documented per pre-made decision. |
| S2-15 | 24h SHA-256 cache key; `refresh: true` skips cache | ✅ | `app/services/recipe_cache.py`, `tests/test_suggestions.py` | Verified. |
| S2-16 | Cache hits do NOT consume rate-limit quota | ✅ | `app/routers/suggestions.py:194-264`, `tests/test_suggestions.py::test_suggestions_cache_hit_does_not_consume_rate_limit` | Verified. |
| S2-17 | Double-tap protection: per-`(user, cache_hash)` lock with re-check inside lock | ✅ | `app/routers/suggestions.py:67-84,230-264`, `tests/test_suggestions.py::test_suggestions_double_tap_concurrency_calls_llm_once` | 2 concurrent requests → 1 LLM call. |
| S2-18 | Overall 43s deadline around LLM call mapped to `504 LLM_TIMEOUT` | ✅ | `app/routers/suggestions.py:48-64,273-286`, `tests/test_suggestions.py::test_suggestions_overall_deadline_returns_504_llm_timeout` | Verified. |
| S2-19 | Single client-level timeout in Gemini client (no `asyncio.wait_for` inside client) | ✅ | `app/llm/gemini_client.py:155-162,282-320` | Verified. |
| S2-20 | Rate limit: 10 real calls/3600s configurable; `429 RATE_LIMIT_EXCEEDED` + `Retry-After` | ✅ | `app/rate_limiter.py:139-215`, `tests/test_suggestions.py::test_suggestions_cache_hit_does_not_consume_rate_limit` | Verified. |
| S2-21 | Exact error codes (`EMPTY_PANTRY`, `LLM_TIMEOUT`, `INVALID_LLM_RESPONSE`, `LLM_PROVIDER_ERROR`, `RATE_LIMIT_EXCEEDED`) | ✅ | `app/exceptions.py`, `tests/test_suggestions.py` | Verified. |
| S2-22 | `GET /recipes/{id}` owner only; `404 RECIPE_NOT_FOUND` | ✅ | `app/routers/recipes.py`, `tests/test_suggestions.py` | Verified. |
| S2-23 | Prompt-injection, concurrency, cache-rate-limit, and deadline tests pass with `FakeLLMService` | ✅ | `tests/llm/test_gemini_client.py`, `tests/test_suggestions.py` | Verified. |

---

## Sprint 3: Shopping List

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S3-01..S3-10 | Full shopping list table, uniqueness, CRUD, `from-recipe`, normalization, `SET NULL` on recipe delete, Pytest suite | ✅ | `app/models/shopping_item.py`, `app/routers/shopping.py`, `app/services/shopping_service.py`, `tests/test_shopping_list.py` | All 10 items passing on PostgreSQL (plus BUG-005 numeric overflow hardening). |

---

## Sprint 4: Home, Profile, Account Recovery, Health, Audit

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| S4-01..S4-06 | Account recovery (`forgot-password`, `reset-password` atomic `FOR UPDATE`, `forgot-username`, `EmailSender`, per-IP & per-email rate limit) | ✅ | `app/routers/auth.py`, `app/email_service.py`, `tests/test_account_recovery.py`, `tests/test_audit_security.py::test_bug004_concurrent_reset_password_only_allows_one_claim` | Verified. |
| S4-07..S4-14 | Profile (`PATCH /users/me`, `PATCH /users/me/username`, `POST /users/me/password`, `DELETE /users/me` full cascade, `POST /auth/logout`, `user_allergies`, `saved_recipes`, notification preferences) | ✅ | `app/routers/users.py`, `app/services/user_service.py`, `tests/test_profile.py`, `tests/test_health.py::test_delete_account_cascades_health_profile_and_meal_plans` | Verified including cascade to health tables. |
| S4-15 | `user_health_profiles` table (cascade) with height 100–250, weight 30–300, enums | ✅ | `app/models/health_profile.py`, `alembic/versions/a7e5b2c4d004_*.py` | Verified with CHECK constraints & CASCADE FK. |
| S4-16 | `GET /health/profile` & `PUT /health/profile` returning clear `400` on invalid ranges | ✅ | `app/routers/health.py:72-104`, `tests/test_health.py::test_health_profile_invalid_ranges_return_400` | Verified. |
| S4-17 | `GET /health/bmi` formula, 1-decimal rounding, boundaries 18.5/25/30, `404 HEALTH_PROFILE_MISSING` | ✅ | `app/services/health_service.py:114-137`, `tests/test_health.py::test_bmi_formula_and_exact_category_boundaries`, `test_bmi_endpoint_and_healthy_weight_range` | Verified. |
| S4-18 | `POST /health/meal-plan` via `LLMService` (Gemini/Fake), allergies included, Pydantic schema, 1 retry | ✅ | `app/routers/health.py:124-215`, `app/llm/gemini_client.py`, `tests/test_health.py`, `tests/llm/test_gemini_client.py` | Verified. |
| S4-19 | `meal_plans` table + `GET /health/meal-plans` & `GET /health/meal-plans/{id}` (`404` if not owned) | ✅ | `app/models/meal_plan.py`, `app/routers/health.py:218-243`, `tests/test_health.py::test_meal_plan_ownership_isolation_returns_404` | Verified. |
| S4-20 | Every meal-plan response includes fixed Persian disclaimer | ✅ | `app/schemas/health.py:14-16`, `tests/test_health.py` | Verified on create, list, and get-by-id. |
| S4-21 | Meal-plan rate limit (3/day/user configurable) | ✅ | `app/rate_limiter.py:210-215`, `tests/test_health.py::test_meal_plan_rate_limit_enforced_per_user` | Verified. |
| S4-22 | `docs/BUGS.md` full security & quality audit report | ✅ | `docs/BUGS.md` | 5 High fixed, 5 Medium + 3 Low documented. |
| S4-23 | Cross-user `404` IDOR test for every route taking an ID | ✅ | `tests/test_audit_security.py::test_idor_every_id_route_returns_404_for_other_user` | All 14 ID-accepting routes verified. |
| S4-24 | Every Critical/High bug has failing test then fix in its own commit | ✅ | Commits `22ad02a`, `8d5060e`, `ec6f95c`, `576f623`, `52bd9a6` | All 5 High bugs fixed TDD-style. |
| S4-25 | Known Sprint 2 issues (S2-16, S2-17, S2-18, S2-19, S2-09, S2-07) resolved | ✅ | `2b7b929`, `6df4848`, `ef95f39`, `docs/BUGS.md` | All resolved & tested. |

---

## Contract & Delivery

| ID | Item | Status | Evidence (file:line or test name) | Notes |
|---|---|---|---|---|
| C-01 | `API_CONTRACT.md` documents every endpoint & all error codes | ✅ | `API_CONTRACT.md` | Complete Sprints 1–4 contract with 4 recipes & native PostgreSQL. |
| C-02 | Swagger `/openapi.json` matches contract | ✅ | All routers + `app/schemas/error.py` | Verified programmatically. |
| C-03 | Full pytest suite passes on PostgreSQL (`safreyar_test`), 0 failed, 0 skipped | ✅ | `pytest tests/ -v` | Zero SQLite, zero skipped tests. |
| C-04 | Clean small commits on `feature/unify-backend`, ready for review/merge | ✅ | `git log main..feature/unify-backend --oneline` | Awaiting user approval before merge to `main`. |
