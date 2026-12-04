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
    assert len(metadata) == 43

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


def test_phase2_downgrade_and_reupgrade_preserves_change_type_check_constraint(tmp_path):
    database = tmp_path / "phase2_check.db"
    url = f"sqlite:///{database.as_posix()}"
    project_root = Path(__file__).resolve().parents[2]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)

    def inspect_table():
        conn = sqlite3.connect(database)
        ddl = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='change_manifest_entry'"
        ).fetchone()[0]
        fks = conn.execute("PRAGMA foreign_key_list('change_manifest_entry')").fetchall()
        cols = [row[1] for row in conn.execute("PRAGMA table_info('change_manifest_entry')").fetchall()]
        conn.close()
        return ddl, fks, cols

    command.upgrade(config, "head")
    ddl_up, fks_up, cols_up = inspect_table()
    assert "CHECK" in ddl_up.upper()
    assert "ADDED" in ddl_up and "UNCHANGED" in ddl_up
    assert any(fk[2] == "change_manifest" and fk[3] == "manifest_id" for fk in fks_up)
    assert "execution_id" in cols_up

    command.downgrade(config, "a87b8a2662f2")
    ddl_down, fks_down, cols_down = inspect_table()
    assert "CHECK" in ddl_down.upper()
    assert "ADDED" in ddl_down and "UNCHANGED" in ddl_down
    assert any(fk[2] == "change_manifest" and fk[3] == "manifest_id" for fk in fks_down)
    assert "execution_id" not in cols_down

    command.upgrade(config, "head")
    ddl_reup, fks_reup, cols_reup = inspect_table()
    assert "CHECK" in ddl_reup.upper()
    assert any(fk[2] == "change_manifest" and fk[3] == "manifest_id" for fk in fks_reup)
    assert "execution_id" in cols_reup

    conn = sqlite3.connect(database)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "INSERT INTO change_manifest_entry (entry_id, manifest_id, file_path, change_type, symlink_escape) "
        "VALUES ('e1', 'm1', 'a.py', 'ADDED', 0)"
    )
    try:
        conn.execute(
            "INSERT INTO change_manifest_entry (entry_id, manifest_id, file_path, change_type, symlink_escape) "
            "VALUES ('e2', 'm1', 'b.py', 'INVALID', 0)"
        )
        raise AssertionError("Expected IntegrityError for invalid change_type")
    except sqlite3.IntegrityError:
        pass
    finally:
        conn.close()
