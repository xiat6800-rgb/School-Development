"""作品と描画セッションのモデル。

作品は制作中 ``making`` から始まり、正式保存で ``draft``、出品で
``listed``、落札で ``sold`` となる。取消 ``cancelled`` は公開履歴として残す。
描画の開始・期限・保存猶予は 1 作品 1 件の描画セッションで管理する。
"""

from __future__ import annotations

from app.constants import (
    ARTWORK_LISTED,
    ARTWORK_MAKING,
    ARTWORK_SOLD,
    AUCTION_ACTIVE,
    VISIBILITY_PUBLIC,
)
from app.extensions import db
from app.models.base import (
    TABLE_OPTIONS,
    id_type,
    uint_type,
    usmallint_type,
)
from app.timeutil import utcnow


class Artwork(db.Model):
    """作者が描いた作品。"""

    __tablename__ = "artworks"
    __table_args__ = (
        db.Index("ix_artworks_artist_status", "artist_id", "status"),
        db.Index("ix_artworks_status_visibility", "status", "visibility"),
        db.Index("ix_artworks_official_saved_at", "official_saved_at"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    artist_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_artworks_artist"),
        nullable=False,
    )
    title = db.Column(db.String(200), nullable=False, default="")
    description = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), nullable=False, default=ARTWORK_MAKING)
    visibility = db.Column(
        db.String(10), nullable=False, default=VISIBILITY_PUBLIC
    )
    preview_path = db.Column(db.String(500), nullable=True)
    original_png_path = db.Column(db.String(500), nullable=True)
    layer_zip_path = db.Column(db.String(500), nullable=True)
    layer_count = db.Column(usmallint_type(), nullable=True)
    png_bytes = db.Column(uint_type(), nullable=True)
    zip_bytes = db.Column(uint_type(), nullable=True)
    official_saved_at = db.Column(db.DateTime, nullable=True)
    hidden_reason = db.Column(db.String(500), nullable=True)
    hidden_by = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_artworks_hidden_by"),
        nullable=True,
    )
    hidden_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    artist = db.relationship(
        "User", back_populates="artworks", foreign_keys=[artist_id]
    )
    hidden_by_user = db.relationship("User", foreign_keys=[hidden_by])
    drawing_session = db.relationship(
        "DrawingSession", back_populates="artwork", uselist=False
    )
    auctions = db.relationship(
        "Auction", back_populates="artwork", order_by="Auction.attempt_no"
    )
    tag_links = db.relationship("ArtworkTag", back_populates="artwork")
    tags = db.relationship(
        "Tag",
        secondary="artwork_tags",
        viewonly=True,
        order_by="Tag.name",
    )
    favorites = db.relationship("ArtworkFavorite", back_populates="artwork")

    @property
    def is_officially_saved(self) -> bool:
        """原寸 PNG とレイヤー ZIP の両方が保存済みかを返す。"""
        return (
            self.official_saved_at is not None
            and bool(self.original_png_path)
            and bool(self.layer_zip_path)
        )

    @property
    def is_public(self) -> bool:
        """ゲストを含めて閲覧できる公開作品かを返す。"""
        return (
            self.is_officially_saved
            and self.visibility == VISIBILITY_PUBLIC
            and self.status in (ARTWORK_LISTED, ARTWORK_SOLD)
        )

    @property
    def active_auction(self):
        """開催中の競売があれば返す。"""
        for auction in reversed(self.auctions):
            if auction.status == AUCTION_ACTIVE:
                return auction
        return None

    @property
    def latest_auction(self):
        """最後の競売履歴を返す。"""
        return self.auctions[-1] if self.auctions else None

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<Artwork {self.id} {self.status}>"


class DrawingSession(db.Model):
    """描画の開始時刻・期限・保存猶予をサーバー側で管理する。"""

    __tablename__ = "drawing_sessions"
    __table_args__ = (
        db.UniqueConstraint("artwork_id", name="uq_drawing_sessions_artwork"),
        db.Index("ix_drawing_sessions_user_id", "user_id"),
        db.Index("ix_drawing_sessions_status", "status"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    artwork_id = db.Column(
        id_type(),
        db.ForeignKey("artworks.id", name="fk_drawing_sessions_artwork"),
        nullable=False,
    )
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_drawing_sessions_user"),
        nullable=False,
    )
    duration_seconds = db.Column(usmallint_type(), nullable=False)
    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    deadline_at = db.Column(db.DateTime, nullable=False)
    finished_at = db.Column(db.DateTime, nullable=True)
    save_grace_until = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(12), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    artwork = db.relationship("Artwork", back_populates="drawing_session")
    user = db.relationship("User")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<DrawingSession {self.id} {self.status}>"
