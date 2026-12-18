"""HEW2026 Ver0.5 のアプリケーションファクトリ。

``create_app`` で設定・拡張・Blueprint・CLI・エラーハンドラをまとめて登録する。
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask

from app.config import load_config
from app.errors import register_error_handlers
from app.extensions import csrf, db, login_manager, migrate
from app.timeutil import format_jst


def create_app(config_name: str | None = None, test_config: dict | None = None):
    """Flask アプリを生成する。

    :param config_name: ``development`` / ``testing`` / ``production``。
        省略時は環境変数 ``FLASK_ENV`` を使う。
    :param test_config: テスト用に上書きする設定値。
    """
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(load_config(config_name))
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    if not app.config.get("UPLOAD_ROOT"):
        app.config["UPLOAD_ROOT"] = os.path.join(
            app.instance_path, "uploads"
        )
    os.makedirs(app.config["UPLOAD_ROOT"], exist_ok=True)

    # 入札・返還は行ロックで直列化する。MariaDB の REPEATABLE READ では
    # ロック取得前の読み取り後に他トランザクションが更新すると 1020 が
    # 発生するため、MySQL 系では READ COMMITTED を使う。
    database_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if not database_uri.startswith("sqlite"):
        engine_options = dict(
            app.config.get("SQLALCHEMY_ENGINE_OPTIONS") or {}
        )
        engine_options.setdefault("isolation_level", "READ COMMITTED")
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "この画面を表示するにはログインが必要です。"
    login_manager.login_message_category = "warning"

    # モデルを import して metadata に全テーブルを登録する。
    from app import models  # noqa: F401
    from app.models.user import User

    @login_manager.user_loader
    def load_user(user_id: str):
        """セッションの識別子から利用者を取得する。

        識別子は ``{id}:{auth_version}`` 形式で、保存済みの認証バージョンと
        一致しない場合はセッションを無効として扱う。
        """
        raw_id, _, raw_version = user_id.partition(":")
        try:
            identifier = int(raw_id)
            version = int(raw_version or 0)
        except ValueError:
            return None
        user = db.session.get(User, identifier)
        if user is None or not user.is_active:
            return None
        if (user.auth_version or 0) != version:
            return None
        return user

    from app.account import bp as account_bp
    from app.artworks import bp as artworks_bp
    from app.auctions import bp as auctions_bp
    from app.auth import bp as auth_bp
    from app.favorites import bp as favorites_bp
    from app.main import bp as main_bp
    from app.notifications import bp as notifications_bp
    from app.search import bp as search_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(artworks_bp)
    app.register_blueprint(auctions_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(favorites_bp)
    app.register_blueprint(notifications_bp)

    register_error_handlers(app)

    from app.commands import register_commands

    register_commands(app)

    app.jinja_env.filters["jst"] = format_jst
    app.jinja_env.filters["points"] = _format_points

    return app


def _format_points(value: int | None) -> str:
    """ポイントを 3 桁区切りで表示する。"""
    if value is None:
        return "0"
    return f"{value:,}"
