# Safreyar API Contract

**Backend:** FastAPI (Python 3.12)  
**Database:** Native PostgreSQL (`DATABASE_URL`)  
**API Base URL (Local):** `http://localhost:8001`  
**Swagger Documentation:** `http://localhost:8001/docs`  
**Error Envelope (All Endpoints):** `{"detail": "<human-readable message>", "error_code": "<MACHINE_CODE>"}`

---

## 1. Authentication & Account Recovery (`/auth`)

### 1.1 Register

**Endpoint:** `POST /auth/register`  
**Authentication:** Not required.  
**Rate Limit:** 5 requests / 60s per IP.

**Request Body:**

```json
{
  "name": "Ali Ahmadi",
  "username": "ali.ahmadi",
  "email": "ali@example.com",
  "password": "Password123"
}
```

**Validation:**
- `name`: Required, 1–200 characters (extra whitespace collapsed).
- `username`: Optional (for backward compatibility with existing clients), 3–20 characters, lowercase English letters, digits, `_`, `.` (`^[a-z0-9_.]{3,20}$`). Case-insensitive unique.
- `email`: Required, valid email address. Stored lowercase, case-insensitive unique.
- `password`: Required, 8–72 characters, hashed with bcrypt.

**Success Response:** `201 Created`

```json
{
  "id": 1,
  "name": "Ali Ahmadi",
  "username": "ali.ahmadi",
  "email": "ali@example.com",
  "created_at": "2026-12-20T12:00:00",
  "access_token": "JWT_TOKEN",
  "token_type": "bearer"
}
```

**Possible Errors:**
- `409 Conflict` (`EMAIL_TAKEN`): Email is already registered.
- `409 Conflict` (`USERNAME_TAKEN`): Username is already taken.
- `422 Unprocessable Content` (`INVALID_REQUEST`): Invalid request data.
- `429 Too Many Requests` (`RATE_LIMIT_EXCEEDED`): Rate limit exceeded (`Retry-After` header).

---

### 1.2 Login

**Endpoint:** `POST /auth/login`  
**Authentication:** Not required.  
**Rate Limit:** 5 requests / 60s per IP.

**Request Body:**

```json
{
  "email": "ali@example.com",
  "password": "Password123"
}
```

**Success Response:** `200 OK`

```json
{
  "access_token": "JWT_TOKEN",
  "token_type": "bearer"
}
```

Send on protected endpoints via `Authorization: Bearer <JWT_TOKEN>`.

**Possible Errors:**
- `401 Unauthorized` (`INVALID_CREDENTIALS`): Same message for unknown email and wrong password.
- `422 Unprocessable Content` (`INVALID_REQUEST`): Invalid request data.
- `429 Too Many Requests` (`RATE_LIMIT_EXCEEDED`): Rate limit exceeded.

---

### 1.3 Logout

**Endpoint:** `POST /auth/logout`  
**Authentication:** Required.

Revokes the caller's current JWT (`jti`) until its expiration without affecting other active sessions.

**Success Response:** `200 OK`

```json
{
  "message": "Logged out successfully."
}
```

---

### 1.4 Get Current User (Legacy Alias)

**Endpoint:** `GET /auth/me`  
**Authentication:** Required.

Returns `{id, name, username, email, created_at}` (never returns `hashed_password`). See also `GET /users/me`.

---

### 1.5 Forgot Password

**Endpoint:** `POST /auth/forgot-password`  
**Authentication:** Not required.  
**Rate Limit:** 3 requests / 600s per IP and per email.

**Request Body:**

```json
{
  "email": "ali@example.com"
}
```

**Success Response:** `200 OK` (always returns the exact same generic message whether or not the email exists; reset token is hashed with SHA-256, valid 30 minutes, single-use, delivered only via `EmailSender`, and **never** returned in HTTP responses):

```json
{
  "message": "If this email is registered, password reset instructions have been sent."
}
```

---

### 1.6 Reset Password

**Endpoint:** `POST /auth/reset-password`  
**Authentication:** Not required.  
**Rate Limit:** 5 requests / 300s per IP, per token prefix, and per email.

**Request Body:**

