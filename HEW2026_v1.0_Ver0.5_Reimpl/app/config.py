"""アプリケーション設定。

環境変数は設定クラスの生成時に読む（``load_dotenv`` の後で評価するため）。
タイムゾーンの扱いは :mod:`app.timeutil` に集約する。
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

DEFAULT_DATABASE_URL = (
    "mysql+pymysql://hew:hew@127.0.0.1:3306/hew_ver05?charset=utf8mb4"
)
DEFAULT_TEST_DATABASE_URL = (
    "mysql+pymysql://hew:hew@127.0.0.1:3306/hew_ver05_test?charset=utf8mb4"
)
DEV_SECRET_KEY = "dev-only-insecure-secret-key"
JST = ZoneInfo("Asia/Tokyo")


def _as_bool(value: str | None, default: bool = False) -> bool:
    """環境変数の真偽値を解釈する。"""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    """環境変数の整数値を解釈する。不正値は既定値に落とす。"""
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def _as_utc(value: str | None) -> datetime | None:
    """イベント終了日時を naive UTC に変換する。

    タイムゾーンが無い場合は日本時間として解釈する。未設定なら
    イベント終了の制限を設けない。
    """
    if not value or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(
            "EVENT_END_AT は ISO 8601 形式で指定してください。"
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=JST)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


class BaseConfig:
    """全環境共通の設定。"""

    ENVIRONMENT = "production"
    DEBUG = False
    TESTING = False
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # 表示は日本時間、保存は UTC。
    APP_TIMEZONE = "Asia/Tokyo"

    def __init__(self) -> None:
        self.SECRET_KEY = os.environ.get("SECRET_KEY")
        self.SQLALCHEMY_DATABASE_URI = os.environ.get(
            "DATABASE_URL", DEFAULT_DATABASE_URL
        )
        self.SQLALCHEMY_ECHO = _as_bool(os.environ.get("SQL_ECHO"), False)

        # ボーナス量（仕様決定事項5章の仮データ。将来再検討する）
        self.BONUS_SIGNUP_POINTS = _as_int(
            os.environ.get("BONUS_SIGNUP_POINTS"), 1000
        )
        self.BONUS_FIRST_LISTING_POINTS = _as_int(
            os.environ.get("BONUS_FIRST_LISTING_POINTS"), 300
        )
        self.BONUS_DRAW_POINTS = _as_int(
            os.environ.get("BONUS_DRAW_POINTS"), 100
        )

        # 描画・画像の制限（5MiB・50MiB は実機検証前の仮上限）
        self.CANVAS_SIZE = _as_int(os.environ.get("CANVAS_SIZE"), 1024)
        self.MAX_LAYERS = _as_int(os.environ.get("MAX_LAYERS"), 10)
        self.MAX_IMAGE_BYTES = _as_int(
            os.environ.get("MAX_IMAGE_BYTES"), 5 * 1024 * 1024
        )
        self.MAX_LAYER_BYTES = _as_int(
            os.environ.get("MAX_LAYER_BYTES"), 5 * 1024 * 1024
        )
        self.MAX_LAYER_TOTAL_BYTES = _as_int(
            os.environ.get("MAX_LAYER_TOTAL_BYTES"), 50 * 1024 * 1024
        )
        self.SAVE_GRACE_SECONDS = _as_int(
            os.environ.get("SAVE_GRACE_SECONDS"), 60
        )

        # 保存先のルート。未指定なら create_app で instance/uploads に解決する。
        self.UPLOAD_ROOT = os.environ.get("UPLOAD_ROOT")

        # イベント終了日時（未設定なら出品時の終了時刻制限なし）。
        self.EVENT_END_AT = _as_utc(os.environ.get("EVENT_END_AT"))


class DevelopmentConfig(BaseConfig):
    """ローカル開発用。SECRET_KEY 未設定なら開発専用の値を使う。"""

    ENVIRONMENT = "development"
    DEBUG = True

    def __init__(self) -> None:
        super().__init__()
        if not self.SECRET_KEY:
            self.SECRET_KEY = DEV_SECRET_KEY


class TestingConfig(BaseConfig):
    """自動テスト用。DB は専用のテストデータベースを使う。"""

    ENVIRONMENT = "testing"
    TESTING = True
    WTF_CSRF_ENABLED = False

    def __init__(self) -> None:
        super().__init__()
        self.SECRET_KEY = self.SECRET_KEY or "test-only-secret-key"
        self.SQLALCHEMY_DATABASE_URI = os.environ.get(
            "TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL
        )


class ProductionConfig(BaseConfig):
    """本番用。SECRET_KEY は必須で、既定値に落とさない。"""

    SESSION_COOKIE_SECURE = True

    def __init__(self) -> None:
        super().__init__()
        if not self.SECRET_KEY:
            raise RuntimeError("本番環境では SECRET_KEY の設定が必要です")


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def load_config(config_name: str | None = None):
    """設定インスタンスを解決する。未指定なら FLASK_ENV で切り替える。"""
    name = (config_name or os.environ.get("FLASK_ENV") or "development").lower()
    try:
        config_class = CONFIG_MAP[name]
    except KeyError:
        raise ValueError(f"未知の設定名です: {name}") from None
    return config_class()
