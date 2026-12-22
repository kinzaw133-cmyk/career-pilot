"""Safe Autonomous Auto-Apply Agent supporting Manual, Approval, and Controlled Auto modes."""

from datetime import datetime, timezone
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from agents.application_agent import prepare_application_for_job
from agents.job_analyzer_agent import analyze_single_job
from database.models import Application, AutomationRule, Job, JobAnalysis, Profile
from integrations.browser_automation import PermittedBrowserAutomation
from services.audit_service import log_activity
from services.pdf_service import render_text_to_pdf_bytes
from services.profile_service import get_active_profile
from services.safety_service import (
    DuplicateApplicationError,
    check_cv_not_outdated,
    verify_grounded_content,
)


def _get_rule(db: Session, user_id: int, rule_name: str) -> Optional[AutomationRule]:
    return (
        db.query(AutomationRule)
        .filter(
            AutomationRule.user_id == user_id,
            AutomationRule.rule_name == rule_name,
        )
        .first()
    )


def get_auto_apply_mode(db: Session, user_id: int) -> str:
    """Resolve explicit mode: 'manual' | 'approval' | 'auto'."""
    rule = _get_rule(db, user_id, "auto_submit_applications")
    if rule is None:
        return "approval"
    cfg_mode = str((rule.config or {}).get("approval_mode") or "").strip().lower()
    if cfg_mode in ("manual", "approval", "auto"):
        if cfg_mode == "auto" and (not rule.enabled or rule.require_approval):
            return "approval"
        return cfg_mode
    if rule.enabled and not rule.require_approval:
        return "auto"
    return "approval"


def _submitted_today_count(db: Session, user_id: int) -> int:
    today_start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return (
        db.query(Application)
        .filter(
            Application.user_id == user_id,
            Application.submitted_at.isnot(None),
            Application.submitted_at >= today_start,
        )
        .count()
    )


def _build_applicant_data(profile: Profile, cover_letter: str) -> Dict[str, str]:
    links = profile.links or {}
    gh = str(profile.github_username or "").strip()
    gh_url = links.get("github") or (f"https://github.com/{gh}" if gh else "")
    return {
        "full_name": str(profile.full_name or "").strip(),
        "email": str(profile.email or "").strip(),
        "phone": str(profile.phone or "").strip(),
        "linkedin": str(links.get("linkedin") or "").strip(),
        "github": str(gh_url).strip(),
        "portfolio": str(profile.portfolio_url or links.get("portfolio") or "").strip(),
        "cover_letter": cover_letter or "",
    }


