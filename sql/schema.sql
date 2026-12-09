-- Product Query Agent 数据库结构（MySQL 8.0+）
CREATE DATABASE IF NOT EXISTS test DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE test;

CREATE TABLE IF NOT EXISTS product (
    id BIGINT NOT NULL AUTO_INCREMENT,
    name VARCHAR(128) NOT NULL,
    stock INT NOT NULL DEFAULT 0,
    price DECIMAL(10, 2) NOT NULL,
    start_time DATETIME NOT NULL,
    end_time DATETIME NOT NULL,
    version INT NOT NULL DEFAULT 1,
    PRIMARY KEY (id),
    KEY idx_product_name (name),
    KEY idx_product_valid (start_time, end_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS query_log (
    id BIGINT NOT NULL AUTO_INCREMENT,
    thread_id VARCHAR(64) NOT NULL DEFAULT '',
    user_id VARCHAR(64) NOT NULL DEFAULT 'anonymous',
    question VARCHAR(500) NOT NULL,
    tools_used TEXT,
    duration_ms INT NOT NULL DEFAULT 0,
    status VARCHAR(32) NOT NULL DEFAULT 'ok',
    from_cache TINYINT NOT NULL DEFAULT 0,
    prompt_version VARCHAR(64) DEFAULT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_query_log_created (created_at),
    KEY idx_query_log_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS feedback (
    id BIGINT NOT NULL AUTO_INCREMENT,
    thread_id VARCHAR(64) NOT NULL DEFAULT '',
    user_id VARCHAR(64) NOT NULL DEFAULT 'anonymous',
    question VARCHAR(2000) NOT NULL,
    answer TEXT,
    rating TINYINT NOT NULL,
    comment VARCHAR(1000) DEFAULT NULL,
    tool_calls TEXT,
    prompt_version VARCHAR(64) DEFAULT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_feedback_created (created_at),
    KEY idx_feedback_rating (rating)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS prompt_version (
    id BIGINT NOT NULL AUTO_INCREMENT,
    version VARCHAR(64) NOT NULL,
    description VARCHAR(255) DEFAULT NULL,
    content TEXT NOT NULL,
    is_active TINYINT NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_prompt_version (version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 演示数据
INSERT INTO product (name, stock, price, start_time, end_time, version)
SELECT 'iPhone 15', 30, 5999.00, DATE_SUB(NOW(), INTERVAL 1 YEAR), DATE_ADD(NOW(), INTERVAL 1 YEAR), 1
WHERE NOT EXISTS (SELECT 1 FROM product WHERE name = 'iPhone 15');
INSERT INTO product (name, stock, price, start_time, end_time, version)
SELECT 'iPhone 13', 3, 3999.00, DATE_SUB(NOW(), INTERVAL 1 YEAR), DATE_ADD(NOW(), INTERVAL 1 YEAR), 1
WHERE NOT EXISTS (SELECT 1 FROM product WHERE name = 'iPhone 13');
INSERT INTO product (name, stock, price, start_time, end_time, version)
SELECT 'MacBook Pro', 12, 12999.00, DATE_SUB(NOW(), INTERVAL 1 YEAR), DATE_ADD(NOW(), INTERVAL 1 YEAR), 1
WHERE NOT EXISTS (SELECT 1 FROM product WHERE name = 'MacBook Pro');
INSERT INTO product (name, stock, price, start_time, end_time, version)
SELECT 'iPad Air', 50, 4399.00, DATE_SUB(NOW(), INTERVAL 1 YEAR), DATE_ADD(NOW(), INTERVAL 1 YEAR), 1
WHERE NOT EXISTS (SELECT 1 FROM product WHERE name = 'iPad Air');

-- 生产环境最小权限示例（按需设置密码后启用）：
-- CREATE USER 'pqa_ro'@'%' IDENTIFIED BY '<strong-password>';
-- GRANT SELECT ON test.product TO 'pqa_ro'@'%';
-- GRANT SELECT, INSERT ON test.query_log TO 'pqa_ro'@'%';
-- GRANT SELECT, INSERT ON test.feedback TO 'pqa_ro'@'%';
-- GRANT SELECT ON test.prompt_version TO 'pqa_ro'@'%';
-- FLUSH PRIVILEGES;
