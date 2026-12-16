# DB設計書

## 2026/10/26の確定仕様と現行SQLの差分

本書のカラム表は現行[deploy.sql](../DB-deploy/deploy.sql)の記録であり、目標仕様とは区別する。
最新仕様は[仕様決定事項](仕様決定事項-2026-10-26.md)を優先する。今回はSQL・モデル・マイグレーションを変更していない。
目標スキーマ（移行後に目指す定義）は6章に記載する。

| 対象 | 現行の問題 | 今後必要な変更 |
| --- | --- | --- |
| ユーザー | `email`が必須 | メールを一切使わない構成へ移行。復旧コードのハッシュ・無効化を管理 |
| 複数入札 | `bids.auction_id`が一意 | 複数入札履歴・最高入札者自身の差額消費・返還を管理 |
| 再出品 | `auctions.artwork_id`が一意 | 過去履歴を保持し、同時開催だけ最大1件に制限 |
| 作品・制作 | 画像必須、描画時間ENUMの値が重複 | 画像なし下書き、制作開始・期限・保存猶予・正式保存完了を管理。10・30・60・300秒に対応 |
| 配布データ | PNGのみを想定 | 非公開の原寸PNG・全レイヤーZIP・構成情報、取得権限を管理 |
| 公開状態 | 取消と非公開の扱いが未整理 | 未落札・取消の公開履歴と、管理者の非公開・公開復帰を区別 |
| ポイント | 確定代金・重複防止が未具体化 | 出品者への全額加算、ボーナス、未返還額と重複防止履歴を管理 |
| 通知 | メール配信・課金結果を含む | アプリ内のみ。対象と契機は仕様決定事項8章に従う |
| 配信・コメント | 新仕様未反映 | 1作品1配信、描画期限連動、200文字・連投制限、監査・本文消去期限を管理 |

以降に残るメール・決済関連テーブルは現行スキーマの記録であり、使用する製品要件ではない。


## 1. 目的
HEWの現行SQL構造を記録する。メール・決済の旧定義を含むため、製品要件は冒頭の差分と仕様決定事項を参照する。

現行スキーマには新しい制作配信・コメント設計が未反映。これらは追加仕様として設計対象であり、NFT・タイムラプス・印刷とは区別する。

定義の基準は[`DB-deploy/deploy.sql`](../DB-deploy/deploy.sql)とする。コメントアウトされたカラムは現行のテーブル定義に含めない。

DB前提:

- データベース名は`hew`（SQLで作成・選択する）。
- 想定環境はMariaDB（XAMPP）、InnoDB、utf8mb4。ただし、SQLにストレージエンジン・文字コードの明示指定はなく、実際の設定は環境に依存する。
- 時刻をUTCで保存し、画面表示時に日本時間へ変換する運用を想定する。ただし、SQLにタイムゾーン指定はないため、接続・サーバー側で設定する。

## 2. 設計方針

- 1ユーザーは複数の作品・入札を持てる。オークションの出品者は、関連する作品の出品者として取得する。
- 1作品に対してオークションは0件または1件とする。`auctions.artwork_id`の一意制約により、同じ作品に複数のオークションを登録できない。
- 現行SQLでは`bids.auction_id`が一意であり、1オークションに保存できる入札は0件または1件となる。複数入札・高値更新を想定した運用との相違は5章に記載する。
- 作品とタグは多対多とし、タグで作品を検索できるようにする。
- オークションのお気に入りと作品のお気に入りは別テーブルで管理する。
- 描画を保存した作品は`draft`とし、作者が出品設定を完了した時だけオークションを作成して公開する。
- 入札の受理時にポイントを即時減算し、高値更新で前最高入札者へ即時返却する。
- オークション終了時に落札入札・落札者・確定額を記録する。
- ポイント残高の変更は履歴と同一トランザクションで処理する。
- 取引履歴を保護するため、ユーザー・作品・オークションは原則として物理削除しない。

命名規則: テーブル名は小文字・複数形のsnake_case、主キーは`id`、外部キーは`{対象}_id`、日時は`created_at`、`updated_at`とする。

## 3. エンティティと関係
親1件に対する子の件数と、子から見た参照の必須・任意を示す。任意参照の外部キーはNULLを許可する。

| 親テーブル | 子テーブル（外部キー） | 親1件に対する子の件数 | 子からの参照 |
| --- | --- | --- | --- |
| users | artworks(artist_id), bids(bidder_id), auto_bid_settings(user_id), bookmarks(user_id), artwork_bookmarks(user_id), wallet_transactions(user_id), payment_intents(user_id), notifications(user_id) | 0件以上 | 必須 |
| users | auctions(winner_id) | 0件以上 | 任意 |
| artworks | auctions(artwork_id) | 0〜1件 | 必須 |
| artworks | artwork_bookmarks(artwork_id), artwork_tags(artwork_id) | 0件以上 | 必須 |
| tags | artwork_tags(tag_id) | 0件以上 | 必須 |
| auctions | bids(auction_id) | 0〜1件 | 必須 |
| auctions | auto_bid_settings(auction_id), bookmarks(auction_id) | 0件以上 | 必須 |
| auctions | payment_intents(auction_id), wallet_transactions(related_auction_id), notifications(related_auction_id) | 0件以上 | 任意 |
| bids | auctions(winner_bid_id) | 0〜1件 | 任意 |
| bids | wallet_transactions(related_bid_id), notifications(related_bid_id) | 0件以上 | 任意 |
| payment_intents | bids(payment_intent_id) | 0件以上 | 任意 |
| notifications | notification_deliveries(notification_id) | 0件以上 | 必須 |

