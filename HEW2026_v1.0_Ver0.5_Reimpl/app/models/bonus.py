"""ボーナス付与履歴モデル。

1 アカウント 1 回・日本時間の暦日で 1 日 1 回という条件を
``scope_key`` の一意制約で保証する。付与量は仮データ。
"""

from __future__ import annotations

from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type, uint_type
from app.timeutil import utcnow


class BonusGrant(db.Model):
    """ボーナスを付与した記録。"""

    __tablename__ = "bonus_grants"
    __table_args__ = (
        db.UniqueConstraint("scope_key", name="uq_bonus_grants_scope_key"),
        db.UniqueConstraint(
            "wallet_transaction_id",
            name="uq_bonus_grants_wallet_transaction",
        ),
        db.Index("ix_bonus_grants_user_granted_on", "user_id", "granted_on"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_bonus_grants_user"),
        nullable=False,
    )
    bonus_type = db.Column(db.String(20), nullable=False)
    amount = db.Column(uint_type(), nullable=False)
    scope_key = db.Column(db.String(80), nullable=False)
    granted_on = db.Column(db.Date, nullable=False)
    artwork_id = db.Column(
        id_type(),
        db.ForeignKey("artworks.id", name="fk_bonus_grants_artwork"),
        nullable=True,
    )
    wallet_transaction_id = db.Column(
        id_type(),
        db.ForeignKey(
            "wallet_transactions.id", name="fk_bonus_grants_wallet_transaction"
        ),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="bonus_grants")
    artwork = db.relationship("Artwork")
    wallet_transaction = db.relationship("WalletTransaction")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return (
            f"<BonusGrant {self.id} {self.bonus_type} user={self.user_id} "
            f"amount={self.amount}>"
        )
