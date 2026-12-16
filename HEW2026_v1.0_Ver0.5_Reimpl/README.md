# HEW2026 Ver0.5 再実装

`設計・要件/` の Ver0.5 仕様に沿って、Flask で一から実装し直したものです。
既存の `HEW2026_v1.0_MiniMaxCode_xhigh/` と `high/` には手を入れていません。

現在の到達点は **M0（基礎骨格）・M1（認証・アカウント）・M2（描画・正式保存）・M3（出品・公開閲覧・タグ検索・お気に入り）・M4（手動入札・自動入札・通知）・M5（落札確定・入金・ダウンロード・定期実行）・M6（安定化・受入）** です。

## 技術スタック

| 区分 | 採用 |
| --- | --- |
| 言語 | Python 3.13 |
| Web | Flask 3.1（Application Factory + Blueprint） |
| ORM | Flask-SQLAlchemy 3.1 / SQLAlchemy 2.0 |
| マイグレーション | Flask-Migrate / Alembic |
| 認証 | Flask-Login、Werkzeug のパスワードハッシュ |
| CSRF | Flask-WTF（全 POST に適用） |
| DB | MySQL 8 / MariaDB（InnoDB、utf8mb4） |
| 画面 | Jinja2 + 純粋な Vanilla JS / CSS（CDN・外部フォント・Node ビルドなし） |
| テスト | pytest |

## ディレクトリ構成

```text
HEW2026_v1.0_Ver0.5_Reimpl/
├── main.py                     # 開発サーバー起動
├── app/
│   ├── __init__.py             # create_app、Blueprint・CLI・エラー登録
│   ├── config.py               # 開発 / テスト / 本番の設定
│   ├── extensions.py           # db / migrate / login_manager / csrf
│   ├── errors.py               # 400・403・404・500 の共通ハンドラ
│   ├── timeutil.py             # UTC 保存・JST 表示
│   ├── constants.py            # 状態値・上限・ボーナス量
│   ├── commands.py             # seed-tags / seed-users
│   ├── models/                 # 13 モデル
│   ├── auth/                   # 登録・ログイン・ログアウト・復旧コード
│   ├── account/                # マイページ・表示名・復旧コード再発行
│   ├── artworks/               # 描画時間選択・キャンバス・正式保存・下書き・出品設定
│   ├── auctions/               # 商品詳細・手動入札・自動入札
│   ├── notifications/          # アプリ内通知の一覧・既読
│   ├── search/                 # タグ AND 検索
│   ├── favorites/              # 作品・競売のお気に入り
│   ├── main/                   # トップ・healthz
│   ├── services/               # auth / point / image / layer / artwork / auction / bid / tag / browse / favorite / notification
│   ├── templates/
│   └── static/
│       ├── css/app.css
│       ├── js/canvas.js        # Canvas 描画・レイヤー・IndexedDB
│       └── js/detail.js        # 入札の入力→確認→確定
├── migrations/                 # Alembic（0001 がベースライン）
├── DB-deploy/deploy.sql        # マイグレーションと等価な DDL
├── tests/                      # pytest
├── tools/
│   ├── check_schema_parity.py  # モデル・DB・deploy.sql の整合チェック
│   └── smoke_check.py          # 主要導線の通貫チェック
├── requirements.txt / requirements-dev.txt
├── pytest.ini / pyproject.toml
└── .env.example
```

## セットアップ

### 1. データベース

MySQL 8 または MariaDB で、開発用とテスト用の 2 つのデータベースを用意します。

```sql
CREATE DATABASE hew_ver05 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE hew_ver05_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'hew'@'localhost' IDENTIFIED BY 'hew';
GRANT ALL PRIVILEGES ON hew_ver05.* TO 'hew'@'localhost';
GRANT ALL PRIVILEGES ON hew_ver05_test.* TO 'hew'@'localhost';
```

