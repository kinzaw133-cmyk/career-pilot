"""Permitted Playwright browser automation with robots.txt and CAPTCHA safety guards."""

import logging
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from config.settings import get_settings

logger = logging.getLogger("careerpilot.integrations.playwright")

CAPTCHA_SIGNATURES = (
    "recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "verify you are human",
    "are you a robot",
    "captcha",
)


def is_url_permitted_by_robots(url: str, user_agent: str) -> bool:
    """Check robots.txt before scraping or opening a public job page."""
    settings = get_settings()
    if not settings.playwright_respect_robots:
        return True

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False

    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        rp.read()
        return rp.can_fetch(user_agent, url)
    except Exception as exc:
        logger.debug("robots.txt check unreachable for %s (%s); defaulting cautious allow for public GET.", robots_url, exc)
        return True


def contains_anti_bot_gate(html: str) -> bool:
    """Detect CAPTCHA or anti-bot gates so CareerPilot AI never attempts to bypass them."""
    lowered = (html or "").lower()
    return any(sig in lowered for sig in CAPTCHA_SIGNATURES)


class PermittedBrowserAutomation:
    """
    Playwright helper strictly scoped to permitted job page reading and
    human-in-the-loop pre-fill previews (never auto-submits or bypasses CAPTCHAs).
    """

    def __init__(self, headless: Optional[bool] = None):
        settings = get_settings()
        self.headless = (
            headless if headless is not None else settings.playwright_headless
        )
        self.user_agent = settings.job_scraper_user_agent

    def fetch_rendered_html(self, url: str, timeout_ms: int = 15000) -> Dict[str, Any]:
        """Render a permitted public job URL using Playwright and return HTML or block reason."""
        if not is_url_permitted_by_robots(url, self.user_agent):
            return {
                "ok": False,
                "blocked": True,
                "reason": f"Disallowed by robots.txt policy for {url}",
                "html": "",
            }

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            return {
                "ok": False,
                "blocked": False,
                "reason": f"Playwright not installed: {exc}",
                "html": "",
            }

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.headless)
                context = browser.new_context(user_agent=self.user_agent)
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(1200)
                html = page.content()
                browser.close()

            if contains_anti_bot_gate(html):
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "Anti-bot/CAPTCHA gate detected; CareerPilot AI stops automatically for compliance.",
                    "html": "",
                }

            return {"ok": True, "blocked": False, "html": html}
        except Exception as exc:
            logger.warning("Playwright fetch failed for %s: %s", url, exc)
            return {"ok": False, "blocked": False, "reason": str(exc), "html": ""}

    def prefill_application_preview(
        self,
        url: str,
        applicant_data: Dict[str, str],
        screenshot_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Open an application form, pre-fill standard fields, and capture a preview
        WITHOUT clicking submit. Requires user review and approval.
        """
        if not is_url_permitted_by_robots(url, self.user_agent):
            return {
                "ok": False,
                "reason": f"Disallowed by robots.txt for {url}",
                "filled_fields": [],
            }

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            return {"ok": False, "reason": f"Playwright not installed: {exc}", "filled_fields": []}

        filled_fields = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.headless)
                context = browser.new_context(user_agent=self.user_agent)
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=15000)

                if contains_anti_bot_gate(page.content()):
                    browser.close()
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": "CAPTCHA detected on application page; manual completion required.",
                        "filled_fields": [],
                    }

                field_selectors = {
                    "full_name": ["input[name*='name' i]", "input[id*='name' i]"],
                    "email": ["input[type='email']", "input[name*='email' i]"],
                    "phone": ["input[type='tel']", "input[name*='phone' i]"],
                    "linkedin": ["input[name*='linkedin' i]"],
                    "github": ["input[name*='github' i]"],
                    "portfolio": ["input[name*='portfolio' i]", "input[name*='website' i]"],
                    "cover_letter": ["textarea[name*='cover' i]", "textarea"],
                }

                for key, selectors in field_selectors.items():
                    value = applicant_data.get(key)
                    if not value:
                        continue
                    for selector in selectors:
                        loc = page.locator(selector).first
                        if loc.count() > 0 and loc.is_visible():
                            loc.fill(value)
                            filled_fields.append(key)
                            break

                saved_preview = None
                if screenshot_path:
                    out = Path(screenshot_path)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(out), full_page=True)
                    saved_preview = str(out)

                browser.close()

            return {
                "ok": True,
                "submitted": False,
                "note": "Preview pre-filled only. Final submission requires user approval.",
                "filled_fields": filled_fields,
                "screenshot_path": saved_preview,
            }
        except Exception as exc:
            logger.warning("Playwright form preview failed for %s: %s", url, exc)
            return {"ok": False, "reason": str(exc), "filled_fields": filled_fields}

    def fill_and_submit_application(
        self,
        url: str,
        applicant_data: Dict[str, str],
        cv_pdf_path: Optional[str] = None,
        allow_submit: bool = False,
        timeout_ms: int = 20000,
    ) -> Dict[str, Any]:
        """
        Open a permitted job application URL, fill supported fields, attach tailored CV PDF,
        and submit ONLY when allow_submit=True and no CAPTCHA/login gate is detected.
        Returns submitted=True ONLY when explicit submission confirmation text is verified.
        """
        parsed = urlparse(url or "")
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {
                "ok": False,
                "submitted": False,
                "verified": False,
                "blocked": True,
                "reason": "Missing or invalid HTTP(S) application URL.",
                "filled_fields": [],
            }
        if not is_url_permitted_by_robots(url, self.user_agent):
            return {
                "ok": False,
                "submitted": False,
                "verified": False,
                "blocked": True,
                "reason": f"Disallowed by robots.txt for {url}",
                "filled_fields": [],
            }

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            return {
                "ok": False,
                "submitted": False,
                "verified": False,
                "blocked": False,
                "reason": f"Playwright not installed: {exc}",
                "filled_fields": [],
            }

        filled_fields = []
        uploaded_cv = False
        confirmation_markers = (
            "thank you for applying",
            "application received",
            "application submitted",
            "successfully submitted",
            "we have received your application",
            "thanks for applying",
            "your application has been sent",
        )

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.headless)
                context = browser.new_context(user_agent=self.user_agent)
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(900)

                html = page.content()
                if contains_anti_bot_gate(html):
                    browser.close()
                    return {
                        "ok": False,
                        "submitted": False,
                        "verified": False,
                        "blocked": True,
                        "reason": "CAPTCHA / anti-bot gate detected; stopped without bypassing.",
                        "filled_fields": [],
                    }

                if page.locator("input[type='password']:visible").count() > 0:
                    browser.close()
                    return {
                        "ok": False,
                        "submitted": False,
                        "verified": False,
                        "blocked": True,
                        "reason": "Account login wall detected; manual sign-in required.",
                        "filled_fields": [],
                    }

                field_selectors = {
                    "full_name": ["input[name*='name' i]", "input[id*='name' i]"],
                    "email": ["input[type='email']", "input[name*='email' i]"],
                    "phone": ["input[type='tel']", "input[name*='phone' i]"],
                    "linkedin": ["input[name*='linkedin' i]"],
                    "github": ["input[name*='github' i]"],
                    "portfolio": ["input[name*='portfolio' i]", "input[name*='website' i]"],
                    "cover_letter": ["textarea[name*='cover' i]", "textarea"],
                }

                for key, selectors in field_selectors.items():
                    value = applicant_data.get(key)
                    if not value:
                        continue
                    for selector in selectors:
                        loc = page.locator(selector).first
                        if loc.count() > 0 and loc.is_visible():
                            loc.fill(value)
                            filled_fields.append(key)
                            break

                if cv_pdf_path and Path(cv_pdf_path).exists():
                    file_input = page.locator("input[type='file']").first
                    if file_input.count() > 0:
                        file_input.set_input_files(str(cv_pdf_path))
                        uploaded_cv = True

                if not allow_submit:
                    browser.close()
                    return {
                        "ok": True,
                        "submitted": False,
                        "verified": False,
                        "blocked": False,
                        "uploaded_cv": uploaded_cv,
                        "filled_fields": filled_fields,
                        "reason": "Approval mode: form pre-filled only; awaiting user approval before submission.",
                    }

                submit_selectors = [
                    "button[type='submit']",
                    "input[type='submit']",
                    "button:has-text('Submit Application')",
                    "button:has-text('Apply Now')",
                    "button:has-text('Submit')",
                ]
                clicked = False
                for sel in submit_selectors:
                    btn = page.locator(sel).first
                    if btn.count() > 0 and btn.is_visible():
                        btn.click()
                        clicked = True
                        break

                if not clicked:
                    browser.close()
                    return {
                        "ok": False,
                        "submitted": False,
                        "verified": False,
                        "blocked": False,
                        "uploaded_cv": uploaded_cv,
                        "filled_fields": filled_fields,
                        "reason": "Could not locate a supported submit button on the application page.",
                    }

                page.wait_for_timeout(2000)
                post_html = page.content()
                if contains_anti_bot_gate(post_html):
                    browser.close()
                    return {
                        "ok": False,
                        "submitted": False,
                        "verified": False,
                        "blocked": True,
                        "uploaded_cv": uploaded_cv,
                        "filled_fields": filled_fields,
                        "reason": "CAPTCHA / verification challenge appeared after clicking submit; completion unverified.",
                    }

                post_text = page.inner_text("body").lower() if page.locator("body").count() > 0 else ""
                matched_marker = next((m for m in confirmation_markers if m in post_text), None)
                final_url = page.url
                browser.close()

                if not matched_marker:
                    return {
                        "ok": False,
                        "submitted": False,
                        "verified": False,
                        "blocked": False,
                        "uploaded_cv": uploaded_cv,
                        "filled_fields": filled_fields,
                        "confirmation_url": final_url,
                        "reason": "Submission could not be verified (no confirmation message detected). Please verify manually before marking as submitted.",
                    }

                return {
                    "ok": True,
                    "submitted": True,
                    "verified": True,
                    "blocked": False,
                    "uploaded_cv": uploaded_cv,
                    "filled_fields": filled_fields,
                    "confirmation_url": final_url,
                    "confirmation_text": matched_marker,
                }
        except Exception as exc:
            logger.warning("Auto-apply browser run failed for %s: %s", url, exc)
            return {
                "ok": False,
                "submitted": False,
                "verified": False,
                "blocked": False,
                "uploaded_cv": uploaded_cv,
                "filled_fields": filled_fields,
                "reason": str(exc),
            }
