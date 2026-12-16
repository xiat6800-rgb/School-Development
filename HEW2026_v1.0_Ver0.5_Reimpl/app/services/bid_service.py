"""手動入札・自動入札・返還・通知の業務ロジック。"""

from __future__ import annotations

from datetime import datetime

from app.constants import (
    AUCTION_ACTIVE,
    AUTO_BID_INSUFFICIENT_BALANCE,
    AUTO_BID_MANUAL,
    BID_ACCEPTED,
    BID_MIN_INCREMENT,
    NOTIFICATION_AUTO_BID_STOPPED,
    NOTIFICATION_BID_RECEIVED,
    NOTIFICATION_OUTBID,
    TRANSACTION_BID,
    TRANSACTION_REFUND,
)
from app.extensions import db
from app.models.auction import Auction
from app.models.auto_bid import AutoBidSetting
from app.models.bid import Bid
from app.models.user import User
from app.models.wallet import WalletTransaction
from app.services import notification_service
from app.services.errors import (
    ConflictError,
    InsufficientPointsError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.timeutil import utcnow

MAX_AUTO_BID_STEPS = 20


def _parse_integer(value, label: str) -> int:
    """整数入力を検証して返す。"""
    if value is None or str(value).strip() == "":
        raise ValidationError(f"{label}を入力してください。")
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label}は整数で入力してください。") from exc
    if number < 0:
        raise ValidationError(f"{label}に負の値は指定できません。")
    return number


def _lock_auction(auction_id: int) -> Auction:
    """競売行を排他ロックして取得する。"""
    auction = (
        Auction.query.filter_by(id=auction_id)
        .with_for_update()
        .populate_existing()
        .first()
    )
    if auction is None:
        raise NotFoundError("オークションが見つかりません。")
    return auction


def _lock_users(user_ids) -> dict[int, User]:
    """利用者行を ID の昇順で排他ロックする（デッドロック防止）。"""
    unique_ids = sorted({int(user_id) for user_id in user_ids if user_id})
    if not unique_ids:
        return {}
    users = (
        User.query.filter(User.id.in_(unique_ids))
        .order_by(User.id.asc())
        .with_for_update()
        .populate_existing()
        .all()
    )
    return {user.id: user for user in users}


def _top_accepted_bid(auction: Auction) -> Bid | None:
    """現在の最高入札を返す。同額なら先着順。"""
    return (
        Bid.query.filter_by(
            auction_id=auction.id, bid_status=BID_ACCEPTED
        )
        .order_by(
            Bid.bid_amount.desc(), Bid.created_at.asc(), Bid.id.asc()
        )
        .populate_existing()
        .first()
    )


def _validate_open_auction(
    auction: Auction, bidder: User, now: datetime
) -> None:
    """開催中・終了前・出品者本人でないことを検証する。"""
    if auction.status != AUCTION_ACTIVE:
        raise ConflictError("このオークションは終了しています。")
    if now >= auction.end_time:
        raise ConflictError("終了日時を過ぎているため入札できません。")
    if auction.artwork.artist_id == bidder.id:
        raise PermissionDeniedError("自分の作品には入札できません。")


def _apply_wallet(
    user: User,
    amount: int,
    transaction_type: str,
    *,
    auction_id: int,
    bid_id: int,
    idempotency_key: str,
) -> None:
    """残高を更新し、取引履歴を追加する。"""
    balance_after = (user.point_balance or 0) + amount
    if balance_after < 0:
        raise InsufficientPointsError("ポイント残高が不足しています。")
    user.point_balance = balance_after
    db.session.add(
        WalletTransaction(
            user_id=user.id,
            transaction_type=transaction_type,
            amount=amount,
            balance_after=balance_after,
            related_auction_id=auction_id,
            related_bid_id=bid_id,
            idempotency_key=idempotency_key,
        )
    )


