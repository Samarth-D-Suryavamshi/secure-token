import os

from alembic import context
from sqlalchemy import engine_from_config, pool

from src.st_app import models  # noqa: F401
from src.st_app.database import Base

config = context.config
target_metadata = Base.metadata
# An explicitly configured URL wins; otherwise follow the application's DATABASE_URL.
DATABASE_URL = config.get_main_option("sqlalchemy.url") or os.getenv(
    "DATABASE_URL", "sqlite:///./secure_token.db"
)
config.set_main_option("sqlalchemy.url", DATABASE_URL)


def run_migrations_offline() -> None:
    context.configure(url=DATABASE_URL, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
