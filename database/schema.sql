-- Dunder Mifflin - Real-Time Shipment Tracker
-- MySQL 8.0+ Database Schema

CREATE DATABASE IF NOT EXISTS dunder_supply_chain
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE dunder_supply_chain;

-- 1. Users table (Administrators & Staff)
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(80) NOT NULL UNIQUE,
  email VARCHAR(120) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('admin', 'staff') NOT NULL DEFAULT 'admin',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Shipments table (Current state of each paper shipment)
CREATE TABLE IF NOT EXISTS shipments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tracking_id VARCHAR(32) NOT NULL UNIQUE,
  customer_name VARCHAR(150) NOT NULL,
  origin VARCHAR(150) NOT NULL DEFAULT 'Scranton, PA Warehouse',
  destination VARCHAR(150) NOT NULL,
  product_name VARCHAR(150) NOT NULL,
  quantity INT NOT NULL,
  current_status ENUM(
    'Created',
    'Picked Up',
    'In Transit',
    'Out for Delivery',
    'Delivered',
    'Delayed'
  ) NOT NULL DEFAULT 'Created',
  current_location VARCHAR(150) NOT NULL,
  created_by INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT chk_shipments_quantity CHECK (quantity > 0),
  CONSTRAINT fk_shipments_created_by FOREIGN KEY (created_by)
    REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_shipments_status ON shipments(current_status);
CREATE INDEX idx_shipments_updated_at ON shipments(updated_at);

-- 3. Shipment_Updates table (Append-only audit trail / status history)
CREATE TABLE IF NOT EXISTS shipment_updates (
  id INT AUTO_INCREMENT PRIMARY KEY,
  shipment_id INT NOT NULL,
  status ENUM(
    'Created',
    'Picked Up',
    'In Transit',
    'Out for Delivery',
    'Delivered',
    'Delayed'
  ) NOT NULL,
  location VARCHAR(150) NOT NULL,
  notes VARCHAR(500) NULL,
  updated_by INT NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_updates_shipment FOREIGN KEY (shipment_id)
    REFERENCES shipments(id) ON DELETE CASCADE,
  CONSTRAINT fk_updates_updated_by FOREIGN KEY (updated_by)
    REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_updates_shipment_time ON shipment_updates(shipment_id, updated_at);