## 4. テーブル定義

### 4.1 users
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | ユーザーID |
| username | VARCHAR(20) | NOT NULL, UNIQUE | 一意のユーザー名 |
| disp_name | VARCHAR(50) | NOT NULL | 表示名。初期値はFlask側で設定する |
| email | VARCHAR(225) | NOT NULL, UNIQUE | ログインに使用するメールアドレス |
| password_hash | VARCHAR(255) | NOT NULL | パスワードハッシュ |
| role | ENUM('user','admin') | NOT NULL DEFAULT 'user' | 権限 |
| point_balance | INT UNSIGNED | NOT NULL DEFAULT 0 | 所持ポイント |
| is_active | BOOLEAN | NOT NULL DEFAULT TRUE | 有効フラグ |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 登録日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

`disp_name`にはDBのDEFAULT指定がない。SQLのコメントではFlask側で`user{user.id}`形式の初期値を設定する想定とされている。表示名は一意制約を持たず、`username`とは別に管理する。後から編集可能とし、入力値の検証はFlask側で行う。

### 4.2 artworks
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 作品ID |
| artist_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 出品者ID |
| title | VARCHAR(200) | NOT NULL | 作品タイトル |
| description | TEXT | NULL | 作品説明 |
| image_path | VARCHAR(500) | NOT NULL | PNG画像の相対保存先 |
| status | ENUM('draft','listed','sold','cancelled') | NOT NULL DEFAULT 'draft' | 状態 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `(artist_id)`, `(status)`

### 4.3 auctions
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | オークションID |
| artwork_id | BIGINT UNSIGNED | NOT NULL, UNIQUE, FK -> artworks(id) | 作品ID。再出品を防止する |
| start_price | INT UNSIGNED | NOT NULL | 開始価格 |
| current_price | INT UNSIGNED | NOT NULL | 現在価格 |
| reserve_price | INT UNSIGNED | NULL | 最低落札価格 |
| status | ENUM('active','ended','cancelled') | NOT NULL DEFAULT 'active' | 状態。初期実装では作成と同時に開始する |
| start_time | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 開始日時 |
| end_time | DATETIME | NOT NULL | 終了日時 |
| winner_id | BIGINT UNSIGNED | NULL, FK -> users(id) | 落札者ID |
| winner_bid_id | BIGINT UNSIGNED | NULL, UNIQUE, FK -> bids(id) | 落札を確定した入札ID |
| final_price | INT UNSIGNED | NULL | 確定落札額 |
| closed_reason | ENUM('time_expired','seller_finished','cancelled') | NULL | 終了理由 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `(status, end_time)`, `(winner_id)`

### 4.4 bids
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 入札ID |
| auction_id | BIGINT UNSIGNED | NOT NULL, UNIQUE, FK -> auctions(id) | オークションID。1オークションにつき最大1入札 |
| bidder_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 入札者ID |
| bid_amount | INT UNSIGNED | NOT NULL | 入札額 |
| is_auto_bid | BOOLEAN | NOT NULL DEFAULT FALSE | 自動入札による入札か |
| bid_status | ENUM('accepted','rejected') | NOT NULL | 入札状態 |
| payment_intent_id | BIGINT UNSIGNED | NULL, FK -> payment_intents(id) | 関連決済ID |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 入札日時 |

インデックス: `(auction_id, bid_amount, created_at)`, `(bidder_id, created_at)`

### 4.5 auto_bid_settings
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 自動入札設定ID |
| auction_id | BIGINT UNSIGNED | NOT NULL, FK -> auctions(id) | 対象オークションID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 設定ユーザーID |
| max_amount | INT UNSIGNED | NOT NULL | 自動入札の上限額 |
| is_active | BOOLEAN | NOT NULL DEFAULT TRUE | 有効フラグ |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 設定日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `UNIQUE(auction_id, user_id)`, `(auction_id, is_active)`

### 4.6 payment_intents
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 決済ID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 顧客ID |
| auction_id | BIGINT UNSIGNED | NULL, FK -> auctions(id) | 関連オークション |
| amount | INT UNSIGNED | NOT NULL | 決済金額 |
| status | ENUM('pending','succeeded','failed','cancelled') | NOT NULL DEFAULT 'pending' | 決済状態 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `(user_id)`, `(auction_id)`, `(status)`

`provider`、`provider_intent_id`、`currency`はSQLでコメントアウトされており、作成されない。

### 4.7 wallet_transactions
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 取引ID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | ユーザーID |
| transaction_type | ENUM('charge','bid','refund','purchase','bonus') | NOT NULL | 取引種別 |
| amount | INT | NOT NULL | 取引額。増加は正、減少は負 |
| balance_after | INT UNSIGNED | NOT NULL | 取引後残高 |
| related_auction_id | BIGINT UNSIGNED | NULL, FK -> auctions(id) | 関連オークション |
| related_bid_id | BIGINT UNSIGNED | NULL, FK -> bids(id) | 関連入札 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |

インデックス: `(user_id, created_at)`, `(related_auction_id)`, `(related_bid_id)`

