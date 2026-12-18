"""タグの取得と選択検証。

出品時のタグは既存タグから 0〜5 個を選ぶ。新しいタグは作成しない。
検索では複数タグを AND 条件で扱う。
"""

from __future__ import annotations

from app.models.tag import Tag
from app.services.errors import ValidationError


def parse_tag_ids(values) -> list[int]:
    """入力値から重複のないタグ ID を取り出す。不正値は無視する。"""
    ids: list[int] = []
    for value in values or []:
        try:
            tag_id = int(value)
        except (TypeError, ValueError):
            continue
        if tag_id < 1 or tag_id in ids:
            continue
        ids.append(tag_id)
    return ids


def list_tags() -> list[Tag]:
    """登録済みのタグを名前順で返す。"""
    return Tag.query.order_by(Tag.name).all()


def validate_tag_selection(values, *, max_tags: int = 5) -> list[Tag]:
    """出品用のタグ選択を検証し、Tag の一覧を返す。

    0 個は許可する。6 個以上、または存在しないタグは拒否する。
    """
    ids = parse_tag_ids(values)
    if len(ids) > max_tags:
        raise ValidationError("タグは最大 %d 個まで選択できます。" % max_tags)
    if not ids:
        return []

    tags = Tag.query.filter(Tag.id.in_(ids)).all()
    by_id = {tag.id: tag for tag in tags}
    if len(by_id) != len(ids):
        raise ValidationError("選択したタグが見つかりません。")
    return [by_id[tag_id] for tag_id in ids]