```json
{
  "token": "SINGLE_USE_RESET_TOKEN",
  "new_password": "NewSecretPassword123"
}
```

**Success Response:** `200 OK` (atomically marks token used via `SELECT ... FOR UPDATE` and increments `token_version` to revoke existing sessions):

```json
{
  "message": "Password has been reset successfully. You can now log in."
}
```

**Possible Errors:**
- `400 Bad Request` (`INVALID_RESET_TOKEN`): Unknown, expired, or already-used reset token.
- `422 Unprocessable Content` (`INVALID_REQUEST`): Password shorter than 8 or longer than 72 characters.
- `429 Too Many Requests` (`RATE_LIMIT_EXCEEDED`).

---

### 1.7 Forgot Username

**Endpoint:** `POST /auth/forgot-username`  
**Authentication:** Not required.  
**Rate Limit:** 3 requests / 600s per IP and per email.

**Request Body:**

```json
{
  "email": "ali@example.com"
}
```

**Success Response:** `200 OK` (always generic; username is sent only via `EmailSender` and never in HTTP response):

```json
{
  "message": "If this email is registered, your username reminder has been sent."
}
```

---

## 2. Users & Profile (`/users`)

All `/users/*` endpoints require JWT authentication.

### 2.1 Get Profile

**Endpoint:** `GET /users/me`  
**Success Response:** `200 OK`

```json
{
  "id": 1,
  "name": "Ali Ahmadi",
  "username": "ali.ahmadi",
  "email": "ali@example.com",
  "created_at": "2026-12-20T12:00:00"
}
```

### 2.2 Update Display Name

**Endpoint:** `PATCH /users/me`  
**Request Body:** `{"name": "علی احمدی"}` (extra fields forbidden).  
**Success Response:** `200 OK` — Updated profile.

### 2.3 Update Username

**Endpoint:** `PATCH /users/me/username`  
**Request Body:** `{"username": "ali_chef"}` (3–20 chars, `[a-z0-9_.]`, case-insensitive unique).  
**Success Response:** `200 OK` — Updated profile.  
**Possible Errors:** `409 Conflict` (`USERNAME_TAKEN`), `422` (`INVALID_REQUEST`).

### 2.4 Change Password

**Endpoint:** `POST /users/me/password`  
**Request Body:** `{"current_password": "...", "new_password": "..."}` (8–72 chars).  
**Success Response:** `200 OK` (`{"message": "رمز عبور با موفقیت تغییر یافت."}`) and invalidates prior sessions.  
**Possible Errors:** `400 Bad Request` (`INVALID_CREDENTIALS`), `422` (`INVALID_REQUEST`).

### 2.5 Delete Account

**Endpoint:** `DELETE /users/me`  
**Request Body:** `{"password": "current_password"}`  
**Success Response:** `204 No Content`. Cascades deletion across `pantry_items`, `recipes`, `shopping_items`, `notifications`, `user_allergies`, `saved_recipes`, `user_notification_preferences`, `user_health_profiles`, `meal_plans`, `password_reset_tokens`, and `revoked_tokens`.  
**Possible Errors:** `400 Bad Request` (`INVALID_CREDENTIALS`).

### 2.6 Allergies (Sensitivities)

- `GET /users/me/allergies` → `200 OK` — List of `{id, user_id, ingredient_name, created_at}`.
- `POST /users/me/allergies` with `{"ingredient_name": "تخم‌مرغ"}` → `201 Created` (stored normalized). Duplicate returns `409 Conflict` (`ALLERGY_EXISTS`).
- `DELETE /users/me/allergies/{id}` → `204 No Content`. Non-owned or missing ID returns `404 Not Found` (`ALLERGY_NOT_FOUND`).

### 2.7 Saved Recipes

- `GET /users/me/saved-recipes` → `200 OK` — List of `{id, recipe_id, created_at, recipe}`.
- `POST /users/me/saved-recipes` with `{"recipe_id": 12}` → `201 Created`. Non-owned recipe returns `404` (`RECIPE_NOT_FOUND`); duplicate returns `409` (`SAVED_RECIPE_EXISTS`).
- `DELETE /users/me/saved-recipes/{recipe_id}` → `204 No Content`. Missing returns `404` (`SAVED_RECIPE_NOT_FOUND`).

