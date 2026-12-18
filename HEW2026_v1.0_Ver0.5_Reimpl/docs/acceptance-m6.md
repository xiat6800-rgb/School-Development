# HEW2026 Ver0.5 验收对照表（M6）

- 対象実装: `HEW2026_v1.0_Ver0.5_Reimpl/`
- 规格正本: `設計・要件/要件定義書.md` 第5章・第8章
- 実施日: 2026-12-16
- 実施環境: Python 3.13 / Flask 3.1 / MariaDB 11.8（InnoDB・utf8mb4）/ Chrome 157
- 判定: **通过**（機能要件はすべて確認済み。性能・実機の一部は「残存リスク」に記載）

## 1. 実行した検証

| 検証 | コマンド | 結果 |
| --- | --- | --- |
| 全量回帰 | `SECRET_KEY=test .venv/bin/python -m pytest -q` | **140 passed** |
| 静的解析 | `.venv/bin/ruff check .` | **All checks passed** |
| スキーマ整合 | `DATABASE_URL=... .venv/bin/python tools/check_schema_parity.py` | 13 テーブル一致 |
| スモーク | `SECRET_KEY=test .venv/bin/python tools/smoke_check.py` | 全項目成功 |
| 20 並列入札 | `pytest tests/test_bid_concurrency.py::test_twenty_concurrent_bidders_keep_balance_and_ledger --durations=3` | 合格（call 1.28 秒） |
| バックアップ復元 | `mysqldump` → 一時 DB + `uploads` コピー → 検証 | 合格（後述） |
| ブラウザ E2E | Chrome CDP で描画・レイヤー・Undo/Redo・再読込・正式保存 | 合格（後述） |

## 2. 第8章「Ver0.5の完成条件」对照

| # | 完成条件 | 判定 | 通过证据 |
| --- | --- | --- | --- |
| 8-1 | 認証・権限: 登録・ログイン・ログアウト、復旧コードの使用/再発行後無効、無権限操作の拒否 | 通过 | `tests/test_auth.py` 10 件、`tests/test_account.py` 6 件、`test_foundation.py::test_guest_cannot_open_account`、`test_drawing.py::test_canvas_is_only_visible_to_author`、`test_official_save.py::test_draft_is_visible_only_to_author`、`test_notifications.py::test_cannot_read_another_users_notification` |
| 8-2 | 描画: 4 種類の制限時間、開始後変更拒否、時間切れ/途中完成で固定、PNG+全レイヤー ZIP、途中復元・50 操作・保存後加筆禁止 | 通过 | `test_drawing.py` 14 件（`test_each_duration_starts_with_server_deadline[10/30/60/300]` 含む）、`test_official_save.py` 16 件、`test_saved_artwork_cannot_be_drawn_again`。ブラウザ E2E で履歴 **50/50**、レイヤー追加→Undo→Redo、再読込後の **2 レイヤー復元**、非白画素 **5,206** を確認 |
| 8-3 | 出品: 下書きから出品情報を設定して公開、描画終了だけでは競売を開始・終了しない | 通过 | `test_listing.py` 19 件（`test_publish_creates_active_auction_and_bonus`、`test_unsaved_artwork_cannot_be_listed`、`test_artwork_cannot_have_two_active_auctions`）。競売作成は明示的な出品操作 `publish_auction` のみ |
| 8-4 | 入札: 複数ユーザーで競り上がれる、自己入札・低額・残高不足・終了後を拒否 | 通过 | `test_bids.py` 9 件、`test_bid_concurrency.py` 3 件 |
| 8-5 | ポイント: ボーナス/落札代金の加算、入札消費・差額・返還の残高と履歴が整合、再送で重複せず負残高なし | 通过 | `test_bonus.py` 3 件、`test_bids.py` の差額・返還、`test_close_auction.py` の入金、20 並列テスト（残高合計 19,880、最小残高 880、負残高なし、bid 20 件・refund 19 件） |
| 8-6 | 自動入札: 他人の入札に応じて上限・残高内で動作、同額上限は設定日時優先 | 通过 | `test_auto_bid.py` 11 件（`test_proxy_bid_jumps_to_amount_needed_to_beat_other_cap`、`test_same_max_earlier_setting_wins`、`test_insufficient_balance_stops_and_notifies`） |
| 8-7 | 終了・落札: 終了後入札不可、最高入札者・確定額を記録、入札なしは落札者なし、二重差し引きなし | 通过 | `test_close_auction.py` 8 件（有入札/無入札/同額先着/再実行/CLI/ダウンロード） |
| 8-8 | 検索・お気に入り: タグ AND、作品/競売それぞれの登録・解除・一覧 | 通过 | `test_browse.py::test_tag_search_uses_and_condition`、`test_favorites.py` 5 件、`test_listing.py::test_duplicate_tag_ids_are_deduplicated` |
| 8-9 | 通知: 合意した契機・対象者へアプリ内通知、既読記録、メール不使用 | 通过 | `test_notifications.py` 5 件、`test_bids.py::test_notifications_for_bid_and_outbid_are_deduped`、`test_close_auction.py::test_close_with_bid_pays_seller_once_and_notifies` |
| 8-10 | 課金画面: 遷移先を表示、Stripe 通信・決済・残高変更なし | 通过 | `test_charge.py` 3 件（`test_charge_screen_explains_payment_is_not_available` が `stripe.com` 不在と残高不変を確認） |