### 4.8 notifications
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 通知ID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 対象ユーザー |
| notification_type | ENUM('bid_received','auction_ending','auction_won','auction_lost','payment_result') | NOT NULL | 通知種別 |
| title | VARCHAR(200) | NOT NULL | タイトル |
| message | TEXT | NOT NULL | 本文 |
| is_read | BOOLEAN | NOT NULL DEFAULT FALSE | 既読フラグ |
| related_auction_id | BIGINT UNSIGNED | NULL, FK -> auctions(id) | 関連オークション |
| related_bid_id | BIGINT UNSIGNED | NULL, FK -> bids(id) | 関連入札 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 生成日時 |

インデックス: `(user_id, is_read, created_at)`, `(related_auction_id)`

### 4.9 bookmarks
| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | ブックマークID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 登録ユーザーID |
| auction_id | BIGINT UNSIGNED | NOT NULL, FK -> auctions(id) | 対象オークションID |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 登録日時 |

インデックス: `UNIQUE(user_id, auction_id)`, `(auction_id)`

### 4.10 notification_deliveries
メール通知の配信結果を記録する。アプリ内通知は`notifications`で管理し、メール送信の再試行・失敗確認は本テーブルで行う。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 配信履歴ID |
| notification_id | BIGINT UNSIGNED | NOT NULL, FK -> notifications(id) | 対象通知ID |
| channel | ENUM('email') | NOT NULL DEFAULT 'email' | 配信チャネル |
| recipient | VARCHAR(255) | NOT NULL | 送信先メールアドレスのスナップショット |
| delivery_status | ENUM('pending','sent','failed') | NOT NULL DEFAULT 'pending' | 配信状態 |
| sent_at | DATETIME | NULL | 送信完了日時 |
| error_message | VARCHAR(500) | NULL | 失敗理由 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `(delivery_status, created_at)`, `(notification_id)`

### 4.11 artwork_bookmarks
作品をお気に入り登録するためのテーブル。`bookmarks`は従来どおりオークションのお気に入り専用とし、対象を混在させない。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 作品お気に入りID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 登録ユーザーID |
| artwork_id | BIGINT UNSIGNED | NOT NULL, FK -> artworks(id) | 対象作品ID |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 登録日時 |

インデックス: `UNIQUE(user_id, artwork_id)`, `(artwork_id)`

### 4.12 tags
作品の分類・検索に使用するタグのマスタテーブル。タグ名は一意とする。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | タグID |
| name | VARCHAR(50) | NOT NULL, UNIQUE | タグ名 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `UNIQUE(name)`（カラムのUNIQUE指定に加え、`idx_tag_name`でも明示定義されている）

### 4.13 artwork_tags
作品とタグを対応付ける中間テーブル。1作品に複数タグ、1タグに複数作品を関連付ける。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 作品タグID |
| artwork_id | BIGINT UNSIGNED | NOT NULL, FK -> artworks(id) | 対象作品ID |
| tag_id | BIGINT UNSIGNED | NOT NULL, FK -> tags(id) | タグID |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 登録日時 |

インデックス: `UNIQUE(artwork_id, tag_id)`, `(tag_id, artwork_id)`

## 5. 制約と運用ルール

### 5.1 現行SQLで定義される制約

- 4章のPK・NOT NULL・UNIQUE・外部キー・DEFAULTとインデックスを定義する。各`id`は`BIGINT UNSIGNED`の自動採番主キーである。
- `bids.auction_id`のUNIQUE制約は入札状態に関係なく適用されるため、同一オークションへの2件目の入札は保存できない。下記の高値更新・返金・自動入札など、複数の入札を履歴として保存する運用とは整合しない。
- `auctions.winner_bid_id`の外部キーは参照先作成後に追加される。`bids.payment_intent_id`は現行SQLではコメントアウトされており、有効な外部キーではない。
- 外部キーに`ON DELETE`・`ON UPDATE`の明示指定はなく、参照中の親行の削除・キー更新はデフォルト動作で制限される。CASCADEは定義されていない。
- 落札入札が同じオークションの入札であることや、落札者がその入札者と一致することを保証する複合制約はない。アプリケーション側で検証する必要がある。

### 5.2 目標とするアプリケーション側の運用方針
以下は運用上の要件であり、SQLだけでは処理・検証されない。複数入札を前提とする処理には、5.1に記載したUNIQUE制約との調整が必要となる。

- `auctions.start_price` は0以上、`current_price` は開始価格以上とする。
- `bids.bid_amount` は現在価格より大きい値とする。出品者本人の入札・自動入札設定は不可とする。
- オークションの出品者判定は`auctions.artwork_id`で作品を取得し、`artworks.artist_id`（現行SQL名）を使用する。`auctions`に出品者IDを重複保存しない。
- `artwork_bookmarks`は同一ユーザーが同一作品を重複して登録できない。作品をお気に入り一覧で取得する際は`artwork_bookmarks.created_at`の降順とする。
- タグ検索は`artwork_tags.tag_id`を起点に作品を取得する。1作品への同一タグの重複付与は不可とする。
- `artworks`は`draft → listed → sold`、または`draft / listed → cancelled`と遷移する。`draft`は作者だけが閲覧・編集でき、`listed`以降を公開する。
- 初期実装のオークションは作成と同時に`active`となり、終了日時の定期処理で`ended`へ遷移する。終了・取消済みには入札不可とする。予約開始の`scheduled`状態は後続拡張とする。
- 落札時は`winner_id`、`winner_bid_id`、`final_price`を同一トランザクションで確定する。最低落札価格は使わず、受理済み入札があれば最高入札者が落札する。出品者へ全額を一度だけ加算する。
- 入札処理では対象`auctions`行と入札者`users`行を`SELECT ... FOR UPDATE`でロックし、最新価格・状態・残高を検証してから、入札・残高・履歴を同一トランザクションで更新する。
- 受理した入札では、最高入札者自身の増額は差額、それ以外は入札額を減算して`bid`取引を記録する。別ユーザーによる高値更新時は前最高入札者の未返還額を返却して`refund`取引を記録する。残高更新・入札・取引履歴は同一トランザクションで処理し、残高は負にしない。
- 自動入札は`max_amount`の範囲内で処理し、同額上限なら設定日時が早いものを優先する。
- 決済・課金は対象外。コメントアウトされた`bids.payment_intent_id`を有効な現行カラムとして扱わない。
- ユーザー・作品・オークションは削除の代わりに`is_active`または`status`で無効化する。
- タグを複数指定した検索はAND条件とし、選択したすべてのタグを持つ作品だけを返す。
- 通知はアプリ内だけに保存し、メール配信は行わない。既存の`notification_deliveries`は廃止対象として移行を設計する。