### 2. Python 環境

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env             # SECRET_KEY と接続先を環境に合わせる
```

`.env` は Git 管理外です。`SECRET_KEY` を設定しない場合、開発環境では
開発専用の固定値にフォールバックし、本番（`FLASK_ENV=production`）では
起動時に `RuntimeError` で停止します。

画像は既定で `instance/uploads/`（Git 管理外）へ保存します。
`UPLOAD_ROOT` を設定すると別のディレクトリへ切り替えられます。
`previews/`・`originals/`・`layers/` を分離し、いずれも static 配下には置きません。

### 3. スキーマと初期データ

```bash
flask --app main db upgrade        # 13 テーブルを作成
flask --app main seed-tags         # 初期タグ
flask --app main seed-users        # 開発用ユーザー（artist01 / artist02）
python main.py                     # http://127.0.0.1:5000
```

`DB-deploy/deploy.sql` を使う場合は、空のデータベースに対して
`mysql -u hew -p hew_ver05 < DB-deploy/deploy.sql` を実行し、
`flask --app main db stamp head` でマイグレーション適用済みとして記録します。

### 4. テストとチェック

```bash
pytest                                   # 140 件
ruff check .
python tools/check_schema_parity.py      # DATABASE_URL が必要
python tools/smoke_check.py              # TEST_DATABASE_URL を使う
```

テストは `TEST_DATABASE_URL`（既定 `hew_ver05_test`）に対して、
実際の Alembic マイグレーションを適用してから実行します。
各テストの前後で全テーブルを TRUNCATE するため、開発 DB のデータは触りません。

## 実装済みの範囲（M1）

- 登録: ユーザー名は小文字に正規化して一意。表示名の初期値は `user{id}`。
- パスワード: Werkzeug でハッシュ化。8〜128 文字。
- 復旧コード: 登録時に一度だけ表示し、サーバーにはハッシュのみ保存。
  ユーザー名＋コードでパスワード再設定。使用したコードは無効化。
- ログイン中の再発行: 現在のパスワード確認が必須。旧コードは無効化。
- セッション失効: `users.auth_version` を `{id}:{version}` 形式の
  セッション識別子に含め、パスワード再設定で旧セッションをすべて無効化。
- アカウント: 表示名の編集、所持ポイント、ボーナス履歴の表示。
- 登録ボーナス: 1,000pt を 1 アカウント 1 回。`bonus_grants.scope_key` と
  `wallet_transactions.idempotency_key` の一意制約で二重付与を防止。
- CSRF: Flask-WTF を全 POST に適用。テスト時のみ設定で無効化。
- エラー: 400（CSRF 失効を含む）・403・404・500 の日本語ページ。

## 実装済みの範囲（M2）

- 描画時間: 10秒・30秒・1分・5分。開始時にサーバーで `started_at` と
  `deadline_at` を記録し、開始後に変更する経路は用意しない。
- キャンバス: 1,024×1,024px 固定。レイヤーは最大 10 枚で、追加・削除・
  並び替え・表示切替・不透明度変更ができる。
- 履歴: 元に戻す・やり直すは作品全体で直近 50 操作。ペンストロークに加え、
  レイヤー操作も履歴に含める。
- 一時保存: ペンを離した時点とレイヤー操作完了時に、作品 ID・期限・
  レイヤー画像・履歴を IndexedDB へ保存する。同じブラウザの再読み込みで復元する。
- 固定: 期限到達または「完成する」で描画を固定し、以後の加筆を禁止する。
  サーバーは期限から 60 秒の保存猶予だけ再送を受け付ける。
- 正式保存: 合成 PNG・各レイヤー PNG・manifest を multipart で送信する。
  サーバーで 1,024×1,024px、合成 PNG 5MiB、各レイヤー 5MiB、
  展開後合計 50MiB、レイヤー 1〜10 枚を検証する。
- 保存先: `previews/`（公開用）・`originals/`（原寸）・`layers/`（ZIP）へ
  UUID 名で保存する。ZIP はサーバーが構築し、manifest を含み、編集履歴を含まない。
- 正式保存の成立: PNG と ZIP の両方を書き終えた時点で `official_saved_at` を
  記録する。片方でも失敗した場合は未保存のままファイルを後片付けする。
- 描画ボーナス: 正式保存成功で 100pt。日本時間の暦日で 1 日 1 回、
  `bonus_grants.scope_key` により再送・別作品でも重複付与しない。
- 猶予切れ: 出品不可・ボーナスなし。描画画面から合成 PNG を端末へ保存できる。
- ダウンロード: 原寸 PNG とレイヤー ZIP は作者本人のみ（落札者の許可は M5 で追加）。
- 下書き: マイページに一覧を表示し、作者だけが詳細を閲覧できる。

### M2 の既知の制限

- `previews/` は現段階では合成 PNG の複製を保存する。縮小画像の生成は
  今後のマイルストーンで追加する。
- 落札確定は未実装のため、入札後も競売は開催中のままとなる。
- 期限後の加筆を完全に検出する仕組みは仕様どおり設けていない（クライアント側で固定）。

## 実装済みの範囲（M3）

- 出品設定: タイトル（200文字以内）・説明（任意）・既存タグ 0〜5 個・
  開始価格 0 以上の整数・開催時間 5/10/15/20 分（既定 10 分）。
- 出品条件: 作者本人・正式保存済み・下書き状態・同一作品の開催中競売なし・
  イベント終了までに開催時間を確保できること。イベント終了日時は
  `EVENT_END_AT`（ISO 8601、未設定なら制限なし）で指定する。
- 出品成功: 作品を `listed` にし、`auctions` に `active` の競売を作成する。
  `start_price` と `current_price` は同じ値で開始する。
- 初出品ボーナス: 300pt。`bonus_grants.scope_key` により 1 アカウント 1 回。
- 公開閲覧: トップページに開催中オークションと公開作品を表示する。
  公開条件は正式保存済み・公開・`listed`/`sold`。
- 商品詳細: プレビュー・価格・入札履歴・終了日時・お気に入りボタンを表示する。
  M4 で手動入札・自動入札フォームを追加する。
- タグ検索: `/search?tags=...` で複数タグの AND 検索。0 個なら公開作品すべて。
- お気に入り: 作品（`artwork_bookmarks`）と競売（`bookmarks`）を別々に登録・解除。
  重複は一意制約で拒否し、再送は登録済みとして扱う。アカウント画面に
  作品・競売それぞれの一覧を表示する。
- プレビュー画像: `/artworks/<id>/preview` の制御ルート経由で返し、static 直リンクを
  使わない。未公開の下書きは作者本人だけが取得できる。
- アカウント画面: 出品履歴（出品中・落札済み）とお気に入り一覧を追加する。

### M3 の既知の制限

- 落札確定・未落札終了・落札者へのダウンロード許可は未実装（M5 以降）。
- 出品後の取消・再出品は Ver0.5 の対象外。
- 終了時刻を過ぎた競売は商品詳細で「終了・結果確定待ち」と表示するが、
  落札確定処理は M5 以降。
- タグは既存マスタからの選択のみで、出品時に新規作成できない。

## 実装済みの範囲（M4）

- 手動入札: 商品詳細内で「入力 → 確認 → 確定」の三段階。確認時の
  `expected_price` を送信し、ロック後の現在価格と一致しない場合は再確認とする。
- 入札条件: 開催中・終了日時前・出品者本人でない・現在価格＋1pt 以上・
  必要残高あり。判定はすべて競売行ロック後に行う。
- 消費と返還: 非最高者は入札額全額、最高入札者自身の増額は差額のみを消費する。
  他人が高値更新したときは、前最高入札者の未返還の受理済み入札を
  1 件ずつ全額返還し、`refunded_at` / `refund_amount` を記録する。
- 同一トランザクション: 残高・入札履歴・`wallet_transactions`・
  `auctions.current_price` を同時に更新する。取引キーは
  `bid:{auction_id}:{bid_id}` / `refund:{auction_id}:{bid_id}`。
- 自動入札: 競売ごとに上限額を設定。非作者・開催中・上限 ≥ 現在価格＋1、
  設定時点で次の入札を支払える残高を必須とする。上限全額は確保しない。
- 自動入札の判定: 入札がない場合は待機し、他人が最高で自分が非最高なら
  即時に必要な額だけ競り上げる。他の自動入札上限に勝つための最小額まで
  1pt 単位で代理競りする。同額上限は設定日時が早い利用者を優先する。
- 自動入札の停止: 上限変更・手動停止が可能。受理済み入札は維持する。
  実行時に残高不足なら停止し、`stop_reason='insufficient_balance'` と
  本人への通知を記録する。上限を未返還の受理済み入札額より下げる変更は拒否する。
- 通知: 入札受付は出品者、高値更新は前最高入札者へ通知する。
  通知一覧・未読件数・既読化・商品詳細への遷移を提供し、
  `notifications.dedupe_key` の一意制約で重複を防ぐ。
- 並行性: 競売行 → 利用者行（ID 昇順）の順で `SELECT ... FOR UPDATE`。
  MySQL 系では `READ COMMITTED` と `populate_existing` で最新値を取得し、
  同額入札・残高競合でも最高入札者と残高の整合性を保つ。

### M4 の既知の制限

- 落札確定・未落札終了・落札者への原寸/ZIP ダウンロード許可は M5 以降。
- 自動入札の停止通知は同一設定につき 1 回（`dedupe_key`）であり、
  再設定後に再び残高不足となっても再通知しない。
- 終了日時を過ぎた競売は入札を拒否するが、定期確定処理は未実装。
- 手動入札の確認画面は同一ページ内のクライアント切替であり、
  価格変動の最終判定はサーバーの `expected_price` で行う。



## スキーマの方針

- 13 モデル: `User` / `Artwork` / `DrawingSession` / `Auction` / `Bid` /
  `AutoBidSetting` / `WalletTransaction` / `BonusGrant` / `Notification` /
  `Tag` / `ArtworkTag` / `AuctionFavorite`（`bookmarks`） /
  `ArtworkFavorite`（`artwork_bookmarks`）。
- 状態は VARCHAR + `app/constants.py` の定数で扱う（ENUM 不使用）。
- `wallet_transactions.idempotency_key`、`bonus_grants.scope_key`、
  `notifications.dedupe_key` は一意。
- 同一作品の同時開催は、`status='active'` のときだけ `artwork_id` を返す
  生成列 `auctions.active_artwork_key` の一意制約で DB 側から保証。
  再出品の履歴は `UNIQUE(artwork_id, attempt_no)` で保持。
- `bids` は同一競売に複数行を保存できる（`auction_id` は一意でない）。
- `users.point_balance` は UNSIGNED。残高更新と履歴は同一トランザクション。
- 日時は UTC の naive datetime で保存し、表示時に `Asia/Tokyo` へ変換
  （`app.timeutil`、Jinja フィルタ `jst`）。
- 描画の開始・期限・保存猶予は仕様の `draw_*` 列を
  `drawing_sessions`（1 作品 1 件）として分離して保持する。

## 実装済みの範囲（M5）

- `flask --app main close-auctions` で期限切れ競売を確定する。
  まず `active` かつ終了日時を過ぎた競売を `closing` に進め、その後
  1 件ずつ独立したトランザクションで `ended` にする。前回 `closing` の
  まま残った競売も再処理する。
- 落札確定: 最高の受理済み入札（同額は先着順）を採用し、
  `winner_id` / `winner_bid_id` / `final_price` を記録する。作品は `sold`、
  出品者へ落札額全額を `payout` 取引（`payout:{auction_id}`）で加算する。
  落札者への再課金は行わない。
- 入札なし: 落札不成立として `closed_reason='no_bid'` を記録し、
  作品は公開履歴のまま残す。出品者へ `auction_no_bid` を通知する。
- 冪等性: 既に `ended` の競売は何もせずスキップする。payout の一意キーと
  通知の `dedupe_key` により、再実行しても入金・通知は重複しない。
- 通知: 落札者 `auction_won`、出品者 `auction_sold`、入札なし
  `auction_no_bid`。すべて `dedupe_key` 付き。
- ダウンロード: 原寸 PNG・レイヤー ZIP は開催中・確定待ちの間は不可。
  確定後は作者と落札者のみ 200、第三者は 403。未落札で確定した作品は
  作者のみ取得できる。
- 画面: `closing` は「終了・結果確定待ち」、`ended` は落札者・落札価格を
  表示し、権限がある利用者にダウンロード入口を出す。
- 自動入札設定は競売終了時に `auction_ended` 理由で停止する。
- スモークチェックは 登録→描画→正式保存→出品→入札→落札確定→
  ダウンロード の全流程を検証する。

### M5 の既知の制限

- 落札確定は外部 cron / systemd timer の毎分実行に依存する。アプリ内
  スケジューラは持たない。
- 出品取消・再出品、返金・異議申立て、管理画面は Ver0.5 の対象外。
- 落札確定後に購入者が支払う実課金は扱わない（ポイント内決済のみ）。

## M6: 安定化・受入

- 全量回帰: pytest 140 件、ruff、スキーマ整合、スモークを実行する。
- 20 人同時入札のストレステストを MySQL 上で実行する。
  `tests/test_bid_concurrency.py::test_twenty_concurrent_bidders_keep_balance_and_ledger`
  が残高の非負性、台帳の連続性、最高価格の一意性を検証する。
- 受入結果は [docs/acceptance-m6.md](docs/acceptance-m6.md) に、
  第 5 章・第 8 章との対照、証拠、残存リスクをまとめている。
- チャージ画面 `/account/charge` は遷移先のみを提供し、Stripe 通信・
  決済・残高変更を行わない。残高不足時だけ商品詳細から導線を出す。
- `EVENT_END_AT` を過ぎると新規登録・描画開始・出品を停止する。
  ログイン・閲覧・ダウンロードは継続する。
- 描画の IndexedDB 復元、50 操作履歴、レイヤー操作、正式保存は
  Chrome 実機（CDP）でも確認済み。

## バックアップと復元

`mysqldump` と `instance/uploads` を同じ世代で取得する。DB だけ戻しても
画像パスが指すファイルが無いとダウンロードできないため、必ず両方を
セットで保管する。

```bash
# 取得（DB と画像）
mysqldump -h 127.0.0.1 -u hew -p \
  --single-transaction --routines --triggers \
  --default-character-set=utf8mb4 hew_ver05 \
  > hew_ver05_$(date -u +%Y%m%d%H%M%S).sql
