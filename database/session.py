"""Database engine, session management, PostgreSQL RLS context, initialization, and seeding helpers."""

from contextlib import contextmanager
import hashlib
import json
import logging
from pathlib import Path
from typing import Generator, Optional

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from config.settings import get_settings
from database.models import (
    Base,
    CVDocument,
    GitHubRepository,
    Profile,
    User,
)
from services.auth_service import hash_password, seed_user_automation_rules

logger = logging.getLogger("careerpilot.database")

_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker] = None


def build_engine(database_url: Optional[str] = None) -> Engine:
    """Create a configured SQLAlchemy engine for PostgreSQL or SQLite."""
    settings = get_settings()
    url = database_url or settings.database_url

    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        return create_engine(
            url,
            connect_args=connect_args,
            future=True,
            pool_pre_ping=True,
        )

    return create_engine(
        url,
        future=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=settings.db_pool_recycle,
        pool_pre_ping=True,
    )


def get_engine() -> Engine:
    """Get or initialize the singleton SQLAlchemy engine."""
    global _engine, _session_factory
    if _engine is None:
        _engine = build_engine()
        _session_factory = sessionmaker(
            bind=_engine, autocommit=False, autoflush=False, expire_on_commit=False
        )
    return _engine


def SessionLocal() -> Session:
    """Create a new database session using the configured session factory."""
    global _session_factory
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory()


def reset_engine(database_url: Optional[str] = None) -> Engine:
    """Dispose existing engine and reinitialize (useful for tests)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = build_engine(database_url)
    _session_factory = sessionmaker(
        bind=_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    return _engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def set_postgres_rls_user(db: Session, user_id: int) -> None:
    """Set PostgreSQL session variable app.current_user_id for database-enforced RLS."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": str(user_id)},
        )