## 6. 目標スキーマ（2026-10-26仕様準拠）

本章は[仕様決定事項](仕様決定事項-2026-10-26.md)で確定した製品要件を満たすための**目標スキーマ**を定義する。4章までの表は現行[deploy.sql](../DB-deploy/deploy.sql)の記録であり、本章とは区別する。SQL・モデル・マイグレーションは未変更で、反映はFlask-Migrateで行う。実装・移行が完了するまで、本章は設計上の目標であり稼働中の構造ではない。

目標スキーマのER図は[ER図の目標スキーマ](ER図.md)を参照する。採番・命名規則は4章までと同じ（小文字・複数形のsnake_case、`id`主キー、`{対象}_id`外部キー、`created_at`・`updated_at`）とする。

### 6.1 現行からの変更点

| 対象 | 現行（4章） | 目標（本章） | 理由 |
| --- | --- | --- | --- |
| ユーザー | `email`が必須・一意 | `email`を削除し、復旧コードのハッシュと発行・使用日時を追加 | ユーザー名認証・メール不使用 |
| 競売 | `auctions.artwork_id`が一意 | `attempt_no`付きの複数履歴。開催中1件は生成列`active_artwork_key`の一意制約で保証 | 再出品と同時開催1件 |
| 入札 | `bids.auction_id`が一意 | 一意制約を削除し、複数入札を履歴保存。`charged_amount`を追加 | 複数入札・差額消費 |
| 作品 | 画像必須、状態は`draft`から | `making`状態と画像未登録下書き、制作セッション列、原寸PNG・レイヤーZIPの保存先 | 制作配信・正式保存 |
| 公開状態 | 取消と非公開が未整理 | `visibility`と`hidden_*`を追加 | 管理者の非公開・公開復帰 |
| ポイント | 種別は`purchase`まで | `payout`を追加し、`idempotency_key`で重複防止 | 返還・加算・付与の重複防止 |
| 通知 | `notification_deliveries`でメール配信 | 同テーブルを廃止し、`dedupe_key`を追加 | アプリ内のみ・重複生成防止 |
| 配信 | なし | `streams`を追加 | 1作品1配信 |
| コメント | なし | `comments`・`comment_audits`を追加 | 投稿制限・監査・本文消去期限 |
| ボーナス | 種別`bonus`のみ | `bonus_grants`を追加 | 1回限り・1日1回の重複防止 |
| 管理者操作 | なし | `admin_audit_logs`を追加 | 取消・非公開の理由記録 |
| 決済 | `payment_intents` | 廃止（テーブル削除） | 実課金は対象外 |

### 6.2 users（目標）

`email`を削除する。復旧コードはハッシュのみを保持し、使用・再発行で上書きして旧コードを無効化する。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | ユーザーID |
| username | VARCHAR(20) | NOT NULL, UNIQUE | 一意のユーザー名。ログインに使用する |
| disp_name | VARCHAR(50) | NOT NULL | 表示名。`username`とは別に管理する |
| password_hash | VARCHAR(255) | NOT NULL | パスワードハッシュ |
| recovery_code_hash | VARCHAR(255) | NULL | 復旧コードのハッシュ。未発行ならNULL |
| recovery_code_issued_at | DATETIME | NULL | 発行・再発行日時 |
| recovery_code_used_at | DATETIME | NULL | 使用日時。使用・再発行時に旧ハッシュを無効化する |
| role | ENUM('user','admin') | NOT NULL DEFAULT 'user' | 権限 |
| point_balance | INT UNSIGNED | NOT NULL DEFAULT 0 | 所持ポイント。負にしない |
| is_active | BOOLEAN | NOT NULL DEFAULT TRUE | 有効フラグ |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 登録日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

- 復旧コードは平文を保存せず、登録時に一度だけ表示する。パスワードとコードの両方を失った場合は復旧できない。
- `recovery_code_used_at`は無効化の記録であり、再設定の可否判定はハッシュの有無と日時で行う。

### 6.3 artworks（目標）