def run_auto_apply_for_job(
    db: Session,
    job_id: int,
    user_id: Optional[int] = None,
    open_browser_preview: bool = False,
    browser_client: Optional[PermittedBrowserAutomation] = None,
    workflow_run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Execute the end-to-end grounded application pipeline for one job:
    1. Analyze JD & score compatibility
    2. Select best matching current CV, tailor CV + cover letter + answers
    3. Verify grounding & anti-fabrication rules
    4. Respect mode:
       - manual: prepare draft only
       - approval: prepare draft (+ optional non-submitting browser pre-fill)
       - auto: open real URL, attach tailored ATS PDF, submit ONLY when all safety checks
         pass AND external website confirmation is explicitly verified.
    Never applies to sample/fake jobs, never bypasses CAPTCHAs, and never claims submission
    without verified confirmation.
    """
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    job = db.query(Job).filter(Job.id == job_id, Job.user_id == uid).first()
    if job is None:
        return {"ok": False, "status": "not_found", "reason": f"Job #{job_id} not found."}

    mode = get_auto_apply_mode(db, uid)
    rule = _get_rule(db, uid, "auto_submit_applications")
    min_score = float(rule.min_compatibility_score) if rule else 75.0
    max_daily = int(rule.max_daily_actions) if rule else 0

    analysis = (
        db.query(JobAnalysis)
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.job_id == job.id,
            JobAnalysis.profile_id == profile.id,
        )
        .first()
    )
    if analysis is None:
        analysis = analyze_single_job(
            db, job_id=job.id, workflow_run_id=workflow_run_id, user_id=uid
        )

    score = float(analysis.compatibility_score or 0.0)
    app = (
        db.query(Application)
        .options(joinedload(Application.selected_cv))
        .filter(Application.job_id == job.id, Application.user_id == uid)
        .first()
    )

    if app is not None and app.status == "submitted":
        return {
            "ok": True,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": False,
            "verified": True,
            "status": "already_submitted",
            "reason": "Application already submitted previously.",
        }

    if app is None:
        try:
            app = prepare_application_for_job(
                db,
                job_id=job.id,
                workflow_run_id=workflow_run_id,
                user_id=uid,
            )
        except DuplicateApplicationError as exc:
            return {
                "ok": False,
                "job_id": job.id,
                "mode": mode,
                "submitted": False,
                "verified": False,
                "status": "duplicate_blocked",
                "reason": str(exc),
            }

    grounding = verify_grounded_content(
        f"{app.customized_cv_markdown}\n\n{app.cover_letter}",
        profile,
        missing_skills=list(analysis.missing_skills or []),
    )
    app.grounded_facts_used = grounding

    if mode == "manual":
        app.notes = "Prepared in Manual mode. Review documents and submit manually."
        db.commit()
        return {
            "ok": True,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": False,
            "verified": False,
            "status": app.status,
            "compatibility_score": score,
            "reason": "Manual mode: tailored documents prepared for your review only.",
        }

    # Hard safety check: NEVER auto-apply to sample/fake jobs
    if str(job.source or "").strip().lower() == "sample":
        reason = "Sample/demo listings are strictly blocked from automatic submission."
        app.notes = reason
        log_activity(
            db,
            agent_name="AutoApplyAgent",
            action="sample_job_blocked",
            status="blocked",
            entity_type="application",
            entity_id=app.id,
            summary=f"Blocked auto-apply for sample job '{job.title}' ({job.company}).",
            workflow_run_id=workflow_run_id,
            user_id=uid,
        )
        db.commit()
        return {
            "ok": True,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": False,
            "verified": False,
            "status": app.status,
            "reason": reason,
        }

    if not grounding.get("grounded", False):
        reason = "Grounding safety check flagged potential unverified claims; blocked auto-submission."
        app.notes = reason
        db.commit()
        return {
            "ok": False,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": False,
            "verified": False,
            "status": app.status,
            "reason": reason,
            "grounding_warnings": grounding.get("warnings", []),
        }

    cv_ok, cv_msg = check_cv_not_outdated(db, app.selected_cv_id, user_id=uid)
    if not cv_ok:
        app.notes = cv_msg
        db.commit()
        return {
            "ok": False,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": False,
            "verified": False,
            "status": app.status,
            "reason": cv_msg,
        }

    allow_submit = False
    if mode == "auto":
        submitted_today = _submitted_today_count(db, uid)
        if score < min_score:
            reason = f"Match score {score}% is below auto-apply minimum {min_score}%."
            app.notes = reason
            db.commit()
            return {
                "ok": True,
                "application_id": app.id,
                "job_id": job.id,
                "mode": mode,
                "submitted": False,
                "verified": False,
                "status": app.status,
                "reason": reason,
            }
        if max_daily <= 0 or submitted_today >= max_daily:
            reason = f"Daily auto-apply limit reached ({submitted_today}/{max_daily})."
            app.notes = reason
            db.commit()
            return {
                "ok": True,
                "application_id": app.id,
                "job_id": job.id,
                "mode": mode,
                "submitted": False,
                "verified": False,
                "status": app.status,
                "reason": reason,
            }
        allow_submit = True
    elif not open_browser_preview:
        app.notes = "Approval mode: tailored application prepared and awaiting your approval."
        db.commit()
        return {
            "ok": True,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": False,
            "verified": False,
            "status": app.status,
            "compatibility_score": score,
            "reason": "Approval mode: awaiting your approval before opening/submitting.",
        }

    # Build temporary ATS PDF to upload to supported file input
    browser = browser_client or PermittedBrowserAutomation()
    applicant_data = _build_applicant_data(profile, app.cover_letter or "")
    tmp_pdf_path: Optional[str] = None
    try:
        pdf_bytes = render_text_to_pdf_bytes(
            title=f"{profile.full_name} - {job.title}",
            subtitle=f"{profile.email} | {profile.location}",
            body_markdown=app.customized_cv_markdown or "",
        )
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_pdf_path = tmp.name

        result = browser.fill_and_submit_application(
            url=job.source_url or "",
            applicant_data=applicant_data,
            cv_pdf_path=tmp_pdf_path,
            allow_submit=allow_submit,
        )
    finally:
        if tmp_pdf_path:
            Path(tmp_pdf_path).unlink(missing_ok=True)

    # ONLY mark submitted when external website explicitly confirmed submission
    if result.get("submitted") is True and result.get("verified") is True:
        now = datetime.now(timezone.utc)
        app.status = "submitted"
        app.submitted_at = now
        app.last_contact_at = now
        app.submission_method = "auto_apply_playwright_verified"
        conf_url = result.get("confirmation_url") or job.source_url
        conf_txt = result.get("confirmation_text") or "confirmed"
        app.notes = f"Verified submission ({conf_txt}) at {conf_url}"
        job.status = "applied"
        log_activity(
            db,
            agent_name="AutoApplyAgent",
            action="application_submitted_verified",
            status="success",
            entity_type="application",
            entity_id=app.id,
            summary=f"Verified external submission for '{job.title}' at '{job.company}' ({conf_txt}).",
            details={
                "confirmation_url": conf_url,
                "uploaded_cv": result.get("uploaded_cv", False),
                "filled_fields": result.get("filled_fields", []),
            },
            workflow_run_id=workflow_run_id,
            user_id=uid,
        )
        db.commit()
        return {
            "ok": True,
            "application_id": app.id,
            "job_id": job.id,
            "mode": mode,
            "submitted": True,
            "verified": True,
            "status": "submitted",
            "confirmation_url": conf_url,
            "confirmation_text": conf_txt,
            "uploaded_cv": result.get("uploaded_cv", False),
            "filled_fields": result.get("filled_fields", []),
        }

    note = result.get("reason") or "Submission was not verified externally."
    app.notes = note
    log_activity(
        db,
        agent_name="AutoApplyAgent",
        action="auto_apply_halted",
        status="blocked" if result.get("blocked") else "warning",
        entity_type="application",
        entity_id=app.id,
        summary=f"Auto-apply did NOT mark '{job.title}' submitted: {note}",
        details={
            "mode": mode,
            "blocked": result.get("blocked", False),
            "filled_fields": result.get("filled_fields", []),
            "uploaded_cv": result.get("uploaded_cv", False),
        },
        workflow_run_id=workflow_run_id,
        user_id=uid,
    )
    db.commit()
    return {
        "ok": bool(result.get("ok")),
        "application_id": app.id,
        "job_id": job.id,
        "mode": mode,
        "submitted": False,
        "verified": False,
        "blocked": bool(result.get("blocked", False)),
        "status": app.status,
        "filled_fields": result.get("filled_fields", []),
        "uploaded_cv": result.get("uploaded_cv", False),
        "reason": note,
    }


def run_auto_apply_batch(
    db: Session,
    user_id: Optional[int] = None,
    max_jobs: int = 3,
    workflow_run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Process eligible high-match jobs (never sample listings in auto mode) up to max_jobs."""
    profile = get_active_profile(db, user_id=user_id)
    uid = profile.user_id
    mode = get_auto_apply_mode(db, uid)
    rule = _get_rule(db, uid, "auto_submit_applications")
    min_score = float(rule.min_compatibility_score) if rule else 75.0

    rows = (
        db.query(JobAnalysis, Job)
        .join(Job, Job.id == JobAnalysis.job_id)
        .filter(
            JobAnalysis.user_id == uid,
            JobAnalysis.profile_id == profile.id,
            JobAnalysis.compatibility_score >= min_score,
            Job.status.notin_(["applied", "expired", "rejected"]),
        )
        .order_by(JobAnalysis.compatibility_score.desc())
        .limit(max(1, min(max_jobs, 20)))
        .all()
    )

    results: List[Dict[str, Any]] = []
    submitted_count = 0
    prepared_count = 0
    blocked_count = 0

    for _analysis, job in rows:
        if mode == "auto" and str(job.source or "").lower() == "sample":
            continue
        res = run_auto_apply_for_job(
            db,
            job_id=job.id,
            user_id=uid,
            open_browser_preview=False,
            workflow_run_id=workflow_run_id,
        )
        results.append(res)
        if res.get("submitted") and res.get("verified"):
            submitted_count += 1
        elif res.get("blocked"):
            blocked_count += 1
        elif res.get("application_id"):
            prepared_count += 1

    log_activity(
        db,
        agent_name="AutoApplyAgent",
        action="auto_apply_batch",
        summary=(
            f"Auto-apply batch ({mode}): {len(results)} evaluated, "
            f"{prepared_count} prepared, {submitted_count} verified submitted, {blocked_count} blocked."
        ),
        workflow_run_id=workflow_run_id,
        user_id=uid,
    )
    db.commit()
    return {
        "mode": mode,
        "processed": len(results),
        "prepared_count": prepared_count,
        "submitted_count": submitted_count,
        "blocked_count": blocked_count,
        "results": results,
    }
