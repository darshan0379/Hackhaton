-- Dunder Mifflin - Live GPS Shipment Tracking System
-- MySQL 8.0+ Database Schema

CREATE DATABASE IF NOT EXISTS dunder_supply_chain
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE dunder_supply_chain;

-- 1. Users table (Administrators, Staff, and Drivers)
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(80) NOT NULL UNIQUE,
  email VARCHAR(120) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('admin', 'staff', 'driver') NOT NULL DEFAULT 'driver',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Drivers table (Fleet driver profiles linked to Users)
CREATE TABLE IF NOT EXISTS drivers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL UNIQUE,
  full_name VARCHAR(120) NOT NULL,
  phone VARCHAR(40) NULL,
  vehicle_number VARCHAR(40) NOT NULL,
  license_plate VARCHAR(30) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_drivers_user FOREIGN KEY (user_id)
    REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 3. Shipments table (Order details, coordinates, latest GPS & ETA snapshot)
CREATE TABLE IF NOT EXISTS shipments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tracking_id VARCHAR(32) NOT NULL UNIQUE,
  access_code VARCHAR(16) NOT NULL,
  customer_name VARCHAR(150) NOT NULL,
  origin VARCHAR(150) NOT NULL DEFAULT 'Scranton, PA Warehouse',
  origin_lat DOUBLE NOT NULL DEFAULT 41.408969,
  origin_lng DOUBLE NOT NULL DEFAULT -75.662412,
  destination VARCHAR(150) NOT NULL,
  dest_lat DOUBLE NOT NULL DEFAULT 40.712776,
  dest_lng DOUBLE NOT NULL DEFAULT -74.005974,
  product_name VARCHAR(150) NOT NULL,
  quantity INT NOT NULL,
  driver_id INT NULL,
  current_status ENUM(
    'Created',
    'Picked Up',
    'In Transit',
    'Delayed',
    'Out for Delivery',
    'Delivered'
  ) NOT NULL DEFAULT 'Created',
  current_location VARCHAR(150) NOT NULL,
  latest_lat DOUBLE NULL,
  latest_lng DOUBLE NULL,
  latest_accuracy DOUBLE NULL,
  latest_speed DOUBLE NULL,
  latest_gps_at DATETIME NULL,
  tracking_active TINYINT(1) NOT NULL DEFAULT 0,
  is_simulated TINYINT(1) NOT NULL DEFAULT 0,
  total_distance_m DOUBLE NULL,
  remaining_distance_m DOUBLE NULL,
  eta_seconds INT NULL,
  eta_timestamp DATETIME NULL,
  eta_status VARCHAR(40) NOT NULL DEFAULT 'unavailable',
  created_by INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT chk_shipments_quantity CHECK (quantity > 0),
  CONSTRAINT fk_shipments_driver FOREIGN KEY (driver_id)
    REFERENCES drivers(id) ON DELETE SET NULL,
  CONSTRAINT fk_shipments_created_by FOREIGN KEY (created_by)
    REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_shipments_status ON shipments(current_status);
CREATE INDEX idx_shipments_driver ON shipments(driver_id);
CREATE INDEX idx_shipments_updated_at ON shipments(updated_at);