制作中の状態と、正式保存した成果物（原寸PNG・レイヤーZIP）を保持する。現行`image_path`は公開用の縮小画像である`preview_path`へ改名し、原寸と分離する。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 作品ID |
| artist_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 作者ID。文書上は「作者」と呼称を統一し、列名は現行どおり維持する |
| title | VARCHAR(200) | NOT NULL | 作品タイトル。画像未登録の下書きでも設定する |
| description | TEXT | NULL | 作品説明 |
| status | ENUM('making','draft','listed','sold','cancelled') | NOT NULL DEFAULT 'making' | 制作中・下書き・出品中・落札済み・取消済み |
| visibility | ENUM('public','hidden') | NOT NULL DEFAULT 'public' | 管理者による非公開化 |
| draw_seconds | SMALLINT UNSIGNED | NULL | 選択した描画制限時間。10・30・60・300のみ |
| draw_started_at | DATETIME | NULL | 描画開始日時。サーバーで記録する |
| draw_deadline | DATETIME | NULL | 描画期限。開始後に変更しない |
| draw_finished_at | DATETIME | NULL | 期限到達または完成操作で固定した日時 |
| save_grace_until | DATETIME | NULL | 固定後60秒の保存猶予の期限 |
| official_saved_at | DATETIME | NULL | 正式保存完了日時。PNGとZIPの両方の保存成功で確定する |
| preview_path | VARCHAR(500) | NULL | 公開用画像の相対保存先 |
| original_png_path | VARCHAR(500) | NULL | 原寸PNGの保存先。作者・落札者・管理者のみ取得できる |
| layer_zip_path | VARCHAR(500) | NULL | レイヤー付きZIPの保存先。閲覧は原寸PNGと同じ権限とする |
| layer_count | TINYINT UNSIGNED | NULL | 完成時のレイヤー数。1〜10 |
| png_bytes | INT UNSIGNED | NULL | 合成PNGのサイズ。上限5MiB |
| zip_bytes | INT UNSIGNED | NULL | ZIPの圧縮後サイズ。合計は展開後50MiBを仮上限とする |
| hidden_reason | VARCHAR(500) | NULL | 非公開の理由。管理者が記録する |
| hidden_by | BIGINT UNSIGNED | NULL, FK -> users(id) | 非公開にした管理者 |
| hidden_at | DATETIME | NULL | 非公開にした日時 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `(artist_id, status)`, `(status, visibility)`, `(official_saved_at)`

- 出品には`official_saved_at`の確定を必須とする。正式保存後は画像・レイヤーの差し替えを認めない。
- レイヤー1枚ごとのデータはDBに持たない。レイヤーPNGと構成情報（名前・順序・表示状態・不透明度）はZIP内に保持し、元に戻す・やり直す履歴（直近50操作）と一時保存はIndexedDB側の管理とする。
- `visibility='hidden'`でも取引結果は変更しない。落札後は作者・落札者・管理者だけが閲覧できる。
- 未落札終了・取消済みは`draft`へ戻さず、`status`と`visibility`で公開履歴として扱う。

### 6.4 auctions（目標）

1作品に複数の競売履歴を持てるようにし、同時開催は最大1件に制限する。最低落札価格は判定に使わない。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | オークションID |
| artwork_id | BIGINT UNSIGNED | NOT NULL, FK -> artworks(id) | 作品ID。一意制約は付けない |
| attempt_no | INT UNSIGNED | NOT NULL DEFAULT 1 | 同一作品の出品順。再出品で加算する |
| duration_minutes | SMALLINT UNSIGNED | NOT NULL | 開催時間。5・10・15・20のみ。初期値10 |
| start_price | INT UNSIGNED | NOT NULL | 開始価格。0以上の整数pt |
| current_price | INT UNSIGNED | NOT NULL | 現在価格。開始時は開始価格 |
| status | ENUM('active','closing','ended','cancelled') | NOT NULL DEFAULT 'active' | 開催中・結果確定待ち・終了・取消 |
| start_time | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 開始日時。出品確定で即時開始する |
| end_time | DATETIME | NOT NULL | 終了日時。`start_time`と`duration_minutes`から決める |
| winner_id | BIGINT UNSIGNED | NULL, FK -> users(id) | 落札者ID。入札なしはNULL |
| winner_bid_id | BIGINT UNSIGNED | NULL, UNIQUE, FK -> bids(id) | 落札を確定した入札ID |
| final_price | INT UNSIGNED | NULL | 確定落札額 |
| closed_reason | ENUM('time_expired','seller_finished','no_bid','cancelled_by_seller','cancelled_by_admin') | NULL | 終了理由 |
| cancelled_by | ENUM('seller','admin') | NULL | 取消の実行者区分 |
| cancel_reason | VARCHAR(500) | NULL | 取消理由。管理者は必須 |
| cancelled_at | DATETIME | NULL | 取消日時 |
| active_artwork_key | BIGINT UNSIGNED | GENERATED, UNIQUE | `status='active'`のときだけ`artwork_id`を返す生成列。同時開催1件をDBで保証する |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `UNIQUE(active_artwork_key)`, `UNIQUE(artwork_id, attempt_no)`, `(status, end_time)`, `(winner_id)`

- `active_artwork_key`は`AS (IF(status = 'active', artwork_id, NULL)) PERSISTENT`と定義し、一意制約を付ける。NULLは複数登録できるため、終了・取消済みの履歴は何件でも保持できる。
- `reserve_price`（最低落札価格）は移行時に削除する。将来拡張で残す場合もVer0.5の画面・落札判定では使わない。
- 開催時間は出品時にイベント終了まで確保できることを検証する。確保できない出品・再出品は拒否する。
- 終了日時直前の入札でも自動延長しない。ロック取得後のサーバー時刻が`end_time`以上なら拒否する。
- 出品者は`auctions.artwork_id → artworks.artist_id`から取得し、`auctions`に重複保存しない。

