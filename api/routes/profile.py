"""Per-user candidate profile CRUD endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import ProfileResponse, ProfileUpdateRequest
from database.models import User
from database.session import get_db
from services.profile_service import (
    get_active_profile,
    reset_profile_to_default,
    update_profile,
)

router = APIRouter(prefix="/api/profile", tags=["Profile"])


@router.get("", response_model=ProfileResponse)
def read_profile(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ProfileResponse:
    """Retrieve the authenticated user's candidate profile."""
    profile = get_active_profile(db, user_id=current_user.id)
    return ProfileResponse.model_validate(profile)


@router.put("", response_model=ProfileResponse)
def edit_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Update editable fields on the authenticated user's candidate profile."""
    profile = update_profile(
        db, payload.model_dump(exclude_unset=True), user_id=current_user.id
    )
    return ProfileResponse.model_validate(profile)


@router.post("/reset", response_model=ProfileResponse)
def reset_profile(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ProfileResponse:
    """Reset the authenticated demo user's profile back to the sample_profile.json baseline."""
    try:
        profile = reset_profile_to_default(db, user_id=current_user.id)
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    return ProfileResponse.model_validate(profile)
