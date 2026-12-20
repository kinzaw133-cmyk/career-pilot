"""Tests for integrations: BeautifulSoup job parser, robots/CAPTCHA guard, local Ollama AI (HTTPX/Qwen2.5/Llama), Gmail/Calendar offline mode."""

from datetime import datetime, timedelta, timezone

from integrations.browser_automation import contains_anti_bot_gate
from integrations.calendar_client import GoogleCalendarClient
from integrations.gmail_client import GmailClient
from integrations.job_scraper import (
    JobScraper,
    clean_html_text,
    extract_job_from_html,
    extract_skills_from_text,
)
from integrations.ollama_client import OllamaClient


def test_beautifulsoup_job_extraction_and_json_ld():
    html = """
    <html>
      <head>
        <title>Junior Full-Stack Developer - SkyLabs</title>
        <script type="application/ld+json">
          {
            "@type": "JobPosting",
            "title": "Junior Full-Stack Developer",
            "hiringOrganization": {"name": "SkyLabs"},
            "jobLocationType": "TELECOMMUTE",
            "description": "<p>Work with React, Next.js, TypeScript, Python, FastAPI, and PostgreSQL.</p>"
          }
        </script>
      </head>
      <body><h1>Ignored</h1></body>
    </html>
    """
    parsed = extract_job_from_html(html, url="https://example.com/job/1")
    assert parsed["title"] == "Junior Full-Stack Developer"
    assert parsed["company"] == "SkyLabs"
    assert parsed["remote_type"] == "remote"
    assert parsed["experience_level"] == "junior"
    assert "FastAPI" in parsed["skills_required"]
    assert "PostgreSQL" in parsed["skills_required"]


def test_clean_html_and_skills_extraction():
    cleaned = clean_html_text("<div><script>alert(1)</script><p>Hello <b>FastAPI</b> &amp; Tailwind CSS</p></div>")
    assert "alert(1)" not in cleaned
    assert "Hello FastAPI & Tailwind CSS" in cleaned

    skills = extract_skills_from_text("Seeking Next.js, TypeScript, Supabase, Django, and REST APIs.")
    for expected in ["Next.js", "TypeScript", "Supabase", "Django", "REST APIs"]:
        assert expected in skills


def test_captcha_gate_detection():
    assert contains_anti_bot_gate("<div class='g-recaptcha'></div>") is True
    assert contains_anti_bot_gate("Please verify you are human to continue") is True
    assert contains_anti_bot_gate("<h1>Junior Python Developer</h1>") is False


def test_ollama_disabled_and_connection_error_fallback(monkeypatch):
    import httpx

    disabled_client = OllamaClient(enabled=False)
    assert disabled_client.is_configured is False
    res = disabled_client.chat_json(
        "sys", "user", lambda: {"compatibility_score": 82, "recommendation": "strong_match"}
    )
    assert res["compatibility_score"] == 82
    assert res["_model_used"] == "heuristic_offline"

    # Simulate Ollama server not running (ConnectError)
    def fake_post_connect_err(self, url, **kwargs):
        raise httpx.ConnectError("Connection refused")

    def fake_get_connect_err(self, url, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx.Client, "post", fake_post_connect_err)
    monkeypatch.setattr(httpx.Client, "get", fake_get_connect_err)

    OllamaClient.clear_connection_cache()
    client = OllamaClient(base_url="http://localhost:11434", model="qwen2.5", fallback_model="llama3.2", enabled=True)
    conn_info = client.check_connection()
    assert conn_info["available"] is False
    assert "ollama serve" in conn_info["error"]

    OllamaClient.clear_connection_cache()
    fb_res = client.chat_json(
        "sys", "user", lambda: {"compatibility_score": 77, "recommendation": "good_match"}
    )
    assert fb_res["compatibility_score"] == 77
    assert fb_res["_model_used"] == "heuristic_fallback"
    assert "Cannot connect to Ollama" in fb_res["_ollama_error"]