@contextmanager
def db_session_scope() -> Generator[Session, None, None]:
    """Context manager for background tasks, agents, and CLI scripts."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _load_default_profile_data() -> dict:
    settings = get_settings()
    profile_path = Path(settings.default_profile_path)
    if profile_path.exists():
        with profile_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "full_name": "Kinza Noor",
        "headline": "Junior Full-Stack & Python Developer",
        "email": "kinzaw133@gmail.com",
        "phone": "+92 3482897820",
        "location": "Karachi, Pakistan",
        "github_username": "kinzaw133-cmyk",
        "portfolio_url": "https://kinzanoor-portfoli.vercel.app/",
        "skills": [
            "JavaScript",
            "TypeScript",
            "React.js",
            "Next.js",
            "Python",
            "Django",
            "Tailwind CSS",
            "Supabase",
            "PostgreSQL",
        ],
        "experience": [],
        "education": [],
        "certifications": [],
        "projects": [],
        "preferences": {"remote_only": True, "min_compatibility_score": 60},
        "links": {
            "github": "https://github.com/kinzaw133-cmyk",
            "portfolio": "https://kinzanoor-portfoli.vercel.app/",
        },
    }


def _seed_baseline_cvs_and_repos(db: Session, profile: Profile) -> None:
    """Seed baseline CV records and known GitHub repositories for the demo/initial user."""
    settings = get_settings()
    storage_dir = Path(settings.cv_storage_dir) / f"user_{profile.user_id}"
    storage_dir.mkdir(parents=True, exist_ok=True)

    existing_cvs = db.query(CVDocument).filter(CVDocument.user_id == profile.user_id).count()
    if existing_cvs == 0:
        fullstack_text = (
            "KINZA NOOR - FULL-STACK DEVELOPER\n"
            "Karachi, Pakistan | +92 3482897820 | kinzaw133@gmail.com\n"
            "GitHub: https://github.com/kinzaw133-cmyk | Portfolio: https://kinzanoor-portfoli.vercel.app/\n\n"
            "PROFESSIONAL SUMMARY\n"
            "Computer Science student with practical experience building web applications. "
            "Skilled in Next.js, React, TypeScript, Tailwind CSS, and Supabase.\n\n"
            "TECHNICAL SKILLS\n"
            "JavaScript, TypeScript, HTML5, CSS3, React.js, Next.js, Astro, Tailwind CSS, "
            "Node.js, Supabase, PostgreSQL, MongoDB, Django, Framer Motion, React Hook Form, "
            "Zod, SweetAlert2, Recharts, Leaflet, Git, GitHub, VS Code, Vercel.\n\n"
            "PROJECTS\n"
            "- Nimza - Restaurant Web Application (Team of 2): Team leader & frontend developer; Next.js, TypeScript, Tailwind CSS, Supabase (nimza-r.vercel.app).\n"
            "- EduVista - Education Web Platform: Next.js 15, React 19, TypeScript, Supabase auth, PostgreSQL RLS, Realtime, Tailwind CSS (eduvista-ao2j.vercel.app).\n"
            "- Stayscape - Hotel & Resort Discovery Platform: Next.js App Router, TypeScript, Tailwind CSS, Leaflet, OpenStreetMap, Framer Motion, Supabase, AI concierge chatbot.\n\n"
            "EDUCATION\n"
            "BSCS - Allama Iqbal Open University (4th Semester | Expected Graduation: 2028)\n"
            "DIT - ITC\n\n"
            "CERTIFICATIONS\n"
            "Web Development - IBM SkillsBuild (November 2026); Cyber Job Simulation - Deloitte, Forage (August 2026)."
        )
        python_text = (
            "KINZA NOOR - PYTHON DEVELOPER\n"
            "Karachi, Pakistan | +92 3482897820 | kinzaw133@gmail.com\n"
            "GitHub: https://github.com/kinzaw133-cmyk | Portfolio: https://kinzanoor-portfoli.vercel.app/\n\n"
            "PROFESSIONAL SUMMARY\n"
            "Computer Science student and Python developer with hands-on experience building Django web applications, "
            "AI-powered voice assistants, and 3D games.\n\n"
            "TECHNICAL SKILLS\n"
            "Python, JavaScript, HTML5, CSS3, Django, Django REST Framework (DRF), Web Speech API, "
            "AI-Powered Applications, AI API Integration, Panda3D, SpeechRecognition, Scikit-learn, "
            "NumPy, Pandas, python-dotenv, SQLite, PostgreSQL, MongoDB, Git, GitHub, VS Code, Vercel.\n\n"
            "PROJECTS\n"
            "- Zuno - 3D Adventure Game: Python, Panda3D (github.com/kinzaw133-cmyk/zuno).\n"
            "- OfficeVoice - AI Voice-Based Office Automation: Python, Django, DRF, SQLite, JavaScript, Web Speech API, AI API (github.com/kinzaw133-cmyk/officevoice).\n"
            "- Voxa AI - AI Voice Chatbot: Python, Django, JavaScript, HTML, CSS, OpenAI API (github.com/kinzaw133-cmyk/voxa-ai1).\n\n"
            "EDUCATION\n"
            "BSCS - Allama Iqbal Open University (4th Semester | Expected Graduation: 2028)\n"
            "DIT - ITC\n\n"
            "CERTIFICATIONS\n"
            "Web Development - IBM SkillsBuild (November 2026); Cyber Job Simulation - Deloitte, Forage (August 2026)."
        )

        baseline_cvs = [
            {
                "version_group": "fullstack-developer",
                "title": "Kinza Noor — Full-Stack Developer CV",
                "role_focus": "Full-Stack Developer",
                "filename": "kinza_noor_fullstack_cv_v1.txt",
                "text": fullstack_text,
                "skills": [
                    "JavaScript", "TypeScript", "HTML5", "CSS3", "React.js", "Next.js",
                    "Astro", "Tailwind CSS", "Node.js", "Supabase", "PostgreSQL",
                    "MongoDB", "Django", "Framer Motion", "React Hook Form", "Zod",
                    "SweetAlert2", "Recharts", "Leaflet", "Git", "GitHub", "Vercel",
                ],
                "projects": [
                    p
                    for p in (profile.projects or [])
                    if p.get("name") in ("Nimza", "EduVista", "Stayscape", "Personal Portfolio")
                ],
                "is_default": True,
            },
            {
                "version_group": "python-developer",
                "title": "Kinza Noor — Python Developer CV",
                "role_focus": "Python Developer",
                "filename": "kinza_noor_python_cv_v1.txt",
                "text": python_text,
                "skills": [
                    "Python", "JavaScript", "HTML5", "CSS3", "Django",
                    "Django REST Framework (DRF)", "Web Speech API", "OpenAI API",
                    "AI API Integration", "Panda3D", "SpeechRecognition",
                    "Scikit-learn", "NumPy", "Pandas", "python-dotenv",
                    "SQLite", "PostgreSQL", "MongoDB", "Git", "GitHub", "Vercel",
                ],
                "projects": [
                    p
                    for p in (profile.projects or [])
                    if p.get("name") in ("Zuno", "OfficeVoice", "Voxa AI")
                ],
                "is_default": False,
            },
        ]

        for cv_item in baseline_cvs:
            file_path = storage_dir / cv_item["filename"]
            raw_bytes = cv_item["text"].encode("utf-8")
            if not file_path.exists():
                file_path.write_bytes(raw_bytes)
            file_hash = hashlib.sha256(raw_bytes).hexdigest()
            db.add(
                CVDocument(
                    user_id=profile.user_id,
                    profile_id=profile.id,
                    version_group=cv_item["version_group"],
                    version_number=1,
                    title=cv_item["title"],
                    role_focus=cv_item["role_focus"],
                    original_filename=cv_item["filename"],
                    stored_path=str(file_path),
                    file_format="txt",
                    file_size_bytes=len(raw_bytes),
                    file_hash=file_hash,
                    extracted_text=cv_item["text"],
                    parsed_sections={
                        "education": profile.education,
                        "certifications": profile.certifications,
                        "experience": profile.experience,
                    },
                    skills=cv_item["skills"],
                    projects=cv_item["projects"],
                    is_latest=True,
                    is_default=cv_item["is_default"],
                    is_archived=False,
                    notes="Seeded baseline CV extracted from Kinza Noor's resume. Upload PDF/DOCX to replace or version.",
                )
            )

    existing_repos = (
        db.query(GitHubRepository)
        .filter(GitHubRepository.user_id == profile.user_id)
        .count()
    )
    if existing_repos == 0:
        username = profile.github_username or "kinzaw133-cmyk"
        seed_repos = [
            {
                "repo_name": "officevoice",
                "full_name": f"{username}/officevoice",
                "html_url": f"https://github.com/{username}/officevoice",
                "homepage_url": "",
                "description": "AI Voice-Based Office Automation built with Python, Django, DRF, SQLite, JavaScript, and Web Speech API.",
                "primary_language": "Python",
                "languages": ["Python", "JavaScript", "HTML", "CSS"],
                "topics": ["django", "drf", "voice-assistant", "ai-automation"],
            },
            {
                "repo_name": "voxa-ai1",
                "full_name": f"{username}/voxa-ai1",
                "html_url": f"https://github.com/{username}/voxa-ai1",
                "homepage_url": "",
                "description": "AI Voice Chatbot supporting Urdu greetings, customizable voice selection, and OpenAI API integration.",
                "primary_language": "Python",
                "languages": ["Python", "JavaScript", "HTML", "CSS"],
                "topics": ["django", "openai", "chatbot", "voice-ai"],
            },
            {
                "repo_name": "zuno",
                "full_name": f"{username}/zuno",
                "html_url": f"https://github.com/{username}/zuno",
                "homepage_url": "",
                "description": "Colorful low-poly 3D adventure game developed with Python and Panda3D.",
                "primary_language": "Python",
                "languages": ["Python"],
                "topics": ["panda3d", "3d-game", "python"],
            },
            {
                "repo_name": "nimza",
                "full_name": f"{username}/nimza",
                "html_url": f"https://github.com/{username}",
                "homepage_url": "https://nimza-r.vercel.app",
                "description": "Restaurant web application built with Next.js, TypeScript, Tailwind CSS, and Supabase (Team of 2 - Team Leader).",
                "primary_language": "TypeScript",
                "languages": ["TypeScript", "JavaScript", "CSS"],
                "topics": ["nextjs", "typescript", "tailwindcss", "supabase"],
            },
            {
                "repo_name": "eduvista",
                "full_name": f"{username}/eduvista",
                "html_url": f"https://github.com/{username}",
                "homepage_url": "https://eduvista-ao2j.vercel.app",
                "description": "Education web platform using Next.js 15, React 19, TypeScript, Supabase Auth, PostgreSQL RLS, and Realtime.",
                "primary_language": "TypeScript",
                "languages": ["TypeScript", "JavaScript", "CSS"],
                "topics": ["nextjs", "react", "supabase", "postgresql"],
            },
            {
                "repo_name": "stayscape",
                "full_name": f"{username}/stayscape",
                "html_url": f"https://github.com/{username}",
                "homepage_url": "",
                "description": "Hotel & Resort discovery platform using Next.js App Router, TypeScript, Tailwind CSS, Leaflet, Framer Motion, Supabase, and AI concierge chatbot.",
                "primary_language": "TypeScript",
                "languages": ["TypeScript", "JavaScript", "CSS"],
                "topics": ["nextjs", "leaflet", "framer-motion", "supabase"],
            },
        ]
        for repo in seed_repos:
            db.add(
                GitHubRepository(
                    user_id=profile.user_id,
                    profile_id=profile.id,
                    github_username=username,
                    **repo,
                )
            )


def seed_defaults(db: Session) -> None:
    """Seed initial demo user, profile, baseline CVs, GitHub repos, and governance rules if empty.

    Strictly disabled when APP_ENV=production.
    """
    if get_settings().is_production:
        logger.info("Skipping demo data seeding in production environment.")
        return
    data = _load_default_profile_data()
    default_email = (data.get("email") or "kinzaw133@gmail.com").strip().lower()

    user = db.query(User).order_by(User.id.asc()).first()
    if user is None:
        user = User(
            email=default_email,
            password_hash=hash_password("CareerPilotDemo123!"),
            full_name=data.get("full_name", "Kinza Noor"),
            is_active=True,
            is_verified=True,
        )
        db.add(user)
        db.flush()
        logger.info("Seeded default user account (%s).", user.email)

    profile = db.query(Profile).filter(Profile.user_id == user.id).first()
    if profile is None:
        prefs = data.get("preferences", {})
        desired = prefs.get("target_roles", [])
        profile = Profile(
            user_id=user.id,
            full_name=data.get("full_name", "Kinza Noor"),
            headline=data.get("headline", "Junior Full-Stack & Python Developer"),
            profession=data.get("headline", "Junior Full-Stack & Python Developer"),
            email=default_email,
            phone=data.get("phone", "+92 3482897820"),
            location=data.get("location", "Karachi, Pakistan"),
            work_preference="remote" if prefs.get("remote_only", True) else "any",
            salary_expectation=data.get("salary_expectation", "Negotiable"),
            experience_years=float(data.get("experience_years", 1.0)),
            desired_roles=desired,
            github_username=data.get("github_username", "kinzaw133-cmyk"),
            portfolio_url=data.get(
                "portfolio_url", "https://kinzanoor-portfoli.vercel.app/"
            ),
            summary=data.get("summary", ""),
            skills=data.get("skills", []),
            experience=data.get("experience", []),
            education=data.get("education", []),
            certifications=data.get("certifications", []),
            projects=data.get("projects", []),
            preferences=prefs,
            links=data.get("links", {}),
            onboarding_completed=True,
            is_active=True,
        )
        db.add(profile)
        db.flush()
        logger.info("Seeded initial default profile for %s.", profile.full_name)

        # Only seed baseline CVs & GitHub repos on initial demo account setup
        _seed_baseline_cvs_and_repos(db, profile)

    seed_user_automation_rules(db, user.id)
    db.commit()


def _ensure_additive_columns(engine: Engine) -> None:
    """Apply safe, strictly additive column upgrades for existing databases."""
    inspector = inspect(engine)
    if "users" in set(inspector.get_table_names()):
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "role" not in user_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
                )
            logger.info("Added missing additive column users.role with default 'user'.")


def init_db(engine: Optional[Engine] = None) -> None:
    """Create database tables and seed demo defaults for development and tests only.

    In production (APP_ENV=production), database schema is managed by Alembic migrations
    and demo seeding must never run.
    """
    if get_settings().is_production:
        raise RuntimeError(
            "init_db() must not be called in production. "
            "Run Alembic migrations (`alembic upgrade head`) instead."
        )
    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)
    _ensure_additive_columns(target_engine)
    session_maker = sessionmaker(
        bind=target_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    with session_maker() as db:
        seed_defaults(db)
    logger.info("Database initialized successfully.")


def check_db_health() -> dict:
    """Verify database connectivity and return dialect info."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "healthy", "dialect": engine.dialect.name}
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        error_detail = (
            "Database connectivity check failed."
            if get_settings().is_production
            else str(exc)
        )
        return {"status": "unhealthy", "error": error_detail}
