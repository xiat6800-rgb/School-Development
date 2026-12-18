"""pytest 共通フィクスチャ。

テスト用 MySQL（``hew_ver05_test``）に対して、実際の Alembic マイグレーションを
適用してスキーマを作る。各テストの前に全テーブルを空にする。
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
import sqlalchemy as sa
from flask import has_app_context
from flask_migrate import upgrade

from app import create_app
from app.extensions import db

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _reset_schema(app) -> None:
    """テスト DB を作り直し、マイグレーションを適用する。"""
    with app.app_context():
        with db.engine.begin() as connection:
            connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=0"))
            tables = connection.execute(sa.text("SHOW TABLES")).scalars().all()
            for table in tables:
                connection.execute(sa.text(f"DROP TABLE IF EXISTS `{table}`"))
            connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=1"))
        upgrade(directory=str(PROJECT_ROOT / "migrations"))


def _truncate_all(app) -> None:
    """全テーブルを空にして採番をリセットする。

    テスト用のアプリコンテキストが残っている場合は、そのセッションの
    トランザクションを終わらせてから TRUNCATE する。残したままだと
    メタデータロック待ちで停止する。
    """

    def truncate() -> None:
        db.session.remove()
        with db.engine.begin() as connection:
            connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=0"))
            for table in reversed(db.metadata.sorted_tables):
                connection.execute(sa.text(f"TRUNCATE TABLE `{table.name}`"))
            connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=1"))
        db.session.remove()

    if has_app_context():
        truncate()
    else:
        with app.app_context():
            truncate()


@pytest.fixture(scope="session")
def app():
    """テスト設定のアプリ。画像は一時ディレクトリへ保存する。"""
    upload_root = tempfile.mkdtemp(prefix="hew_ver05_uploads_")
    application = create_app("testing", {"UPLOAD_ROOT": upload_root})
    _reset_schema(application)
    yield application
    shutil.rmtree(upload_root, ignore_errors=True)


@pytest.fixture(autouse=True)
def clean_database(app):
    """各テストの前後にデータを消す。"""
    _truncate_all(app)
    yield
    _truncate_all(app)


@pytest.fixture()
def app_ctx(app):
    """ORM を直接使うテスト用のアプリコンテキスト。

    リクエストをまたいで 1 つのアプリコンテキストを共有すると
    Flask-Login が ``g`` に利用者をキャッシュしてしまうため、
    リクエストを出すテストではこのフィクスチャを使わない。
    """
    with app.app_context():
        yield


@pytest.fixture()
def client(app):
    """未ログインのテストクライアント。"""
    return app.test_client()