-- 4. Shipment_Locations table (Historical GPS coordinates trail)
CREATE TABLE IF NOT EXISTS shipment_locations (
  id INT AUTO_INCREMENT PRIMARY KEY,
  shipment_id INT NOT NULL,
  driver_id INT NULL,
  latitude DOUBLE NOT NULL,
  longitude DOUBLE NOT NULL,
  accuracy DOUBLE NULL,
  speed DOUBLE NULL,
  heading DOUBLE NULL,
  is_simulated TINYINT(1) NOT NULL DEFAULT 0,
  recorded_at DATETIME NOT NULL,
  received_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_locations_shipment FOREIGN KEY (shipment_id)
    REFERENCES shipments(id) ON DELETE CASCADE,
  CONSTRAINT fk_locations_driver FOREIGN KEY (driver_id)
    REFERENCES drivers(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_locations_shipment_time ON shipment_locations(shipment_id, recorded_at);

-- 5. Shipment_Updates table (Append-only status change history)
CREATE TABLE IF NOT EXISTS shipment_updates (
  id INT AUTO_INCREMENT PRIMARY KEY,
  shipment_id INT NOT NULL,
  status ENUM(
    'Created',
    'Picked Up',
    'In Transit',
    'Delayed',
    'Out for Delivery',
    'Delivered'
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

-- ============================================================================
-- Checkpoint 2: Inventory Management, Forecasting & Restock Recommendations
-- ============================================================================

-- 6. Suppliers table
CREATE TABLE IF NOT EXISTS suppliers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(150) NOT NULL UNIQUE,
  contact_name VARCHAR(120) NULL,
  email VARCHAR(120) NULL,
  phone VARCHAR(40) NULL,
  lead_time_days INT NOT NULL DEFAULT 3,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 7. Products table
CREATE TABLE IF NOT EXISTS products (
  id INT AUTO_INCREMENT PRIMARY KEY,
  sku VARCHAR(40) NOT NULL UNIQUE,
  name VARCHAR(150) NOT NULL UNIQUE,
  category VARCHAR(80) NOT NULL,
  unit VARCHAR(40) NOT NULL DEFAULT 'packs',
  supplier_id INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_products_supplier FOREIGN KEY (supplier_id)
    REFERENCES suppliers(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_products_category ON products(category);

-- Optional link from Shipments to Inventory Products (for incoming restock deliveries)
ALTER TABLE shipments
  ADD COLUMN IF NOT EXISTS product_id INT NULL AFTER quantity,
  ADD COLUMN IF NOT EXISTS shipment_type ENUM('outgoing', 'incoming') NOT NULL DEFAULT 'outgoing' AFTER product_id,
  ADD COLUMN IF NOT EXISTS inventory_synced TINYINT(1) NOT NULL DEFAULT 0 AFTER shipment_type;

-- 8. Inventory table
CREATE TABLE IF NOT EXISTS inventory (
  id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL UNIQUE,
  available_stock INT NOT NULL DEFAULT 0,
  minimum_threshold INT NOT NULL DEFAULT 50,
  safety_stock INT NOT NULL DEFAULT 30,
  daily_demand_target DOUBLE NULL,
  weekly_demand_target DOUBLE NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT chk_inventory_stock_nonneg CHECK (available_stock >= 0),
  CONSTRAINT chk_inventory_min_nonneg CHECK (minimum_threshold >= 0),
  CONSTRAINT chk_inventory_safety_nonneg CHECK (safety_stock >= 0),
  CONSTRAINT fk_inventory_product FOREIGN KEY (product_id)
    REFERENCES products(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 9. Inventory_Transactions table
CREATE TABLE IF NOT EXISTS inventory_transactions (
  id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL,
  transaction_type ENUM('incoming', 'outgoing', 'damaged', 'adjustment') NOT NULL,
  quantity INT NOT NULL,
  balance_after INT NOT NULL,
  shipment_id INT NULL,
  notes VARCHAR(500) NULL,
  created_by INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_inv_tx_product FOREIGN KEY (product_id)
    REFERENCES products(id) ON DELETE CASCADE,
  CONSTRAINT fk_inv_tx_shipment FOREIGN KEY (shipment_id)
    REFERENCES shipments(id) ON DELETE SET NULL,
  CONSTRAINT fk_inv_tx_user FOREIGN KEY (created_by)
    REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_inv_tx_product_time ON inventory_transactions(product_id, created_at);

-- 10. Demand_History table
CREATE TABLE IF NOT EXISTS demand_history (
  id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL,
  recorded_date DATE NOT NULL,
  quantity_consumed DOUBLE NOT NULL,
  period_type ENUM('daily', 'weekly') NOT NULL DEFAULT 'daily',
  is_simulated TINYINT(1) NOT NULL DEFAULT 0,
  notes VARCHAR(300) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_demand_product FOREIGN KEY (product_id)
    REFERENCES products(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE INDEX idx_demand_product_date ON demand_history(product_id, recorded_date);

-- 11. Restock_Recommendations table
CREATE TABLE IF NOT EXISTS restock_recommendations (
  id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL,
  supplier_id INT NULL,
  current_stock INT NOT NULL,
  avg_daily_demand DOUBLE NOT NULL DEFAULT 0,
  days_remaining DOUBLE NULL,
  risk_level ENUM('High', 'Medium', 'Low') NOT NULL DEFAULT 'Low',
  recommended_qty INT NOT NULL DEFAULT 0,
  order_by_date DATE NULL,
  expected_shortage_date DATE NULL,
  forecast_confidence VARCHAR(30) NOT NULL DEFAULT 'insufficient',
  explanation VARCHAR(800) NOT NULL,
  status ENUM('pending', 'approved', 'dismissed', 'ordered') NOT NULL DEFAULT 'pending',
  approved_by INT NULL,
  approved_at DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_restock_product FOREIGN KEY (product_id)
    REFERENCES products(id) ON DELETE CASCADE,
  CONSTRAINT fk_restock_supplier FOREIGN KEY (supplier_id)
    REFERENCES suppliers(id) ON DELETE SET NULL,
  CONSTRAINT fk_restock_approver FOREIGN KEY (approved_by)
    REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_restock_product_status ON restock_recommendations(product_id, status);

-- ============================================================================
-- Separate Driver Module: Assignments, Driver Locations & Extended Lifecycle
-- ============================================================================

ALTER TABLE drivers
  ADD COLUMN IF NOT EXISTS availability_status ENUM('available', 'on_delivery', 'offline') NOT NULL DEFAULT 'available',
  ADD COLUMN IF NOT EXISTS current_lat DOUBLE NULL,
  ADD COLUMN IF NOT EXISTS current_lng DOUBLE NULL,
  ADD COLUMN IF NOT EXISTS last_gps_at DATETIME NULL;

ALTER TABLE shipments
  ADD COLUMN IF NOT EXISTS customer_phone VARCHAR(40) NULL AFTER customer_name,
  ADD COLUMN IF NOT EXISTS assignment_status VARCHAR(40) NOT NULL DEFAULT 'Unassigned' AFTER driver_id,
  ADD COLUMN IF NOT EXISTS accepted_at DATETIME NULL AFTER assignment_status,
  ADD COLUMN IF NOT EXISTS rejected_at DATETIME NULL AFTER accepted_at,
  ADD COLUMN IF NOT EXISTS rejection_reason VARCHAR(500) NULL AFTER rejected_at,
  MODIFY COLUMN current_status ENUM(
    'Created',
    'Driver Assigned',
    'Awaiting Driver Acceptance',
    'Driver Accepted',
    'Driver Reached Pickup Location',
    'Package Picked Up',
    'Picked Up',
    'Delivery Started',
    'In Transit',
    'Out for Delivery',
    'Delivered',
    'Rejected',
    'Delayed',
    'Cancelled'
  ) NOT NULL DEFAULT 'Created';

ALTER TABLE shipment_updates
  MODIFY COLUMN status ENUM(
    'Created',
    'Driver Assigned',
    'Awaiting Driver Acceptance',
    'Driver Accepted',
    'Driver Reached Pickup Location',
    'Package Picked Up',
    'Picked Up',
    'Delivery Started',
    'In Transit',
    'Out for Delivery',
    'Delivered',
    'Rejected',
    'Delayed',
    'Cancelled'
  ) NOT NULL;

CREATE TABLE IF NOT EXISTS driver_assignments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  shipment_id INT NOT NULL,
  driver_id INT NOT NULL,
  assigned_by INT NULL,
  status ENUM(
    'Awaiting Driver Acceptance',
    'Driver Accepted',
    'Rejected',
    'Reassigned',
    'Completed',
    'Cancelled'
  ) NOT NULL DEFAULT 'Awaiting Driver Acceptance',
  assigned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  accepted_at DATETIME NULL,
  rejected_at DATETIME NULL,
  rejection_reason VARCHAR(500) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  CONSTRAINT fk_assign_shipment FOREIGN KEY (shipment_id)
    REFERENCES shipments(id) ON DELETE CASCADE,
  CONSTRAINT fk_assign_driver FOREIGN KEY (driver_id)
    REFERENCES drivers(id) ON DELETE CASCADE,
  CONSTRAINT fk_assign_user FOREIGN KEY (assigned_by)
    REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_assign_shipment_active ON driver_assignments(shipment_id, is_active);
CREATE INDEX idx_assign_driver_status ON driver_assignments(driver_id, status);

CREATE TABLE IF NOT EXISTS driver_locations (
  id INT AUTO_INCREMENT PRIMARY KEY,
  driver_id INT NOT NULL,
  shipment_id INT NOT NULL,
  latitude DOUBLE NOT NULL,
  longitude DOUBLE NOT NULL,
  accuracy DOUBLE NULL,
  speed DOUBLE NULL,
  heading DOUBLE NULL,
  is_simulated TINYINT(1) NOT NULL DEFAULT 0,
  recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  received_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_dloc_driver FOREIGN KEY (driver_id)
    REFERENCES drivers(id) ON DELETE CASCADE,
  CONSTRAINT fk_dloc_shipment FOREIGN KEY (shipment_id)
    REFERENCES shipments(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE INDEX idx_driver_loc_driver_time ON driver_locations(driver_id, recorded_at);
CREATE INDEX idx_driver_loc_ship_time ON driver_locations(shipment_id, recorded_at);
