"""ユーザーモデル。

ログインはユーザー名とパスワードのみ。メールアドレスは保持しない。
復旧コードはハッシュだけを保存し、使用・再発行で旧コードを無効化する。
"""

from __future__ import annotations

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.constants import ROLE_ADMIN, ROLE_USER
from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type, uint_type
from app.timeutil import utcnow


class User(UserMixin, db.Model):
    """登録ユーザー。"""

    __tablename__ = "users"
    __table_args__ = (
        db.UniqueConstraint("username", name="uq_users_username"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    username = db.Column(db.String(20), nullable=False)
    disp_name = db.Column(db.String(50), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    recovery_code_hash = db.Column(db.String(255), nullable=True)
    recovery_code_issued_at = db.Column(db.DateTime, nullable=True)
    recovery_code_used_at = db.Column(db.DateTime, nullable=True)
    auth_version = db.Column(uint_type(), nullable=False, default=0)
    role = db.Column(db.String(16), nullable=False, default=ROLE_USER)
    point_balance = db.Column(uint_type(), nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    wallet_transactions = db.relationship(
        "WalletTransaction",
        back_populates="user",
        order_by="WalletTransaction.created_at",
    )
    bonus_grants = db.relationship(
        "BonusGrant",
        back_populates="user",
        order_by="BonusGrant.created_at",
    )
    artworks = db.relationship(
        "Artwork",
        back_populates="artist",
        foreign_keys="Artwork.artist_id",
    )
    notifications = db.relationship(
        "Notification",
        back_populates="user",
        order_by="Notification.created_at",
    )

    def set_password(self, password: str) -> None:
        """パスワードをハッシュ化して設定する。"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """入力パスワードが保存済みハッシュと一致するかを返す。"""
        return check_password_hash(self.password_hash, password)

    def set_recovery_code(self, code: str) -> None:
        """復旧コードをハッシュ化して設定する。"""
        self.recovery_code_hash = generate_password_hash(code)
        self.recovery_code_issued_at = utcnow()
        self.recovery_code_used_at = None

    def check_recovery_code(self, code: str) -> bool:
        """復旧コードが有効かを返す。使用済み・未発行なら False。"""
        if not self.recovery_code_hash or self.recovery_code_used_at:
            return False
        return check_password_hash(self.recovery_code_hash, code)

    def invalidate_recovery_code(self) -> None:
        """復旧コードを使用済みにして無効化する。"""
        self.recovery_code_hash = None
        self.recovery_code_used_at = utcnow()

    def bump_auth_version(self) -> None:
        """認証バージョンを進め、発行済みセッションを無効化する。"""
        self.auth_version = (self.auth_version or 0) + 1

    def get_id(self) -> str:
        """Flask-Login 用のセッション識別子。

        認証バージョンを含めることで、パスワード再設定後に
        古いセッションを無効化できる。
        """
        return f"{self.id}:{self.auth_version}"

    @property
    def is_admin(self) -> bool:
        """管理者権限を持つかを返す。"""
        return self.role == ROLE_ADMIN

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<User {self.id} {self.username}>"
