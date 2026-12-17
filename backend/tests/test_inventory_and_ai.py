"""Tests for Checkpoint 2 Inventory Management, Forecasting, Reorder Math, Shipment Sync & AI Assistant."""

from datetime import date, timedelta


def _create_supplier(client, admin_headers, name="Hammermill Test Mill", lead_time=3):
    resp = client.post(
        "/api/inventory/suppliers",
        json={"name": name, "lead_time_days": lead_time},
        headers=admin_headers,
    )
    assert resp.status_code == 201
    return resp.get_json()["supplier"]


def test_add_product_and_stock_movements(client, admin_headers):
    supplier = _create_supplier(client, admin_headers)
    create_resp = client.post(
        "/api/inventory/products",
        json={
            "name": "Legal Pads",
            "sku": "DM-LP-01",
            "category": "Stationery",
            "unit": "packs",
            "supplier_id": supplier["id"],
            "available_stock": 100,
            "minimum_threshold": 40,
            "safety_stock": 20,
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    pid = create_resp.get_json()["product"]["id"]

    # Incoming stock increases balance
    in_resp = client.post(
        f"/api/inventory/products/{pid}/transactions",
        json={"transaction_type": "incoming", "quantity": 50, "notes": "Manual dock receipt"},
        headers=admin_headers,
    )
    assert in_resp.status_code == 201
    assert in_resp.get_json()["inventory"]["available_stock"] == 150

    # Outgoing stock decreases balance and records demand
    out_resp = client.post(
        f"/api/inventory/products/{pid}/transactions",
        json={"transaction_type": "outgoing", "quantity": 30, "notes": "Customer dispatch"},
        headers=admin_headers,
    )
    assert out_resp.status_code == 201
    assert out_resp.get_json()["inventory"]["available_stock"] == 120

    # Outgoing exceeding available stock must fail with 400
    bad_out = client.post(
        f"/api/inventory/products/{pid}/transactions",
        json={"transaction_type": "outgoing", "quantity": 500},
        headers=admin_headers,
    )
    assert bad_out.status_code == 400

    history = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert len(history["transactions"]) == 3
    assert len(history["demand_history"]) == 1


def test_shortage_prediction_and_a4_paper_reorder_math(client, admin_headers):
    supplier = _create_supplier(client, admin_headers, name="Hammermill Paper Co.", lead_time=3)
    prod = client.post(
        "/api/inventory/products",
        json={
            "name": "A4 Paper",
            "sku": "DM-A4-TEST",
            "category": "Copy Paper",
            "unit": "packs",
            "supplier_id": supplier["id"],
            "available_stock": 120,
            "minimum_threshold": 100,
            "safety_stock": 50,
        },
        headers=admin_headers,
    ).get_json()["product"]
    pid = prod["id"]

    # Record 5 days of 60 packs/day demand
    today = date.today()
    for i in range(5):
        res = client.post(
            f"/api/inventory/products/{pid}/demand",
            json={
                "period_type": "daily",
                "quantity_consumed": 60,
                "recorded_date": (today - timedelta(days=5 - i)).isoformat(),
                "is_simulated": True,
            },
            headers=admin_headers,
        )
        assert res.status_code == 201

    dash = client.get("/api/inventory/dashboard").get_json()
    item = next(i for i in dash["items"] if i["product"]["id"] == pid)
    forecast = item["forecast"]

    # 120 stock / 60 per day = 2.0 days left (< 3d lead time -> High risk)
    assert forecast["avg_daily_demand"] == 60.0
    assert forecast["days_remaining"] == 2.0
    assert forecast["risk_level"] == "High"
    assert forecast["expected_shortage_date"] == (today + timedelta(days=2)).isoformat()
    assert forecast["order_by_date"] == today.isoformat()  # Must order immediately
    assert forecast["forecast_confidence"] == "sufficient"
    # Reorder point = 3 * 60 + 50 = 230; Target = 60*(3+7) + 50 = 650; Qty = 650 - 120 = 530
    assert forecast["reorder_point"] == 230.0
    assert forecast["recommended_qty"] == 530

    # Pending recommendation was automatically generated
    rec = next(r for r in dash["recommendations"] if r["product_id"] == pid and r["status"] == "pending")
    assert rec["recommended_qty"] == 530

    # Admin approval required (unauthenticated rejected with 401; admin succeeds)
    unauth = client.post(f"/api/inventory/recommendations/{rec['id']}/approve")
    assert unauth.status_code == 401

    approved = client.post(
        f"/api/inventory/recommendations/{rec['id']}/approve",
        headers=admin_headers,
    )
    assert approved.status_code == 200
    assert approved.get_json()["recommendation"]["status"] == "approved"


def test_insufficient_historical_data_handled_honestly(client, admin_headers):
    prod = client.post(
        "/api/inventory/products",
        json={
            "name": "Thermal Rolls",
            "sku": "DM-TR-01",
            "category": "Specialty",
            "unit": "rolls",
            "available_stock": 140,
            "minimum_threshold": 40,
            "safety_stock": 20,
        },
        headers=admin_headers,
    ).get_json()["product"]

    hist = client.get(f"/api/inventory/products/{prod['id']}/history").get_json()
    f = hist["forecast"]
    assert f["forecast_confidence"] == "insufficient"
    assert f["days_remaining"] is None
    assert f["expected_shortage_date"] is None
    assert "insufficient" in f["explanation"].lower()


def test_delivered_incoming_shipment_updates_inventory_and_preserves_outgoing(client, admin_headers):
    prod = client.post(
        "/api/inventory/products",
        json={
            "name": "Copy Paper Cases",
            "sku": "DM-CP-99",
            "category": "Paper",
            "unit": "cases",
            "available_stock": 50,
            "minimum_threshold": 40,
            "safety_stock": 20,
        },
        headers=admin_headers,
    ).get_json()["product"]
    pid = prod["id"]

    # 1. Outgoing customer shipment linked to product must NOT increment inventory when delivered
    out_ship = client.post(
        "/api/shipments",
        json={
            "customer_name": "Vance Refrigeration",
            "destination": "Scranton, PA",
            "product_name": "Copy Paper Cases",
            "quantity": 10,
            "product_id": pid,
            "shipment_type": "outgoing",
        },
        headers=admin_headers,
    ).get_json()["shipment"]

    client.patch(
        f"/api/shipments/{out_ship['tracking_id']}/status",
        json={"status": "Delivered", "location": "Scranton, PA"},
        headers=admin_headers,
    )
    after_out = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert after_out["inventory"]["available_stock"] == 50

    # 2. Incoming supplier shipment linked to product MUST increment inventory when Delivered (once!)
    in_ship = client.post(
        "/api/shipments",
        json={
            "customer_name": "Scranton Warehouse Restock",
            "destination": "Scranton, PA Warehouse",
            "product_name": "Copy Paper Cases",
            "quantity": 200,
            "product_id": pid,
            "shipment_type": "incoming",
        },
        headers=admin_headers,
    ).get_json()["shipment"]

    deliv = client.patch(
        f"/api/shipments/{in_ship['tracking_id']}/status",
        json={"status": "Delivered", "location": "Scranton, PA Warehouse"},
        headers=admin_headers,
    )
    assert deliv.status_code == 200
    assert deliv.get_json()["shipment"]["inventory_synced"] is True

    after_in = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert after_in["inventory"]["available_stock"] == 250
    assert any(tx["tracking_id"] == in_ship["tracking_id"] for tx in after_in["transactions"])


def test_agentic_ai_assistant_briefing_and_qa(client, admin_headers):
    supplier = _create_supplier(client, admin_headers, name="AI Test Mill", lead_time=3)
    prod = client.post(
        "/api/inventory/products",
        json={
            "name": "Cardstock 110lb",
            "sku": "DM-CS-AI",
            "category": "Specialty",
            "unit": "boxes",
            "supplier_id": supplier["id"],
            "available_stock": 20,
            "minimum_threshold": 50,
            "safety_stock": 25,
            "daily_demand_target": 15,
        },
        headers=admin_headers,
    ).get_json()["product"]

    summary = client.get("/api/inventory/assistant/summary").get_json()
    assert len(summary["urgent_products"]) == 1
    assert summary["urgent_products"][0]["product_name"] == "Cardstock 110lb"
    assert "URGENT ATTENTION" in summary["summary"]

    ask_resp = client.post(
        "/api/inventory/assistant/ask",
        json={"question": "Why should we reorder Cardstock 110lb?"},
    )
    assert ask_resp.status_code == 200
    answer = ask_resp.get_json()["answer"]
    assert "Cardstock 110lb" in answer
    assert "20" in answer