def _refund_previous_bidder(
    auction: Auction,
    previous_bidder: User,
    now: datetime,
) -> int:
    """前最高入札者の未返還入札をすべて返還し、合計額を返す。"""
    bids = (
        Bid.query.filter_by(
            auction_id=auction.id,
            bidder_id=previous_bidder.id,
            bid_status=BID_ACCEPTED,
        )
        .filter(Bid.refunded_at.is_(None))
        .order_by(Bid.id.asc())
        .populate_existing()
        .all()
    )
    total = 0
    for bid in bids:
        refund_amount = bid.charged_amount
        if refund_amount > 0:
            _apply_wallet(
                previous_bidder,
                refund_amount,
                TRANSACTION_REFUND,
                auction_id=auction.id,
                bid_id=bid.id,
                idempotency_key=f"refund:{auction.id}:{bid.id}",
            )
            total += refund_amount
        bid.refunded_at = now
        bid.refund_amount = refund_amount
    return total


def _notify_bid(
    auction: Auction,
    bid: Bid,
    previous_bidder_id: int | None,
    refund_total: int,
) -> None:
    """入札受付・高値更新の通知を作成する。"""
    seller_id = auction.artwork.artist_id
    title = auction.artwork.title or f"作品 {auction.artwork_id}"
    link_path = f"/auctions/{auction.id}"

    if seller_id != bid.bidder_id:
        notification_service.create_notification(
            user_id=seller_id,
            notification_type=NOTIFICATION_BID_RECEIVED,
            title="入札を受け付けました",
            message=f"「{title}」に {bid.bid_amount}pt の入札がありました。",
            dedupe_key=f"bid_received:{bid.id}",
            related_auction_id=auction.id,
            related_bid_id=bid.id,
            link_path=link_path,
        )

    if previous_bidder_id and previous_bidder_id != bid.bidder_id:
        notification_service.create_notification(
            user_id=previous_bidder_id,
            notification_type=NOTIFICATION_OUTBID,
            title="高値が更新されました",
            message=(
                f"「{title}」の現在価格は {bid.bid_amount}pt になりました。"
                f"返還額 {refund_total}pt は残高に戻ります。"
            ),
            dedupe_key=f"outbid:{bid.id}",
            related_auction_id=auction.id,
            related_bid_id=bid.id,
            link_path=link_path,
        )


def _place_bid_locked(
    auction: Auction,
    bidder: User,
    amount: int,
    *,
    is_auto: bool,
    now: datetime,
    locked_users: dict[int, User],
) -> Bid:
    """ロック取得済みの状態で入札を確定する内部関数。"""
    top_bid = _top_accepted_bid(auction)
    previous_bidder_id = top_bid.bidder_id if top_bid is not None else None

    if previous_bidder_id == bidder.id:
        charged_amount = amount - auction.current_price
    else:
        charged_amount = amount

    if charged_amount <= 0:
        raise ValidationError("入札額は現在価格より大きくしてください。")
    if (bidder.point_balance or 0) < charged_amount:
        raise InsufficientPointsError(
            f"入札には {charged_amount}pt 必要です"
            f"（残高 {bidder.point_balance}pt）。"
        )

    bid = Bid(
        auction_id=auction.id,
        bidder_id=bidder.id,
        bid_amount=amount,
        charged_amount=charged_amount,
        is_auto_bid=is_auto,
        bid_status=BID_ACCEPTED,
    )
    db.session.add(bid)
    db.session.flush()

    _apply_wallet(
        bidder,
        -charged_amount,
        TRANSACTION_BID,
        auction_id=auction.id,
        bid_id=bid.id,
        idempotency_key=f"bid:{auction.id}:{bid.id}",
    )

    refund_total = 0
    if previous_bidder_id and previous_bidder_id != bidder.id:
        previous_bidder = locked_users.get(previous_bidder_id)
        if previous_bidder is None:
            previous_bidder = db.session.get(User, previous_bidder_id)
        if previous_bidder is not None:
            refund_total = _refund_previous_bidder(
                auction, previous_bidder, now
            )

    auction.current_price = amount
    db.session.flush()

    _notify_bid(auction, bid, previous_bidder_id, refund_total)
    return bid


