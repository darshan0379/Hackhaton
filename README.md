# Dunder Mifflin – Real-Time Shipment Tracker

A full-stack real-time logistics and shipment tracking web application built for Dunder Mifflin Paper Company using **HTML/CSS/JavaScript**, **Python Flask**, **Flask-SocketIO**, and **MySQL**.

## Features

- **Live Logistics Dashboard (`/`)**: Real-time KPI cards (Total, Delivered, In Transit, Delayed), status filter pills, quick tracking lookup, and recent shipments table that updates live via Socket.IO.
- **Customer Tracking Portal (`/track.html`)**: Search by tracking ID (or click sample shipments), view shipment details, 5-stage progress stepper, last updated timestamp, and full status timeline with instant live alerts when status changes.
- **Administrator Console (`/admin.html`)**: Authenticated dispatch panel to create shipments with auto-generated unique tracking IDs (`DM-YYYY-XXXXXX`), update shipment locations & statuses (`Created`, `Picked Up`, `In Transit`, `Out for Delivery`, `Delivered`, `Delayed`), and inspect immutable shipment history.
- **Append-Only Audit Trail**: Every status update is inserted into `shipment_updates` with timestamp, location, author, and notes rather than overwriting prior records.

## Project Structure

```text
dunder-supply-chain/
├── frontend/
│   ├── index.html            # Live logistics dashboard
│   ├── track.html            # Customer shipment lookup & status timeline
│   ├── admin.html            # Admin login, create shipment & status update UI
│   ├── css/
│   │   └── styles.css        # Responsive design system
│   └── js/
│       ├── api.js            # Fetch wrapper, auth storage & XSS-safe helpers
│       ├── socket.js         # Socket.IO real-time client & toast notifications
│       ├── dashboard.js      # Dashboard KPI & table live sync
│       ├── track.js          # Customer tracking details & timeline live sync
│       └── admin.js          # Admin actions & history modal
├── backend/
│   ├── app/
│   │   ├── __init__.py       # Flask app factory, logging & error handlers
│   │   ├── config.py         # Environment-driven configuration
│   │   ├── extensions.py     # SQLAlchemy, CORS & SocketIO instances
│   │   ├── sockets.py        # Socket.IO room handlers
│   │   ├── models/           # User, Shipment, ShipmentUpdate ORM models
│   │   ├── services/         # Auth, tracking ID generator & shipment logic
│   │   ├── routes/           # REST API blueprints & static frontend serving
│   │   └── utils/            # Validators & @admin_required decorator
│   ├── tests/                # Pytest test suite (CRUD, validation, DB errors, SocketIO)
│   ├── run.py                # Application entrypoint
│   ├── seed.py               # Idempotent sample data & admin user seeder
│   └── requirements.txt      # Python dependencies
├── database/
│   ├── schema.sql            # MySQL 8.0 DDL (users, shipments, shipment_updates)
│   └── seed.sql              # Sample Dunder Mifflin shipments SQL
├── docs/
│   └── architecture.md       # System architecture, ERD & API contract
├── .env.example              # Environment variable template
├── .gitignore
└── README.md
```

## Setup & Installation

### 1. Clone & Install Python Dependencies

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` in the project root and fill in your MySQL credentials and `SECRET_KEY`:

```bash
cp .env.example .env
```

Key variables in `.env`:
- `SECRET_KEY`: Random secret used to sign admin session tokens.
- `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`: MySQL connection details.
- `SEED_ADMIN_USERNAME`, `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD`: Initial admin user created by `seed.py`.

*(For a quick local dry run without MySQL running, you can set `DATABASE_URL=sqlite:///dunder_dev.db` in `.env`.)*

### 3. Initialize MySQL Database & Seed Sample Data

Create the schema in MySQL:

```bash
mysql -u root -p < database/schema.sql
```

Then run the Python seed script to create the admin account (with a securely hashed password) and 6 sample Dunder Mifflin shipments:

```bash
python backend/seed.py
```

### 4. Run the Application

```bash
python backend/run.py
```

Open your browser at:
- **Dashboard**: `http://localhost:5000/`
- **Customer Tracking**: `http://localhost:5000/track.html`
- **Admin Portal**: `http://localhost:5000/admin.html`

## Running Automated Tests

The test suite uses an isolated in-memory database and covers shipment creation, unique tracking ID generation, search, status updates, history preservation, input validation, invalid tracking IDs, database connection failures, and real-time Socket.IO broadcasts:

```bash
pytest backend/tests -v
```