## 3. 第5章「Ver0.5の機能要件」对照

### 5.1 アカウント・認証

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.1-1 | ユーザー名・パスワード必須、ユーザー名一意 | 通过 | `test_registration_normalizes_username_and_grants_bonus`、`test_duplicate_username_is_case_insensitive` |
| 5.1-2 | ユーザー名+パスワードでログイン/ログアウト | 通过 | `test_login_and_logout` |
| 5.1-3 | 表示名をユーザー名と別管理、初期値設定・後から編集 | 通过 | `test_account_page_shows_profile_points_and_bonus`、`test_display_name_can_be_updated` |
| 5.1-4 | メール不使用、復旧コードを一度表示・ハッシュ保存、使用後無効 | 通过 | `test_registration_shows_recovery_code_only_once`、`test_recovery_code_resets_password_and_is_single_use`、`test_password_reset_invalidates_existing_sessions` |
| 5.1-5 | ログイン中の再発行は現在パスワード確認、旧コード無効 | 通过 | `test_reissue_requires_password_and_invalidates_old_code`、`test_reissued_code_is_shown_once` |
| 5.1-6 | パスワードとコードを両方失うと復旧不可であることを登録時に明示 | 通过 | `test_register_page_warns_that_lost_credentials_are_unrecoverable` |

### 5.2 描画・下書き保存

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.2-1 | Canvas で描画、色・ペン変更 | 通过 | `canvas.js` の Gペン/丸ペン/ぼかし/消しゴム、色・太さ。ブラウザ E2E で描画とレイヤー操作を確認 |
| 5.2-2 | 10 秒・30 秒・1 分・5 分を選択、開始後変更不可 | 通过 | `test_setup_page_shows_four_durations`、`test_each_duration_starts_with_server_deadline[10/30/60/300]`、`test_duration_and_deadline_cannot_be_changed_after_start` |
| 5.2-3 | 時間切れ/完成で停止し PNG を下書き保存 | 通过 | `test_deadline_fixes_drawing_without_client_action`、`test_finish_freezes_and_is_idempotent`、ブラウザ E2E の正式保存→下書き画面 |
| 5.2-4 | 保存後は加筆不可、タイトル等の出品情報は編集可能 | 通过 | `test_saved_artwork_cannot_be_drawn_again`、出品設定でタイトル/説明を保存（`test_publish_creates_active_auction_and_bonus`） |
| 5.2-5 | 下書きは作者のみ閲覧、アカウント画面から出品設定へ | 通过 | `test_draft_is_visible_only_to_author`、`test_account.py`、`test_listing.py::test_listing_form_rejects_other_user_and_draft` |
| 5.2-6 | 1024×1024、合成 PNG 5MiB、PNG+ZIP 両方で正式保存 | 通过 | `test_wrong_dimensions_are_rejected`、`test_oversized_png_and_layer_are_rejected`、`test_save_writes_png_zip_and_grants_draw_bonus`、`test_zip_failure_keeps_unsaved_and_cleans_files` |
| 5.2-7 | 最大 10 レイヤー、Undo/Redo 直近 50、ペンアップ/レイヤー操作で IndexedDB 保存、再読込復元 | 通过 | `test_layer_count_and_manifest_mismatch_are_rejected`。ブラウザ E2E: 履歴 **50/50**、レイヤー追加→Undo→Redo、再読込後「前回の続きを復元しました」・2 レイヤー・非白画素 5,206 |
| 5.2-8 | 開始時刻・期限はサーバー管理、完成/期限で固定、60 秒保存再試行 | 通过 | `test_each_duration_starts_with_server_deadline`、`test_grace_boundary_is_inclusive`、`test_save_after_grace_is_rejected_without_bonus` |
| 5.2-9 | 猶予切れは出品・描画ボーナス不可、端末保存、正式保存後に一時データ削除 | 通过 | `test_save_after_grace_is_rejected_without_bonus`、`canvas.js` の `downloadComposite` / `idbDelete`、ブラウザ E2E の保存成功 |
| 5.2-10 | ZIP は全レイヤー PNG+構成情報、各 5MiB・展開後 50MiB | 通过 | `test_saved_files_can_be_downloaded_and_zip_has_no_history`、`test_total_layer_bytes_limit_is_enforced`、`test_oversized_png_and_layer_are_rejected` |

