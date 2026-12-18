"""M1 ポイント: ボーナス付与の冪等性と残高整合。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.constants import BONUS_DAILY_DRAW, BONUS_SIGNUP
from app.extensions import db
from app.models import BonusGrant, User, WalletTransaction
from app.services.point_service import grant_bonus
from app.timeutil import jst_today


def make_user(username: str = "bonus01") -> User:
    user = User(
        username=username,
        disp_name=username,
        point_balance=0,
        auth_version=0,
    )
    user.set_password("password123")
    db.session.add(user)
    db.session.commit()
    return user


def test_grant_bonus_is_idempotent_per_scope_key(app_ctx):
    user = make_user()
    scope = f"signup:{user.id}"

    first, created_first = grant_bonus(
        user,
        bonus_type=BONUS_SIGNUP,
        amount=1000,
        scope_key=scope,
        granted_on=jst_today(),
    )
    db.session.commit()

    second, created_second = grant_bonus(
        user,
        bonus_type=BONUS_SIGNUP,
        amount=1000,
        scope_key=scope,
        granted_on=jst_today(),
    )
    db.session.commit()

    assert created_first is True
    assert created_second is False
    assert first.id == second.id
    assert BonusGrant.query.count() == 1
    assert WalletTransaction.query.count() == 1
    assert db.session.get(User, user.id).point_balance == 1000
    assert first.granted_on == jst_today()


def test_daily_bonus_is_granted_once_per_jst_day(app_ctx):
    user = make_user()
    today = jst_today()
    tomorrow = today + timedelta(days=1)

    grant_bonus(
        user,
        bonus_type=BONUS_DAILY_DRAW,
        amount=100,
        scope_key=f"daily_draw:{user.id}:{today.isoformat()}",
        granted_on=today,
    )
    grant_bonus(
        user,
        bonus_type=BONUS_DAILY_DRAW,
        amount=100,
        scope_key=f"daily_draw:{user.id}:{tomorrow.isoformat()}",
        granted_on=tomorrow,
    )
    db.session.commit()

    assert BonusGrant.query.filter_by(user_id=user.id).count() == 2
    assert db.session.get(User, user.id).point_balance == 200


def test_grant_bonus_rejects_non_positive_amount(app_ctx):
    user = make_user()
    with pytest.raises(ValueError):
        grant_bonus(
            user,
            bonus_type=BONUS_SIGNUP,
            amount=0,
            scope_key=f"signup:{user.id}",
            granted_on=date.today(),
        )
