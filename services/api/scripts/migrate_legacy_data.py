"""One-time migration from the legacy PostgreSQL + S3 development stack to portable SQLite + files.

Usage:
    python scripts/migrate_legacy_data.py --replace \
        --source-database-url postgresql+psycopg://practice:local-change-me@localhost:5432/practice \
        --source-uploads ../../.superpowers/legacy-backup/s3
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import domain
from app.core.database import Base, create_database_engine
from app.core.settings import PROJECT_ROOT, Settings

DEFAULT_SOURCE_URL = "postgresql+psycopg://practice:local-change-me@localhost:5432/practice"
DEFAULT_SOURCE_UPLOADS = PROJECT_ROOT / ".superpowers" / "legacy-backup" / "s3"


def _remove_sqlite_files(database_path: Path) -> None:
    for candidate in (
        database_path,
        database_path.with_name(database_path.name + "-wal"),
        database_path.with_name(database_path.name + "-shm"),
    ):
        candidate.unlink(missing_ok=True)


def migrate(
    source_database_url: str,
    source_uploads: Path,
    target_data_dir: Path,
    replace: bool,
) -> list[str]:
    target_data_dir.mkdir(parents=True, exist_ok=True)
    target_database = target_data_dir / "practice.db"
    target_uploads = target_data_dir / "uploads"
    if target_database.exists():
        if not replace:
            raise RuntimeError(
                f"目标数据库已存在：{target_database}。确认要覆盖时请传入 --replace。"
            )
        _remove_sqlite_files(target_database)
    target_uploads.mkdir(parents=True, exist_ok=True)

    source_url_text = source_database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    source_engine = create_engine(source_url_text, pool_pre_ping=True)
    target_url = f"sqlite+pysqlite:///{target_database.as_posix()}"
    target_engine = create_database_engine(target_url)
    report: list[str] = []
    created_fresh = True
    try:
        Base.metadata.create_all(target_engine)
        source_tables = set(inspect(source_engine).get_table_names())
        known_tables = {table.name for table in Base.metadata.sorted_tables}
        skipped = sorted(source_tables - known_tables)

        with source_engine.connect() as source, target_engine.begin() as target:
            for table in Base.metadata.sorted_tables:
                rows = [dict(row) for row in source.execute(select(table)).mappings()]
                if rows:
                    target.execute(table.insert(), rows)

        with source_engine.connect() as source, target_engine.connect() as target:
            for table in Base.metadata.sorted_tables:
                expected = int(source.scalar(select(func.count()).select_from(table)) or 0)
                actual = int(target.scalar(select(func.count()).select_from(table)) or 0)
                if expected != actual:
                    raise RuntimeError(
                        f"表 {table.name} 行数不一致：源 {expected}，目标 {actual}"
                    )
                if expected:
                    report.append(f"{table.name}: {actual}")
        if skipped:
            report.append("skipped legacy-only tables: " + ", ".join(skipped))

        with target_engine.connect() as target:
            material_rows = list(
                target.execute(
                    select(
                        domain.material.Material.object_key,
                        domain.material.Material.sha256,
                        domain.material.Material.size_bytes,
                    )
                ).mappings()
            )
        copied = 0
        for row in material_rows:
            key = row["object_key"]
            source_file = (source_uploads / key).resolve()
            if not source_file.is_file():
                raise RuntimeError(f"缺少上传文件：{source_file}")
            body = source_file.read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            if digest != row["sha256"] or len(body) != row["size_bytes"]:
                raise RuntimeError(f"上传文件校验失败：{key}")
            destination = (target_uploads / key).resolve()
            if not destination.is_relative_to(target_uploads.resolve()):
                raise RuntimeError(f"非法对象路径：{key}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, destination)
            copied += 1
        report.append(f"copied upload objects: {copied}")
        with target_engine.connect() as target:
            target.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        created_fresh = False
        return report
    finally:
        source_engine.dispose()
        target_engine.dispose()
        if created_fresh:
            _remove_sqlite_files(target_database)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-database-url",
        default=os.environ.get("LEGACY_DATABASE_URL", DEFAULT_SOURCE_URL),
    )
    parser.add_argument(
        "--source-uploads",
        default=str(DEFAULT_SOURCE_UPLOADS),
    )
    parser.add_argument(
        "--target-data-dir",
        default=str(Settings().data_path),
    )
    parser.add_argument("--replace", action="store_true")
    options = parser.parse_args()
    try:
        report = migrate(
            options.source_database_url,
            Path(options.source_uploads).expanduser().resolve(),
            Path(options.target_data_dir).expanduser().resolve(),
            options.replace,
        )
    except Exception as error:  # noqa: BLE001 - CLI reports concise failure
        print(f"迁移失败：{error}", file=sys.stderr)
        return 1
    print("迁移完成：")
    for line in report:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())