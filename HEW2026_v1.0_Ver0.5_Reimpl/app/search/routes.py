"""タグの AND 検索。"""

from __future__ import annotations

from flask import render_template, request

from app.search import bp
from app.services import browse_service, tag_service


@bp.get("")
def show_search():
    """選択したタグをすべて持つ公開作品を表示する。"""
    tags = tag_service.list_tags()
    known_ids = {tag.id for tag in tags}
    selected_ids = [
        tag_id
        for tag_id in tag_service.parse_tag_ids(request.args.getlist("tags"))
        if tag_id in known_ids
    ]
    artworks = browse_service.search_public_artworks(selected_ids)

    return render_template(
        "search/index.html",
        tags=tags,
        selected_ids=selected_ids,
        artworks=artworks,
    )