def test_ollama_httpx_qwen_primary_and_llama_fallback(monkeypatch):
    import httpx

    calls = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict, text: str = ""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request("POST", "http://localhost:11434/api/chat")
                resp = httpx.Response(self.status_code, text=self.text, request=req)
                raise httpx.HTTPStatusError("HTTP error", request=req, response=resp)

        def json(self):
            return self._payload

    def fake_post_qwen(self, url, json=None, **kwargs):
        calls.append(json["model"])
        return FakeResponse(
            200,
            {
                "message": {
                    "content": '```json\n{"compatibility_score": 91, "recommendation": "strong_match"}\n```'
                }
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post_qwen)
    OllamaClient.clear_connection_cache()
    client = OllamaClient(model="qwen2.5", fallback_model="llama3.2", enabled=True)
    out = client.chat_json("sys", "user", lambda: {"compatibility_score": 0})
    assert calls == ["qwen2.5"]
    assert out["compatibility_score"] == 91
    assert out["_model_used"] == "ollama:qwen2.5"

    # Now test primary model 404 -> falls back automatically to Llama when no qwen2.5:* tag exists
    calls.clear()

    def fake_get_only_llama(self, url, **kwargs):
        return FakeResponse(200, {"models": [{"name": "llama3.2"}]})

    def fake_post_llama_fallback(self, url, json=None, **kwargs):
        calls.append(json["model"])
        if json["model"] == "qwen2.5":
            return FakeResponse(404, {}, text="model 'qwen2.5' not found")
        return FakeResponse(200, {"message": {"content": '{"summary": "Analyzed by Llama"}'}})

    monkeypatch.setattr(httpx.Client, "get", fake_get_only_llama)
    monkeypatch.setattr(httpx.Client, "post", fake_post_llama_fallback)
    out2 = client.chat_json("sys", "user", lambda: {"summary": "fallback"})
    assert calls == ["qwen2.5", "llama3.2"]
    assert out2["summary"] == "Analyzed by Llama"
    assert out2["_model_used"] == "ollama:llama3.2"

    # Test text call via Ollama HTTPX
    def fake_post_text(self, url, json=None, **kwargs):
        return FakeResponse(200, {"message": {"content": "Polite local Ollama reply."}})

    monkeypatch.setattr(httpx.Client, "post", fake_post_text)
    txt = client.chat_text("sys", "user", lambda: "fallback text")
    assert txt == "Polite local Ollama reply."


def test_sample_job_scraper_and_offline_google_clients():
    scraper = JobScraper()
    jobs = scraper.fetch_sample_jobs(limit=5)
    assert len(jobs) == 5
    assert jobs[0]["company"] == "NovaStack Labs"

    gmail = GmailClient()
    assert gmail.is_configured is False
    fetch_res = gmail.fetch_recruiter_messages()
    assert fetch_res["mode"] == "offline"

    cal = GoogleCalendarClient()
    assert cal.is_configured is False
    busy_start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    busy_end = busy_start + timedelta(hours=2)
    avail = cal.find_available_slots(
        days_ahead=3,
        local_busy_intervals=[(busy_start, busy_end)],
        max_slots=3,
    )
    assert avail["source"] == "local_schedule"
    assert len(avail["slots"]) == 3
    # Confirm first slot doesn't overlap the busy 09:00-11:00 block
    first_start = datetime.fromisoformat(avail["slots"][0]["start"])
    assert not (first_start >= busy_start and first_start < busy_end)


def test_remotive_arbeitnow_and_github_parsers_with_mocked_http(monkeypatch):
    from integrations.github_client import GitHubClient

    class FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def fake_get(self, url, **kwargs):
        if "remotive.com" in url:
            return FakeResp(
                {
                    "jobs": [
                        {
                            "id": 901,
                            "url": "https://remotive.com/remote-jobs/901",
                            "title": "Junior Next.js & Python Developer",
                            "company_name": "RemoteLab",
                            "candidate_required_location": "Worldwide",
                            "job_type": "full_time",
                            "description": "<p>Build with Next.js, TypeScript, Supabase, and Python Django.</p>",
                            "tags": ["nextjs", "python"],
                        }
                    ]
                }
            )
        if "arbeitnow.com" in url:
            return FakeResp(
                {
                    "data": [
                        {
                            "slug": "junior-django-902",
                            "url": "https://arbeitnow.com/view/902",
                            "title": "Junior Python Django Developer",
                            "company_name": "EuroTech",
                            "location": "Remote",
                            "remote": True,
                            "job_types": ["Full-time"],
                            "description": "<p>Django, DRF, PostgreSQL developer role.</p>",
                            "tags": ["python", "django"],
                        }
                    ]
                }
            )
        if "api.github.com" in url:
            return FakeResp(
                [
                    {
                        "name": "voxa-ai1",
                        "full_name": "kinzaw133-cmyk/voxa-ai1",
                        "html_url": "https://github.com/kinzaw133-cmyk/voxa-ai1",
                        "homepage": "",
                        "description": "AI Voice Chatbot",
                        "language": "Python",
                        "topics": ["django", "openai"],
                        "stargazers_count": 3,
                        "forks_count": 1,
                        "fork": False,
                        "pushed_at": "2026-11-01T12:00:00Z",
                    }
                ]
            )
        raise AssertionError(f"Unexpected URL: {url}")

    import httpx

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    scraper = JobScraper()
    rem_jobs = scraper.fetch_remotive_jobs(query="developer", limit=5)
    assert len(rem_jobs) == 1
    assert rem_jobs[0]["company"] == "RemoteLab"
    assert "Supabase" in rem_jobs[0]["skills_required"]

    arb_jobs = scraper.fetch_arbeitnow_jobs(query="django", remote_only=True, limit=5)
    assert len(arb_jobs) == 1
    assert arb_jobs[0]["company"] == "EuroTech"

    gh = GitHubClient(username="kinzaw133-cmyk")
    gh_res = gh.fetch_public_repositories()
    assert gh_res["ok"] is True
    assert gh_res["repositories"][0]["repo_name"] == "voxa-ai1"


def test_robots_url_validation_rejects_invalid_scheme():
    from integrations.browser_automation import is_url_permitted_by_robots

    assert is_url_permitted_by_robots("javascript:alert(1)", "CareerPilotAI/1.0") is False
    assert is_url_permitted_by_robots("file:///etc/passwd", "CareerPilotAI/1.0") is False


def test_ollama_strict_local_only_and_prefix_tag_resolution(monkeypatch):
    import httpx
    from config.settings import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ollama_local_only", True)
    monkeypatch.setattr(settings, "ollama_cloud_enabled", True)
    monkeypatch.setattr(settings, "ollama_prefer_cloud", True)
    monkeypatch.setattr(settings, "ollama_api_key", "dummy-key")

    # Strict local-only mode ignores cloud env vars unless caller opts in explicitly
    local_client = OllamaClient(
        model="qwen2.5", fallback_model="llama3.2", enabled=True, num_predict=384
    )
    assert local_client.local_only is True
    assert local_client.cloud_enabled is False
    assert local_client.cloud_configured is False
    assert local_client.prefer_cloud is False

    calls = []
    captured_options = []

    class FakeResp:
        def __init__(self, status_code: int, payload: dict, text: str = ""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request("POST", "http://localhost:11434/api/chat")
                resp = httpx.Response(self.status_code, text=self.text, request=req)
                raise httpx.HTTPStatusError("HTTP error", request=req, response=resp)

        def json(self):
            return self._payload

    def fake_get_tags(self, url, **kwargs):
        return FakeResp(200, {"models": [{"name": "qwen2.5:1.5b"}]})

    def fake_post_chat(self, url, json=None, **kwargs):
        calls.append(json["model"])
        captured_options.append(json.get("options", {}))
        if json["model"] == "qwen2.5":
            return FakeResp(404, {}, text="model 'qwen2.5' not found")
        assert json["model"] == "qwen2.5:1.5b"
        return FakeResp(200, {"message": {"content": '{"ok": true}'}})

    monkeypatch.setattr(httpx.Client, "get", fake_get_tags)
    monkeypatch.setattr(httpx.Client, "post", fake_post_chat)
    OllamaClient.clear_connection_cache()

    status = local_client.check_connection()
    assert status["available"] is True
    assert status["primary_model_ready"] is True
    assert status["resolved_model"] == "qwen2.5:1.5b"
    assert status["cloud_configured"] is False

    # Resolves qwen2.5 -> qwen2.5:1.5b BEFORE trying llama3.2, and passes num_predict
    out1 = local_client.chat_json("sys", "usr", lambda: {"ok": False})
    assert out1["_model_used"] == "ollama:qwen2.5:1.5b"
    assert calls == ["qwen2.5", "qwen2.5:1.5b"]
    assert captured_options[-1]["num_predict"] == 384
    assert captured_options[-1]["num_ctx"] == 2048

    # Second call uses cached resolved tag directly without a wasted 404
    calls.clear()
    out2 = local_client.chat_json("sys", "usr", lambda: {"ok": False})
    assert out2["_model_used"] == "ollama:qwen2.5:1.5b"
    assert calls == ["qwen2.5:1.5b"]
