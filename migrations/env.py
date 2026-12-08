import os
from alembic import context
from sqlalchemy import engine_from_config, pool

from src.st_app import models  # noqa: F401
from src.st_app.database import Base

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.st_app import models  # noqa: F401


config = context.config
target_metadata = Base.metadata
DATABASE_URL = config.get_main_option("sqlalchemy.url") or os.getenv("DATABASE_URL") or "postgresql+psycopg://secure_token:secure_token_dev_only@postgres:5432/secure_token"
config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))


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
