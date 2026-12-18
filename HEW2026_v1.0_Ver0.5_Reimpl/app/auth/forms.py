"""認証フォーム。

ユーザー名は小文字に正規化し、復旧コードは区切り文字を除いて検証する。
"""

from __future__ import annotations

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import (
    DataRequired,
    EqualTo,
    Length,
    Regexp,
)

from app.constants import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    USERNAME_MAX_LENGTH,
    USERNAME_MIN_LENGTH,
)
from app.services.auth_service import normalize_recovery_code, normalize_username


def _normalize_username_field(value: str | None) -> str:
    return normalize_username(value)


def _normalize_code_field(value: str | None) -> str:
    return normalize_recovery_code(value)


class RegisterForm(FlaskForm):
    """新規登録フォーム。"""

    username = StringField(
        "ユーザー名",
        filters=[_normalize_username_field],
        validators=[
            DataRequired(message="ユーザー名を入力してください。"),
            Length(
                min=USERNAME_MIN_LENGTH,
                max=USERNAME_MAX_LENGTH,
                message="ユーザー名は %d〜%d 文字で入力してください。"
                % (USERNAME_MIN_LENGTH, USERNAME_MAX_LENGTH),
            ),
            Regexp(
                r"^[a-z0-9_]+$",
                message="ユーザー名は半角英小文字・数字・アンダースコアのみ使えます。",
            ),
        ],
    )
    password = PasswordField(
        "パスワード",
        validators=[
            DataRequired(message="パスワードを入力してください。"),
            Length(
                min=PASSWORD_MIN_LENGTH,
                max=PASSWORD_MAX_LENGTH,
                message="パスワードは %d〜%d 文字で入力してください。"
                % (PASSWORD_MIN_LENGTH, PASSWORD_MAX_LENGTH),
            ),
        ],
    )
    password_confirm = PasswordField(
        "パスワード（確認）",
        validators=[
            DataRequired(message="確認用のパスワードを入力してください。"),
            EqualTo("password", message="パスワードが一致しません。"),
        ],
    )


class LoginForm(FlaskForm):
    """ログインフォーム。"""

    username = StringField(
        "ユーザー名",
        filters=[_normalize_username_field],
        validators=[DataRequired(message="ユーザー名を入力してください。")],
    )
    password = PasswordField(
        "パスワード",
        validators=[DataRequired(message="パスワードを入力してください。")],
    )


class RecoverForm(FlaskForm):
    """復旧コードによるパスワード再設定フォーム。"""

    username = StringField(
        "ユーザー名",
        filters=[_normalize_username_field],
        validators=[DataRequired(message="ユーザー名を入力してください。")],
    )
    recovery_code = StringField(
        "復旧コード",
        filters=[_normalize_code_field],
        validators=[DataRequired(message="復旧コードを入力してください。")],
    )
    password = PasswordField(
        "新しいパスワード",
        validators=[
            DataRequired(message="新しいパスワードを入力してください。"),
            Length(
                min=PASSWORD_MIN_LENGTH,
                max=PASSWORD_MAX_LENGTH,
                message="パスワードは %d〜%d 文字で入力してください。"
                % (PASSWORD_MIN_LENGTH, PASSWORD_MAX_LENGTH),
            ),
        ],
    )
    password_confirm = PasswordField(
        "新しいパスワード（確認）",
        validators=[
            DataRequired(message="確認用のパスワードを入力してください。"),
            EqualTo("password", message="パスワードが一致しません。"),
        ],
    )
