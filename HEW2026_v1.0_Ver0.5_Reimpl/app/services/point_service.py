"""ポイント付与の業務ロジック。

付与は ``bonus_grants.scope_key`` と
``wallet_transactions.idempotency_key`` の一意制約で重複を防ぐ。
残高更新と履歴は同一トランザクションで処理する。
"""

from __future__ import annotations

from datetime import date

from app.constants import TRANSACTION_BONUS
from app.extensions import db
from app.models.bonus import BonusGrant
from app.models.user import User
from app.models.wallet import WalletTransaction


def grant_bonus(
    user: User,
    *,
    bonus_type: str,
    amount: int,
    scope_key: str,
    granted_on: date,
    artwork_id: int | None = None,
) -> tuple[BonusGrant, bool]:
    """ボーナスを付与する。

    同じ ``scope_key`` が既に付与済みなら、新しい取引を作らずに
    既存の付与記録を返す（``created=False``）。
    """
    if amount <= 0:
        raise ValueError("ボーナス額は 1 以上である必要があります。")

    existing = BonusGrant.query.filter_by(scope_key=scope_key).first()
    if existing is not None:
        return existing, False

    grant = BonusGrant(
        user_id=user.id,
        bonus_type=bonus_type,
        amount=amount,
        scope_key=scope_key,
        granted_on=granted_on,
        artwork_id=artwork_id,
    )
    db.session.add(grant)
    db.session.flush()

    balance_after = (user.point_balance or 0) + amount
    transaction = WalletTransaction(
        user_id=user.id,
        transaction_type=TRANSACTION_BONUS,
        amount=amount,
        balance_after=balance_after,
        related_artwork_id=artwork_id,
        idempotency_key=f"bonus:{grant.id}",
    )
    user.point_balance = balance_after
    db.session.add(transaction)
    db.session.flush()

    grant.wallet_transaction_id = transaction.id
    db.session.flush()
    return grant, True
