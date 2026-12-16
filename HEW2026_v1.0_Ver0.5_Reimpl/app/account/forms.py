"""アカウント画面のフォーム。"""

from __future__ import annotations

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import DataRequired, Length

from app.constants import DISPLAY_NAME_MAX_LENGTH


def _strip(value: str | None) -> str:
    return (value or "").strip()


class DisplayNameForm(FlaskForm):
    """表示名の編集フォーム。"""

    disp_name = StringField(
        "表示名",
        filters=[_strip],
        validators=[
            DataRequired(message="表示名を入力してください。"),
            Length(
                max=DISPLAY_NAME_MAX_LENGTH,
                message="表示名は %d 文字以内で入力してください。"
                % DISPLAY_NAME_MAX_LENGTH,
            ),
        ],
    )


class ReissueRecoveryForm(FlaskForm):
    """復旧コード再発行フォーム。現在のパスワード確認を必須とする。"""

    password = PasswordField(
        "現在のパスワード",
        validators=[DataRequired(message="現在のパスワードを入力してください。")],
    )
