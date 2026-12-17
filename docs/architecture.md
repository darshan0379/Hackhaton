# Architecture & System Design — Dunder Mifflin Live GPS Shipment Tracking System

## 1. High-Level Architecture

The platform extends the real-time shipment dashboard with live browser GPS telemetry (`navigator.geolocation.watchPosition()`), OSRM road routing & ETA calculations, authorized customer tracking rooms, and an interactive Leaflet.js map:

```text
+-----------------------------------------------------------------------+
|                    Frontend (HTML / CSS / JavaScript)                 |
|  - index.html   (Operations Dashboard & KPI Counters)                 |
|  - driver.html  (Driver GPS Console, watchPosition(), Demo Simulator) |
|  - track.html   (Customer Live Leaflet Map, Route, ETA & Timeline)    |
|  - admin.html   (Admin Dispatch, Driver Assignment & Status Updates)  |
+-----------------------------+-----------------------------------------+
                              | REST API (/api/*) & Socket.IO (/)
                              v
+-----------------------------------------------------------------------+
|               Backend (Python Flask + Flask-SocketIO)                 |
|  - routes/     (auth_routes, driver_routes, shipment_routes, web)     |
|  - services/   (auth_svc, gps_svc, routing_svc, shipment_svc)         |
|  - models/     (User, Driver, Shipment, ShipmentLocation, Update)     |
|  - utils/      (validators, admin_required, driver_required)          |
|  - sockets.py  (Authorized join_tracking / leave_tracking rooms)      |
+-----------------------------+-----------------------------------------+
                              | SQLAlchemy ORM + PyMySQL   | OSRM HTTP API
                              v                            v
+----------------------------------+         +--------------------------+
|         Database (MySQL)         |         |  OSRM Routing Engine     |
|  - users                         |         |  (Road geometry,         |
|  - drivers                       |         |   distance & duration,   |
|  - shipments                     |         |   Haversine fallback)    |
|  - shipment_locations (GPS log)  |         +--------------------------+
|  - shipment_updates (status log) |
+----------------------------------+
```

## 2. Database Schema & Relationships

- **`users`**: Admin, staff, and driver login accounts (`id`, `username`, `email`, `password_hash`, `role`, `created_at`).
- **`drivers`**: Fleet profiles linked 1-to-1 to `users` (`id`, `user_id` FK, `full_name`, `phone`, `vehicle_number`, `license_plate`, `is_active`).
- **`shipments`**: Core order record, `access_code`, origin/destination coordinates (`origin_lat`, `origin_lng`, `dest_lat`, `dest_lng`), `driver_id` FK, latest GPS fix (`latest_lat`, `latest_lng`, `latest_accuracy`, `latest_speed`, `latest_gps_at`), `tracking_active`, `is_simulated`, and ETA metrics (`total_distance_m`, `remaining_distance_m`, `eta_seconds`, `eta_timestamp`, `eta_status`).
- **`shipment_locations`**: Append-only GPS breadcrumb log (`id`, `shipment_id` FK, `driver_id` FK, `latitude`, `longitude`, `accuracy`, `speed`, `heading`, `is_simulated`, `recorded_at`, `received_at`) indexed on `(shipment_id, recorded_at)`.
- **`shipment_updates`**: Append-only status audit trail (`id`, `shipment_id` FK, `status`, `location`, `notes`, `updated_by` FK, `updated_at`).

## 3. Security & Reliability Controls

- **Driver Ownership**: `driver_required` authenticates the driver Bearer token; `gps_service` rejects any update where `shipment.driver_id != current_driver.id` (`403 Forbidden`).
- **Authorized Customer Rooms**: `GET /api/track/<tracking_id>?code=<access_code>` verifies the shipment access code in constant time and issues a signed `tracking_token`. Socket.IO `join_tracking` verifies `tracking_token` before subscribing the client to `shipment:<tracking_id>`. Live GPS coordinates (`gps_location_updated`) are emitted **strictly** to that room—never broadcast globally.
- **Stale / Unavailable / Simulated Clarity**: Coordinates older than `STALE_GPS_SECONDS` (default 30s) or paused sessions are explicitly flagged `stale`; Demo Mode coordinates are tagged `is_simulated=True` and prominently badged **`DEMO MODE`**.
- **HTTPS Note**: Modern mobile browsers require **HTTPS** (or `localhost`) for `navigator.geolocation.watchPosition()`.


