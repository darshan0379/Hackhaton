# Dunder Mifflin – Live GPS Shipment Tracking System

A real-time GPS-based logistics and shipment tracking platform built for Dunder Mifflin Paper Company with **HTML/CSS/JavaScript**, **Leaflet.js + OpenStreetMap**, **OSRM Routing**, **Python Flask**, **Flask-SocketIO**, and **MySQL**.

## Key Capabilities

- **Driver Mobile GPS Console (`/driver.html`)**:
  - Authenticated driver login (`darryl.philbin`, `dwight.schrute`) with assigned shipment list.
  - Continuous live GPS streaming via browser Geolocation `watchPosition()` (throttled to ~6 seconds, with offline buffering and permission/timeout error handling).
  - Live Leaflet map showing pickup origin, destination, planned route, vehicle position, and GPS accuracy circle.
  - Start Delivery, Stop Tracking, and Status Update controls (auto-stops GPS tracking when marked `Delivered`).
- **Separate Demo GPS Simulator (`DEMO MODE`)**:
  - Steps along the real OSRM road route between origin and destination for indoor/hackathon demonstrations.
  - Explicitly tags all simulated coordinates (`is_simulated = true`) and displays a prominent **`DEMO MODE`** banner on both driver and customer views.
- **Customer Live Map Tracking (`/track.html`)**:
  - Authorized tracking access using **Tracking ID + Access Code**, issuing a scoped Socket.IO room token so locations are never broadcast to unrelated customers.
  - Interactive Leaflet.js map displaying pickup marker, destination marker, solid blue **actual travelled route**, dashed teal **remaining route**, and a **live moving vehicle marker**.
  - Displays total route distance, travelled distance, remaining distance, OSRM-based ETA (with explicit notes for stopped vehicles, low GPS accuracy, or offline fallback), and stale-GPS warnings.
- **Operations Dashboard (`/`) & Admin Console (`/admin.html`)**:
  - Live KPI cards, status filtering, driver assignment, destination coordinate presets, access code generation, and append-only status history.

## Project Structure

```text
dunder-supply-chain/
├── frontend/
│   ├── index.html            # Live logistics dashboard
│   ├── track.html            # Customer live GPS map, ETA & timeline
│   ├── driver.html           # Driver GPS console & Demo Mode simulator
│   ├── admin.html            # Admin login, dispatch & status updates
│   ├── css/styles.css        # Responsive design system
│   └── js/
│       ├── api.js            # Fetch client, scoped auth & distance/ETA formatters
│       ├── socket.js         # Socket.IO client & toast notifications
│       ├── dashboard.js      # Dashboard KPI & table sync
│       ├── driver.js         # watchPosition() GPS streaming & Demo simulator
│       ├── track.js          # Leaflet live map, travelled/remaining routes & ETA
│       └── admin.js          # Admin dispatch, driver assignment & history modal
├── backend/
│   ├── app/
│   │   ├── __init__.py       # Flask app factory, logging & error handlers
│   │   ├── config.py         # Environment-driven configuration
│   │   ├── extensions.py     # SQLAlchemy, CORS & SocketIO instances
│   │   ├── sockets.py        # Authorized Socket.IO room handlers
│   │   ├── models/           # User, Driver, Shipment, ShipmentLocation, ShipmentUpdate
│   │   ├── services/         # Auth, OSRM routing/ETA, GPS ingestion & shipment logic
│   │   ├── routes/           # Auth, Driver/Demo, Shipment/Track & Web blueprints
│   │   └── utils/            # Input/GPS validators & auth decorators
│   ├── tests/                # Pytest suite (GPS, ETA, security, realtime, DB errors)
│   ├── run.py                # Application entrypoint
│   ├── seed.py               # Idempotent sample users, drivers & GPS shipments seeder
│   └── requirements.txt      # Python dependencies
├── database/
│   ├── schema.sql            # MySQL 8.0 DDL
│   └── seed.sql              # Sample SQL records
├── docs/
│   └── architecture.md       # System architecture & security model
├── .env.example
├── .gitignore
└── README.md
```