### 5.3 出品・公開

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.3-1 | 出品対象はサイト上で描いて正式保存した下書き | 通过 | `test_unsaved_artwork_cannot_be_listed`、`test_listing_form_rejects_other_user_and_draft` |
| 5.3-2 | タイトル・説明・既存タグ・開始価格 0 以上・5/10/15/20 分（初期 10） | 通过 | `test_title_is_required_and_limited`、`test_start_price_must_be_non_negative_integer`、`test_tags_are_limited_and_must_exist`、`test_default_duration_is_ten_minutes`、`test_allowed_durations_are_accepted[5/10/15/20]` |
| 5.3-3 | イベント終了まで確保できない出品を拒否 | 通过 | `test_event_end_limits_listing`、`test_event_gate.py` 2 件 |
| 5.3-4 | 出品確定で公開・競売開始、予約開始なし | 通过 | `test_publish_creates_active_auction_and_bonus` |
| 5.3-5 | 1 作品 1 競売、再出品なし | 通过 | `test_artwork_cannot_have_two_active_auctions`、`auctions.active_artwork_key` 一意制約（`test_models.py::test_only_one_active_auction_per_artwork`） |
| 5.3-6 | 最低落札価格なし、開始価格を希望額として扱う | 通过 | `create_auction` は `start_price` のみ。`test_publish_creates_active_auction_and_bonus` |
| 5.3-7 | 取消・再出品の操作を提供しない | 不适用（仕様どおり対象外） | 取消ルートなし。第6章で Ver1 扱い |

### 5.4 手動入札・ポイント消費と返却

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.4-1 | 商品詳細内で入力→確認→確定、成功後は同画面で最新価格 | 通过 | `test_bid_routes_use_three_step_form_and_expected_price`、ブラウザ/HTTP 通貫 |
| 5.4-2 | 開催中・終了前のみ、出品者本人は不可 | 通过 | `test_manual_bid_rejects_self_low_amount_and_expired`、`test_bid_route_blocks_author_and_guest` |
| 5.4-3 | 現在価格より大きく、残高を満たす。開始時は開始価格 | 通过 | `test_manual_bid_accepts_minimum_and_updates_wallet`、`test_insufficient_balance_is_rejected` |
| 5.4-4 | 最小 1pt、自己増額は差額のみ、終了後拒否・自動延長なし、価格変化時は再確認 | 通过 | `test_self_increase_charges_only_the_difference`、`test_expected_price_change_is_rejected_without_side_effects`、`test_manual_bid_rejects_self_low_amount_and_expired` |
| 5.4-5 | 受理時に残高減算、高値更新で前最高者へ返却 | 通过 | `test_manual_bid_accepts_minimum_and_updates_wallet`、`test_outbid_refunds_every_unrefunded_bid` |
| 5.4-6 | 同一競売への複数入札を履歴保存 | 通过 | `test_self_increase_charges_only_the_difference`（2 件）、`test_models.py::test_multiple_bids_per_auction_are_stored` |
| 5.4-7 | 残高・入札・台帳・現在価格を同一トランザクション、同時入札で不整合・負残高なし | 通过 | `test_bid_concurrency.py` 3 件（20 並列含む。bid 20 件・refund 19 件・最高価格 120 が一意） |

