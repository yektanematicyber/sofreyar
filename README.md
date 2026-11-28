# Safreyar Backend (سفره‌یار)

Safreyar is a smart food pantry and AI-powered meal planning application backend built with FastAPI, PostgreSQL 17, SQLAlchemy 2.0, Pydantic V2, and Docker.

---

## 1. Features

- **Authentication:** JWT (HMAC-SHA256) with bcrypt password hashing and secure password recovery.
- **Pantry Management:** Track pantry items with quantities, units, and expiration dates.
- **Deterministic Food Safety:** Automatic backend business-logic filtering of expired items.
- **AI Meal Suggestions (`POST /suggestions`):** Suggests 1 to 3 realistic, validated Persian recipes matching pantry ingredients and strict meal-type rules.
- **Dual-Mode LLM Architecture:**
  - **`fake` (Default):** Offline, deterministic Persian recipes for local development and CI testing (0 API cost, 0 external network dependencies).
  - **`real` (Google AI Studio / Gemini API):** Native REST integration via async `httpx` targeting `https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent` (default verified model: `gemini-3.5-flash-lite`).
- **Shared Validation Pipeline:** Both Fake and Gemini modes run through the same backend validator (`app/llm/validator.py`) for Persian ingredient matching, quantity checks, meal-type verification, and detailed step checks.
- **Resilient AI Pipeline:** One-shot retry on invalid JSON/validation errors, token telemetry tracking, SHA-256 caching with prompt/rules versioning, and sliding-window rate limiting (in-memory or atomic Redis Lua script).
- **PostgreSQL 17 & Alembic:** Native `JSONB` recipe storage, foreign keys with cascade deletion, and optimized indexes.

---

## 2. LLM Configuration Modes

Safreyar supports **two LLM modes**, configured in your untracked `.env` file:

### Mode 1: Fake Mode (Offline & Automated Testing)
Used by default. Generates realistic, structured Persian recipes offline without calling any external service or consuming API quota.

```env
LLM_MODE=fake
LLM_PROVIDER=google
GEMINI_API_KEY=your_google_ai_studio_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
LLM_TIMEOUT_SECONDS=60
```

### Mode 2: Google Gemini Mode (Real AI Provider)
Connects asynchronously via `httpx` to Google AI Studio's Gemini REST API.

```env
LLM_MODE=real
LLM_PROVIDER=google
GEMINI_API_KEY=your_google_ai_studio_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
LLM_TIMEOUT_SECONDS=60
```

> **Where to place your key and model:**
> Put `GEMINI_API_KEY` and `GEMINI_MODEL` inside the local `.env` file in the repository root (`.env` is gitignored and never committed). Both local `uvicorn` and Docker Compose (`env_file: .env`) load settings from this file automatically.

### Verified Gemini Model & Pricing Notes
- **Default Model (`gemini-3.5-flash-lite`):** Google's fast, low-cost Flash-Lite model with 1M input context, structured JSON mode (`responseMimeType: "application/json"`), and strong Persian-language support. Alternative higher-capacity Flash model: `gemini-3.8-flash`.
- **Free Tier:** Available on Google AI Studio at \$0 input / \$0 output within developer rate limits (`LLM_BILLING_TIER=free`, telemetry reports \$0.00). Note that Free Tier prompts/responses may be reviewed by Google to improve products.
- **Paid Tier:** When using a billed Google Cloud account (`LLM_BILLING_TIER=paid`), reference rates for `gemini-3.5-flash-lite` are \$0.30 / 1M input tokens and \$2.50 / 1M output tokens (`LLM_PRICE_INPUT_PER_MILLION`, `LLM_PRICE_OUTPUT_PER_MILLION`).

---

## 3. Quick Start & Verification

### Local Setup
```bash
# 1. Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements-dev.txt

# 3. Configure environment
cp .env.example .env

# 4. Run offline automated tests (0 API quota consumed)
pytest tests/ -v

# 5. Manual live Gemini API check (requires GEMINI_API_KEY in .env)
python scripts/test_gemini.py
python scripts/try_prompt.py --limit 1

# 6. Start development server
uvicorn app.main:app --reload --port 8001
```

### Docker Compose
```bash
docker compose up --build -d
```

---

## 4. API Documentation
Once running, interactive API documentation is available at:
- Swagger UI: `http://localhost:8001/docs`
- ReDoc: `http://localhost:8001/redoc`
