import subprocess
import sys


def test_worker_entrypoint_registers_every_domain_table() -> None:
    code = (
        "import app.worker;"
        "from app.core.database import Base;"
        "assert 'users' in Base.metadata.tables;"
        "assert 'materials' in Base.metadata.tables"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr