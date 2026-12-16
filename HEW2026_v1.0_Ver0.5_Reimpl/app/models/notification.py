"""アプリ内通知モデル。

メール配信は行わない。``dedupe_key`` の一意制約で確定処理の
再実行による重複生成を防ぐ。
"""

from __future__ import annotations

from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type
from app.timeutil import utcnow


class Notification(db.Model):
    """利用者向けのアプリ内通知。"""

    __tablename__ = "notifications"
    __table_args__ = (
        db.UniqueConstraint("dedupe_key", name="uq_notifications_dedupe_key"),
        db.Index(
            "ix_notifications_user_read_created", "user_id", "is_read", "created_at"
        ),
        db.Index("ix_notifications_related_auction", "related_auction_id"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_notifications_user"),
        nullable=False,
    )
    notification_type = db.Column(db.String(30), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    link_path = db.Column(db.String(500), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    related_auction_id = db.Column(
        id_type(),
        db.ForeignKey(
            "auctions.id", name="fk_notifications_related_auction"
        ),
        nullable=True,
    )
    related_bid_id = db.Column(
        id_type(),
        db.ForeignKey("bids.id", name="fk_notifications_related_bid"),
        nullable=True,
    )
    dedupe_key = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="notifications")
    related_auction = db.relationship("Auction")
    related_bid = db.relationship("Bid")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<Notification {self.id} {self.notification_type}>"