### 6.5 bids（目標）

同一オークションへの複数入札を履歴として保存する。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 入札ID |
| auction_id | BIGINT UNSIGNED | NOT NULL, FK -> auctions(id) | オークションID。一意制約は付けない |
| bidder_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 入札者ID |
| bid_amount | INT UNSIGNED | NOT NULL | 入札額。現在価格＋1pt以上 |
| charged_amount | INT UNSIGNED | NOT NULL | 実際に減算した額。最高入札者の増額は差額 |
| is_auto_bid | BOOLEAN | NOT NULL DEFAULT FALSE | 自動入札による入札か |
| bid_status | ENUM('accepted','rejected') | NOT NULL | 入札状態。拒否理由の保存は監査ログで扱わない |
| refunded_at | DATETIME | NULL | 返還済みの日時。高値更新・取消で記録する |
| refund_amount | INT UNSIGNED | NULL | 返還した額 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 入札日時 |

インデックス: `(auction_id, bid_amount DESC, created_at)`, `(auction_id, created_at)`, `(bidder_id, created_at)`

- 最高入札は`bid_amount`の降順、同額なら`created_at`→`id`の昇順で一意に決める。`bid_status='accepted'`のみを対象とする。
- 受理時に`charged_amount`だけ残高を減算し、`wallet_transactions`に`bid`を記録する。最高入札者本人の増額は差額だけを減算する。
- 別ユーザーが高値更新した時点で、前最高入札者の未返還分を返還し、`refunded_at`・`refund_amount`と`refund`取引を記録する。二重返還しない。
- `payment_intent_id`は削除する。現行SQLではコメントアウトされており、決済は対象外とする。

### 6.6 auto_bid_settings（目標）

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 自動入札設定ID |
| auction_id | BIGINT UNSIGNED | NOT NULL, FK -> auctions(id) | 対象オークションID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 設定ユーザーID |
| max_amount | INT UNSIGNED | NOT NULL | 上限額。残高を超えてよい |
| is_active | BOOLEAN | NOT NULL DEFAULT TRUE | 有効フラグ |
| stop_reason | ENUM('manual','insufficient_balance','auction_ended','auction_cancelled') | NULL | 停止理由 |
| stopped_at | DATETIME | NULL | 停止日時 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 設定日時。同額上限の優先順位に使用する |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `UNIQUE(auction_id, user_id)`, `(auction_id, is_active)`

- 上限額は確保しない。設定時点で次の入札に必要な残高（最高入札者なら差額）だけを必須とする。
- 上限を現在の受理済み入札額より低く変更することは拒否する。受理済み入札は維持する。
- 残高不足で停止した場合は`stop_reason='insufficient_balance'`を記録し、本人へ通知する。

### 6.7 wallet_transactions（目標）

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 取引ID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | ユーザーID |
| transaction_type | ENUM('charge','bid','refund','payout','bonus') | NOT NULL | 取引種別。`payout`は出品者への落札額加算 |
| amount | INT | NOT NULL | 取引額。増加は正、減少は負 |
| balance_after | INT UNSIGNED | NOT NULL | 取引後残高 |
| related_auction_id | BIGINT UNSIGNED | NULL, FK -> auctions(id) | 関連オークション |
| related_bid_id | BIGINT UNSIGNED | NULL, FK -> bids(id) | 関連入札 |
| related_artwork_id | BIGINT UNSIGNED | NULL, FK -> artworks(id) | 関連作品。描画ボーナスで使用する |
| idempotency_key | VARCHAR(120) | NOT NULL, UNIQUE | 重複実行を防ぐキー |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |

インデックス: `UNIQUE(idempotency_key)`, `(user_id, created_at)`, `(related_auction_id)`, `(related_bid_id)`

`idempotency_key`の例:

| 契機 | キーの形式 |
| --- | --- |
| 入札の消費 | `bid:{auction_id}:{bid_id}` |
| 高値更新の返還 | `refund:{auction_id}:{bid_id}` |
| 落札額の出品者加算 | `payout:{auction_id}` |
| ボーナス付与 | `bonus:{bonus_grant_id}` |
| 管理者取消の返還 | `refund:cancel:{auction_id}:{bid_id}` |

- 残高更新と取引履歴は同一トランザクションで処理する。`idempotency_key`の一意制約により、確定処理や取消の再実行でも加算・返還を重複させない。
- `purchase`は使用しない。落札時の出品者加算は`payout`とする。

### 6.8 notifications（目標）

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 通知ID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 対象ユーザー |
| notification_type | ENUM('bid_received','outbid','auction_won','auction_lost','auction_no_bid','auction_cancelled','auto_bid_stopped','bonus_granted') | NOT NULL | 通知種別 |
| title | VARCHAR(200) | NOT NULL | タイトル |
| message | TEXT | NOT NULL | 本文 |
| link_path | VARCHAR(500) | NULL | 対象の商品詳細などのリンク先 |
| is_read | BOOLEAN | NOT NULL DEFAULT FALSE | 既読フラグ |
| related_auction_id | BIGINT UNSIGNED | NULL, FK -> auctions(id) | 関連オークション |
| related_bid_id | BIGINT UNSIGNED | NULL, FK -> bids(id) | 関連入札 |
| dedupe_key | VARCHAR(160) | NOT NULL, UNIQUE | 重複生成を防ぐキー |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 生成日時 |