### 5.5 自動入札

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.5-1 | 競売ごとに上限額を設定 | 通过 | `test_setting_without_bids_waits`、`test_auto_bid_routes_and_permissions` |
| 5.5-2 | 他人の入札に応じて上限内で上乗せ | 通过 | `test_setting_bids_immediately_against_other_highest`、`test_proxy_bid_jumps_to_amount_needed_to_beat_other_cap` |
| 5.5-3 | 自己入札禁止・終了日時・残高・消費返却の共通ルール | 通过 | `test_insufficient_balance_stops_and_notifies`、`test_setting_requires_payment_for_next_bid` |
| 5.5-4 | 同額上限は設定日時が早い者を優先 | 通过 | `test_same_max_earlier_setting_wins` |
| 5.5-5 | 設定直後から判定、勝つために必要な額だけ 1pt 単位、上限全額を確保しない | 通过 | `test_setting_bids_immediately_against_other_highest`、`test_proxy_bid_jumps_to_amount_needed_to_beat_other_cap` |
| 5.5-6 | 設定時に次の入札額を支払える残高必須、実行時不足は停止・本人通知 | 通过 | `test_setting_requires_payment_for_next_bid`、`test_insufficient_balance_stops_and_notifies` |
| 5.5-7 | 上限変更・停止可能、受理済み入札は維持、受理額未満への変更拒否 | 通过 | `test_max_cannot_drop_below_accepted_bid`、`test_stop_keeps_accepted_bids`、`test_changing_max_triggers_immediate_bid` |
| 5.5-8 | 吊り上げ bot は対象外 | 不适用（仕様どおり対象外） | bot 機能なし |

### 5.6 オークション終了・落札

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.6-1 | 終了日時で受付終了、描画終了/完成操作では競売を終了しない | 通过 | `test_manual_bid_rejects_self_low_amount_and_expired`、出品と描画が分離 |
| 5.6-2 | 定期処理で終了対象を処理、確定待ちでも終了後入札は拒否 | 通过 | `test_expired_active_auction_moves_to_closing`、`test_close_auctions_cli`、`test_close_expired_auctions_is_retryable` |
| 5.6-3 | 受理済み最高入札者が落札、最低落札価格なし | 通过 | `test_close_with_bid_pays_seller_once_and_notifies`、`test_same_amount_tie_goes_to_earlier_bid` |
| 5.6-4 | 入札なしは落札者なし、ポイント消費なし | 通过 | `test_close_without_bid_keeps_public_history` |
| 5.6-5 | 落札確定時に同額を再差し引きしない | 通过 | `test_close_with_bid_pays_seller_once_and_notifies`（落札者残高不変） |
| 5.6-6 | 出品者へ落札額全額を手数料なしで加算、履歴保存、確定待ち表示 | 通过 | `test_close_with_bid_pays_seller_once_and_notifies`、`test_expired_active_auction_moves_to_closing`、詳細画面の「終了・結果確定待ち」 |
| 5.6-7 | 公開継続、作者と落札確定済み落札者のみ原寸/ZIP、未確定は不可 | 通过 | `test_download_permissions_before_and_after_close`、`test_ended_no_bid_allows_author_download` |
| 5.6-8 | ZIP に編集履歴を含めず、非表示レイヤーも渡す | 通过 | `test_saved_files_can_be_downloaded_and_zip_has_no_history`、`layer_service` は全レイヤーを保存 |
| 5.6-9 | 正式保存後のアプリ内編集・差し替え不可、再アップロード不可 | 通过 | `test_saved_artwork_cannot_be_drawn_again`、`test_save_is_idempotent_and_does_not_replace_files` |
| 5.6-10 | 公開画像の複製を完全には防止しない | 既知の制限 | `previews/` は公開用コピー。仕様どおり完全防止しない |

