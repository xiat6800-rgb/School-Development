"""お気に入りのモデル。

競売のお気に入りは ``bookmarks``、作品のお気に入りは
``artwork_bookmarks`` とテーブルを分けて管理する。
"""

from __future__ import annotations

from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type
from app.timeutil import utcnow


class AuctionFavorite(db.Model):
    """競売のお気に入り（テーブル名は ``bookmarks``）。"""

    __tablename__ = "bookmarks"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "auction_id", name="uq_bookmarks_user_auction"
        ),
        db.Index("ix_bookmarks_auction_id", "auction_id"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_bookmarks_user"),
        nullable=False,
    )
    auction_id = db.Column(
        id_type(),
        db.ForeignKey("auctions.id", name="fk_bookmarks_auction"),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
    auction = db.relationship("Auction", back_populates="favorites")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<AuctionFavorite user={self.user_id} auction={self.auction_id}>"


class ArtworkFavorite(db.Model):
    """作品のお気に入り（テーブル名は ``artwork_bookmarks``）。"""

    __tablename__ = "artwork_bookmarks"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "artwork_id", name="uq_artwork_bookmarks_user_artwork"
        ),
        db.Index("ix_artwork_bookmarks_artwork_id", "artwork_id"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_artwork_bookmarks_user"),
        nullable=False,
    )
    artwork_id = db.Column(
        id_type(),
        db.ForeignKey("artworks.id", name="fk_artwork_bookmarks_artwork"),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
    artwork = db.relationship("Artwork", back_populates="favorites")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<ArtworkFavorite user={self.user_id} artwork={self.artwork_id}>"
