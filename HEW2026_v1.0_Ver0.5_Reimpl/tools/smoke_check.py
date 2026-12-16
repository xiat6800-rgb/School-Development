"""スモークチェック。

アプリの起動可否と、M1 までの主要導線（登録・ログイン・マイページ・
ログアウト・復旧コードによる再設定・ボーナス冪等性）をまとめて確認する。

テスト DB を対象に動く。実行すると確認用の利用者を作成したあと削除する。

使い方::

    python tools/smoke_check.py
    python tools/smoke_check.py --database-url mysql+pymysql://...
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import inspect, text  # noqa: E402

from app import create_app  # noqa: E402
from app.constants import BONUS_SIGNUP  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    Auction,
    BonusGrant,
    Notification,
    User,
    WalletTransaction,
)
from app.services import auction_service  # noqa: E402
from app.services.point_service import grant_bonus  # noqa: E402
from app.timeutil import jst_today, utcnow  # noqa: E402
from tests.helpers import make_saved_artwork  # noqa: E402

RECOVERY_CODE_PATTERN = re.compile(
    r'class="recovery-code"[^>]*>\s*([A-Z0-9\-]+)\s*<'
)
EXPECTED_TABLES = 13


class SmokeFailure(AssertionError):
    """スモークチェックの失敗。"""


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)
    print(f"  ok: {message}")


def run(database_url: str | None) -> int:
    if database_url:
        os.environ["TEST_DATABASE_URL"] = database_url

    upload_root = tempfile.mkdtemp(prefix="hew_smoke_uploads_")
    app = create_app("testing", {"UPLOAD_ROOT": upload_root})
    username = f"smoke_{uuid.uuid4().hex[:8]}"
    bidder_username = f"smokebid_{uuid.uuid4().hex[:6]}"
    password = "password123"

    print("アプリ起動と設定")
    check(app.config["TESTING"] is True, "テスト設定で起動できる")
    check(
        app.config["SQLALCHEMY_DATABASE_URI"].startswith("mysql"),
        "MySQL 接続先が設定されている",
    )

    with app.app_context():
        tables = inspect(db.engine).get_table_names()
        check(
            len([name for name in tables if name != "alembic_version"])
            == EXPECTED_TABLES,
            f"13 テーブルが存在する（実際: {len(tables) - 1}）",
        )

    client = app.test_client()
    print("画面")
    check(client.get("/").status_code == 200, "トップページが 200 を返す")
    check(client.get("/healthz").status_code == 200, "healthz が 200 を返す")
    check(client.get("/missing").status_code == 404, "404 が専用ページを返す")

    print("認証")
    registered = client.post(
        "/auth/register",
        data={
            "username": username,
            "password": password,
            "password_confirm": password,
        },
        follow_redirects=True,
    )
    check(registered.status_code == 200, "登録できる")
    match = RECOVERY_CODE_PATTERN.search(registered.get_data(as_text=True))
    check(match is not None, "復旧コードが一度だけ表示される")
    recovery_code = match.group(1)

    check(client.get("/account/").status_code == 200, "登録直後はログイン済み")

    with app.app_context():
        user = User.query.filter_by(username=username).one()
        check(user.point_balance == 1000, "登録ボーナス 1000pt が付与される")
        check(
            WalletTransaction.query.filter_by(user_id=user.id).count() == 1,
            "ポイント取引履歴が 1 件",
        )

        grant, created = grant_bonus(
            user,
            bonus_type=BONUS_SIGNUP,
            amount=1000,
            scope_key=f"signup:{user.id}",
            granted_on=jst_today(),
        )
        db.session.commit()
        check(created is False, "同じ登録ボーナスは二重付与されない")
        check(
            BonusGrant.query.filter_by(user_id=user.id).count() == 1,
            "ボーナス付与履歴が 1 件のまま",
        )

    client.post("/auth/logout")
    check(client.get("/account/").status_code == 302, "ログアウト後は要ログイン")

    check(
        client.post(
            "/auth/login",
            data={"username": username, "password": password},
            follow_redirects=True,
        ).status_code
        == 200,
        "再ログインできる",
    )
    client.post("/auth/logout")

    reset = client.post(
        "/auth/recover",
        data={
            "username": username,
            "recovery_code": recovery_code,
            "password": "newpassword123",
            "password_confirm": "newpassword123",
        },
        follow_redirects=True,
    )
    check(
        "パスワードを再設定しました" in reset.get_data(as_text=True),
        "復旧コードでパスワードを再設定できる",
    )
    reused = client.post(
        "/auth/recover",
        data={
            "username": username,
            "recovery_code": recovery_code,
            "password": "anotherpass123",
            "password_confirm": "anotherpass123",
        },
    )
    check(
        "正しくありません" in reused.get_data(as_text=True),
        "使用済みの復旧コードは拒否される",
    )

    print("全流程（描画→保存→出品→入札→落札確定→ダウンロード）")
    artwork_id = make_saved_artwork(app, username)
    check(
        client.post(
            "/auth/login",
            data={"username": username, "password": "newpassword123"},
            follow_redirects=True,
        ).status_code
        == 200,
        "出品者が再ログインできる",
    )
    listed = client.post(
        f"/artworks/{artwork_id}/listing",
        data={
            "title": "スモーク作品",
            "description": "全流程確認",
            "tag_ids": [],
            "start_price": "100",
            "duration_minutes": "10",
        },
        follow_redirects=True,
    )
    check("スモーク作品" in listed.get_data(as_text=True), "出品できる")

    with app.app_context():
        auction_id = Auction.query.filter_by(
            artwork_id=artwork_id
        ).one().id

    client.post("/auth/logout")
    registered_bidder = client.post(
        "/auth/register",
        data={
            "username": bidder_username,
            "password": password,
            "password_confirm": password,
        },
        follow_redirects=True,
    )
    check(registered_bidder.status_code == 200, "入札者を登録できる")
    bid_response = client.post(
        f"/auctions/{auction_id}/bids",
        data={"bid_amount": "101", "expected_price": "100"},
        follow_redirects=True,
    )
    check(
        "101pt で入札を受け付けました" in bid_response.get_data(as_text=True),
        "手動入札できる",
    )

    with app.app_context():
        auction = db.session.get(Auction, auction_id)
        auction.end_time = utcnow() - timedelta(seconds=1)
        db.session.commit()
        results = auction_service.close_expired_auctions()
        check(len(results) == 1 and results[0][1] is True, "落札確定できる")
        db.session.expire_all()
        auction = db.session.get(Auction, auction_id)
        check(auction.status == "ended", "競売が ended になる")
        check(auction.winner.username == bidder_username, "落札者が記録される")
        seller = User.query.filter_by(username=username).one()
        bidder = User.query.filter_by(username=bidder_username).one()
        check(seller.point_balance == 1501, "出品者へ落札額全額が入金される")
        check(bidder.point_balance == 899, "落札者は再課金されない")
        check(
            WalletTransaction.query.filter_by(
                transaction_type="payout", related_auction_id=auction_id
            ).count()
            == 1,
            "payout 履歴が 1 件",
        )
        check(
            Notification.query.filter_by(
                notification_type="auction_sold",
                related_auction_id=auction_id,
            ).count()
            == 1,
            "出品者へ落札通知が届く",
        )
        bidder_id = bidder.id

    downloaded = client.get(f"/artworks/{artwork_id}/download/original")
    check(downloaded.status_code == 200, "落札者が原寸 PNG を取得できる")
    check(downloaded.data.startswith(b"\x89PNG"), "PNG の内容が正しい")
    check(
        client.get(
            f"/artworks/{artwork_id}/download/layers"
        ).status_code
        == 200,
        "落札者がレイヤー ZIP を取得できる",
    )

    with app.app_context():
        seller_id = User.query.filter_by(username=username).one().id
        db.session.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        params = {"seller": seller_id, "bidder": bidder_id}
        for statement in (
            "DELETE FROM notifications WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM auto_bid_settings WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM wallet_transactions WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM bonus_grants WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM bids WHERE bidder_id IN (:seller, :bidder)"
            " OR auction_id IN (SELECT id FROM auctions WHERE artwork_id IN"
            " (SELECT id FROM artworks WHERE artist_id = :seller))",
            "DELETE FROM auctions WHERE artwork_id IN"
            " (SELECT id FROM artworks WHERE artist_id = :seller)",
            "DELETE FROM artwork_tags WHERE artwork_id IN"
            " (SELECT id FROM artworks WHERE artist_id = :seller)",
            "DELETE FROM bookmarks WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM artwork_bookmarks WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM drawing_sessions WHERE user_id IN (:seller, :bidder)",
            "DELETE FROM artworks WHERE artist_id = :seller",
            "DELETE FROM users WHERE id IN (:seller, :bidder)",
        ):
            db.session.execute(text(statement), params)
        db.session.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        db.session.commit()

    shutil.rmtree(upload_root, ignore_errors=True)
    print("すべてのチェックに成功しました。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="HEW2026 Ver0.5 スモークチェック")
    parser.add_argument(
        "--database-url",
        default=None,
        help="テスト DB の URL（既定は環境変数 TEST_DATABASE_URL）",
    )
    args = parser.parse_args()
    try:
        return run(args.database_url)
    except SmokeFailure as error:
        print(f"NG: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