### 5.7 ボーナス・チャージ画面

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.7-1 | 条件達成で自動付与、条件と履歴を表示、受取操作不要 | 通过 | `test_account_page_shows_profile_points_and_bonus`、アカウント画面に条件と履歴を表示 |
| 5.7-2 | 残高へ反映し入札に使用、付与履歴を保存 | 通过 | `test_bonus.py` 3 件、`test_manual_bid_accepts_minimum_and_updates_wallet` |
| 5.7-3 | 登録 1,000pt・初出品 300pt・描画 100pt（JST 1 日 1 回）、同作品で両方付与 | 通过 | `test_registration_normalizes_username_and_grants_bonus`、`test_publish_creates_active_auction_and_bonus`、`test_draw_bonus_is_once_per_jst_day_across_artworks` |
| 5.7-4 | チャージ画面を遷移先として用意、Stripe/決済/残高変更なし | 通过 | `test_charge.py` 3 件、`/account/charge` |
| 5.7-5 | 商品詳細からチャージへの導線は残高不足時のみ | 通过 | `test_detail_shows_charge_link_only_when_balance_is_short` |

### 5.8 検索・お気に入り

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.8-1 | 公開作品をタグで検索、複数タグは AND | 通过 | `test_browse.py::test_tag_search_uses_and_condition` |
| 5.8-2 | 既存タグから複数選択、同一作品への同一タグ重複不可 | 通过 | `test_tags_are_limited_and_must_exist`、`test_duplicate_tag_ids_are_deduplicated`、`artwork_tags` 一意制約 |
| 5.8-3 | 作品と競売のお気に入りを別々に登録・解除 | 通过 | `test_favorites.py::test_artwork_and_auction_favorites_are_independent`、`test_duplicate_favorite_is_blocked` |
| 5.8-4 | アカウント画面で 2 種類の一覧を分けて表示 | 通过 | `test_favorites.py` 5 件、`account/index.html` |

### 5.9 通知

| # | 验收点 | 判定 | 证据 |
| --- | --- | --- | --- |
| 5.9-1 | アプリ内のみ、メール不使用 | 通过 | 通知 Blueprint のみ。メール送信コードなし |
| 5.9-2 | 一覧・既読状態・関連商品詳細への移動 | 通过 | `test_notification_list_read_and_redirect`、`test_outbid_notification_links_to_auction` |
| 5.9-3 | 入札受付→出品者、高値更新→前最高者、落札→落札者/出品者、未落札→出品者、残高不足停止→本人 | 通过 | `test_bids.py::test_notifications_for_bid_and_outbid_are_deduped`、`test_close_auction.py`、`test_auto_bid.py::test_insufficient_balance_stops_and_notifies` |
| 5.9-4 | 取消通知 | 不适用（取消機能が Ver0.5 対象外） | 第5.3・第6章のとおり取消操作を提供しない |
| 5.9-5 | 確定前の成功通知・再実行の重複通知を防ぐ | 通过 | `test_notifications.py::test_dedupe_key_prevents_duplicate_notifications`、`test_close_expired_auctions_is_retryable` |

## 4. 20 並列入札ストレステスト

- テスト: `tests/test_bid_concurrency.py::test_twenty_concurrent_bidders_keep_balance_and_ledger`
- 方法: MySQL 上で 20 ユーザーが同じ競売に同時入札。`expected_price` 競合時は最新価格を読み直して再試行。
- 結果:
  - 成功 20 人、受理入札 20 件、入札者 20 人（重複なし）
  - 入札額は 101〜120 の各 1 件、最高額 120 は 1 件のみ
  - 返還 19 件、bid 台帳 20 件・refund 台帳 19 件
  - 最終残高: 落札者 880pt、他 19 人は 1,000pt、負残高なし
  - 残高合計 19,880pt（20,000 − 落札額 120）
  - 各ユーザーの台帳最終 `balance_after` が現在残高と一致
  - `pytest --durations=3`: call **1.28 秒**
- 追加確認: 同額 2 人同時入札は 1 人だけ成功、同一ユーザーの残高 150pt で 2 競売同時入札は 1 件だけ成功（既存 2 テスト）。

