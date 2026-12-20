"""Per-user CV management, GitHub sync, and Portfolio Intelligence endpoints."""

from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import (
    ApplyCVToProfileRequest,
    CVDocumentDetailResponse,
    CVDocumentSummary,
    CVExtractedProfileResponse,
    CVUpdateMetadataRequest,
    GitHubRepositoryResponse,
    PortfolioIntelligenceResponse,
    ProfileResponse,
)
from config.settings import get_settings
from database.models import User
from database.session import get_db
from services.cv_portfolio_service import (
    apply_cv_to_profile,
    check_cv_freshness,
    get_cv_detail,
    get_extracted_profile_preview,
    list_cvs,
    list_github_repositories,
    sync_github_repositories,
    update_cv_metadata,
    upload_and_parse_cv,
)
from services.job_service import get_job_detail
from services.profile_service import get_active_profile

router = APIRouter(tags=["CV & Portfolio Intelligence"])


@router.get("/api/cv", response_model=List[CVDocumentSummary])
def get_cvs(
    include_archived: bool = Query(default=False),
    latest_only: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[CVDocumentSummary]:
    """List the authenticated user's CV documents with version metadata."""
    docs = list_cvs(
        db,
        include_archived=include_archived,
        latest_only=latest_only,
        user_id=current_user.id,
    )
    return [CVDocumentSummary.model_validate(d) for d in docs]


@router.get("/api/cv/{cv_id}", response_model=CVDocumentDetailResponse)
def get_cv(
    cv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CVDocumentDetailResponse:
    """Get extracted text, parsed skills/projects, and version metadata for a user's CV."""
    doc = get_cv_detail(db, cv_id, user_id=current_user.id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"CV #{cv_id} not found.")
    return CVDocumentDetailResponse.model_validate(doc)


async def _read_cv_upload_bounded(file: UploadFile) -> bytes:
    """Read uploaded CV bytes with a hard size limit to protect RAM on constrained laptops."""
    max_bytes = get_settings().cv_max_upload_bytes
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded CV exceeds the maximum allowed size of {max_mb:.0f} MB.",
        )
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded CV file is empty.")
    return raw_bytes


@router.post("/api/cv/upload", response_model=CVDocumentDetailResponse, status_code=201)
async def upload_cv(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    role_focus: str = Form(default="Full-Stack Developer"),
    version_group: Optional[str] = Form(default=None),
    is_default: bool = Form(default=False),
    notes: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CVDocumentDetailResponse:
    """Upload a PDF, DOCX, or TXT CV into user-isolated storage and parse structured sections."""
    filename = file.filename or "uploaded_cv.pdf"
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in ("pdf", "docx", "txt"):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '.{ext}'. Upload a PDF, DOCX, or TXT CV.",
        )

    raw_bytes = await _read_cv_upload_bounded(file)

    doc = upload_and_parse_cv(
        db=db,
        original_filename=filename,
        file_bytes=raw_bytes,
        title=title,
        role_focus=role_focus,
        version_group=version_group,
        is_default=is_default,
        notes=notes,
        user_id=current_user.id,
    )
    return CVDocumentDetailResponse.model_validate(doc)


@router.post("/api/cv/{cv_id}/replace", response_model=CVDocumentDetailResponse, status_code=201)
async def replace_cv(
    cv_id: int,
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    role_focus: Optional[str] = Form(default=None),
    is_default: bool = Form(default=False),
    notes: str = Form(default="Updated CV version"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CVDocumentDetailResponse:
    """Upload a new CV version replacing cv_id while preserving the original file in history."""
    existing = get_cv_detail(db, cv_id, user_id=current_user.id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"CV #{cv_id} not found.")

    filename = file.filename or "updated_cv.pdf"
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in ("pdf", "docx", "txt"):
        raise HTTPException(status_code=400, detail="Upload a PDF, DOCX, or TXT file.")

    raw_bytes = await _read_cv_upload_bounded(file)

    new_doc = upload_and_parse_cv(
        db=db,
        original_filename=filename,
        file_bytes=raw_bytes,
        title=title,
        role_focus=role_focus or existing.role_focus,
        version_group=existing.version_group,
        replace_cv_id=cv_id,
        is_default=is_default or existing.is_default,
        notes=notes,
        user_id=current_user.id,
    )
    return CVDocumentDetailResponse.model_validate(new_doc)


@router.get("/api/cv/{cv_id}/extracted-profile", response_model=CVExtractedProfileResponse)
def get_cv_extracted_profile(
    cv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CVExtractedProfileResponse:
    """Return structured contact, education, certs, skills, experience & projects for user review."""
    preview = get_extracted_profile_preview(db, cv_id, user_id=current_user.id)
    if preview is None:
        raise HTTPException(status_code=404, detail=f"CV #{cv_id} not found.")
    return CVExtractedProfileResponse.model_validate(preview)


@router.post("/api/cv/{cv_id}/apply-to-profile", response_model=ProfileResponse)
def apply_cv_extracted_profile(
    cv_id: int,
    payload: ApplyCVToProfileRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Save user-reviewed CV extraction into the reusable Profile while preserving the CV."""
    reviewed = payload.model_dump(exclude_unset=True)
    replace_lists = reviewed.pop("replace_lists", False)
    profile = apply_cv_to_profile(
        db,
        cv_id=cv_id,
        reviewed_data=reviewed,
        replace_lists=replace_lists,
        user_id=current_user.id,
    )
    if profile is None:
        raise HTTPException(status_code=404, detail=f"CV #{cv_id} not found.")
    return ProfileResponse.model_validate(profile)


@router.patch("/api/cv/{cv_id}", response_model=CVDocumentSummary)
def patch_cv(
    cv_id: int,
    payload: CVUpdateMetadataRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CVDocumentSummary:
    """Update CV organization metadata for a user's CV."""
    doc = update_cv_metadata(
        db,
        cv_id=cv_id,
        user_id=current_user.id,
        **payload.model_dump(exclude_unset=True),
    )
    if doc is None:
        raise HTTPException(status_code=404, detail=f"CV #{cv_id} not found.")
    return CVDocumentSummary.model_validate(doc)


@router.get("/api/cv/{cv_id}/freshness")
def cv_freshness(
    cv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Verify whether a user's CV is current or superseded by a newer version."""
    return check_cv_freshness(db, cv_id, user_id=current_user.id)


@router.get("/api/cv/{cv_id}/download")
def download_cv(
    cv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Download the preserved original CV file owned by current_user."""
    doc = get_cv_detail(db, cv_id, user_id=current_user.id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"CV #{cv_id} not found.")
    user_root = (Path(get_settings().cv_storage_dir) / f"user_{current_user.id}").resolve()
    file_path = Path(doc.stored_path).resolve()
    if not file_path.is_relative_to(user_root):
        raise HTTPException(
            status_code=403, detail="Access denied: CV path outside user storage."
        )
    if not file_path.exists():
        raise HTTPException(
            status_code=404, detail="Preserved CV file not found on disk."
        )
    return FileResponse(
        path=str(file_path),
        filename=doc.original_filename,
        media_type="application/octet-stream",
    )


@router.post("/api/cv/select-for-job/{job_id}")
def select_cv_for_job_endpoint(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Analyze a job and recommend the best matching CV and portfolio projects for current_user."""
    detail = get_job_detail(db, job_id, user_id=current_user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Job #{job_id} not found.")
    try:
        from agents.cv_portfolio_agent import select_best_cv_for_job
    except ImportError as exc:
        raise HTTPException(
            status_code=501, detail=f"CVPortfolioAgent not available yet: {exc}"
        ) from exc

    profile = get_active_profile(db, user_id=current_user.id)
    return select_best_cv_for_job(db, detail["job"], profile, user_id=current_user.id)


@router.get("/api/portfolio", response_model=PortfolioIntelligenceResponse)
def get_portfolio_intelligence(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> PortfolioIntelligenceResponse:
    """Return user's knowledge base, portfolio URL, GitHub repos, and CVs."""
    profile = get_active_profile(db, user_id=current_user.id)
    repos = list_github_repositories(db, user_id=current_user.id)
    cvs = list_cvs(db, include_archived=False, user_id=current_user.id)
    gh_user = profile.github_username or ""
    return PortfolioIntelligenceResponse(
        profile=ProfileResponse.model_validate(profile),
        portfolio_url=profile.portfolio_url or "",
        github_profile_url=f"https://github.com/{gh_user}" if gh_user else "",
        repositories=[GitHubRepositoryResponse.model_validate(r) for r in repos],
        cvs=[CVDocumentSummary.model_validate(c) for c in cvs],
    )


@router.post("/api/portfolio/github/sync")
def sync_github(
    username: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Fetch public repositories from GitHub API and refresh user's cache."""
    return sync_github_repositories(db, username=username, user_id=current_user.id)
