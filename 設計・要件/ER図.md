# ER図（Mermaid）

2026/10/26更新：以下は**現行SQLの図**であり、最新製品要件を満たす移行後の図ではない。
メール必須・メール配信・入札最大1件・作品最大1競売などは現行の制約であり、採用仕様ではない。
[仕様決定事項](仕様決定事項-2026-10-26.md)と[DB設計書の差分](db設計.md)に従い、今後移行する。
目標はユーザー名認証・メール不使用、1競売に複数入札、1作品に複数の競売履歴（同時開催最大1件）、1作品1配信。
制作セッション・レイヤーZIP・復旧コード・非公開状態・返還／加算履歴・コメント監査も追加設計が必要。今回SQLは変更しない。
目標スキーマ（移行後に目指す図）は本ページ末尾の「目標スキーマ」節に記載する。


[`DB-deploy/deploy.sql`](../DB-deploy/deploy.sql)の有効なテーブル定義・外部キー・一意制約をもとにしたHEW Ver0.5のER図です。詳細な型・デフォルト値・運用方針は[`db設計.md`](db設計.md)を参照してください。1作品に対するオークションは0〜1件、1オークションに対する入札も現行SQLの一意制約により0〜1件です。

エンティティ名は図中で大文字に統一しています。実テーブル名は小文字・複数形のsnake_caseで、図中の`TAGS`は`tags`に対応します。`||`は必須の1件、`o|`は0〜1件、`o{`は0件以上を表します。属性の`UK`は単一カラムの一意制約を示し、複合一意制約は補足に記載します。数値型の`UNSIGNED`、NULL許可、ENUMの値、デフォルト値はDB設計書に記載します。