def place_bid(
    auction_id: int,
    bidder: User,
    amount,
    *,
    expected_price,
    now: datetime | None = None,
) -> Bid:
    """手動入札を確定する。

    競売行 → 利用者行（ID 昇順）の順でロックし、現在価格・残高・
    期待価格を最新状態で検証する。
    """
    bid_amount = _parse_integer(amount, "入札額")
    expected = _parse_integer(expected_price, "確認時の現在価格")
    current = now or utcnow()

    auction = _lock_auction(auction_id)
    if expected != auction.current_price:
        raise ConflictError(
            "現在価格が変わりました。最新の金額を確認して再度入札してください。",
            code="price_changed",
        )

    _validate_open_auction(auction, bidder, current)
    minimum = auction.current_price + BID_MIN_INCREMENT
    if bid_amount < minimum:
        raise ValidationError(
            f"入札額は {minimum}pt 以上で入力してください。"
        )

    top_bid = _top_accepted_bid(auction)
    auto_user_ids = [
        setting.user_id
        for setting in AutoBidSetting.query.filter_by(
            auction_id=auction.id, is_active=True
        ).all()
    ]
    lock_ids = [bidder.id, *auto_user_ids]
    if top_bid is not None:
        lock_ids.append(top_bid.bidder_id)
    locked_users = _lock_users(lock_ids)
    bidder_row = locked_users.get(bidder.id)
    if bidder_row is None:
        raise NotFoundError("利用者が見つかりません。")

    bid = _place_bid_locked(
        auction,
        bidder_row,
        bid_amount,
        is_auto=False,
        now=current,
        locked_users=locked_users,
    )

    _process_auto_bids(auction, locked_users, current)
    return bid


def _deactivate_auto_bid(
    setting: AutoBidSetting,
    reason: str,
    now: datetime,
    *,
    notify: bool,
) -> None:
    """自動入札を停止する。残高不足なら本人へ通知する。"""
    setting.is_active = False
    setting.stop_reason = reason
    setting.stopped_at = now
    if notify:
        title = setting.auction.artwork.title or f"作品 {setting.auction_id}"
        notification_service.create_notification(
            user_id=setting.user_id,
            notification_type=NOTIFICATION_AUTO_BID_STOPPED,
            title="自動入札を停止しました",
            message=(
                f"「{title}」の自動入札を残高不足のため停止しました。"
                "残高を確認してください。"
            ),
            dedupe_key=(
                f"auto_bid_stopped:{setting.auction_id}:"
                f"{setting.user_id}:{setting.id}"
            ),
            related_auction_id=setting.auction_id,
            link_path=f"/auctions/{setting.auction_id}",
        )


def _process_auto_bids(
    auction: Auction,
    locked_users: dict[int, User],
    now: datetime,
) -> list[Bid]:
    """自動入札を必要な額だけ 1pt 単位で競り上げる。"""
    placed: list[Bid] = []
    seller_id = auction.artwork.artist_id

    for _ in range(MAX_AUTO_BID_STEPS):
        settings = (
            AutoBidSetting.query.filter_by(
                auction_id=auction.id, is_active=True
            )
            .order_by(
                AutoBidSetting.max_amount.desc(),
                AutoBidSetting.created_at.asc(),
                AutoBidSetting.id.asc(),
            )
            .populate_existing()
            .all()
        )
        candidates = [
            setting
            for setting in settings
            if setting.user_id != seller_id
            and setting.max_amount > auction.current_price
        ]
        if not candidates:
            break

        candidate = candidates[0]
        top_bid = _top_accepted_bid(auction)
        if top_bid is not None and top_bid.bidder_id == candidate.user_id:
            break

        runner = next(
            (
                setting
                for setting in candidates
                if setting.user_id != candidate.user_id
            ),
            None,
        )
        minimum = auction.current_price + BID_MIN_INCREMENT
        if runner is not None and runner.max_amount >= minimum:
            target = min(candidate.max_amount, runner.max_amount + 1)
        else:
            target = min(candidate.max_amount, minimum)
        if target < minimum:
            break

        candidate_user = locked_users.get(candidate.user_id)
        if candidate_user is None:
            _deactivate_auto_bid(
                candidate,
                AUTO_BID_INSUFFICIENT_BALANCE,
                now,
                notify=False,
            )
            continue

        required = (
            target
            if top_bid is None or top_bid.bidder_id != candidate_user.id
            else target - auction.current_price
        )
        if (candidate_user.point_balance or 0) < required:
            _deactivate_auto_bid(
                candidate,
                AUTO_BID_INSUFFICIENT_BALANCE,
                now,
                notify=True,
            )
            continue

        bid = _place_bid_locked(
            auction,
            candidate_user,
            target,
            is_auto=True,
            now=now,
            locked_users=locked_users,
        )
        placed.append(bid)

    return placed