### 2.8 Notification Preferences

- `GET /users/me/notification-preferences` → `200 OK` (`{"expiry_alert_enabled": true, "days_before_expiry": 3, "updated_at": null}`).
- `PATCH /users/me/notification-preferences` with `{expiry_alert_enabled?, days_before_expiry?}` (`days_before_expiry`: integer 1–7). → `200 OK`.

---

## 3. Ingredients (`/ingredients`)

### 3.1 Autocomplete / Search Ingredients

**Endpoints:** `GET /ingredients` and `GET /ingredients/search` (identical behavior)  
**Authentication:** Not required.

**Query Parameters:**
- `q`: Search text (1–100 chars). Normalizes Persian/Arabic characters (`ي→ی`, `ك→ک`), ZWNJ, and extra spaces; escapes SQL LIKE wildcards.
- `limit`: 1–50 (default: `10`).

**Success Response:** `200 OK`

```json
[
  {
    "id": 1,
    "name": "گوجه‌فرنگی",
    "category": "سبزیجات",
    "default_unit": "عدد"
  }
]
```

---

## 4. Pantry (`/pantry`)

All pantry endpoints require JWT authentication and strictly scope records to `current_user.id`.

### 4.1 Add Pantry Item

**Endpoint:** `POST /pantry`

Accepts **either** `ingredient_id` **or** `name` (not both, not neither):

```json
{
  "ingredient_id": 6,
  "quantity": 2,
  "unit": "piece",
  "expiry_date": "2026-12-28"
}
```
or
```json
{
  "name": "تخم‌مرغ",
  "quantity": 6,
  "unit": "piece",
  "expiry_date": "2026-12-28"
}
```

**Validation:**
- `quantity`: Finite float, `0 < quantity <= 1,000,000`.
- `unit`: Canonical units `g`, `kg`, `ml`, `l`, `piece` (plus backward-compatible Persian UI units `گرم`, `کیلوگرم`, `میلی‌لیتر`, `میلی لیتر`, `لیتر`, `عدد`, `بسته`).
- `expiry_date`: Optional ISO date (`YYYY-MM-DD`).

**Success Response:** `201 Created`  
**Possible Errors:** `401` (`UNAUTHORIZED`), `404` (`INGREDIENT_NOT_FOUND`), `422` (`INVALID_REQUEST`).

### 4.2 List Pantry Items

**Endpoint:** `GET /pantry?sort=id|expiry`  
**Success Response:** `200 OK` — Current user's pantry items.

### 4.3 Update & Delete Pantry Item

