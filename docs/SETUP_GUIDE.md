# CareerPilot AI — Windows Setup & Configuration Guide

This guide walks through configuring **PostgreSQL**, **Ollama (Local Qwen2.5 / Llama)**, **Gmail**, **Google Calendar**, **GitHub**, and **Playwright** locally on Windows.

---

## 1. PostgreSQL Database Setup (Windows)

CareerPilot AI supports PostgreSQL natively (`psycopg[binary]`) and falls back cleanly to SQLite (`sqlite:///./careerpilot.db`) for quick demos.

1. Download and install **PostgreSQL 16+** for Windows from https://www.postgresql.org/download/windows/.
2. Open **pgAdmin** or **SQL Shell (psql)** and create the database:
   ```sql
   CREATE DATABASE careerpilot_ai;
   ```
3. Run Alembic database migrations (recommended for PostgreSQL or upgrading existing DBs):
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   ```
   You can also inspect the standalone PostgreSQL schema in `database/init_postgres.sql`:
   ```powershell
   psql -U postgres -d careerpilot_ai -f database/init_postgres.sql
   ```
   *(If you skip running migrations manually on a fresh DB, FastAPI's `init_db()` creates all tables and seeds Kinza Noor's profile, baseline CVs, GitHub repos, and automation rules automatically on startup.)*
4. Set `DATABASE_URL` in `.env`:
   ```ini
   DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/careerpilot_ai
   ```

---

## 2. Local AI Setup with Ollama (Free, Private, No Paid API Keys)

1. Download and install **Ollama** for Windows from https://ollama.com/download.
2. Pull the primary model (**Qwen2.5**) and optional **Llama** alternative:
   ```powershell
   ollama pull qwen2.5
   ollama pull llama3.2
   ```
3. Verify Ollama is running (`http://localhost:11434`) and verify `.env`:
   ```ini
   OLLAMA_ENABLED=true
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_MODEL=qwen2.5
   OLLAMA_FALLBACK_MODEL=llama3.2
   OLLAMA_TEMPERATURE=0.3
   OLLAMA_TIMEOUT_SECONDS=60.0
   # Optional Ollama Cloud inference (automatic failover or prefer cloud):
   OLLAMA_CLOUD_ENABLED=false
   OLLAMA_CLOUD_URL=https://ollama.com/api
   OLLAMA_CLOUD_MODEL=deepseek-v4.1-flash
   OLLAMA_API_KEY=
   ```
4. **Low C: Drive Space & 8 GB RAM Tip:** Store local Ollama model weights on `D:` via Windows environment variable `OLLAMA_MODELS=D:\OllamaModels`, use compact models (`qwen2.5:1.5b` — auto-resolved even when `OLLAMA_MODEL=qwen2.5`), and optionally set `CV_STORAGE_DIR=D:\CareerPilotData\cvs` in `.env` for large CV archives.
5. **Automatic Fallback:** If local Ollama is stopped and `OLLAMA_CLOUD_ENABLED=true`, CareerPilot AI fails over automatically to Ollama Cloud over HTTPS Bearer auth; if both are unavailable, it falls back to deterministic local scoring, CV section parsing, and grounded templates without crashing.

## 2B. SaaS Authentication Secrets & Web OAuth Callback

Set strong random secrets in `.env` for production deployments:
```ini
AUTH_SECRET_KEY=replace-with-random-64-char-secret
FRONTEND_URL=http://localhost:3000
GOOGLE_OAUTH_REDIRECT_URI=http://127.0.0.1:8000/api/oauth/google/callback
```
For Next.js OAuth callbacks using Google Cloud **Web application** credentials, add `http://127.0.0.1:8000/api/oauth/google/callback` to your Authorized Redirect URIs in Google Cloud Console.

---

## 3. Gmail & Google Calendar API Setup (OAuth 2.0)

Both Gmail and Google Calendar share one Google Cloud OAuth 2.0 credential file.

1. Go to https://console.cloud.google.com/ and create a new project (e.g., `CareerPilot AI`).
2. Enable two APIs in **APIs & Services → Library**:
   - **Gmail API**
   - **Google Calendar API**
3. Configure **OAuth consent screen**:
   - Choose **External** (or Internal for Workspace).
   - Add your email (`kinzaw133@gmail.com`) under **Test users** while in Testing mode.
   - Add scopes:
     - `https://www.googleapis.com/auth/gmail.readonly`
     - `https://www.googleapis.com/auth/gmail.compose`
     - `https://www.googleapis.com/auth/gmail.send`
     - `https://www.googleapis.com/auth/calendar.readonly`
     - `https://www.googleapis.com/auth/calendar.events`
4. Go to **Credentials → Create Credentials → OAuth client ID → Desktop app**.
5. Download the JSON file and save it as:
   ```text
   credentials/google_credentials.json
   ```
6. Run the interactive authorization helper once:
   ```powershell
   .\.venv\Scripts\python.exe scripts/google_auth_setup.py
   ```
   Complete consent in the browser. It stores `credentials/google_token.json` locally (git-ignored).
7. Enable the flags in `.env`:
   ```ini
   GMAIL_ENABLED=true
   GOOGLE_CALENDAR_ENABLED=true
   GOOGLE_CALENDAR_ID=primary
   USER_TIMEZONE=Asia/Karachi
   ```

---

## 4. GitHub & Portfolio Configuration

CareerPilot AI queries public repositories via the GitHub REST API (`https://api.github.com/users/{username}/repos`).

- Default `.env` settings:
  ```ini
  GITHUB_USERNAME=kinzaw133-cmyk
  GITHUB_TOKEN=
  PORTFOLIO_URL=https://kinzanoor-portfoli.vercel.app/
  ```
- A `GITHUB_TOKEN` is optional for public repositories (helpful only if you hit GitHub's 60 requests/hour unauthenticated limit).

---

## 5. Playwright Browser Setup

Install Chromium binaries for permitted browser-rendered job page scraping and preview pre-fills:
```powershell
.\.venv\Scripts\playwright.exe install chromium
```

---

## 6. Uploading Your Real PDF / DOCX CVs

1. Start the server: `python main.py`
2. Open `http://127.0.0.1:8000/` and switch to the **CVs & Portfolio** tab.
3. Upload your **Full-Stack Developer PDF/DOCX** and **Python Developer PDF/DOCX**.
4. CareerPilot AI preserves the original uploaded files under `uploads/cvs/`, extracts text via **PyMuPDF** / **python-docx**, and tracks version numbers automatically.