def configure_auto_bid(
    user: User,
    auction_id: int,
    max_amount,
    *,
    now: datetime | None = None,
) -> tuple[AutoBidSetting, list[Bid]]:
    """自動入札の上限額を設定・変更し、直後に判定する。"""
    limit = _parse_integer(max_amount, "上限額")
    current = now or utcnow()
    auction = _lock_auction(auction_id)
    _validate_open_auction(auction, user, current)

    next_amount = auction.current_price + BID_MIN_INCREMENT
    if limit < next_amount:
        raise ValidationError(
            f"上限額は {next_amount}pt 以上で指定してください。"
        )

    top_bid = _top_accepted_bid(auction)
    active_user_ids = [
        setting.user_id
        for setting in AutoBidSetting.query.filter_by(
            auction_id=auction.id, is_active=True
        ).all()
    ]
    lock_ids = [user.id, *active_user_ids]
    if top_bid is not None:
        lock_ids.append(top_bid.bidder_id)
    locked_users = _lock_users(lock_ids)

    user_row = locked_users.get(user.id)
    if user_row is None:
        raise NotFoundError("利用者が見つかりません。")

    is_top = top_bid is not None and top_bid.bidder_id == user.id
    required = 1 if is_top else next_amount
    if (user_row.point_balance or 0) < required:
        raise InsufficientPointsError(
            f"自動入札の設定には次の入札額 {required}pt を支払える"
            f"残高が必要です（残高 {user_row.point_balance}pt）。"
        )

    setting = (
        AutoBidSetting.query.filter_by(
            auction_id=auction.id, user_id=user.id
        )
        .populate_existing()
        .first()
    )
    if setting is None:
        setting = AutoBidSetting(
            auction_id=auction.id,
            user_id=user.id,
            max_amount=limit,
        )
        db.session.add(setting)
    else:
        highest_active_bid = (
            db.session.query(db.func.max(Bid.bid_amount))
            .filter(
                Bid.auction_id == auction.id,
                Bid.bidder_id == user.id,
                Bid.bid_status == BID_ACCEPTED,
                Bid.refunded_at.is_(None),
            )
            .scalar()
            or 0
        )
        if limit < highest_active_bid:
            raise ValidationError(
                "上限額を現在の受理済み入札額より低く変更することはできません。"
            )
        setting.max_amount = limit
        setting.is_active = True
        setting.stop_reason = None
        setting.stopped_at = None

    db.session.flush()

    placed: list[Bid] = []
    if top_bid is not None:
        placed = _process_auto_bids(auction, locked_users, current)
    return setting, placed


def stop_auto_bid(
    user: User, auction_id: int, *, now: datetime | None = None
) -> AutoBidSetting:
    """本人の自動入札を停止する。受理済み入札は維持する。"""
    current = now or utcnow()
    auction = _lock_auction(auction_id)
    _lock_users([user.id])
    setting = (
        AutoBidSetting.query.filter_by(
            auction_id=auction.id, user_id=user.id
        )
        .populate_existing()
        .first()
    )
    if setting is None:
        raise NotFoundError("自動入札の設定がありません。")
    if setting.is_active:
        setting.is_active = False
        setting.stop_reason = AUTO_BID_MANUAL
        setting.stopped_at = current
    return setting


def get_auto_bid_setting(
    user_id: int, auction_id: int
) -> AutoBidSetting | None:
    """本人の自動入札設定を返す。"""
    return AutoBidSetting.query.filter_by(
        auction_id=auction_id, user_id=user_id
    ).first()


def top_bid(auction: Auction) -> Bid | None:
    """現在の最高入札を返す。"""
    return _top_accepted_bid(auction)