インデックス: `UNIQUE(dedupe_key)`, `(user_id, is_read, created_at)`, `(related_auction_id)`

- 契機と対象者の対応は仕様決定事項8章に従う。確定前に成功通知を生成しない。
- `dedupe_key`の例は`won:{auction_id}`、`outbid:{auction_id}:{bid_id}`、`autobid_stop:{setting_id}`とする。
- `notification_deliveries`は廃止する。メール配信を行わないため、配信先・配信状態・送信日時は保持しない。

### 6.9 streams（新規）

1作品につき1配信とし、配信状態を管理する。配信方式・共有範囲・接続／切断検知の方法と秒数は未決であり、本表には追加しない。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 配信ID |
| artwork_id | BIGINT UNSIGNED | NOT NULL, UNIQUE, FK -> artworks(id) | 対象作品。1作品1配信をDBで保証する |
| status | ENUM('before','live','interrupted','ended') | NOT NULL DEFAULT 'before' | 配信前・配信中・一時中断・終了 |
| started_at | DATETIME | NULL | 配信開始日時 |
| interrupted_at | DATETIME | NULL | 切断を検知した日時。10分以内の復帰判定に使用する |
| resumed_at | DATETIME | NULL | 復帰日時 |
| ended_at | DATETIME | NULL | 終了日時 |
| end_reason | ENUM('manual','draw_deadline','draw_finished','event_end','interrupt_timeout') | NULL | 終了理由 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| updated_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP | 更新日時 |

インデックス: `UNIQUE(artwork_id)`, `(status)`

- 配信できるのは作品の作者だけとする。作者は`artworks.artist_id`から取得し、`streams`に重複保存しない。
- 配信前でもタイトルを持つ画像未登録の下書き作品を作成できる。完成時のPNG保存は同じ作品を更新する。
- 描画期限・完成操作・作者の明示終了・イベント終了・中断10分超で終了する。終了した配信は再開せず、同じ作品に2件目の配信を作らない。
- 「10分」「配信中のみ投稿可」などの秒数・判定はアプリ側の設定値として扱う。

### 6.10 comments（新規）

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | コメントID |
| stream_id | BIGINT UNSIGNED | NOT NULL, FK -> streams(id) | 対象配信 |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 投稿者 |
| body | VARCHAR(200) | NULL | 本文。200文字以内。消去後はNULL |
| status | ENUM('visible','deleted_by_author','hidden_by_streamer','hidden_by_admin') | NOT NULL DEFAULT 'visible' | 公開・本人削除・配信者非表示・管理者非表示 |
| moderated_by | BIGINT UNSIGNED | NULL, FK -> users(id) | 削除・非表示を実行したユーザー |
| moderated_reason | VARCHAR(500) | NULL | 非表示の理由 |
| moderated_at | DATETIME | NULL | 削除・非表示の日時。消去期限の起算日 |
| body_purge_due_at | DATETIME | NULL | 本文の消去期限。操作日から暦月1か月後 |
| body_purged_at | DATETIME | NULL | 本文を消去した日時 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 投稿日時 |

インデックス: `(stream_id, created_at)`, `(status)`, `(body_purge_due_at)`

- 投稿はログイン済みかつ配信中のみ。空白のみの本文は不可。同じユーザーは3秒に1件までとし、直前の投稿日時との比較でアプリ側が判定する。
- `status='visible'`以外は即座に一般閲覧の対象外とする。通常コメント（`visible`）に1か月の保存期限は適用しない。
- 消去期限は操作日から暦月で計算し、翌月に同日がなければ月末の同時刻とする。削除・非表示を繰り返しても期限を延長しない。
- 期限到達後は消去処理待ちでも本文を返さない。`body`をNULLにし、`body_purged_at`を記録する。
- 編集機能は提供しない。競売価格・入札履歴・通知は3秒以内、コメントは1秒程度の更新を目標とする。

### 6.11 comment_audits（新規）

本文を含まない監査記録。本文の消去後も操作者・日時・理由を保持する。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 監査記録ID |
| comment_id | BIGINT UNSIGNED | NOT NULL, FK -> comments(id) | 対象コメント |
| actor_user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 操作者。本人・配信者・管理者 |
| action | ENUM('delete','hide') | NOT NULL | 削除・非表示 |
| reason | VARCHAR(500) | NULL | 理由。管理者は必須 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 操作日時 |

インデックス: `(comment_id, created_at)`, `(actor_user_id, created_at)`

### 6.12 bonus_grants（新規）

ボーナスの付与履歴。1回限り・1日1回の条件を`scope_key`の一意制約で保証する。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 付与ID |
| user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 付与対象 |
| bonus_type | ENUM('signup','first_listing','daily_draw') | NOT NULL | 登録・初出品・描画の正式保存 |
| amount | INT UNSIGNED | NOT NULL | 付与量。仮データとして保存する |
| scope_key | VARCHAR(80) | NOT NULL, UNIQUE | 重複防止キー |
| granted_on | DATE | NOT NULL | 付与日。日本時間の暦日 |
| artwork_id | BIGINT UNSIGNED | NULL, FK -> artworks(id) | 契機となった作品 |
| wallet_transaction_id | BIGINT UNSIGNED | NULL, UNIQUE, FK -> wallet_transactions(id) | 付与した取引 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 作成日時 |

