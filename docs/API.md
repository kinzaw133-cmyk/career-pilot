# CareerPilot AI — REST API Reference

Interactive OpenAPI / Swagger UI is always available at `http://127.0.0.1:8000/docs` when running the server.

All user-scoped endpoints require an `Authorization: Bearer <jwt_token>` header obtained from `/api/auth/register` or `/api/auth/login`, isolating every user's profile, CVs, jobs, applications, emails, notifications, and OAuth tokens.

---

## Authentication, Onboarding & Per-User Google OAuth

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/auth/register` | Register a new isolated user account, create profile & return JWT |
| `POST` | `/api/auth/login` | Authenticate email + password and return Bearer JWT |
| `GET` | `/api/auth/me` | Return authenticated user, profile & refreshed JWT |
| `POST` | `/api/auth/onboarding` | Complete user onboarding form (roles, skills, preferences, links) |
| `GET` | `/api/oauth/google/status` | Check per-user Google Gmail/Calendar OAuth connection status |
| `GET` | `/api/oauth/google/authorize-url` | Generate Google OAuth 2.0 consent URL signed for current user |
| `GET` | `/api/oauth/google/callback` | Exchange OAuth code, encrypt token with Fernet & store per user |
| `DELETE` | `/api/oauth/google/disconnect` | Disconnect & remove current user's stored Google OAuth token |

---

## Health & Dashboard

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Serves the interactive CareerPilot AI web dashboard |
| `GET` | `/api/health` | Returns DB health, integration status, and safety configuration |
| `GET` | `/api/dashboard/summary` | Aggregated KPIs, top matched jobs, applications, messages, interviews, follow-ups, and logs |

---

## Centralized Profile Knowledge Base

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/profile` | Retrieve the active candidate Knowledge Base profile |
| `PUT` | `/api/profile` | Update skills, education, certifications, projects, experience, links, or preferences |
| `POST` | `/api/profile/reset` | Reset profile back to `config/sample_profile.json` baseline |

---

## CV Management & Portfolio Intelligence

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/cv` | List stored CV versions (`?include_archived=false&latest_only=false`) |
| `GET` | `/api/cv/{cv_id}` | View extracted CV text, parsed sections, skills, and file hash |
| `POST` | `/api/cv/upload` | Upload PDF, DOCX, or TXT CV (`multipart/form-data`), preserving original file |
| `GET` | `/api/cv/{cv_id}/extracted-profile` | Preview extracted contact, education, certs, skills & projects for review |
| `POST` | `/api/cv/{cv_id}/apply-to-profile` | Save user-reviewed CV extraction into reusable Profile (preserves CV) |
| `POST` | `/api/cv/{cv_id}/replace` | Upload newer version replacing `cv_id` while preserving history |
| `PATCH` | `/api/cv/{cv_id}` | Update title, role focus, default flag, or archive status |
| `GET` | `/api/cv/{cv_id}/freshness` | Check if CV is current or superseded |
| `GET` | `/api/cv/{cv_id}/download` | Download the preserved original CV file |
| `POST` | `/api/cv/select-for-job/{job_id}` | Run intelligent CV selection & project recommendation for a job |
| `GET` | `/api/portfolio` | Return Knowledge Base, portfolio URL, GitHub repos, and CVs |
| `POST` | `/api/portfolio/github/sync` | Sync public repositories from GitHub REST API |

---

## Jobs & Analysis

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/jobs` | List jobs with scores (`?status=&remote_type=&min_score=&search=`) |
| `GET` | `/api/jobs/{job_id}` | Detailed view of a job and its compatibility analysis |
| `POST` | `/api/jobs` | Manually add a job posting |
| `PATCH` | `/api/jobs/{job_id}/status` | Update status (`discovered`, `analyzed`, `shortlisted`, `applied`, `archived`) |
| `POST` | `/api/jobs/discover` | Trigger Job Finder + Job Analyzer agents across permitted sources |
| `POST` | `/api/jobs/{job_id}/analyze` | Run Job Analyzer + CV selection on a single job |

---

