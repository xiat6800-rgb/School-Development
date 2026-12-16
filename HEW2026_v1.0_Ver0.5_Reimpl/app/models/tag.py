"""タグと作品タグのモデル。

タグは作品の分類・検索に使う。同じ作品への同一タグの重複付与は
一意制約で防ぐ。
"""

from __future__ import annotations

from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type
from app.timeutil import utcnow


class Tag(db.Model):
    """作品タグのマスタ。"""

    __tablename__ = "tags"
    __table_args__ = (
        db.UniqueConstraint("name", name="uq_tags_name"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    name = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<Tag {self.id} {self.name}>"


class ArtworkTag(db.Model):
    """作品とタグの対応付け。"""

    __tablename__ = "artwork_tags"
    __table_args__ = (
        db.UniqueConstraint(
            "artwork_id", "tag_id", name="uq_artwork_tags_artwork_tag"
        ),
        db.Index("ix_artwork_tags_tag_artwork", "tag_id", "artwork_id"),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    artwork_id = db.Column(
        id_type(),
        db.ForeignKey("artworks.id", name="fk_artwork_tags_artwork"),
        nullable=False,
    )
    tag_id = db.Column(
        id_type(),
        db.ForeignKey("tags.id", name="fk_artwork_tags_tag"),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    artwork = db.relationship("Artwork", back_populates="tag_links")
    tag = db.relationship("Tag")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return f"<ArtworkTag artwork={self.artwork_id} tag={self.tag_id}>"