## 4. Checkpoint 2: Inventory Forecasting, Restocking & Agentic AI

The application extends Checkpoint 1 without breaking any GPS tracking tables or endpoints:

- **`suppliers`**: Vendor details and `lead_time_days`.
- **`products`**: SKU, product name, category, unit, and `supplier_id` FK.
- **`inventory`**: Current `available_stock`, `minimum_threshold`, `safety_stock`, and optional baseline demand targets.
- **`inventory_transactions`**: Full audit trail (`incoming`, `outgoing`, `adjustment`) optionally linked to `shipments.id`.
- **`demand_history`**: Daily/weekly consumption records (`is_simulated` flagged clearly when seeded for demos).
- **`restock_recommendations`**: Statistical shortage predictions (`High`/`Medium`/`Low`), expected shortage date, order-by date, recommended reorder quantity, human-readable explanation, and `pending`/`approved`/`dismissed` workflow.

### Shipment-to-Inventory Integration
- `shipments` includes optional `product_id`, `shipment_type` (`outgoing` or `incoming`), and `inventory_synced`.
- Non-inventory shipments (`product_id IS NULL`) and `outgoing` shipments never alter warehouse stock when delivered.
- When an `incoming` shipment linked to a `product_id` is marked `Delivered`, `sync_delivered_shipment_to_inventory()` atomically logs an `incoming` `InventoryTransaction`, adds `shipment.quantity` to `Inventory.available_stock`, recalculates forecasts, and emits `inventory_updated`.

### Forecasting & Reorder Math
- Uses a 7-point moving average over `demand_history` (or flags `limited` / `insufficient` confidence when historical data is sparse/missing).
- `days_remaining = available_stock / avg_daily_demand`
- `reorder_point = (avg_daily_demand * lead_time_days) + safety_stock`
- `recommended_qty = max(0, ceil((avg_daily_demand * (lead_time_days + 7)) + safety_stock - available_stock))`
- All recommendations require explicit Administrator approval (`POST /api/inventory/recommendations/<id>/approve`).


## 5. Separate Driver Module & Real-Time Admin Synchronization

- **Role-Based Portals**:
  - **Admin Dashboard (`/admin.html`)**: Requires `admin`/`staff` token (`admins` Socket.IO room). Includes **Live Driver Fleet Map** tracking multiple active drivers simultaneously with distinct colored markers, remaining distance, ETA, last GPS timestamp, and **Assign / Reassign Driver** modal.
  - **Driver Dashboard (`/driver.html`)**: Requires `driver` token (`driver:<driver_id>` Socket.IO room). Displays driver profile, real-time new assignment notifications, **ACCEPT DELIVERY** / **REJECT DELIVERY** (with optional rejection reason), validated delivery lifecycle updates, and browser `watchPosition()` GPS streaming.
  - **Customer Tracking (`/track.html`)**: Authorized via Tracking ID + Access Code (`shipment:<tracking_id>` room). Cannot access admin or driver endpoints.
- **New Tables**:
  - `driver_assignments`: Tracks every assignment, acceptance timestamp, rejection timestamp/reason, and prevents duplicate active driver acceptance.
  - `driver_locations`: Stores historical per-driver GPS coordinates alongside `shipment_locations`.
- **Real-Time Socket.IO Events**: `shipment_assigned`, `driver_assignment_received`, `driver_accepted`, `driver_rejected`, `driver_location_updated`, `delivery_status_updated`, `shipment_delivered`.
