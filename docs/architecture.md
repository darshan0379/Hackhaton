# Architecture & System Design — Dunder Mifflin Real-Time Shipment Tracker

## 1. High-Level Architecture

The application follows a clean three-tier client-server architecture with real-time WebSocket/Socket.IO push updates:

```text
+---------------------------------------------------------------+
|                 Frontend (HTML / CSS / JS)                    |
|  - index.html  (Live Logistics Dashboard & KPI Counters)      |
|  - track.html  (Customer Tracking Search, Stepper & Timeline) |
|  - admin.html  (Admin Login, Create Shipment, Status Updates) |
+---------------------------+-----------------------------------+
                            | REST API (/api/*) & Socket.IO (/)
                            v
+---------------------------------------------------------------+
|              Backend (Python Flask + Flask-SocketIO)          |
|  - routes/     (auth_routes, shipment_routes, web_routes)     |
|  - services/   (auth_service, tracking_service, shipment_svc) |
|  - models/     (User, Shipment, ShipmentUpdate)               |
|  - utils/      (validators, admin_required decorator)         |
|  - sockets.py  (join_tracking / leave_tracking room handlers) |
+---------------------------+-----------------------------------+
                            | SQLAlchemy ORM + PyMySQL
                            v
+---------------------------------------------------------------+
|                    Database (MySQL 8.0)                       |
|  - users            (admin accounts & salted password hashes) |
|  - shipments        (current state, unique tracking_id)       |
|  - shipment_updates (append-only status/location audit log)   |
+---------------------------------------------------------------+
```

## 2. Database Schema & Relationships

- **`users`**: Stores administrator credentials (`id`, `username`, `email`, `password_hash`, `role`, `created_at`). Passwords are hashed using Werkzeug PBKDF2.
- **`shipments`**: Stores each order's current snapshot (`id`, `tracking_id` UNIQUE, `customer_name`, `origin`, `destination`, `product_name`, `quantity` > 0, `current_status`, `current_location`, `created_by` FK -> `users.id`, `created_at`, `updated_at`).
- **`shipment_updates`**: Append-only history table (`id`, `shipment_id` FK -> `shipments.id` ON DELETE CASCADE, `status`, `location`, `notes`, `updated_by` FK -> `users.id`, `updated_at`). Every status transition inserts a new row instead of overwriting history.

## 3. REST API Endpoints

| Method | Endpoint | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Public | Verify server and database connectivity |
| `POST` | `/api/auth/login` | Public | Authenticate admin user and issue signed token |
| `GET` | `/api/auth/me` | Admin | Validate current session token |
| `GET` | `/api/stats` | Public | Get total, delivered, in-transit, and delayed counts |
| `GET` | `/api/shipments` | Public | List/search shipments (`?search=...&status=...`) |
| `GET` | `/api/shipments/<tracking_id>` | Public | Get shipment details and full update history |
| `POST` | `/api/shipments` | Admin | Create shipment with auto-generated tracking ID |
| `PATCH` | `/api/shipments/<tracking_id>/status` | Admin | Append status & location update and broadcast live |

## 4. Real-Time Socket.IO Events

- **Server → All Clients**:
  - `shipment_created`: Emitted when a new shipment is created.
  - `shipment_updated`: Emitted when any shipment status/location changes.
  - `stats_updated`: Emitted with updated KPI counts after every create or status update.
- **Client → Server**:
  - `join_tracking` (`{ tracking_id }`): Subscribes a customer tracking page to `shipment:<tracking_id>`.
  - `leave_tracking` (`{ tracking_id }`): Unsubscribes from that shipment room.
- **Server → Tracking Room (`shipment:<tracking_id>`)**:
  - `tracking_alert`: Targeted real-time payload to update the customer's timeline and toast notification without refreshing.