## 5. バックアップ復元演習

- 手順: `mysqldump --single-transaction --routines --triggers` で `hew_ver05` を取得 → 一時 DB `hew_ver05_restore_m6` へ復元 → `instance/uploads` を一時ディレクトリへコピー。
- 検証結果:
  - テーブル 14 件（アプリ 13 + `alembic_version`）が一致
  - 全テーブルの行数が一致: users 7、artworks 4、auctions 1、bids 4、wallet_transactions 20、notifications 9、bonus_grants 12、tags 10、favorites 各 1、drawing_sessions 4
  - ユーザー残高 7 件が完全一致、合計 7,700pt
  - 台帳集計（件数・金額合計・balance_after 合計・最大 ID）が一致
  - 競売の status / winner / final_price が一致（ended・201pt）
  - 作品ファイル 12 件を SHA-256 で比較し一致。PNG 8 件は署名確認、ZIP 4 件は `manifest.json` の存在と内容を確認
  - 復元先 DB に対して `check_schema_parity.py` を実行し 13 テーブル一致
- 復元先 DB・一時ディレクトリは確認後に削除済み。

## 6. ブラウザ E2E（Chrome 157 / CDP）

- 5 分描画を開始し、55 ストローク描画 → 履歴表示 **50 / 50**
- レイヤー追加 → Undo で 1 層 → Redo で 2 層
- 2 層目に描画後、ページ再読込 → 「前回の続きを復元しました」、2 層、非白画素 5,206
- 「完成する」確認 → 60 秒猶予表示（残り 61 秒）→ 正式保存 → `/artworks/6/draft`、合成 PNG 26,626 bytes、ZIP 24,804 bytes、描画ボーナス +100pt
- 別セッションで猶予切れを再現し、「保存猶予が切れました。この作品は出品できません。合成 PNG を端末へ保存してください」を確認

## 7. 未通过・部分确认项与修复计划

| 项目 | 状态 | 原因 | 修复计划 |
| --- | --- | --- | --- |
| 5.9 取消通知 | 不适用 | 出品取消が Ver0.5 対象外（第5.3・第6章） | Ver1 の取消実装時に `auction_cancelled` 通知を追加 |
| 第9章 価格・入札・通知の 3 秒以内更新 | 未测定 | Ver0.5 は画面再読込型で、ポーリング/WebSocket を実装していない | 必要なら軽量ポーリングまたは SSE を追加し、負荷試験で確認 |
| 第9章 通常操作 2 秒以内（登録 100 人・同時 20 人） | 部分确认 | 20 並列入札の正しさと 1.28 秒は確認したが、全画面の性能試験は未実施 | k6/Locust 等で主要画面の p95 を測定 |
| 第9章 イベント終了 2 時間後の停止 | 部分确认 | `EVENT_END_AT` で新規登録・描画開始・出品を停止するが、+2 時間の停止時刻設定は未実装 | `EVENT_STOP_AT` を追加し、停止後も閲覧・DL を維持する運用を実装 |
| レイヤー 5MiB × 10・展開後 50MiB の実機検証 | 部分确认 | 上限値の境界テストは合成データで確認。実機のメモリ・回線・端末性能は未測定 | 実端末で 10 層の重い作品を保存し、時間・メモリ・失敗率を記録 |
| ブラウザ互換性 | 部分确认 | Chrome 157 のみ CDP で確認 | Firefox/Safari/モバイル実機で IndexedDB・Pointer Events を確認 |
| バックアップの遠隔地保管・RPO/RTO | 未实施 | 本次は同一ホスト上の復元演習 | 本番では暗号化した遠隔地保管、復元目標時間、定期演習を運用に追加 |

## 8. 結論

第8章の 10 項目、第5章の機能要件は、取消・bot など仕様上対象外の項目を除き、**すべて実装と証拠を確認できた**。20 並列入札、バックアップ復元、ブラウザでの描画復元・正式保存も合格している。残る課題は性能目標の実測、イベント停止時刻の +2 時間運用、実機・クロスブラウザ検証であり、機能受入を妨げる欠陥ではない。
