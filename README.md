# CareerPilot AI

**CareerPilot AI** is a multi-user, AI-powered Career Management SaaS platform built with Python, FastAPI, Next.js (TypeScript), LangGraph, local Ollama (Qwen2.5 / Llama) + optional Ollama Cloud, PyMuPDF (CV parsing & PDF export), python-docx, SQLAlchemy/PostgreSQL (with Row-Level Security), Playwright, BeautifulSoup4, Gmail API, Google Calendar API, GitHub API, and APScheduler.

Each registered user gets an isolated career workspace, private CV storage (`uploads/cvs/user_<id>/`), encrypted per-user Google OAuth 2.0 credentials, personalized job match scoring, editable customized PDF CVs & cover letters, email intelligence, and human-approved automation—plus a seeded demo workspace configured for **Kinza Noor** (`kinzaw133@gmail.com`).

---

## Core Architecture & Agents

CareerPilot AI uses a centralized **LangGraph** `StateGraph` orchestrator (`agents/orchestrator.py`) coordinating 8 specialized modules:

1. **Job Finder Agent** (`agents/job_finder_agent.py`): Discovers remote and entry-level roles from permitted public APIs (Remotive, Arbeitnow), sample feeds, or permitted job URLs using BeautifulSoup4 & Playwright.
2. **Job Analyzer Agent** (`agents/job_analyzer_agent.py`): Scores job compatibility (0–100) against the verified Knowledge Base and selects the most relevant CV without fabricating skills.
3. **Profile Agent** (`agents/profile_agent.py`): Maintains verified skills, academic leadership (`Nimza` Team of 2), education (`BSCS`, `DIT`), certifications, and project highlights.
4. **CV & Portfolio Intelligence Agent** (`agents/cv_portfolio_agent.py`): Extracts PDF (`PyMuPDF`) and DOCX (`python-docx`) CVs, manages CV version lineage, preserves original files, recommends relevant GitHub/portfolio projects (`Nimza`, `EduVista`, `Stayscape`, `OfficeVoice`, `Voxa AI`, `Zuno`), and warns if a CV is outdated.
5. **Application Agent** (`agents/application_agent.py`): Selects the best CV attachment (with manual override support), drafts customized cover letters and application answers, enforces duplicate prevention, and queues drafts as `pending_approval`.
6. **Communication / Email Intelligence Agent** (`agents/communication_agent.py`): Monitors recruiter messages via Gmail API, detects requests for CVs/portfolios/interviews, attaches the matching current CV + portfolio links, and prepares editable draft replies for approval.
7. **Availability Agent** (`agents/availability_agent.py`): Queries Google Calendar FreeBusy and scheduled database interviews to propose conflict-free interview slots.
8. **Follow-up Agent** (`agents/followup_agent.py`): Detects submitted applications without responses past `FOLLOWUP_AFTER_DAYS` and prepares polite follow-up reminders for approval.

---

## Project Structure