tar -C /srv/hew2026/HEW2026_v1.0_Ver0.5_Reimpl \
  -czf uploads_$(date -u +%Y%m%d%H%M%S).tar.gz instance/uploads

# 復元先を用意（本番 DB へ直接戻さない）
mysql -u root -p -e "CREATE DATABASE hew_ver05_restore \
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mysql -u root -p hew_ver05_restore < hew_ver05_YYYYMMDDHHMMSS.sql
mkdir -p /tmp/hew_restore_uploads
tar -C /tmp/hew_restore_uploads -xzf uploads_YYYYMMDDHHMMSS.tar.gz
```

復元後は次を確認する。

1. `SHOW TABLES` が 14 件（アプリ 13 + `alembic_version`）。
2. `check_schema_parity.py` を復元先 `DATABASE_URL` で実行し一致する。
3. `users.point_balance` の合計、`wallet_transactions` の件数・
   `amount` 合計・`balance_after` 合計が取得元と一致する。
4. `auctions.status` / `winner_id` / `final_price` が一致する。
5. `artworks` の `preview_path` / `original_png_path` / `layer_zip_path`
   のファイルが展開先に存在し、PNG は署名、ZIP は `manifest.json` を
   読めることを確認する。
6. 復元先でログイン・商品詳細・ダウンロードを確認してから、
   一時 DB と一時ディレクトリを削除する。

2026-12-16 の演習では、14 テーブル・全行数・残高合計 7,700pt・
台帳集計・競売結果・画像 12 件（PNG 8 / ZIP 4、SHA-256 一致）を確認し、
復元先 DB のスキーマ整合も合格した。詳細は
[docs/acceptance-m6.md](docs/acceptance-m6.md) を参照する。

## 運用（落札確定の定期実行）

`flask --app main close-auctions` を 1 分ごとに実行する。アプリは UTC で
保存し、表示は JST だが、終了判定は DB の `auctions.end_time` と
サーバー時刻で行うため、サーバーの時計を NTP 等で同期しておく。

### cron の例

```cron
* * * * * cd /srv/hew2026/HEW2026_v1.0_Ver0.5_Reimpl && \
  .venv/bin/flask --app main close-auctions \
  >> /var/log/hew2026/close-auctions.log 2>&1