```mermaid
erDiagram
    direction TB
    USERS ||--o{ ARTWORKS : "出品する"
    USERS ||--o{ BIDS : "入札する"
    USERS ||--o{ AUTO_BID_SETTINGS : "自動入札を設定する"
    USERS ||--o{ BOOKMARKS : "登録する"
    USERS ||--o{ ARTWORK_BOOKMARKS : "作品をお気に入り登録する"
    USERS ||--o{ PAYMENT_INTENTS : "決済する"
    USERS ||--o{ WALLET_TRANSACTIONS : "ポイントを消費・返却する"
    USERS ||--o{ NOTIFICATIONS : "受信する"
    USERS o|--o{ AUCTIONS : "落札者になる"

    ARTWORKS ||--o| AUCTIONS : "1作品につき最大1オークション"
    ARTWORKS ||--o{ ARTWORK_BOOKMARKS : "お気に入り登録される"
    ARTWORKS ||--o{ ARTWORK_TAGS : "タグ付けされる"
    TAGS ||--o{ ARTWORK_TAGS : "作品に付与される"
    AUCTIONS ||--o| BIDS : "最大1件の入札を持つ"
    AUCTIONS ||--o{ AUTO_BID_SETTINGS : "自動入札設定を持つ"
    AUCTIONS ||--o{ BOOKMARKS : "ブックマークされる"
    AUCTIONS o|--o{ PAYMENT_INTENTS : "決済に関連する"
    AUCTIONS o|--o{ WALLET_TRANSACTIONS : "ポイント取引に関連する"
    AUCTIONS o|--o{ NOTIFICATIONS : "通知に関連する"
    BIDS o|--o| AUCTIONS : "落札入札として確定される"
    BIDS o|--o{ WALLET_TRANSACTIONS : "ポイント取引に関連する"
    BIDS o|--o{ NOTIFICATIONS : "通知に関連する"
    PAYMENT_INTENTS o|--o{ BIDS : "入札に関連する"
    NOTIFICATIONS ||--o{ NOTIFICATION_DELIVERIES : "メール配信する"

    USERS {
        bigint id PK
        varchar(20) username UK
        varchar(50) disp_name
        varchar(225) email UK
        varchar password_hash
        enum role
        int point_balance
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    ARTWORKS {
        bigint id PK
        bigint artist_id FK
        varchar title
        text description
        varchar image_path
        enum status
        datetime created_at
        datetime updated_at
    }

    AUCTIONS {
        bigint id PK
        bigint artwork_id FK,UK
        int start_price
        int current_price
        int reserve_price
        enum status
        datetime start_time
        datetime end_time
        bigint winner_id FK
        bigint winner_bid_id FK,UK
        int final_price
        enum closed_reason
        datetime created_at
        datetime updated_at
    }

    BIDS {
        bigint id PK
        bigint auction_id FK,UK
        bigint bidder_id FK
        int bid_amount
        boolean is_auto_bid
        enum bid_status
        bigint payment_intent_id FK
        datetime created_at
    }

    AUTO_BID_SETTINGS {
        bigint id PK
        bigint auction_id FK
        bigint user_id FK
        int max_amount
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    PAYMENT_INTENTS {
        bigint id PK
        bigint user_id FK
        bigint auction_id FK
        int amount
        enum status
        datetime created_at
        datetime updated_at
    }

    WALLET_TRANSACTIONS {
        bigint id PK
        bigint user_id FK
        enum transaction_type
        int amount
        int balance_after
        bigint related_auction_id FK
        bigint related_bid_id FK
        datetime created_at
    }

    NOTIFICATIONS {
        bigint id PK
        bigint user_id FK
        enum notification_type
        varchar title
        text message
        boolean is_read
        bigint related_auction_id FK
        bigint related_bid_id FK
        datetime created_at
    }

    BOOKMARKS {
        bigint id PK
        bigint user_id FK
        bigint auction_id FK
        datetime created_at
    }

    ARTWORK_BOOKMARKS {
        bigint id PK
        bigint user_id FK
        bigint artwork_id FK
        datetime created_at
    }

    TAGS {
        bigint id PK
        varchar name UK
        datetime created_at
        datetime updated_at
    }

    ARTWORK_TAGS {
        bigint id PK
        bigint artwork_id FK
        bigint tag_id FK
        datetime created_at
    }

    NOTIFICATION_DELIVERIES {
        bigint id PK
        bigint notification_id FK
        enum channel
        varchar recipient
        enum delivery_status
        datetime sent_at
        varchar error_message
        datetime created_at
        datetime updated_at
    }

    classDef core fill:#1f4b7a,color:#ffffff,stroke:#163754,stroke-width:2px
    classDef transaction fill:#e8f1fb,color:#102a43,stroke:#6c9bc9
    classDef discovery fill:#eaf7ed,color:#163b22,stroke:#71ad7e
    classDef support fill:#fff2cc,color:#5c4700,stroke:#d6b656

    class USERS,ARTWORKS,AUCTIONS core
    class BIDS,AUTO_BID_SETTINGS,WALLET_TRANSACTIONS transaction
    class TAGS,ARTWORK_TAGS,BOOKMARKS,ARTWORK_BOOKMARKS discovery
    class PAYMENT_INTENTS,NOTIFICATIONS,NOTIFICATION_DELIVERIES support
```

## 補足

- `users.email`は`VARCHAR(225)`、`username`は`VARCHAR(20)`で、いずれも一意かつ必須とする。画面表示用の`disp_name`は`VARCHAR(50) NOT NULL`で、一意制約・DBのDEFAULT指定はない。SQLのコメントに従い、Flask側で`user{user.id}`形式の初期値を設定する想定である。
- PNG保存時に`artworks`へ`draft`を作成し、作者が出品設定を完了した時だけ`auctions`を作成して`listed`へ更新する。
- `auctions.artwork_id` の一意制約により、1作品を複数回出品できない。初期実装ではオークション作成と同時に`active`となる。
- `bids.auction_id`は必須かつ一意のため、同一オークションへの複数入札は保存できない。
- `auctions.winner_id`と`winner_bid_id`はNULLを許可する。`winner_bid_id`は一意で、1入札が落札入札として参照されるオークションは最大1件となる。同じオークションの入札か、落札者と入札者が一致するかはアプリケーション側で検証する。
- `bookmarks` は `user_id` と `auction_id` の組み合わせを一意にする。
- `artwork_bookmarks` は `user_id` と `artwork_id` の組み合わせを一意にする。オークションと作品のお気に入りを混在させない。
- `tags`と`artwork_tags`により、作品とタグを多対多で関連付ける。`artwork_tags`は`artwork_id`と`tag_id`の組み合わせを一意にする。
- オークションの出品者は `auctions.artwork_id → artworks.artist_id` から取得し、`auctions` には保持しない。
- ポイントの即時減算・高値更新時の返却はアプリケーション側の運用方針である。現行SQLの`bids.auction_id`の一意制約では、複数入札を履歴として保存する運用と整合しない。
- `auto_bid_settings` は `auction_id` と `user_id` の組み合わせを一意にする。
- `payment_intents`の`provider`、`provider_intent_id`、`currency`はSQLでコメントアウトされており、図にも含めない。

