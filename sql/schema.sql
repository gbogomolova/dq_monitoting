SET NAMES utf8mb4;
SET time_zone = '+00:00';
CREATE DATABASE IF NOT EXISTS vtbdq CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS vtbdq_warehouse CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE vtbdq;
CREATE TABLE users (
 id INT PRIMARY KEY AUTO_INCREMENT, username VARCHAR(80) NOT NULL UNIQUE,
 full_name VARCHAR(160) NOT NULL, password_hash VARCHAR(255) NOT NULL,
 role ENUM('admin','dq','analyst','guest') NOT NULL, active BOOLEAN NOT NULL DEFAULT 1,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
CREATE TABLE sources (
 id INT PRIMARY KEY AUTO_INCREMENT, name VARCHAR(160) NOT NULL UNIQUE,
 description TEXT NOT NULL, status ENUM('active','inactive') NOT NULL DEFAULT 'active',
 host VARCHAR(200) NOT NULL, port INT NOT NULL DEFAULT 3306,
 database_name VARCHAR(64) NOT NULL, credential_key VARCHAR(80) NOT NULL DEFAULT 'warehouse',
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 checked_at DATETIME NULL, connection_status VARCHAR(20) NULL
) ENGINE=InnoDB;
CREATE TABLE datasets (
 id INT PRIMARY KEY AUTO_INCREMENT, source_id INT NOT NULL,
 schema_name VARCHAR(64) NOT NULL, table_name VARCHAR(64) NOT NULL,
 name VARCHAR(160) NOT NULL, description TEXT NOT NULL, monitored BOOLEAN NOT NULL DEFAULT 1,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_dataset (source_id,schema_name,table_name),
 FOREIGN KEY (source_id) REFERENCES sources(id)
) ENGINE=InnoDB;
CREATE TABLE attributes (
 id INT PRIMARY KEY AUTO_INCREMENT, dataset_id INT NOT NULL, name VARCHAR(64) NOT NULL,
 label VARCHAR(160) NOT NULL, data_type VARCHAR(60) NOT NULL, required BOOLEAN NOT NULL DEFAULT 0,
 description TEXT NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_attribute (dataset_id,name), FOREIGN KEY (dataset_id) REFERENCES datasets(id)
) ENGINE=InnoDB;
CREATE TABLE rules (
 id INT PRIMARY KEY AUTO_INCREMENT, name VARCHAR(200) NOT NULL, description TEXT NOT NULL,
 dataset_id INT NOT NULL, attribute_id INT NULL,
 dimension ENUM('completeness','validity','uniqueness','consistency','timeliness','integrity') NOT NULL,
 check_type ENUM('NOT NULL','UNIQUE','RANGE','REGULAR EXPRESSION','REFERENCE','FRESHNESS','SQL') NOT NULL,
 parameters JSON NOT NULL, threshold DECIMAL(7,4) NOT NULL DEFAULT 0,
 severity ENUM('Critical','High','Medium','Low') NOT NULL,
 active BOOLEAN NOT NULL DEFAULT 1, schedule_minutes INT NOT NULL DEFAULT 0,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 last_checked_at DATETIME NULL,
 CHECK (threshold BETWEEN 0 AND 100), CHECK (schedule_minutes >= 0),
 FOREIGN KEY (dataset_id) REFERENCES datasets(id), FOREIGN KEY (attribute_id) REFERENCES attributes(id),
 INDEX idx_rule_dataset (dataset_id,active), INDEX idx_rule_dimension (dimension,severity)
) ENGINE=InnoDB;
CREATE TABLE runs (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, rule_id INT NOT NULL,
 started_at DATETIME NOT NULL, finished_at DATETIME NOT NULL,
 total_count BIGINT NOT NULL, failed_count BIGINT NOT NULL, dq_score DECIMAL(9,4) NULL,
 status ENUM('PASS','WARNING','FAIL','ERROR') NOT NULL, error_text TEXT NULL,
 duration_ms INT NOT NULL, user_id INT NULL,
 trigger_type ENUM('MANUAL','SCHEDULED','HISTORY') NOT NULL,
 rule_name VARCHAR(200) NOT NULL, dimension VARCHAR(30) NOT NULL, severity VARCHAR(20) NOT NULL,
 weight INT NOT NULL, threshold DECIMAL(7,4) NOT NULL, definition_snapshot JSON NOT NULL,
 CHECK (total_count >= failed_count), CHECK (failed_count >= 0),
 FOREIGN KEY (rule_id) REFERENCES rules(id), FOREIGN KEY (user_id) REFERENCES users(id),
 INDEX idx_run_latest (rule_id,started_at,id), INDEX idx_run_time (started_at,status)
) ENGINE=InnoDB;
CREATE TABLE metrics (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, run_id BIGINT NOT NULL UNIQUE,
 name VARCHAR(100) NOT NULL, value DECIMAL(9,4) NULL, unit VARCHAR(20) NOT NULL,
 measured_at DATETIME NOT NULL, FOREIGN KEY (run_id) REFERENCES runs(id)
) ENGINE=InnoDB;
CREATE TABLE violations (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, rule_id INT NOT NULL, run_id BIGINT NOT NULL UNIQUE,
 detected_at DATETIME NOT NULL, dq_score DECIMAL(9,4) NOT NULL, failed_count BIGINT NOT NULL,
 severity ENUM('Critical','High','Medium','Low') NOT NULL,
 status ENUM('NEW','IN PROGRESS','RESOLVED','IGNORED') NOT NULL DEFAULT 'NEW',
 comment TEXT NULL, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 FOREIGN KEY (rule_id) REFERENCES rules(id), FOREIGN KEY (run_id) REFERENCES runs(id),
 INDEX idx_violation_filter (detected_at,severity,status)
) ENGINE=InnoDB;
CREATE TABLE incidents (
 id INT PRIMARY KEY AUTO_INCREMENT, violation_id BIGINT NOT NULL UNIQUE,
 title VARCHAR(200) NOT NULL, description TEXT NOT NULL,
 status ENUM('OPEN','IN PROGRESS','RESOLVED','CLOSED') NOT NULL DEFAULT 'OPEN',
 owner_id INT NULL, resolution TEXT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 FOREIGN KEY (violation_id) REFERENCES violations(id), FOREIGN KEY (owner_id) REFERENCES users(id)
) ENGINE=InnoDB;
CREATE TABLE logs (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 level ENUM('INFO','WARNING','ERROR') NOT NULL DEFAULT 'INFO', event VARCHAR(80) NOT NULL,
 message TEXT NOT NULL, entity VARCHAR(30) NULL, entity_id BIGINT NULL, user_id INT NULL,
 FOREIGN KEY (user_id) REFERENCES users(id), INDEX idx_log_time (created_at,level)
) ENGINE=InnoDB;
