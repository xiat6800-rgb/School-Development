"""スキーマ整合チェック。

ORM モデル（``db.metadata``）と、実際のデータベース・``DB-deploy/deploy.sql``
の 3 者を見比べ、テーブル・列・NULL 可否・一意制約・索引・外部キーの
ずれを検出する。CI とローカルで実行する。

使い方::

    python tools/check_schema_parity.py
    python tools/check_schema_parity.py --database-url mysql+pymysql://...
    python tools/check_schema_parity.py --skip-db
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import create_engine, inspect  # noqa: E402

from app import models  # noqa: E402,F401  （metadata 登録のため）
from app.extensions import db  # noqa: E402

SQL_FILE = PROJECT_ROOT / "DB-deploy" / "deploy.sql"
CREATE_TABLE_PATTERN = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`([a-z_]+)`",
    re.IGNORECASE,
)


TYPE_ALIASES = {
    "boolean": "tinyint",
    "bool": "tinyint",
    "integer": "int",
    "bigint": "bigint",
}


def _normalized_type(column_type) -> str:
    """型名の表記ゆれ（BOOLEAN/TINYINT など）をならす。"""
    name = str(column_type).lower().split("(")[0].strip()
    return TYPE_ALIASES.get(name, name)


def check_sql_file() -> list[str]:
    """deploy.sql に全テーブルの定義があるかを確認する。"""
    problems: list[str] = []
    if not SQL_FILE.exists():
        return [f"deploy.sql が見つかりません: {SQL_FILE}"]

    sql = SQL_FILE.read_text(encoding="utf-8")
    declared = {
        name.lower() for name in CREATE_TABLE_PATTERN.findall(sql)
    }
    expected = set(db.metadata.tables)
    for missing in sorted(expected - declared):
        problems.append(f"deploy.sql にテーブル定義がありません: {missing}")
    for extra in sorted(declared - expected):
        problems.append(f"deploy.sql にモデル外のテーブルがあります: {extra}")
    return problems


def check_database(database_url: str) -> list[str]:
    """実際の DB と ORM モデルの差分を返す。"""
    problems: list[str] = []
    engine = create_engine(database_url)
    inspector = inspect(engine)

    existing_tables = set(inspector.get_table_names())
    expected_tables = set(db.metadata.tables)

    for missing in sorted(expected_tables - existing_tables):
        problems.append(f"DB にテーブルがありません: {missing}")

    for table_name in sorted(expected_tables & existing_tables):
        table = db.metadata.tables[table_name]
        db_columns = {
            column["name"]: column
            for column in inspector.get_columns(table_name)
        }

        for column in table.columns:
            actual = db_columns.get(column.name)
            if actual is None:
                problems.append(
                    f"{table_name}.{column.name}: DB に列がありません"
                )
                continue
            if bool(actual["nullable"]) != bool(column.nullable):
                problems.append(
                    f"{table_name}.{column.name}: NULL 可否が違います"
                    f"（モデル={column.nullable}, DB={actual['nullable']}）"
                )
            if _normalized_type(actual["type"]) != _normalized_type(
                column.type
            ):
                problems.append(
                    f"{table_name}.{column.name}: 型が違います"
                    f"（モデル={column.type}, DB={actual['type']}）"
                )

        for extra in sorted(set(db_columns) - {c.name for c in table.columns}):
            problems.append(f"{table_name}.{extra}: モデルにない列があります")

        unique_sets = {
            tuple(constraint["column_names"])
            for constraint in inspector.get_unique_constraints(table_name)
        }
        unique_sets |= {
            tuple(index["column_names"])
            for index in inspector.get_indexes(table_name)
            if index.get("unique")
        }
        for constraint in table.constraints:
            column_names = tuple(
                column.name for column in getattr(constraint, "columns", [])
            )
            if constraint.__class__.__name__ == "UniqueConstraint" and (
                column_names not in unique_sets
            ):
                problems.append(
                    f"{table_name}: 一意制約がありません {column_names}"
                )

        index_sets = {
            tuple(index["column_names"])
            for index in inspector.get_indexes(table_name)
        }
        for index in table.indexes:
            column_names = tuple(column.name for column in index.columns)
            if column_names not in index_sets:
                problems.append(f"{table_name}: 索引がありません {column_names}")

        db_foreign_keys = {
            (
                tuple(fk["constrained_columns"]),
                fk["referred_table"],
            )
            for fk in inspector.get_foreign_keys(table_name)
        }
        for foreign_key in table.foreign_keys:
            key = (
                (foreign_key.parent.name,),
                foreign_key.column.table.name,
            )
            if key not in db_foreign_keys:
                problems.append(
                    f"{table_name}: 外部キーがありません {key}"
                )

    engine.dispose()
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="スキーマ整合チェック")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="比較対象の DB URL（既定は環境変数 DATABASE_URL）",
    )
    parser.add_argument(
        "--skip-db",
        action="store_true",
        help="DB との比較を省略し deploy.sql だけを確認する",
    )
    args = parser.parse_args()

    problems = check_sql_file()
    if not args.skip_db:
        if not args.database_url:
            problems.append(
                "DATABASE_URL が未設定のため DB と比較できません"
            )
        else:
            problems.extend(check_database(args.database_url))

    if problems:
        print("スキーマの不整合が見つかりました:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print(
        f"スキーマは一致しています（テーブル {len(db.metadata.tables)} 件、"
        f"deploy.sql と DB を確認）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