- `PATCH /pantry/{item_id}` with `{quantity?, unit?, expiry_date?}` → `200 OK` (`404 PANTRY_ITEM_NOT_FOUND` for another user's item).
- `DELETE /pantry/{item_id}` → `204 No Content` (`404 PANTRY_ITEM_NOT_FOUND` for another user's item).

### 4.4 Scan Expiry Date (OCR)

**Endpoint:** `POST /pantry/{item_id}/scan-expiry` (`multipart/form-data`, `image` JPG/PNG/WEBP, max 5 MB).  
**Possible Errors:** `400` (`INVALID_REQUEST`), `401` (`UNAUTHORIZED`), `404` (`PANTRY_ITEM_NOT_FOUND`), `413` (`PAYLOAD_TOO_LARGE`), `500` (`OCR_PROCESSING_FAILED`).

---

## 5. AI Meal Suggestions & Recipes (`/suggestions`, `/recipes`)

Powered by **Google Gemini** (`LLM_MODE=real`) or deterministic `FakeLLMService` (`LLM_MODE=fake`).

### 5.1 Generate Meal Suggestions

**Endpoint:** `POST /suggestions`  
**Authentication:** Required.

**Request Body (all fields optional):**

```json
{
  "meal_type": "lunch",
  "servings": 2,
  "pantry_item_ids": [1, 2],
  "refresh": false,
  "exclude_titles": []
}
```

**Validation & Rules:**
- `meal_type`: `"breakfast" | "lunch" | "dinner" | "snack"` (default `"lunch"`).
- `servings`: Integer `1..8` (default `2`).
- `pantry_item_ids`: Optional list of pantry item IDs owned by the user. Empty list `[]` returns `400 EMPTY_PANTRY`; any foreign/missing ID returns `404 PANTRY_ITEM_NOT_FOUND`.
- `refresh`: Boolean (default `false`). When `true`, skips cache and generates fresh recipes.
- `exclude_titles`: Optional list of up to 30 recipe titles to avoid repeating.
- **Recipe count:** Returns **4** validated Persian recipes (real Gemini mode strictly validates exact count = 4 with one-shot retry, then `502 INVALID_LLM_RESPONSE`).
- **Food safety:** Expired pantry items are deterministically excluded before prompt construction.
- **Prompt-injection protection:** Pantry item names are stripped of control characters, truncated to 60 characters, and passed as JSON inside `<PANTRY_DATA_JSON>...</PANTRY_DATA_JSON>` delimiters marked as untrusted data.
- **Caching:** Stored on `recipes.cache_hash` (SHA-256 of user, meal type, servings, target count=4, model, prompt version, rules version, and sorted pantry items), valid for 24 hours (`RECIPE_CACHE_EXPIRE_HOURS`).
- **Rate Limiting:** Checked **only** right before a real LLM call — **cache hits never consume quota**. Default: **10 real calls per 3600 seconds (1 hour)** per user (`SUGGESTIONS_RATE_LIMIT_TIMES`, `SUGGESTIONS_RATE_LIMIT_SECONDS`).
- **Double-Tap Protection:** Per-`(user_id, cache_hash)` async lock with double-checked cache lookup ensures two identical concurrent requests make only one LLM call.
- **Overall Deadline:** Bounded at `43` seconds (`SUGGESTIONS_OVERALL_DEADLINE_SECONDS`), mapped to `504 LLM_TIMEOUT`.

**Success Response:** `200 OK` — Array of **4** `RecipeOut` objects.

**Possible Errors:**
- `400` (`EMPTY_PANTRY`)
- `401` (`UNAUTHORIZED`)
- `404` (`PANTRY_ITEM_NOT_FOUND`)
- `422` (`INVALID_REQUEST`)
- `429` (`RATE_LIMIT_EXCEEDED` + `Retry-After`)
- `500` (`DATABASE_ERROR`)
- `502` (`INVALID_LLM_RESPONSE`, `LLM_PROVIDER_ERROR`)
- `504` (`LLM_TIMEOUT`)

### 5.2 Get Saved Recipe & PDF Export

- `GET /recipes/{id}` → `200 OK` (`RecipeOut`). Owner only; returns `404` (`RECIPE_NOT_FOUND`) otherwise. Zero LLM calls.
- `GET /recipes/{id}/pdf` → `200 OK` (`application/pdf`). Owner only; returns `404` (`RECIPE_NOT_FOUND`) otherwise.

---

## 6. Shopping List (`/shopping-list`)

All endpoints require JWT authentication and scope records strictly to `current_user.id`.

- `GET /shopping-list?include_checked=true|false` → `200 OK` (unchecked first, then checked, by `created_at`).
- `POST /shopping-list` `{name, quantity?, unit?}` → `201 Created` (`unit` in `g, kg, ml, l, piece`; `0 < quantity <= 1,000,000`; quantity & unit must be paired or both `null`). Duplicate normalized name → `409` (`SHOPPING_ITEM_EXISTS`).
- `PATCH /shopping-list/{id}` `{name?, quantity?, unit?, is_checked?}` → `200 OK` (`404 SHOPPING_ITEM_NOT_FOUND`, `409 SHOPPING_ITEM_EXISTS`).
- `DELETE /shopping-list/{id}` → `204 No Content` (`404 SHOPPING_ITEM_NOT_FOUND`).
- `DELETE /shopping-list/checked` → `200 OK` (`{"deleted": 3}`).
- `POST /shopping-list/from-recipe` `{"recipe_id": 12}` → `200 OK` (`{"added": [...], "skipped": [...]}`). Single transaction, zero LLM calls, `404 RECIPE_NOT_FOUND` if not owned. Deleting the source recipe keeps items and sets `source_recipe_id = null`.
- `GET /shopping-list/pdf?include_checked=true|false` → `200 OK` (`application/pdf`).

---

## 7. Notifications (`/notifications`)

- `GET /notifications?unread_only=false|true` → `200 OK` (`{"unread_count": 1, "items": [...]}`).
- `PATCH /notifications/{id}/read` → `200 OK` (`404 NOTIFICATION_NOT_FOUND`).
- `POST /notifications/read-all` → `200 OK` (`{"updated": 2}`).

---

## 8. Health & AI Meal Plans (`/health`)

`GET /health` remains the unauthenticated service liveness probe returning `200 {"status": "ok"}`.  
All `/health/*` sub-routes below require JWT authentication.

### 8.1 Body Information Profile

- `GET /health/profile` → `200 OK` (`HealthProfileOut`), or `404` (`HEALTH_PROFILE_MISSING`).
- `PUT /health/profile`:

```json
{
  "gender": "male",
  "birth_year": 1995,
  "height_cm": 175.0,
  "weight_kg": 70.0,
  "activity_level": "moderate",
  "goal": "maintain"
}
```

**Validation (returns `400 Bad Request` with `INVALID_REQUEST` on range/enum violations):**
- `gender`: Optional `"male" | "female" | "other"`.
- `birth_year`: Optional integer `1900..current_year`.
- `height_cm`: Required `100..250`.
- `weight_kg`: Required `30..300`.
- `activity_level`: Required `"sedentary" | "light" | "moderate" | "active"`.
- `goal`: Required `"lose" | "maintain" | "gain"`.

**Success Response:** `200 OK` (`{user_id, gender, birth_year, height_cm, weight_kg, activity_level, goal, updated_at}`).

### 8.2 Deterministic BMI

**Endpoint:** `GET /health/bmi` (deterministic, zero LLM calls).

**Success Response:** `200 OK`

```json
{
  "bmi": 22.5,
  "category": "normal",
  "healthy_weight_range_kg": {
    "min": 53.5,
    "max": 72.0
  }
}
```

- Formula: `round(weight_kg / (height_m ** 2), 1)`.
- Categories: `< 18.5` (`underweight`), `18.5–24.9` (`normal`), `25.0–29.9` (`overweight`), `>= 30.0` (`obese`).
- **Possible Errors:** `401` (`UNAUTHORIZED`), `404` (`HEALTH_PROFILE_MISSING`).

### 8.3 Generate Meal Plan

**Endpoint:** `POST /health/meal-plan`  
**Rate Limit:** Default 3 requests / 86400s (24 hours) per user (`MEAL_PLAN_RATE_LIMIT_TIMES`, `MEAL_PLAN_RATE_LIMIT_SECONDS`).

**Request Body:**

```json
{
  "days": 3,
  "goal": "lose"
}
```

- `days`: Integer `1..7` (default `3`).
- `goal`: Optional override (`"lose" | "maintain" | "gain"`); defaults to profile's `goal`.
- Passes user's health profile and `user_allergies` into `LLMService.generate_meal_plan` (Google Gemini in real mode, `FakeLLMService` in fake mode), validates output with Pydantic + allergy exclusion, retries once on invalid/`MAX_TOKENS` output, and persists to `meal_plans`.

**Success Response:** `201 Created`

```json
{
  "id": 1,
  "goal": "lose",
  "daily_target_calories": 1950,
  "days": [
    {
      "day": 1,
      "meals": [
        {
          "meal_type": "breakfast",
          "title": "نان سبوس‌دار و پنیر با سبزیجات",
          "items": ["نان سبوس‌دار", "پنیر سفید", "خیار", "گوجه‌فرنگی"],
          "approx_calories": 429
        }
      ],
      "total_calories": 1950
    }
  ],
  "notes": "مصرف کافی آب در طول روز توصیه می‌شود.",
  "disclaimer": "این برنامه پزشکی نیست و با پزشک یا متخصص تغذیه مشورت کنید.",
  "created_at": "2026-12-20T14:00:00"
}
```

**Possible Errors:** `401` (`UNAUTHORIZED`), `404` (`HEALTH_PROFILE_MISSING`), `422` (`INVALID_REQUEST`), `429` (`RATE_LIMIT_EXCEEDED`), `502` (`INVALID_LLM_RESPONSE`, `LLM_PROVIDER_ERROR`), `504` (`LLM_TIMEOUT`).

### 8.4 List & Retrieve Meal Plans

- `GET /health/meal-plans` → `200 OK` — Array of current user's saved `MealPlanOut` (newest first, every item includes `disclaimer`).
- `GET /health/meal-plans/{id}` → `200 OK` (`MealPlanOut`). Returns `404` (`MEAL_PLAN_NOT_FOUND`) if missing or owned by another user.

---

## 9. Complete Error Code Reference

| Error Code | HTTP Status | Meaning |
|---|---|---|
| `UNAUTHORIZED` | `401` | Missing, invalid, expired, or revoked Bearer JWT |
| `INVALID_CREDENTIALS` | `400` / `401` | Wrong login credentials (`401`) or wrong current password (`400`) |
| `EMAIL_TAKEN` | `409` | Email already registered (case-insensitive) |
| `USERNAME_TAKEN` | `409` | Username already taken (case-insensitive) |
| `INVALID_RESET_TOKEN` | `400` | Unknown, expired, or already-used password reset token |
| `INVALID_REQUEST` | `400` / `422` | Schema, range, unit, or MIME validation failure |
| `PAYLOAD_TOO_LARGE` | `413` | Uploaded OCR image exceeds 5 MB |
| `OCR_PROCESSING_FAILED` | `500` | Internal OCR processing error |
| `INGREDIENT_NOT_FOUND` | `404` | Referenced `ingredient_id` does not exist |
| `PANTRY_ITEM_NOT_FOUND` | `404` | Pantry item missing or owned by another user |
| `EMPTY_PANTRY` | `400` | Pantry/selection is empty or all items are expired |
| `RECIPE_NOT_FOUND` | `404` | Recipe missing or owned by another user |
| `SHOPPING_ITEM_EXISTS` | `409` | Duplicate normalized shopping item for user |
| `SHOPPING_ITEM_NOT_FOUND` | `404` | Shopping item missing or owned by another user |
| `NOTIFICATION_NOT_FOUND` | `404` | Notification missing or owned by another user |
| `ALLERGY_EXISTS` | `409` | Duplicate normalized allergy for user |
| `ALLERGY_NOT_FOUND` | `404` | Allergy missing or owned by another user |
| `SAVED_RECIPE_EXISTS` | `409` | Recipe already saved by user |
| `SAVED_RECIPE_NOT_FOUND` | `404` | Saved recipe entry missing |
| `HEALTH_PROFILE_MISSING` | `404` | Health profile not set yet |
| `MEAL_PLAN_NOT_FOUND` | `404` | Meal plan missing or owned by another user |
| `RATE_LIMIT_EXCEEDED` | `429` | Per-IP, per-email, or per-user rate limit exceeded (`Retry-After`) |
| `LLM_TIMEOUT` | `504` | LLM generation exceeded timeout or 43s overall deadline |
| `INVALID_LLM_RESPONSE` | `502` | LLM output failed validation after retry |
| `LLM_PROVIDER_ERROR` | `502` | Google Gemini API transport or provider error |
| `PDF_FONT_MISSING` / `PDF_GENERATION_FAILED` | `500` | PDF rendering failure |
| `DATABASE_ERROR` | `500` | Unhandled PostgreSQL error |

---

## 10. Local Development Environment (Native PostgreSQL)

1. Ensure local PostgreSQL is running and `.env` sets `DATABASE_URL=postgresql://...`.
2. Apply migrations and seed ingredients:

```powershell
.\.venv-1\Scripts\python.exe -m alembic upgrade head
.\.venv-1\Scripts\python.exe -m app.seed
```

3. Start the server:

```powershell
.\.venv-1\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

- **Local PC / Swagger:** `http://127.0.0.1:8001/docs`
- **Android Studio Emulator:** `http://10.0.2.2:8001/`
- **Physical Android Device (same Wi-Fi):** `http://<HOST_LAN_IP>:8001/`