インデックス: `UNIQUE(scope_key)`, `(user_id, granted_on)`

`scope_key`の例:

| 契機 | キーの形式 | 制約 |
| --- | --- | --- |
| 登録成功 | `signup:{user_id}` | 1アカウント1回 |
| 初出品成功 | `first_listing:{user_id}` | 1アカウント1回 |
| 描画の正式保存成功 | `daily_draw:{user_id}:{YYYY-MM-DD}` | 日本時間の暦日で1日1回 |

- 付与量・条件・回数は仮データであり、将来再検討する。受け取り操作は不要とし、画面では条件と獲得履歴を表示する。
- 同じ作品で描画保存と初出品の両条件を満たせば両方を付与する。再送時は`scope_key`の一意制約で重複付与しない。

### 6.13 admin_audit_logs（新規）

管理者による取消・非公開・公開復帰の記録。理由を必須とする。

| カラム名 | 型 | 制約 | 説明 |
| --- | --- | --- | --- |
| id | BIGINT UNSIGNED | PK, AUTO_INCREMENT | 記録ID |
| actor_user_id | BIGINT UNSIGNED | NOT NULL, FK -> users(id) | 操作した管理者 |
| action | ENUM('auction_cancel','artwork_hide','artwork_unhide') | NOT NULL | 操作種別 |
| target_type | ENUM('auction','artwork') | NOT NULL | 対象の種別 |
| target_id | BIGINT UNSIGNED | NOT NULL | 対象ID |
| reason | VARCHAR(500) | NOT NULL | 理由 |
| created_at | DATETIME | NOT NULL DEFAULT CURRENT_TIMESTAMP | 操作日時 |

インデックス: `(target_type, target_id)`, `(actor_user_id, created_at)`

- 出品者本人の取消は`auctions.cancelled_by='seller'`と`cancelled_at`で記録し、理由は任意とする。
- 管理者取消では未返還ポイントを全額返還し、自動入札を停止する。落札後の非公開化は取引結果を変更せず、閲覧範囲だけを制限する。

### 6.14 廃止するテーブル

| テーブル | 廃止理由 | 移行 |
| --- | --- | --- |
| payment_intents | 実課金・Stripe連携を行わない。`bids.payment_intent_id`も削除する | 参照コードを削除した後にDROP |
| notification_deliveries | メール通知を提供しない | 参照コードを削除した後にDROP |

### 6.15 状態遷移

| 対象 | 遷移 | 補足 |
| --- | --- | --- |
| artworks.status | `making` → `draft` → `listed` → `sold` | 制作中・画像未保存の段階を含む。正式保存で`draft` |
| artworks.status | `making` / `draft` / `listed` → `cancelled` | 取消済みは公開履歴として残し、`draft`へ戻さない |
| artworks.visibility | `public` ⇄ `hidden` | 管理者のみ。開催中に非公開化した場合は取消・返還を伴う |
| auctions.status | `active` → `closing` → `ended` | `closing`は終了日時到達後の「結果確定待ち」 |
| auctions.status | `active` / `closing` → `cancelled` | 出品者（入札前）または管理者（終了前・理由必須） |
| streams.status | `before` → `live` ⇄ `interrupted` → `ended` | 復帰は切断から10分以内かつ描画期限前・未終了のみ |
| comments.status | `visible` → `deleted_by_author` / `hidden_by_streamer` / `hidden_by_admin` | 編集不可。取消で`visible`へ戻さない |

### 6.16 移行手順（Flask-Migrate）

1. **追加のみ**: NULL許可の列（`recovery_code_*`、`draw_*`、`save_grace_until`、`official_saved_at`、`original_png_path`、`layer_zip_path`、`visibility`、`attempt_no`、`duration_minutes`、`charged_amount`、`idempotency_key`、`dedupe_key`、`scope_key`）と新規テーブルを追加する。
2. **既存データの埋め戻し**: `image_path`→`preview_path`、既存競売の`attempt_no=1`・`duration_minutes`の算出、`idempotency_key`・`dedupe_key`の一意化、`charge`取引の`charge:{id}`付与。
3. **制約の張り替え**: `bids.auction_id`・`auctions.artwork_id`の一意制約を削除し、`active_artwork_key`の生成列と一意制約、`UNIQUE(artwork_id, attempt_no)`を追加する。NOT NULL化できる列を確定する。
4. **廃止**: `users.email`、`auctions.reserve_price`、`bids.payment_intent_id`を削除し、`payment_intents`・`notification_deliveries`をDROPする。
5. **確認**: 1作品あたり同時開催1件、1オークション複数入札、再出品の同時開催拒否、取消再送で二重返還なし、期限付きコメント本文の消去を確認する。

各手順でロールバック可能な単位に分ける。本番相当のデータがない段階では、空DBへの一括作成でもよい。

### 6.17 未決・対象外

| 区分 | 内容 |
| --- | --- |
| 未決（Q42） | 配信の共有範囲、接続方式、接続・切断検知の方法と秒数。技術選定時に再検討する |
| 仮データ | ボーナスの付与量・条件・回数 |
| 仮上限 | レイヤーPNG各5MiB・展開後合計50MiB。`streams`・`comments`の列には影響しない |
| 対象外 | 録画の保存・再生、スーパーチャット、管理画面の実装、予約開始、タイムラプス・印刷・NFT |

本節の内容は設計であり、SQL・モデル・マイグレーションの適用完了を示さない。
