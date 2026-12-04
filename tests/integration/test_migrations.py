import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from src.st_app import models


def test_initial_migration_upgrade_downgrade_cycle(tmp_path):
    database = tmp_path / "migration.db"
    url = f"sqlite:///{database.as_posix()}"
    project_root = Path(__file__).resolve().parents[2]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)

    command.upgrade(config, "head")
    engine = create_engine(url)
    migrated = set(inspect(engine).get_table_names())
    metadata = set(models.Base.metadata.tables)
    assert metadata <= migrated
    assert "alembic_version" in migrated
    assert len(metadata) == 42

    for table_name in metadata:
        assert table_name in migrated

    inspector = inspect(engine)
    task_foreign_keys = inspector.get_foreign_keys("task")
    assert {"project_id", "user_id"} <= {
        column
        for foreign_key in task_foreign_keys
        for column in foreign_key["constrained_columns"]
    }
    claim_uniques = inspector.get_unique_constraints("claim")
    assert any(
        set(constraint["column_names"]) == {"idempotency_key"}
        for constraint in claim_uniques
    )

    command.downgrade(config, "base")
    sqlite = sqlite3.connect(database)
    remaining = {
        row[0]
        for row in sqlite.execute(
            "select name from sqlite_master where type = 'table'"
        )
    }
    sqlite.close()
    assert remaining == {"alembic_version"}

    command.upgrade(config, "head")
    engine.dispose()
    reupgraded = set(inspect(create_engine(url)).get_table_names())
    assert metadata <= reupgraded