## 目標スキーマ（2026-10-26仕様準拠）

上の図は現行SQLの記録である。以下は[仕様決定事項](仕様決定事項-2026-10-26.md)を満たす移行後の**目標スキーマ**であり、SQLは未変更とする。カラムの型・制約・移行手順は[DB設計書6章](db設計.md)を参照する。

現行からの主な変更は、`email`とメール配信の廃止、1競売に複数入札、1作品に複数の競売履歴（同時開催は最大1件）、制作セッションとレイヤーZIPの保持、復旧コード、非公開状態、配信・コメント・ボーナス付与実績・監査記録の追加である。`PAYMENT_INTENTS`と`NOTIFICATION_DELIVERIES`は廃止する。

```mermaid
erDiagram
    direction TB
    USERS ||--o{ ARTWORKS : "作者として制作する"
    USERS ||--o{ BIDS : "入札する"
    USERS ||--o{ AUTO_BID_SETTINGS : "自動入札を設定する"
    USERS ||--o{ BOOKMARKS : "登録する"
    USERS ||--o{ ARTWORK_BOOKMARKS : "作品をお気に入り登録する"
    USERS ||--o{ WALLET_TRANSACTIONS : "ポイントを消費・受領する"
    USERS ||--o{ NOTIFICATIONS : "受信する"
    USERS ||--o{ BONUS_GRANTS : "ボーナスを受け取る"
    USERS ||--o{ COMMENTS : "コメントを投稿する"
    USERS o|--o{ AUCTIONS : "落札者になる"
    USERS o|--o{ ADMIN_AUDIT_LOGS : "管理者として操作する"
    USERS o|--o{ COMMENT_AUDITS : "削除・非表示を実行する"

    ARTWORKS ||--o{ AUCTIONS : "競売履歴を持つ（同時開催は最大1件）"
    ARTWORKS ||--o| STREAMS : "1作品につき最大1配信"
    ARTWORKS ||--o{ ARTWORK_BOOKMARKS : "お気に入り登録される"
    ARTWORKS ||--o{ ARTWORK_TAGS : "タグ付けされる"
    ARTWORKS o|--o{ BONUS_GRANTS : "契機となる作品"
    ARTWORKS o|--o{ WALLET_TRANSACTIONS : "描画ボーナスに関連する"
    TAGS ||--o{ ARTWORK_TAGS : "作品に付与される"

    STREAMS ||--o{ COMMENTS : "コメントを受け付ける"
    COMMENTS ||--o{ COMMENT_AUDITS : "監査記録を持つ"

    AUCTIONS ||--o{ BIDS : "複数の入札を履歴保存する"
    AUCTIONS ||--o{ AUTO_BID_SETTINGS : "自動入札設定を持つ"
    AUCTIONS ||--o{ BOOKMARKS : "ブックマークされる"
    AUCTIONS o|--o{ WALLET_TRANSACTIONS : "ポイント取引に関連する"
    AUCTIONS o|--o{ NOTIFICATIONS : "通知に関連する"
    BIDS o|--o| AUCTIONS : "落札入札として確定される"
    BIDS o|--o{ WALLET_TRANSACTIONS : "消費・返還に関連する"
    BIDS o|--o{ NOTIFICATIONS : "通知に関連する"
    BONUS_GRANTS o|--o| WALLET_TRANSACTIONS : "付与した取引"

    USERS {
        bigint id PK
        varchar(20) username UK
        varchar(50) disp_name
        varchar password_hash
        varchar recovery_code_hash
        datetime recovery_code_issued_at
        datetime recovery_code_used_at
        enum role
        int point_balance
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    ARTWORKS {
        bigint id PK
        bigint artist_id FK
        varchar title
        text description
        enum status
        enum visibility
        smallint draw_seconds
        datetime draw_started_at
        datetime draw_deadline
        datetime draw_finished_at
        datetime save_grace_until
        datetime official_saved_at
        varchar preview_path
        varchar original_png_path
        varchar layer_zip_path
        tinyint layer_count
        int png_bytes
        int zip_bytes
        varchar hidden_reason
        bigint hidden_by FK
        datetime hidden_at
        datetime created_at
        datetime updated_at
    }

    AUCTIONS {
        bigint id PK
        bigint artwork_id FK
        int attempt_no
        smallint duration_minutes
        int start_price
        int current_price
        enum status
        datetime start_time
        datetime end_time
        bigint winner_id FK
        bigint winner_bid_id FK,UK
        int final_price
        enum closed_reason
        enum cancelled_by
        varchar cancel_reason
        datetime cancelled_at
        bigint active_artwork_key FK,UK
        datetime created_at
        datetime updated_at
    }

    BIDS {
        bigint id PK
        bigint auction_id FK
        bigint bidder_id FK
        int bid_amount
        int charged_amount
        boolean is_auto_bid
        enum bid_status
        datetime refunded_at
        int refund_amount
        datetime created_at
    }

    AUTO_BID_SETTINGS {
        bigint id PK
        bigint auction_id FK
        bigint user_id FK
        int max_amount
        boolean is_active
        enum stop_reason
        datetime stopped_at
        datetime created_at
        datetime updated_at
    }

    WALLET_TRANSACTIONS {
        bigint id PK
        bigint user_id FK
        enum transaction_type
        int amount
        int balance_after
        bigint related_auction_id FK
        bigint related_bid_id FK
        bigint related_artwork_id FK
        varchar idempotency_key UK
        datetime created_at
    }

    NOTIFICATIONS {
        bigint id PK
        bigint user_id FK
        enum notification_type
        varchar title
        text message
        varchar link_path
        boolean is_read
        bigint related_auction_id FK
        bigint related_bid_id FK
        varchar dedupe_key UK
        datetime created_at
    }

    STREAMS {
        bigint id PK
        bigint artwork_id FK,UK
        enum status
        datetime started_at
        datetime interrupted_at
        datetime resumed_at
        datetime ended_at
        enum end_reason
        datetime created_at
        datetime updated_at
    }

    COMMENTS {
        bigint id PK
        bigint stream_id FK
        bigint user_id FK
        varchar body
        enum status
        bigint moderated_by FK
        varchar moderated_reason
        datetime moderated_at
        datetime body_purge_due_at
        datetime body_purged_at
        datetime created_at
    }

    COMMENT_AUDITS {
        bigint id PK
        bigint comment_id FK
        bigint actor_user_id FK
        enum action
        varchar reason
        datetime created_at
    }

    BONUS_GRANTS {
        bigint id PK
        bigint user_id FK
        enum bonus_type
        int amount
        varchar scope_key UK
        date granted_on
        bigint artwork_id FK
        bigint wallet_transaction_id FK,UK
        datetime created_at
    }

    ADMIN_AUDIT_LOGS {
        bigint id PK
        bigint actor_user_id FK
        enum action
        enum target_type
        bigint target_id
        varchar reason
        datetime created_at
    }

    BOOKMARKS {
        bigint id PK
        bigint user_id FK
        bigint auction_id FK
        datetime created_at
    }

    ARTWORK_BOOKMARKS {
        bigint id PK
        bigint user_id FK
        bigint artwork_id FK
        datetime created_at
    }

    TAGS {
        bigint id PK
        varchar name UK
        datetime created_at
        datetime updated_at
    }

    ARTWORK_TAGS {
        bigint id PK
        bigint artwork_id FK
        bigint tag_id FK
        datetime created_at
    }

    classDef core fill:#1f4b7a,color:#ffffff,stroke:#163754,stroke-width:2px
    classDef transaction fill:#e8f1fb,color:#102a43,stroke:#6c9bc9
    classDef discovery fill:#eaf7ed,color:#163b22,stroke:#71ad7e
    classDef support fill:#fff2cc,color:#5c4700,stroke:#d6b656
    classDef extension fill:#f4e6f7,color:#3d1a4d,stroke:#a97bbd

    class USERS,ARTWORKS,AUCTIONS core
    class BIDS,AUTO_BID_SETTINGS,WALLET_TRANSACTIONS,BONUS_GRANTS transaction
    class TAGS,ARTWORK_TAGS,BOOKMARKS,ARTWORK_BOOKMARKS discovery
    class NOTIFICATIONS,ADMIN_AUDIT_LOGS support
    class STREAMS,COMMENTS,COMMENT_AUDITS extension
```