## Setup & Running Locally

### 1. Install Dependencies

```powershell
cd backend
pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)

Copy `.env.example` to `.env` in the repository root and configure either MySQL (`DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`) or SQLite (`DATABASE_URL=sqlite:///d:/Hackhaton/dunder_dev.db`).

### 3. Initialize & Seed Database

```powershell
# If using MySQL, run schema first:
# mysql -u root -p < database/schema.sql

python backend/seed.py
```

Seeded accounts:
- **Admin (`/admin.html`)**: `michael.scott` / `dunder-paper-admin`
- **Drivers (`/driver.html`)**: `darryl.philbin` / `dunder-driver-1` and `dwight.schrute` / `dunder-driver-1`
- **Sample Tracking IDs & Access Codes**:
  - `DM-2026-100001` (Code: `1001`) — Delivered
  - `DM-2026-100003` (Code: `1003`) — In Transit (Scranton → Philadelphia)
  - `DM-2026-100004` (Code: `1004`) — Delayed (Scranton → NYC)

### 4. Start the Server

```powershell
python backend/run.py
```

Open:
- **Dashboard:** `http://localhost:5000/`
- **Customer Tracking:** `http://localhost:5000/track.html`
- **Driver GPS Console:** `http://localhost:5000/driver.html`
- **Admin Portal:** `http://localhost:5000/admin.html`

> **Note on Mobile GPS & HTTPS:** Browsers allow `navigator.geolocation.watchPosition()` on `http://localhost` for local testing, but **require HTTPS** when accessed from a phone over a network IP or public domain. In production, terminate TLS/HTTPS in front of Flask (e.g., Nginx, Caddy, or Cloudflare Tunnel).

## Running Automated Tests

```powershell
pytest backend/tests -v
```


---

## Checkpoint 2: Inventory Prediction, Restocking & Agentic AI

Open **`http://localhost:5000/inventory.html`** to access:
- **Inventory KPIs & Charts**: Total products, products at risk, restock alerts, pending AI approvals, stock vs. minimum threshold bar chart, and per-product consumption trend line chart.
- **Shortage Forecasting**: Transparent moving-average consumption forecasts, `High` / `Medium` / `Low` risk badges, expected shortage dates, and honest `insufficient` confidence reporting when demand history is missing.
- **Restock Recommendations & Admin Approval**: Reorder quantity recommendations factoring in current stock, average daily demand, supplier lead time, and safety stock—requiring explicit Administrator approval before confirming any order.
- **Agentic AI Inventory Assistant**: Live executive briefing and natural-language Q&A explaining shortages, urgent priorities, and pending recommendations.
- **Automatic Delivery-to-Inventory Sync**: Marking an **incoming** shipment linked to an inventory product (such as seeded `DM-2026-100007` carrying `500` packs of `A4 Paper`) as `Delivered` automatically increments warehouse stock and records an `InventoryTransaction`.


---

## Separate Driver Module & Real-Time Admin Synchronization

- **Admin Assignment & Live Fleet Map (`/admin.html`)**:
  - Assign or reassign drivers to shipments (`POST /api/shipments/<tracking_id>/assign`) with live `Awaiting Driver Acceptance`, `Driver Accepted`, and `Rejected` status badges.
  - Monitor multiple active drivers simultaneously on the **Live Driver Fleet Map** (`GET /api/admin/fleet` + `driver_location_updated` WebSocket events) with remaining distance, ETA, and last GPS update time.
- **Dedicated Driver Portal (`/driver.html`)**:
  - Displays driver profile, live new delivery notifications (`driver_assignment_received`), **ACCEPT DELIVERY** / **REJECT DELIVERY** actions, validated status transitions (`Driver Reached Pickup Location`, `Package Picked Up`, `Delivery Started`, `In Transit`, `Out for Delivery`, `Delivered`, `Delayed`, `Cancelled`), and live browser GPS (`watchPosition()`).
