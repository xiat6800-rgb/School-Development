-- ============================================================
--  HEW2026 Ver0.5 再実装 — 初期スキーマ（MySQL 8 / MariaDB）
--
--  Flask-Migrate のベースライン（migrations/versions/0001）と
--  同じ定義を SQL で再現する。初期データは CLI で投入する:
--    flask seed-tags
--    flask seed-users   （開発環境のみ）
--
--  前提: MySQL 8.0 以上 / MariaDB 10.5 以上、InnoDB、utf8mb4。
--  日時は UTC で保存し、画面表示時に日本時間へ変換する。
-- ============================================================

SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS `hew_ver05`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
USE `hew_ver05`;

-- ------------------------------------------------------------
--  users
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `users` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `username` VARCHAR(20) NOT NULL,
  `disp_name` VARCHAR(50) NOT NULL,
  `password_hash` VARCHAR(255) NOT NULL,
  `recovery_code_hash` VARCHAR(255) DEFAULT NULL,
  `recovery_code_issued_at` DATETIME DEFAULT NULL,
  `recovery_code_used_at` DATETIME DEFAULT NULL,
  `auth_version` INT UNSIGNED NOT NULL,
  `role` VARCHAR(16) NOT NULL,
  `point_balance` INT UNSIGNED NOT NULL,
  `is_active` TINYINT(1) NOT NULL,
  `created_at` DATETIME NOT NULL,
  `updated_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_users_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  tags
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tags` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `name` VARCHAR(50) NOT NULL,
  `created_at` DATETIME NOT NULL,
  `updated_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_tags_name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  artworks
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `artworks` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `artist_id` BIGINT UNSIGNED NOT NULL,
  `title` VARCHAR(200) NOT NULL,
  `description` TEXT DEFAULT NULL,
  `status` VARCHAR(20) NOT NULL,
  `visibility` VARCHAR(10) NOT NULL,
  `preview_path` VARCHAR(500) DEFAULT NULL,
  `original_png_path` VARCHAR(500) DEFAULT NULL,
  `layer_zip_path` VARCHAR(500) DEFAULT NULL,
  `layer_count` SMALLINT UNSIGNED DEFAULT NULL,
  `png_bytes` INT UNSIGNED DEFAULT NULL,
  `zip_bytes` INT UNSIGNED DEFAULT NULL,
  `official_saved_at` DATETIME DEFAULT NULL,
  `hidden_reason` VARCHAR(500) DEFAULT NULL,
  `hidden_by` BIGINT UNSIGNED DEFAULT NULL,
  `hidden_at` DATETIME DEFAULT NULL,
  `created_at` DATETIME NOT NULL,
  `updated_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_artworks_artist_status` (`artist_id`, `status`),
  KEY `ix_artworks_status_visibility` (`status`, `visibility`),
  KEY `ix_artworks_official_saved_at` (`official_saved_at`),
  CONSTRAINT `fk_artworks_artist` FOREIGN KEY (`artist_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_artworks_hidden_by` FOREIGN KEY (`hidden_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  drawing_sessions（1 作品 1 セッション）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `drawing_sessions` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `artwork_id` BIGINT UNSIGNED NOT NULL,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `duration_seconds` SMALLINT UNSIGNED NOT NULL,
  `started_at` DATETIME NOT NULL,
  `deadline_at` DATETIME NOT NULL,
  `finished_at` DATETIME DEFAULT NULL,
  `save_grace_until` DATETIME DEFAULT NULL,
  `status` VARCHAR(12) NOT NULL,
  `created_at` DATETIME NOT NULL,
  `updated_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_drawing_sessions_artwork` (`artwork_id`),
  KEY `ix_drawing_sessions_user_id` (`user_id`),
  KEY `ix_drawing_sessions_status` (`status`),
  CONSTRAINT `fk_drawing_sessions_artwork` FOREIGN KEY (`artwork_id`) REFERENCES `artworks` (`id`),
  CONSTRAINT `fk_drawing_sessions_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  auctions
--  winner_bid_id -> bids.id は bids 作成後に追加する（相互参照）。
--  active_artwork_key は開催中だけ artwork_id を返す生成列で、
--  同一作品の同時開催 1 件を DB で保証する。
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `auctions` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `artwork_id` BIGINT UNSIGNED NOT NULL,
  `attempt_no` INT UNSIGNED NOT NULL,
  `duration_minutes` SMALLINT UNSIGNED NOT NULL,
  `start_price` INT UNSIGNED NOT NULL,
  `current_price` INT UNSIGNED NOT NULL,
  `status` VARCHAR(16) NOT NULL,
  `start_time` DATETIME NOT NULL,
  `end_time` DATETIME NOT NULL,
  `winner_id` BIGINT UNSIGNED DEFAULT NULL,
  `winner_bid_id` BIGINT UNSIGNED DEFAULT NULL,
  `final_price` INT UNSIGNED DEFAULT NULL,
  `closed_reason` VARCHAR(30) DEFAULT NULL,
  `cancelled_by` VARCHAR(16) DEFAULT NULL,
  `cancel_reason` VARCHAR(500) DEFAULT NULL,
  `cancelled_at` DATETIME DEFAULT NULL,
  `active_artwork_key` BIGINT UNSIGNED GENERATED ALWAYS AS (
    CASE WHEN `status` = 'active' THEN `artwork_id` ELSE NULL END
  ) STORED,
  `created_at` DATETIME NOT NULL,
  `updated_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_auctions_active_artwork_key` (`active_artwork_key`),
  UNIQUE KEY `uq_auctions_artwork_attempt` (`artwork_id`, `attempt_no`),
  UNIQUE KEY `uq_auctions_winner_bid` (`winner_bid_id`),
  KEY `ix_auctions_status_end_time` (`status`, `end_time`),
  KEY `ix_auctions_winner_id` (`winner_id`),
  CONSTRAINT `fk_auctions_artwork` FOREIGN KEY (`artwork_id`) REFERENCES `artworks` (`id`),
  CONSTRAINT `fk_auctions_winner` FOREIGN KEY (`winner_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  bids（同一競売に複数入札を保存する）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `bids` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `auction_id` BIGINT UNSIGNED NOT NULL,
  `bidder_id` BIGINT UNSIGNED NOT NULL,
  `bid_amount` INT UNSIGNED NOT NULL,
  `charged_amount` INT UNSIGNED NOT NULL,
  `is_auto_bid` TINYINT(1) NOT NULL,
  `bid_status` VARCHAR(10) NOT NULL,
  `refunded_at` DATETIME DEFAULT NULL,
  `refund_amount` INT UNSIGNED DEFAULT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_bids_auction_price` (`auction_id`, `bid_amount`),
  KEY `ix_bids_auction_created` (`auction_id`, `created_at`),
  KEY `ix_bids_bidder_created` (`bidder_id`, `created_at`),
  CONSTRAINT `fk_bids_auction` FOREIGN KEY (`auction_id`) REFERENCES `auctions` (`id`),
  CONSTRAINT `fk_bids_bidder` FOREIGN KEY (`bidder_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE `auctions`
  ADD CONSTRAINT `fk_auctions_winner_bid`
  FOREIGN KEY (`winner_bid_id`) REFERENCES `bids` (`id`);

