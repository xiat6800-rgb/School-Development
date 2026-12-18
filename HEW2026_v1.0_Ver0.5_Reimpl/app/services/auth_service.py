"""認証・アカウントの業務ロジック。

ルートは HTTP の入出力だけを扱い、資格情報の検証と更新はここに集約する。
メールアドレスは使用しない。復旧コードはハッシュだけを保存する。
"""

from __future__ import annotations

import re
import secrets

from sqlalchemy.exc import IntegrityError

from app.constants import (
    BONUS_SIGNUP,
    DISPLAY_NAME_MAX_LENGTH,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    RECOVERY_CODE_ALPHABET,
    RECOVERY_CODE_LENGTH,
    USERNAME_MAX_LENGTH,
    USERNAME_MIN_LENGTH,
)
from app.extensions import db
from app.models.user import User
from app.services.errors import BusinessError
from app.services.event_service import is_event_closed
from app.services.point_service import grant_bonus
from app.timeutil import jst_today

USERNAME_PATTERN = re.compile(r"^[a-z0-9_]{%d,%d}$" % (
    USERNAME_MIN_LENGTH,
    USERNAME_MAX_LENGTH,
))


def normalize_username(raw: str | None) -> str:
    """ユーザー名を比較・保存用の小文字に正規化する。"""
    return (raw or "").strip().lower()


def normalize_recovery_code(raw: str | None) -> str:
    """復旧コードから区切り文字を除き、大文字にそろえる。"""
    return re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()


def generate_recovery_code() -> str:
    """表示用の復旧コードを生成する（区切りは表示時のみ）。"""
    return "".join(
        secrets.choice(RECOVERY_CODE_ALPHABET)
        for _ in range(RECOVERY_CODE_LENGTH)
    )


def format_recovery_code(code: str) -> str:
    """復旧コードを 4 文字ごとに区切って読みやすくする。"""
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def _validate_username(username: str) -> None:
    if not USERNAME_PATTERN.fullmatch(username):
        raise BusinessError(
            "ユーザー名は %d〜%d 文字の半角英小文字・数字・アンダースコアで"
            "入力してください。" % (USERNAME_MIN_LENGTH, USERNAME_MAX_LENGTH)
        )


def _validate_password(password: str) -> None:
    if not (PASSWORD_MIN_LENGTH <= len(password or "") <= PASSWORD_MAX_LENGTH):
        raise BusinessError(
            "パスワードは %d〜%d 文字で入力してください。"
            % (PASSWORD_MIN_LENGTH, PASSWORD_MAX_LENGTH)
        )


def find_user_by_username(username: str | None) -> User | None:
    """正規化したユーザー名で利用者を取得する。"""
    normalized = normalize_username(username)
    if not normalized:
        return None
    return User.query.filter_by(username=normalized).first()


def register_user(username: str, password: str) -> tuple[User, str]:
    """利用者を登録し、表示用の復旧コードを一度だけ返す。

    登録ボーナスは ``scope_key='signup:{user_id}'`` の一意制約で
    二重付与を防ぐ。返り値のコードは保存済みハッシュの元の平文で、
    呼び出し元は画面表示後に破棄する。
    """
    normalized = normalize_username(username)
    _validate_username(normalized)
    _validate_password(password)
    if is_event_closed():
        raise BusinessError(
            "イベントは終了したため、新規登録できません。"
        )

    if User.query.filter_by(username=normalized).first() is not None:
        raise BusinessError("このユーザー名は既に使われています。")

    code = generate_recovery_code()
    user = User(username=normalized, disp_name="", point_balance=0, auth_version=0)
    user.set_password(password)
    user.set_recovery_code(code)

    db.session.add(user)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        raise BusinessError("このユーザー名は既に使われています。") from None

    # 表示名の初期値は採番後に決まる。
    user.disp_name = f"user{user.id}"
    grant_bonus(
        user,
        bonus_type=BONUS_SIGNUP,
        amount=_signup_bonus_amount(),
        scope_key=f"signup:{user.id}",
        granted_on=jst_today(),
    )
    db.session.commit()
    return user, code


def _signup_bonus_amount() -> int:
    """設定から登録ボーナス量を取得する。"""
    from flask import current_app

    return int(current_app.config.get("BONUS_SIGNUP_POINTS", 1000))


def authenticate(username: str, password: str) -> User | None:
    """ユーザー名とパスワードを検証し、成功時は利用者を返す。"""
    user = find_user_by_username(username)
    if user is None or not user.is_active:
        return None
    if not password or not user.check_password(password):
        return None
    return user


def reset_password(
    username: str, recovery_code: str, new_password: str
) -> User:
    """ユーザー名と復旧コードでパスワードを再設定する。

    使用した復旧コードは無効化し、認証バージョンを進めて
    発行済みの全セッションを失効させる。
    """
    _validate_password(new_password)
    user = find_user_by_username(username)
    normalized_code = normalize_recovery_code(recovery_code)
    if user is None or not normalized_code or not user.check_recovery_code(
        normalized_code
    ):
        raise BusinessError("ユーザー名または復旧コードが正しくありません。")

    user.set_password(new_password)
    user.invalidate_recovery_code()
    user.bump_auth_version()
    db.session.commit()
    return user


def reissue_recovery_code(user: User, password: str) -> str:
    """ログイン中の利用者に復旧コードを再発行する。

    現在のパスワード確認を必須とし、旧コードは上書きして無効化する。
    """
    if not password or not user.check_password(password):
        raise BusinessError("現在のパスワードが正しくありません。")

    code = generate_recovery_code()
    user.set_recovery_code(code)
    db.session.commit()
    return code


def update_display_name(user: User, disp_name: str) -> User:
    """表示名を更新する。空文字・空白のみは拒否する。"""
    normalized = (disp_name or "").strip()
    if not normalized:
        raise BusinessError("表示名を入力してください。")
    if len(normalized) > DISPLAY_NAME_MAX_LENGTH:
        raise BusinessError(
            "表示名は %d 文字以内で入力してください。" % DISPLAY_NAME_MAX_LENGTH
        )
    user.disp_name = normalized
    db.session.commit()
    return user
