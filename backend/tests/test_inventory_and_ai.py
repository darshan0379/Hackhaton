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


def test_delivered_incoming_and_outgoing_shipment_inventory_sync(client, admin_headers):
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

    # 1. Non-inventory shipment (product_id=None) must NOT alter inventory stock
    non_inv = client.post(
        "/api/shipments",
        json={
            "customer_name": "Paperless Demo",
            "destination": "Scranton, PA",
            "product_name": "Custom Flyers",
            "quantity": 100,
        },
        headers=admin_headers,
    ).get_json()["shipment"]
    client.patch(
        f"/api/shipments/{non_inv['tracking_id']}/status",
        json={"status": "Delivered", "location": "Scranton, PA"},
        headers=admin_headers,
    )
    assert client.get(f"/api/inventory/products/{pid}/history").get_json()["inventory"]["available_stock"] == 50

    # 2. Outgoing customer shipment linked to product deducts stock once on dispatch and does NOT double-deduct on Delivered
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
    assert out_ship["inventory_synced"] is True
    assert client.get(f"/api/inventory/products/{pid}/history").get_json()["inventory"]["available_stock"] == 40

    client.patch(
        f"/api/shipments/{out_ship['tracking_id']}/status",
        json={"status": "Delivered", "location": "Scranton, PA"},
        headers=admin_headers,
    )
    after_out = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert after_out["inventory"]["available_stock"] == 40

    # 3. Incoming supplier shipment linked to product adds stock when marked Delivered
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
    assert client.get(f"/api/inventory/products/{pid}/history").get_json()["inventory"]["available_stock"] == 40

    deliv = client.patch(
        f"/api/shipments/{in_ship['tracking_id']}/status",
        json={"status": "Delivered", "location": "Scranton, PA Warehouse"},
        headers=admin_headers,
    )
    assert deliv.status_code == 200
    assert deliv.get_json()["shipment"]["inventory_synced"] is True

    after_in = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert after_in["inventory"]["available_stock"] == 240
    assert any(tx["tracking_id"] == in_ship["tracking_id"] for tx in after_in["transactions"])
    assert any(tx["tracking_id"] == out_ship["tracking_id"] for tx in after_in["transactions"])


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