-- ------------------------------------------------------------
--  auto_bid_settings
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `auto_bid_settings` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `auction_id` BIGINT UNSIGNED NOT NULL,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `max_amount` INT UNSIGNED NOT NULL,
  `is_active` TINYINT(1) NOT NULL,
  `stop_reason` VARCHAR(30) DEFAULT NULL,
  `stopped_at` DATETIME DEFAULT NULL,
  `created_at` DATETIME NOT NULL,
  `updated_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_auto_bid_settings_auction_user` (`auction_id`, `user_id`),
  KEY `ix_auto_bid_settings_auction_active` (`auction_id`, `is_active`),
  CONSTRAINT `fk_auto_bid_settings_auction` FOREIGN KEY (`auction_id`) REFERENCES `auctions` (`id`),
  CONSTRAINT `fk_auto_bid_settings_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  bookmarks（競売のお気に入り）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `bookmarks` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `auction_id` BIGINT UNSIGNED NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_bookmarks_user_auction` (`user_id`, `auction_id`),
  KEY `ix_bookmarks_auction_id` (`auction_id`),
  CONSTRAINT `fk_bookmarks_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_bookmarks_auction` FOREIGN KEY (`auction_id`) REFERENCES `auctions` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  artwork_bookmarks（作品のお気に入り）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `artwork_bookmarks` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `artwork_id` BIGINT UNSIGNED NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_artwork_bookmarks_user_artwork` (`user_id`, `artwork_id`),
  KEY `ix_artwork_bookmarks_artwork_id` (`artwork_id`),
  CONSTRAINT `fk_artwork_bookmarks_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_artwork_bookmarks_artwork` FOREIGN KEY (`artwork_id`) REFERENCES `artworks` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  artwork_tags
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `artwork_tags` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `artwork_id` BIGINT UNSIGNED NOT NULL,
  `tag_id` BIGINT UNSIGNED NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_artwork_tags_artwork_tag` (`artwork_id`, `tag_id`),
  KEY `ix_artwork_tags_tag_artwork` (`tag_id`, `artwork_id`),
  CONSTRAINT `fk_artwork_tags_artwork` FOREIGN KEY (`artwork_id`) REFERENCES `artworks` (`id`),
  CONSTRAINT `fk_artwork_tags_tag` FOREIGN KEY (`tag_id`) REFERENCES `tags` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  wallet_transactions
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `wallet_transactions` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `transaction_type` VARCHAR(16) NOT NULL,
  `amount` INT NOT NULL,
  `balance_after` INT UNSIGNED NOT NULL,
  `related_auction_id` BIGINT UNSIGNED DEFAULT NULL,
  `related_bid_id` BIGINT UNSIGNED DEFAULT NULL,
  `related_artwork_id` BIGINT UNSIGNED DEFAULT NULL,
  `idempotency_key` VARCHAR(120) NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_wallet_transactions_idempotency_key` (`idempotency_key`),
  KEY `ix_wallet_transactions_user_created` (`user_id`, `created_at`),
  KEY `ix_wallet_transactions_related_auction` (`related_auction_id`),
  KEY `ix_wallet_transactions_related_bid` (`related_bid_id`),
  KEY `ix_wallet_transactions_related_artwork` (`related_artwork_id`),
  CONSTRAINT `fk_wallet_transactions_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_wallet_transactions_related_auction` FOREIGN KEY (`related_auction_id`) REFERENCES `auctions` (`id`),
  CONSTRAINT `fk_wallet_transactions_related_bid` FOREIGN KEY (`related_bid_id`) REFERENCES `bids` (`id`),
  CONSTRAINT `fk_wallet_transactions_related_artwork` FOREIGN KEY (`related_artwork_id`) REFERENCES `artworks` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  notifications（アプリ内のみ。メール配信なし）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `notifications` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `notification_type` VARCHAR(30) NOT NULL,
  `title` VARCHAR(200) NOT NULL,
  `message` TEXT NOT NULL,
  `link_path` VARCHAR(500) DEFAULT NULL,
  `is_read` TINYINT(1) NOT NULL,
  `related_auction_id` BIGINT UNSIGNED DEFAULT NULL,
  `related_bid_id` BIGINT UNSIGNED DEFAULT NULL,
  `dedupe_key` VARCHAR(160) NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_notifications_dedupe_key` (`dedupe_key`),
  KEY `ix_notifications_user_read_created` (`user_id`, `is_read`, `created_at`),
  KEY `ix_notifications_related_auction` (`related_auction_id`),
  CONSTRAINT `fk_notifications_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_notifications_related_auction` FOREIGN KEY (`related_auction_id`) REFERENCES `auctions` (`id`),
  CONSTRAINT `fk_notifications_related_bid` FOREIGN KEY (`related_bid_id`) REFERENCES `bids` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
--  bonus_grants（1 回限り・1 日 1 回を scope_key で保証）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `bonus_grants` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `bonus_type` VARCHAR(20) NOT NULL,
  `amount` INT UNSIGNED NOT NULL,
  `scope_key` VARCHAR(80) NOT NULL,
  `granted_on` DATE NOT NULL,
  `artwork_id` BIGINT UNSIGNED DEFAULT NULL,
  `wallet_transaction_id` BIGINT UNSIGNED DEFAULT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_bonus_grants_scope_key` (`scope_key`),
  UNIQUE KEY `uq_bonus_grants_wallet_transaction` (`wallet_transaction_id`),
  KEY `ix_bonus_grants_user_granted_on` (`user_id`, `granted_on`),
  CONSTRAINT `fk_bonus_grants_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_bonus_grants_artwork` FOREIGN KEY (`artwork_id`) REFERENCES `artworks` (`id`),
  CONSTRAINT `fk_bonus_grants_wallet_transaction` FOREIGN KEY (`wallet_transaction_id`) REFERENCES `wallet_transactions` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
