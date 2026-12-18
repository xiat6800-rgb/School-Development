"""自動入札設定モデル。

上限額は確保しない。残高不足で停止した場合は理由を記録し、本人へ通知する。
"""

from __future__ import annotations

from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type, uint_type
from app.timeutil import utcnow


class AutoBidSetting(db.Model):
    """競売ごとの自動入札設定（1 ユーザー 1 件）。"""

    __tablename__ = "auto_bid_settings"
    __table_args__ = (
        db.UniqueConstraint(
            "auction_id", "user_id", name="uq_auto_bid_settings_auction_user"
        ),
        db.Index(
            "ix_auto_bid_settings_auction_active", "auction_id", "is_active"
        ),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    auction_id = db.Column(
        id_type(),
        db.ForeignKey("auctions.id", name="fk_auto_bid_settings_auction"),
        nullable=False,
    )
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_auto_bid_settings_user"),
        nullable=False,
    )
    max_amount = db.Column(uint_type(), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    stop_reason = db.Column(db.String(30), nullable=True)
    stopped_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    auction = db.relationship("Auction", back_populates="auto_bid_settings")
    user = db.relationship("User")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return (
            f"<AutoBidSetting {self.id} auction={self.auction_id} "
            f"max={self.max_amount}>"
        )
