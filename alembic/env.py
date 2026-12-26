"""Alembic environment configuration wired to CareerPilot AI settings and SQLAlchemy metadata."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from config.settings import get_settings
from database.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Resolve URL in priority order: -x db_url=... > explicit alembic.ini/programmatic URL > Settings.database_url
x_args = context.get_x_argument(as_dictionary=True)
configured_url = (config.get_main_option("sqlalchemy.url") or "").strip()
target_url = x_args.get("db_url") or configured_url or get_settings().database_url
# Escape '%' for ConfigParser compatibility when storing back into config options
config.set_main_option("sqlalchemy.url", target_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=target_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    section = dict(config.get_section(config.config_ini_section, {}))
    section["sqlalchemy.url"] = target_url
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
