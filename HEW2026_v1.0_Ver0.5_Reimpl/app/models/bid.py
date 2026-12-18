"""入札モデル。

同一競売への複数入札を履歴として保存する。最高入札は
``bid_amount`` の降順、同額なら ``created_at`` → ``id`` の昇順で決める。
"""

from __future__ import annotations

from app.constants import BID_ACCEPTED
from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type, uint_type
from app.timeutil import utcnow


class Bid(db.Model):
    """1 回の入札。"""

    __tablename__ = "bids"
    __table_args__ = (
        db.Index("ix_bids_auction_price", "auction_id", "bid_amount"),
        db.Index("ix_bids_auction_created", "auction_id", "created_at"),
        db.Index("ix_bids_bidder_created", "bidder_id", "created_at"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    auction_id = db.Column(
        id_type(),
        db.ForeignKey("auctions.id", name="fk_bids_auction"),
        nullable=False,
    )
    bidder_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_bids_bidder"),
        nullable=False,
    )
    bid_amount = db.Column(uint_type(), nullable=False)
    charged_amount = db.Column(uint_type(), nullable=False)
    is_auto_bid = db.Column(db.Boolean, nullable=False, default=False)
    bid_status = db.Column(db.String(10), nullable=False, default=BID_ACCEPTED)
    refunded_at = db.Column(db.DateTime, nullable=True)
    refund_amount = db.Column(uint_type(), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    auction = db.relationship(
        "Auction", back_populates="bids", foreign_keys=[auction_id]
    )
    bidder = db.relationship("User", foreign_keys=[bidder_id])

    @property
    def is_refunded(self) -> bool:
        """返還済みかどうかを返す。"""
        return self.refunded_at is not None

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<Bid {self.id} auction={self.auction_id} amount={self.bid_amount}>"