## Applications & Approvals

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/applications` | List applications (`?status=`) |
| `GET` | `/api/applications/{app_id}` | View full single application details |
| `POST` | `/api/applications/preview` | Preview job-specific tailored CV, cover letter, match breakdown & grounding check |
| `POST` | `/api/applications/prepare` | Generate grounded cover letter, answers, project picks & CV selection |
| `GET` | `/api/applications/{app_id}/download-cv-pdf` | Download tailored customized CV rendered as PDF (`PyMuPDF`) |
| `GET` | `/api/applications/{app_id}/download-cover-letter-pdf` | Download customized cover letter rendered as PDF (`PyMuPDF`) |
| `PATCH` | `/api/applications/{app_id}/select-cv` | Manually override the attached CV document |
| `POST` | `/api/applications/{app_id}/approve` | Approve draft and save optional user edits |
| `POST` | `/api/applications/{app_id}/reject` | Reject/withdraw an application draft |
| `POST` | `/api/applications/{app_id}/submit` | Submit approved application (blocks duplicates, unapproved, and outdated CVs) |
| `PATCH` | `/api/applications/{app_id}/status` | Update tracking stage (`interviewing`, `offer`, `rejected`, `withdrawn`) |

---

## Recruiter Messages, Email Intelligence, Notifications & Interviews

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/messages` | List messages (`?status=&classification=&job_related_only=`) |
| `GET` | `/api/messages/oauth-status` | Check Gmail OAuth 2.0 connection, minimal scopes & configured account |
| `GET` | `/api/messages/{msg_id}/thread` | View full chronological conversation history for the email thread |
| `POST` | `/api/messages/ingest` | Ingest email, filter non-job noise, classify, and draft grounded reply |
| `POST` | `/api/messages/sync` | Sync Gmail inbox (excluding promos/social) and run Email Intelligence |
| `POST` | `/api/messages/{msg_id}/draft-reply` | Regenerate conversation-aware reply draft + CV/portfolio check |
| `POST` | `/api/messages/{msg_id}/create-gmail-draft` | Save reply draft directly in Gmail Drafts |
| `POST` | `/api/messages/{msg_id}/approve-send` | Approve & send reply (with CV attachment & duplicate-reply guard) |
| `POST` | `/api/messages/{msg_id}/confirm-interview` | Verify calendar conflicts & schedule confirmed interview event |
| `POST` | `/api/messages/{msg_id}/dismiss` | Dismiss a message |
| `GET` | `/api/applications/{app_id}/communications` | Full application timeline (messages, interviews, follow-ups) |
| `GET` | `/api/notifications` | List urgent & high-priority recruiter email alerts |
| `POST` | `/api/notifications/{id}/read` | Mark notification read |
| `POST` | `/api/notifications/mark-all-read` | Mark all unread notifications read |
| `GET` | `/api/interviews` | List proposed and scheduled interviews |
| `GET` | `/api/interviews/availability` | Query Availability Agent + Google Calendar for open slots |
| `POST` | `/api/interviews` | Create or schedule an interview |
| `PATCH` | `/api/interviews/{interview_id}` | Update interview details or status |

---

## Follow-Ups, LangGraph Orchestrator & Automation Rules

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/followups` | List follow-up reminders |
| `POST` | `/api/followups/scan` | Scan stale submitted applications and draft follow-ups |
| `POST` | `/api/followups/{id}/approve-send` | Approve and send/record follow-up |
| `POST` | `/api/followups/{id}/dismiss` | Dismiss a follow-up reminder |
| `POST` | `/api/agents/orchestrate` | Run LangGraph workflow (`full_cycle`, `discover_and_analyze`, `prepare_top_matches`, `sync_inbox`, `followup_sweep`) |
| `GET` | `/api/agents/runs` | View audit trail of agent and safety actions |
| `GET` | `/api/agents/rules` | List explicit automation governance rules |
| `PUT` | `/api/agents/rules/{rule_name}` | Enable/disable rules and adjust thresholds |
| `GET` | `/api/agents/scheduler` | View APScheduler status and registered periodic tasks |
