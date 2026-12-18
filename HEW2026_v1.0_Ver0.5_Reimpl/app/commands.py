"""Flask CLI コマンド。

初期タグと開発用ユーザーを登録する。本番では seed-users を拒否する。
"""

from __future__ import annotations

import click
from flask import current_app
from flask.cli import with_appcontext

from app.constants import DEFAULT_TAGS
from app.extensions import db
from app.models.tag import Tag
from app.models.user import User
from app.services.auth_service import normalize_username, register_user

DEV_USERS = (
    ("artist01", "password123"),
    ("artist02", "password123"),
)


def register_commands(app) -> None:
    """CLI コマンドをアプリへ登録する。"""
    app.cli.add_command(seed_tags)
    app.cli.add_command(seed_users)
    app.cli.add_command(close_auctions)


@click.command("seed-tags")
@with_appcontext
def seed_tags() -> None:
    """初期タグを登録する（既存タグは変更しない）。"""
    created = 0
    for name in DEFAULT_TAGS:
        if Tag.query.filter_by(name=name).first() is None:
            db.session.add(Tag(name=name))
            created += 1
    db.session.commit()
    click.echo(f"タグを登録しました: 新規 {created} 件 / 全 {Tag.query.count()} 件")


@click.command("seed-users")
@with_appcontext
def seed_users() -> None:
    """開発用ユーザーを登録する。本番環境では実行しない。"""
    if current_app.config.get("ENVIRONMENT") not in {"development", "testing"}:
        raise click.ClickException(
            "seed-users は開発・テスト環境でのみ実行できます。"
        )

    created = 0
    for username, password in DEV_USERS:
        normalized = normalize_username(username)
        if User.query.filter_by(username=normalized).first() is not None:
            continue
        register_user(normalized, password)
        created += 1
    db.session.commit()
    click.echo(f"開発用ユーザーを登録しました: 新規 {created} 件")
    click.echo("パスワードはいずれも password123 です（開発専用）。")
    click.echo("復旧コードは登録時の画面でのみ表示されます。")


@click.command("close-auctions")
@with_appcontext
def close_auctions() -> None:
    """期限切れの競売を closing 経由で 1 件ずつ確定する。"""
    from app.services import auction_service

    results = auction_service.close_expired_auctions()
    changed = sum(1 for _, did_change in results if did_change)
    click.echo(
        f"競売の確定処理が完了しました: 対象 {len(results)} 件 / "
        f"確定 {changed} 件"
    )