```

`.env` に `SECRET_KEY` と `DATABASE_URL` を設定しておく。cron の環境では
`PATH` が最小限になるため、Python と flask は絶対パスで指定する。

### systemd timer の例

`/etc/systemd/system/hew2026-close-auctions.service`

```ini
[Unit]
Description=HEW2026 close expired auctions
After=network-online.target mariadb.service

[Service]
Type=oneshot
User=www-data
WorkingDirectory=/srv/hew2026/HEW2026_v1.0_Ver0.5_Reimpl
EnvironmentFile=/srv/hew2026/HEW2026_v1.0_Ver0.5_Reimpl/.env
ExecStart=/srv/hew2026/HEW2026_v1.0_Ver0.5_Reimpl/.venv/bin/flask \
  --app main close-auctions
```

`/etc/systemd/system/hew2026-close-auctions.timer`

```ini
[Unit]
Description=Run HEW2026 auction close every minute

[Timer]
OnCalendar=*-*-* *:*:00
AccuracySec=10s
Persistent=true
Unit=hew2026-close-auctions.service

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hew2026-close-auctions.timer
systemctl list-timers hew2026-close-auctions.timer
journalctl -u hew2026-close-auctions.service -n 50
```

### イベント終了時のチェックリスト

1. `systemctl status hew2026-close-auctions.timer` または crontab で
   定期実行が有効なことを確認する。
2. 終了予定時刻の 1〜2 分後にログへ
   「対象 N 件 / 確定 N 件」が出ていることを確認する。
3. `auctions.status='ended'`、`winner_id`、`final_price`、
   `closed_reason` を確認する。
4. `wallet_transactions` の `payout:{auction_id}` が 1 件だけであること、
   出品者残高が落札額分だけ増えていることを確認する。
5. 落札者・出品者の通知が 1 件ずつで、再実行しても増えないことを確認する。
6. 作者と落札者が原寸 PNG / レイヤー ZIP を取得でき、第三者が 403 に
   なることを確認する。
7. もう一度 `flask --app main close-auctions` を実行し、
   「対象 0 件 / 確定 0 件」で副作用がないことを確認する。

## スコープ外（Ver0.5 でも対象外）

実課金・Stripe、NFT、ライブ配信とコメント、管理画面、出品取消・再出品の
画面操作、メール通知。これらは仕様決定事項で対象外とされています。

## CI

`.github/workflows/ci.yml` が新実装だけを対象に、MySQL 8 サービス上で
Ruff・マイグレーション・スキーマ整合・スモークチェック・pytest を実行します。
既存の `.github/ci.yml` と、他実装のディレクトリには影響しません。
