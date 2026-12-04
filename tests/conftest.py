import os
import tempfile
from pathlib import Path

# Must run before src.st_app.database is imported, so tests never touch the development database.
_database = Path(tempfile.mkdtemp(prefix="st-tests-")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_database.as_posix()}"

from src.st_app.database import initialize_database

initialize_database()