def test_low_stock_emits_realtime_notification(client, admin_headers, socket_client):
    socket_client.get_received()

    # Creating a product with stock <= minimum_threshold emits low_stock_alert immediately
    resp = client.post(
        "/api/inventory/products",
        json={
            "name": "Envelopes #10",
            "sku": "DM-ENV-LOW",
            "category": "Stationery",
            "unit": "packs",
            "available_stock": 10,
            "minimum_threshold": 50,
            "safety_stock": 30,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["low_stock_alert"]["product_name"] == "Envelopes #10"
    assert body["low_stock_alert"]["risk_level"] == "High"

    events = socket_client.get_received()
    alert_evt = next((e for e in events if e["name"] == "low_stock_alert"), None)
    assert alert_evt is not None
    assert alert_evt["args"][0]["available_stock"] == 10


def test_same_day_demand_aggregation_and_approved_restock_to_shipment_flow(client, admin_headers):
    supplier = _create_supplier(client, admin_headers, name="Bengaluru Paper Mill", lead_time=2)
    prod = client.post(
        "/api/inventory/products",
        json={
            "name": "A5 Notepads",
            "sku": "DM-A5-AGG",
            "category": "Stationery",
            "unit": "packs",
            "supplier_id": supplier["id"],
            "available_stock": 30,
            "minimum_threshold": 50,
            "safety_stock": 20,
        },
        headers=admin_headers,
    ).get_json()["product"]
    pid = prod["id"]

    # Two separate dispatches on the same day (10 + 10 = 20 consumed today) + 2 prior days at 20/day
    today = date.today()
    for d in (today - timedelta(days=2), today - timedelta(days=1)):
        client.post(
            f"/api/inventory/products/{pid}/demand",
            json={"period_type": "daily", "quantity_consumed": 20, "recorded_date": d.isoformat()},
            headers=admin_headers,
        )
    client.post(
        f"/api/inventory/products/{pid}/demand",
        json={"period_type": "daily", "quantity_consumed": 10, "recorded_date": today.isoformat()},
        headers=admin_headers,
    )
    client.post(
        f"/api/inventory/products/{pid}/demand",
        json={"period_type": "daily", "quantity_consumed": 10, "recorded_date": today.isoformat()},
        headers=admin_headers,
    )

    hist = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert hist["forecast"]["avg_daily_demand"] == 20.0
    assert any(pt.get("is_projected") for pt in hist["stock_trend"])

    # Cannot create incoming shipment from recommendation before Admin approves it
    dash = client.get("/api/inventory/dashboard").get_json()
    rec = next(r for r in dash["recommendations"] if r["product_id"] == pid and r["status"] == "pending")
    before_approve = client.post(f"/api/inventory/recommendations/{rec['id']}/create-shipment", headers=admin_headers)
    assert before_approve.status_code == 400

    # Approve -> Dispatch Incoming Shipment with explicit origin, destination & driver -> Deliver -> Inventory replenished!
    assert client.post(f"/api/inventory/recommendations/{rec['id']}/approve", headers=admin_headers).status_code == 200
    ship_resp = client.post(
        f"/api/inventory/recommendations/{rec['id']}/create-shipment",
        json={
            "origin": "Delhi",
            "destination": "Karnataka",
            "driver_id": 1,
            "quantity": rec["recommended_qty"],
        },
        headers=admin_headers,
    )
    assert ship_resp.status_code == 201
    created_ship = ship_resp.get_json()["shipment"]
    tracking_id = created_ship["tracking_id"]
    assert created_ship["driver_id"] == 1
    assert created_ship["origin"] == "Delhi"
    assert created_ship["destination"] == "Karnataka"
    assert created_ship["assignment_status"] == "Awaiting Driver Acceptance"
    assert ship_resp.get_json()["recommendation"]["status"] == "ordered"

    # Ask AI about incoming shipments
    ai_in = client.post("/api/inventory/assistant/ask", json={"question": "Are any incoming shipments on the way?"})
    assert ai_in.status_code == 200
    assert tracking_id in ai_in.get_json()["answer"]

    # Mark incoming shipment Delivered -> stock increases by recommended_qty
    client.patch(
        f"/api/shipments/{tracking_id}/status",
        json={"status": "Delivered", "location": "Scranton, PA Warehouse"},
        headers=admin_headers,
    )
    final_hist = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert final_hist["inventory"]["available_stock"] == 30 + rec["recommended_qty"]


def test_damaged_stock_removal_and_delete_product(client, admin_headers, socket_client):
    prod = client.post(
        "/api/inventory/products",
        json={
            "name": "Damaged Test Paper",
            "sku": "DM-DMG-01",
            "category": "Paper",
            "unit": "packs",
            "available_stock": 80,
            "minimum_threshold": 50,
            "safety_stock": 20,
        },
        headers=admin_headers,
    ).get_json()["product"]
    pid = prod["id"]

    socket_client.get_received()
    # Write off 40 damaged packs -> stock drops to 40 (< min 50 -> low_stock_alert) WITHOUT adding demand history
    dmg = client.post(
        f"/api/inventory/products/{pid}/transactions",
        json={"transaction_type": "damaged", "quantity": 40, "notes": "Water leak in bay 2"},
        headers=admin_headers,
    )
    assert dmg.status_code == 201
    assert dmg.get_json()["inventory"]["available_stock"] == 40
    assert dmg.get_json()["low_stock_alert"]["risk_level"] == "High"

    hist = client.get(f"/api/inventory/products/{pid}/history").get_json()
    assert len(hist["demand_history"]) == 0
    assert any(tx["transaction_type"] == "damaged" for tx in hist["transactions"])
    assert any(e["name"] == "low_stock_alert" for e in socket_client.get_received())

    # Unauthenticated delete blocked (401); Admin delete succeeds (200)
    assert client.delete(f"/api/inventory/products/{pid}").status_code == 401
    del_resp = client.delete(f"/api/inventory/products/{pid}", headers=admin_headers)
    assert del_resp.status_code == 200
    assert client.get(f"/api/inventory/products/{pid}/history").status_code == 404


def test_healthy_stock_above_threshold_does_not_trigger_false_low_stock_alert(client, admin_headers):
    supplier = _create_supplier(client, admin_headers, name="Healthy Mill", lead_time=3)
    resp = client.post(
        "/api/inventory/products",
        json={
            "name": "Healthy Envelopes",
            "sku": "DM-HLT-79",
            "category": "Stationery",
            "unit": "packs",
            "supplier_id": supplier["id"],
            "available_stock": 79,
            "minimum_threshold": 50,
            "safety_stock": 3,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201
    assert "low_stock_alert" not in resp.get_json()

    # Single day demand of 10/day -> 7.9 days left (> 3d lead time + buffer) -> stays Low risk, no alert
    pid = resp.get_json()["product"]["id"]
    d_resp = client.post(
        f"/api/inventory/products/{pid}/demand",
        json={"period_type": "daily", "quantity_consumed": 10, "recorded_date": date.today().isoformat()},
        headers=admin_headers,
    )
    assert d_resp.status_code == 201
    body = d_resp.get_json()
    assert body["forecast"]["risk_level"] == "Low"
    assert body["forecast"]["needs_restock"] is False
    assert "low_stock_alert" not in body
