"""ポイント取引履歴モデル。

残高更新と履歴は同一トランザクションで処理し、``idempotency_key`` の
一意制約で確定処理や取消の再実行時の二重加算・二重返還を防ぐ。
"""

from __future__ import annotations

from app.constants import TRANSACTION_BONUS
from app.extensions import db
from app.models.base import TABLE_OPTIONS, id_type, uint_type
from app.timeutil import utcnow


class WalletTransaction(db.Model):
    """ポイントの増減履歴。"""

    __tablename__ = "wallet_transactions"
    __table_args__ = (
        db.UniqueConstraint(
            "idempotency_key", name="uq_wallet_transactions_idempotency_key"
        ),
        db.Index(
            "ix_wallet_transactions_user_created", "user_id", "created_at"
        ),
        db.Index(
            "ix_wallet_transactions_related_auction", "related_auction_id"
        ),
        db.Index("ix_wallet_transactions_related_bid", "related_bid_id"),
        db.Index(
            "ix_wallet_transactions_related_artwork", "related_artwork_id"
        ),
        TABLE_OPTIONS,
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    user_id = db.Column(
        id_type(),
        db.ForeignKey("users.id", name="fk_wallet_transactions_user"),
        nullable=False,
    )
    transaction_type = db.Column(
        db.String(16), nullable=False, default=TRANSACTION_BONUS
    )
    amount = db.Column(db.Integer, nullable=False)
    balance_after = db.Column(uint_type(), nullable=False)
    related_auction_id = db.Column(
        id_type(),
        db.ForeignKey(
            "auctions.id", name="fk_wallet_transactions_related_auction"
        ),
        nullable=True,
    )
    related_bid_id = db.Column(
        id_type(),
        db.ForeignKey("bids.id", name="fk_wallet_transactions_related_bid"),
        nullable=True,
    )
    related_artwork_id = db.Column(
        id_type(),
        db.ForeignKey(
            "artworks.id", name="fk_wallet_transactions_related_artwork"
        ),
        nullable=True,
    )
    idempotency_key = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="wallet_transactions")
    related_auction = db.relationship("Auction")
    related_bid = db.relationship("Bid")
    related_artwork = db.relationship("Artwork")

    def __repr__(self) -> str:  # pragma: no cover - デバッグ用
        return (
            f"<WalletTransaction {self.id} user={self.user_id} "
            f"amount={self.amount}>"
        )
