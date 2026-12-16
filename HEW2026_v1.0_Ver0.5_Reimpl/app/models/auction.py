"""競売（オークション）モデル。

同一作品に複数の開催履歴を持てる。同時開催は 1 件だけとし、
``status='active'`` のときだけ作品 ID を返す生成列の一意制約で保証する。
"""

from __future__ import annotations

from sqlalchemy import Computed

from app.constants import (
    AUCTION_ACTIVE,
    DEFAULT_AUCTION_MINUTES,
)
from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type, uint_type, usmallint_type
from app.timeutil import utcnow


class Auction(db.Model):
    """作品の競売。出品確定と同時に開催を開始する。"""

    __tablename__ = "auctions"
    __table_args__ = (
        db.UniqueConstraint(
            "active_artwork_key", name="uq_auctions_active_artwork_key"
        ),
        db.UniqueConstraint(
            "artwork_id", "attempt_no", name="uq_auctions_artwork_attempt"
        ),
        db.UniqueConstraint("winner_bid_id", name="uq_auctions_winner_bid"),
        db.Index("ix_auctions_status_end_time", "status", "end_time"),
        db.Index("ix_auctions_winner_id", "winner_id"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    artwork_id = db.Column(
        id_type(),
        db.ForeignKey("artworks.id", name="fk_auctions_artwork"),
        nullable=False,
    )
    attempt_no = db.Column(uint_type(), nullable=False, default=1)
    duration_minutes = db.Column(
        usmallint_type(), nullable=False, default=DEFAULT_AUCTION_MINUTES
    )
    start_price = db.Column(uint_type(), nullable=False)
    current_price = db.Column(uint_type(), nullable=False)
    status = db.Column(db.String(16), nullable=False, default=AUCTION_ACTIVE)
    start_time = db.Column(db.DateTime, nullable=False, default=utcnow)
    end_time = db.Column(db.DateTime, nullable=False)
    winner_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_auctions_winner"),
        nullable=True,
    )
    winner_bid_id = db.Column(
        id_type(),
        db.ForeignKey(
            "bids.id",
            name="fk_auctions_winner_bid",
            use_alter=True,
        ),
        nullable=True,
    )
    final_price = db.Column(uint_type(), nullable=True)
    closed_reason = db.Column(db.String(30), nullable=True)
    cancelled_by = db.Column(db.String(16), nullable=True)
    cancel_reason = db.Column(db.String(500), nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    active_artwork_key = db.Column(
        id_type(),
        Computed(
            "(CASE WHEN status = 'active' THEN artwork_id ELSE NULL END)",
            persisted=True,
        ),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    artwork = db.relationship("Artwork", back_populates="auctions")
    winner = db.relationship("User", foreign_keys=[winner_id])
    winner_bid = db.relationship(
        "Bid",
        foreign_keys=[winner_bid_id],
        post_update=True,
    )
    bids = db.relationship(
        "Bid",
        back_populates="auction",
        foreign_keys="Bid.auction_id",
        order_by="Bid.created_at",
    )
    auto_bid_settings = db.relationship(
        "AutoBidSetting", back_populates="auction"
    )
    favorites = db.relationship("AuctionFavorite", back_populates="auction")

    @property
    def is_active(self) -> bool:
        """開催中かどうかを返す。"""
        return self.status == AUCTION_ACTIVE

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<Auction {self.id} artwork={self.artwork_id} {self.status}>"