### 補足（目標スキーマ）

- `users`から`email`を削除する。ログインは`username`と`password_hash`のみで行い、復旧コードは`recovery_code_hash`にハッシュだけを保存する。使用・再発行の時点で旧コードを無効化し、`recovery_code_used_at`に記録する。
- `artworks.status`は`making`（制作中・画像未保存を含む）から始まり、正式保存で`draft`、出品で`listed`、落札で`sold`となる。`cancelled`は公開履歴として残し、`draft`へ戻さない。`visibility='hidden'`は管理者による非公開を表し、取引結果は変更しない。
- 制作セッションは`draw_*`列と`save_grace_until`・`official_saved_at`で管理する。制限時間は10・30・60・300秒で、開始後に変更しない。固定後の保存猶予は60秒とする。1,024×1,024px固定、最大10レイヤー、直近50操作の履歴は端末側（IndexedDB）の管理とし、DBには持たない。
- 原寸PNGとレイヤーZIPは`original_png_path`・`layer_zip_path`に保存先だけを記録し、閲覧は作者・落札確定済みの落札者・管理者に限る。公開用画像は`preview_path`を継続して使用する。
- `auctions.artwork_id`の一意制約は削除し、`attempt_no`で同一作品の出品順を表す。同時開催1件は`status='active'`のみ値を返す生成列`active_artwork_key`の一意制約で保証する。`reserve_price`は使用しない。
- `bids.auction_id`の一意制約は削除し、複数入札を履歴として保持する。最高入札は`bid_amount`の降順、同額なら`created_at`と`id`の昇順で決める。`charged_amount`は実際に減算した額で、最高入札者の増額は差額となる。返還は`refunded_at`・`refund_amount`に記録し、二重返還しない。
- `wallet_transactions.idempotency_key`と`notifications.dedupe_key`、`bonus_grants.scope_key`の一意制約により、確定処理・取消・ボーナス付与の再実行でも重複を防ぐ。`purchase`は廃止し、出品者への落札額加算は`payout`とする。
- `streams.artwork_id`は一意で、1作品1配信を保証する。配信できるのは作品の作者だけで、作者は`artworks.artist_id`から取得し、`streams`に重複保存しない。配信方式・共有範囲・接続／切断検知の方法と秒数は未決（Q42）であり、図には含めない。
- `comments`は配信中のみ投稿でき、本文は200文字以内・空白のみ不可・同一ユーザーは3秒に1件までとする。`visible`以外は即座に一般閲覧の対象外とし、本文の消去期限は`body_purge_due_at`に暦月1か月後を記録する。期限到達後は`body`をNULLにして`body_purged_at`を残す。
- `comment_audits`は本文を含まない監査記録である。`admin_audit_logs`は管理者の取消・非公開・公開復帰の理由を記録し、出品者本人の取消は`auctions.cancelled_by`で区別する。
- `bonus_grants`は登録1回・初出品1回・描画の正式保存1日1回を`scope_key`で保証する。付与量は仮データであり、同じ作品で描画保存と初出品の両条件を満たせば両方を付与する。
- `PAYMENT_INTENTS`と`NOTIFICATION_DELIVERIES`は廃止する。決済・メール配信を行わないため、`bids.payment_intent_id`も削除する。
