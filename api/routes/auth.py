"""Authentication, user registration, login, and career onboarding endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.rate_limit import rate_limit_dependency
from api.schemas import (
    AuthTokenResponse,
    OnboardingRequest,
    ProfileResponse,
    UserLoginRequest,
    UserResponse,
    UserRegisterRequest,
)
from database.models import User
from database.session import get_db, set_postgres_rls_user
from services.auth_service import (
    AuthenticationError,
    authenticate_user,
    create_access_token,
    register_user,
)
from services.profile_service import get_active_profile, update_profile

router = APIRouter(prefix="/api/auth", tags=["Authentication & Onboarding"])


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency("auth", "auth_rate_limit_per_minute"))],
)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Create a new isolated CareerPilot SaaS user account, profile, and JWT access token."""
    try:
        user = register_user(
            db=db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            profession=payload.profession,
        )
    except AuthenticationError as exc:
        detail = str(exc)
        low = detail.lower()
        code = (
            status.HTTP_409_CONFLICT
            if ("already exists" in low or "already registered" in low)
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=detail) from exc

    set_postgres_rls_user(db, user.id)
    initial_updates = {
        "location": payload.location,
        "work_preference": payload.work_preference,
        "salary_expectation": payload.salary_expectation,
        "experience_years": payload.experience_years,
        "desired_roles": payload.desired_roles,
        "skills": payload.skills,
        "github_username": payload.github_username,
        "portfolio_url": payload.portfolio_url,
    }
    if payload.linkedin_url:
        initial_updates["links"] = {"linkedin": payload.linkedin_url}
    if any(
        [
            payload.profession,
            payload.skills,
            payload.desired_roles,
            payload.location,
        ]
    ):
        initial_updates["onboarding_completed"] = True

    profile = update_profile(db, initial_updates, user_id=user.id)
    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    return AuthTokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
        profile=ProfileResponse.model_validate(profile),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_dependency("auth", "auth_rate_limit_per_minute"))],
)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Authenticate with email and password and issue a Bearer JWT token."""
    try:
        user = authenticate_user(db=db, email=payload.email, password=payload.password)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    set_postgres_rls_user(db, user.id)
    profile = get_active_profile(db, user_id=user.id)
    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    return AuthTokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
        profile=ProfileResponse.model_validate(profile),
    )


@router.get("/me", response_model=AuthTokenResponse)
def get_me(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> AuthTokenResponse:
    """Return the authenticated user, refreshed profile, and fresh access token."""
    profile = get_active_profile(db, user_id=current_user.id)
    token = create_access_token(
        user_id=current_user.id, email=current_user.email, role=current_user.role
    )
    return AuthTokenResponse(
        access_token=token,
        user=UserResponse.model_validate(current_user),
        profile=ProfileResponse.model_validate(profile),
    )


@router.post("/onboarding", response_model=ProfileResponse)
def complete_onboarding(
    payload: OnboardingRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Save career onboarding details and mark onboarding completed for current_user."""
    updates = payload.model_dump(exclude_unset=True)
    updates["onboarding_completed"] = True
    profile = update_profile(db, updates, user_id=current_user.id)
    return ProfileResponse.model_validate(profile)
