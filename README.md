# Safreyar Backend (سفره‌یار)

Safreyar is a Persian food pantry, AI-powered meal suggestion, shopping list, and health planning backend built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.0**, **Alembic**, and **Pydantic V2**.

---

## 1. Features

- **Authentication & Account Recovery:** JWT (HMAC-SHA256) with bcrypt password hashing, session revocation (`POST /auth/logout` & `token_version`), single-use hashed password reset tokens, and non-enumerating username recovery.
- **User Profile:** Profile management, unique case-insensitive usernames, allergies/sensitivities, saved recipes, notification preferences, and cascading account deletion.
- **Ingredients & Pantry Management:** Normalized Persian/Arabic/ZWNJ ingredient autocomplete, pantry tracking with units and expiration dates, and deterministic expired-item food-safety filtering.
- **AI Meal Suggestions (`POST /suggestions`):** Generates validated Persian recipes via Google Gemini (`LLM_MODE=real`) or deterministic offline mode (`LLM_MODE=fake`) with prompt-injection protection, SHA-256 caching, double-tap concurrency locking, and per-user rate limiting.
- **Shopping List & Health:** Shopping list management with recipe shortage imports and PDF export, plus health profile, deterministic BMI calculator, and Gemini-powered meal plans.
- **Single Native PostgreSQL Database:** Production uses `DATABASE_URL`; automated tests use a dedicated `safreyar_test` PostgreSQL database.

---

## 2. Native PostgreSQL Setup

1. **Install PostgreSQL 17/18** natively on your machine and ensure the PostgreSQL service is running (`localhost:5432`).
2. **Create the application database and role** (e.g. `safreyar`):
   ```sql
   CREATE DATABASE safreyar;
   ```
3. **Create `.env` from `.env.example`** and set `DATABASE_URL`, `JWT_SECRET_KEY`, and (for real AI mode) `GEMINI_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```

---

## 3. LLM Configuration Modes

Safreyar supports **two LLM modes**, configured in `.env`:

### Mode 1: Fake Mode (Offline & Automated Testing)
```env
LLM_MODE=fake
LLM_PROVIDER=google
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite
LLM_TIMEOUT_SECONDS=40
```

### Mode 2: Google Gemini Mode (Real AI Provider)
```env
LLM_MODE=real
LLM_PROVIDER=google
GEMINI_API_KEY=your_google_ai_studio_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
LLM_TIMEOUT_SECONDS=40
```

---

## 4. Quick Start & Verification

```powershell
# 1. Activate virtual environment and install dependencies
.\.venv-1\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Apply Alembic database migrations to PostgreSQL
alembic upgrade head

# 3. Seed base Persian ingredients (repeatable)
python -m app.seed

# 4. Create dedicated PostgreSQL test database (safreyar_test) and run full test suite
python scripts/setup_test_db.py
pytest tests/ -v

# 5. Start FastAPI development server
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

---

## 5. API Documentation
Once running, interactive API documentation is available at:
- Swagger UI: `http://localhost:8001/docs`
- ReDoc: `http://localhost:8001/redoc`
- Contract specification: [API_CONTRACT.md](API_CONTRACT.md)