```text
career pilot/
├── alembic/
│   ├── env.py                  # Alembic migration environment
│   └── versions/               # Schema migrations (0001 initial + 0002 email intelligence)
├── api/
│   ├── main.py                 # FastAPI entrypoint & lifespan hooks
│   ├── schemas.py              # Pydantic v2 validation schemas
│   └── routes/                 # REST endpoints (profile, cv/portfolio, jobs, apps, messages, notifications, interviews, followups, agents, dashboard)
├── agents/
│   ├── orchestrator.py         # LangGraph StateGraph supervisor
│   ├── state.py                # Shared LangGraph workflow state
│   ├── profile_agent.py
│   ├── cv_portfolio_agent.py
│   ├── job_finder_agent.py
│   ├── job_analyzer_agent.py
│   ├── application_agent.py
│   ├── communication_agent.py
│   ├── availability_agent.py
│   └── followup_agent.py
├── automation/
│   └── scheduler.py            # APScheduler background jobs
├── config/
│   ├── settings.py             # Pydantic BaseSettings (.env loader)
│   ├── logging_config.py       # Rotating file + console logging with secret redaction
│   ├── sample_profile.json     # Verified baseline profile (editable via config or dashboard)
│   └── sample_jobs.json        # Demo job listings
├── dashboard/
│   ├── templates/index.html    # Preserved FastAPI HTML dashboard UI
│   └── static/                 # CSS and vanilla JS client
├── frontend/                   # Next.js (App Router + TypeScript) Multi-User SaaS UI
│   ├── src/app/                # Pages: /login, /register, /onboarding, /dashboard, /settings
│   ├── src/components/         # Jobs, CV Library, Applications/PDF, Inbox, Interviews panels
│   ├── src/context/            # JWT AuthContext
│   └── src/lib/                # Typed REST API client & file downloader
├── database/
│   ├── models.py               # SQLAlchemy ORM models (PostgreSQL + SQLite test support)
│   ├── session.py              # Engine, pooling, init_db(), default seeding
│   └── init_postgres.sql       # Standalone PostgreSQL reference DDL
├── alembic.ini                 # Alembic CLI config
├── integrations/
│   ├── ollama_client.py        # Local Ollama HTTPX client (Qwen2.5 primary, Llama fallback)
│   ├── document_parser.py      # PyMuPDF + python-docx CV extraction & file preservation
│   ├── github_client.py        # GitHub REST API repository sync
│   ├── job_scraper.py          # BeautifulSoup4 + Remotive/Arbeitnow + URL scraper
│   ├── browser_automation.py   # Permitted Playwright automation + robots/CAPTCHA checks
│   ├── gmail_client.py         # Official Gmail OAuth2 client
│   └── calendar_client.py      # Official Google Calendar FreeBusy & event client
├── scripts/
│   ├── seed_demo.py            # Populates demo jobs, matches, drafts, messages & follow-ups
│   ├── google_auth_setup.py    # Interactive Gmail + Calendar OAuth2 token generator
│   └── build_zip.py            # Creates clean CareerPilot-AI.zip archive
├── docs/
│   ├── SETUP_GUIDE.md          # Detailed Windows configuration guide
│   └── API.md                  # REST API reference
├── tests/                      # Pytest suites
├── main.py                     # Uvicorn runner
├── requirements.txt
└── .env.example
```

---

## Quick Start on Windows

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

### 2. Configure Environment
```powershell
Copy-Item .env.example .env
```
Edit `.env` to configure your `DATABASE_URL` (PostgreSQL or quick local SQLite) and local **Ollama** model (`OLLAMA_MODEL=qwen2.5`).
See [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) for step-by-step setup of **PostgreSQL**, **Ollama (Qwen2.5 / Llama)**, **Gmail**, **Google Calendar**, and **GitHub**.

### 3. Run Migrations, Seed Demo Data & Start Backend
```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\seed_demo.py
.\.venv\Scripts\python.exe main.py
```
Open backend URLs:
- **Interactive Swagger API Docs:** `http://127.0.0.1:8000/docs`
- **Legacy HTML Dashboard:** `http://127.0.0.1:8000/`

### 4. Start the Next.js Multi-User SaaS Frontend
```powershell
cd frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```
Open your browser at `http://localhost:3000`:
- **Register a new user:** `/register` → onboarding wizard (`/onboarding`)
- **Or sign in with seeded demo account:** `/login` (`kinzaw133@gmail.com` / `CareerPilotDemo123!`)

### 5. Run Tests
```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## Safety & Governance Guarantees
- **No Fabrication:** System prompts, structured parsers, and `verify_grounded_content()` enforce truthfulness against the candidate's real Knowledge Base.
- **Original CV Preservation & Outdated CV Check:** Uploaded PDF/DOCX CVs are preserved intact on disk (`uploads/cvs/`); replaced versions are marked `is_latest=False` and blocked from accidental submission unless explicitly acknowledged.
- **Duplicate Application Guard:** Both `job_id` and normalized `(company, title)` signatures prevent duplicate applications.
- **Human-in-the-Loop Approvals:** Submitting applications and sending emails/follow-ups require explicit approval by default (`REQUIRE_APPLICATION_APPROVAL=true`, `REQUIRE_MESSAGE_APPROVAL=true`).
- **Compliance:** Checks `robots.txt`, stops on CAPTCHA/anti-bot gates, and redacts API keys from logs.
