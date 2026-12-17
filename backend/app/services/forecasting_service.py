"""Transparent statistical forecasting, shortage risk, and reorder quantity calculations."""

import math
from datetime import date, datetime, timedelta, timezone

from app.extensions import db
from app.models.restock_recommendation import RestockRecommendation
from app.models.user import utc_now

MIN_RELIABLE_HISTORY_POINTS = 3
MOVING_AVERAGE_WINDOW = 7
REPLENISHMENT_CYCLE_DAYS = 7


def _today_utc() -> date:
    return datetime.now(timezone.utc).date()


def calculate_forecast(product) -> dict:
    """Compute moving-average demand, days remaining, risk level, and reorder recommendation.

    Explicitly reports `forecast_confidence` (`sufficient`, `limited`, or `insufficient`)
    and never claims high precision when historical demand data is missing or sparse.
    """
    inventory = product.inventory
    supplier = product.supplier
    lead_time_days = supplier.lead_time_days if supplier else 3
    current_stock = inventory.available_stock if inventory else 0
    min_threshold = inventory.minimum_threshold if inventory else 50
    safety_stock = inventory.safety_stock if inventory else 30

    records = sorted(product.demand_records, key=lambda r: (r.recorded_date, r.id))
    history_count = len(records)
    has_simulated = any(r.is_simulated for r in records)

    # Aggregate consumption per calendar date so multiple dispatches on one day sum cleanly
    daily_totals_by_date: dict[date, float] = {}
    for rec in records:
        d_key = rec.recorded_date
        daily_totals_by_date[d_key] = daily_totals_by_date.get(d_key, 0.0) + rec.daily_equivalent()
    aggregated_dates = sorted(daily_totals_by_date.keys())
    aggregated_rates = [daily_totals_by_date[d] for d in aggregated_dates]

    # 1. Determine average daily consumption using moving averages
    if len(aggregated_rates) >= MIN_RELIABLE_HISTORY_POINTS:
        window = aggregated_rates[-MOVING_AVERAGE_WINDOW:]
        avg_daily_demand = sum(window) / len(window)
        forecast_confidence = "sufficient"
        demand_source = f"{len(window)}-day moving average from demand history"
    elif len(aggregated_rates) > 0:
        avg_daily_demand = sum(aggregated_rates) / len(aggregated_rates)
        forecast_confidence = "limited"
        demand_source = f"limited sample ({len(aggregated_rates)} day(s)); moving average is preliminary"
    elif inventory and inventory.daily_demand_target and inventory.daily_demand_target > 0:
        avg_daily_demand = float(inventory.daily_demand_target)
        forecast_confidence = "limited"
        demand_source = "configured daily demand target (no historical consumption logs yet)"
    elif inventory and inventory.weekly_demand_target and inventory.weekly_demand_target > 0:
        avg_daily_demand = float(inventory.weekly_demand_target) / 7.0
        forecast_confidence = "limited"
        demand_source = "configured weekly demand target / 7 (no historical consumption logs yet)"
    else:
        avg_daily_demand = 0.0
        forecast_confidence = "insufficient"
        demand_source = "insufficient historical demand data"

    avg_daily_demand = round(avg_daily_demand, 2)
    today = _today_utc()

    # 2. Estimate days remaining and expected shortage date
    if avg_daily_demand > 0:
        days_remaining = round(current_stock / avg_daily_demand, 1)
        expected_shortage_date = today + timedelta(days=int(math.floor(days_remaining)))
    else:
        days_remaining = None
        expected_shortage_date = None

    # 3. Classify shortage risk (High, Medium, Low) using AI/statistical lead-time analysis
    lead_time_demand = avg_daily_demand * lead_time_days
    reorder_point = round(lead_time_demand + safety_stock, 1)

    if current_stock <= min_threshold or current_stock <= safety_stock or (
        days_remaining is not None and days_remaining <= lead_time_days
    ):
        risk_level = "High"
    elif days_remaining is not None and (
        (forecast_confidence == "sufficient" and (days_remaining <= (lead_time_days + 2) or current_stock <= reorder_point))
        or (forecast_confidence == "limited" and days_remaining <= (lead_time_days + 1))
    ):
        risk_level = "Medium"
    else:
        risk_level = "Low"

    # 4. Compute reorder point, order-by date, and recommended reorder quantity
    needs_restock = risk_level in ("High", "Medium") or current_stock <= min_threshold

    if needs_restock:
        if avg_daily_demand > 0:
            cycle_demand = avg_daily_demand * REPLENISHMENT_CYCLE_DAYS
            target_stock = max(
                float(min_threshold + safety_stock),
                lead_time_demand + cycle_demand + safety_stock,
            )
            recommended_qty = max(0, int(math.ceil(target_stock - current_stock)))
            buffer_days = max(0, int(math.floor(days_remaining - lead_time_days)))
            order_by_date = today + timedelta(days=buffer_days)
        else:
            # Fallback when stock is below threshold but demand history is missing
            target_stock = float(min_threshold + safety_stock)
            recommended_qty = max(0, int(math.ceil(target_stock - current_stock)))
            order_by_date = today if current_stock <= min_threshold else None
    else:
        recommended_qty = 0
        order_by_date = None

    # 5. Build transparent human-readable explanation
    unit = product.unit or "units"
    if forecast_confidence == "insufficient":
        if current_stock <= min_threshold:
            explanation = (
                f"Stock ({current_stock} {unit}) is at or below minimum threshold ({min_threshold} {unit}). "
                f"Historical demand data is insufficient to predict exact shortage date; recommend restoring "
                f"to minimum + safety stock (+{recommended_qty} {unit})."
            )
        else:
            explanation = (
                f"Insufficient historical demand data to forecast shortage date for {product.name}. "
                f"Current stock is {current_stock} {unit} (minimum threshold: {min_threshold} {unit})."
            )
    else:
        shortage_str = expected_shortage_date.isoformat() if expected_shortage_date else "N/A"
        order_str = (
            "immediately"
            if order_by_date and order_by_date <= today
            else (f"by {order_by_date.isoformat()}" if order_by_date else "when needed")
        )
        if recommended_qty > 0:
            explanation = (
                f"{risk_level} shortage risk ({demand_source}): current stock {current_stock} {unit} "
                f"at {avg_daily_demand:.1f} {unit}/day will last ~{days_remaining} days "
                f"(expected shortage: {shortage_str}). With {lead_time_days}d supplier lead time "
                f"(lead-time demand {lead_time_demand:.0f}) + {safety_stock} safety stock, "
                f"reorder point is {reorder_point:.0f} {unit}. Recommend ordering {recommended_qty} {unit} {order_str}."
            )
        else:
            explanation = (
                f"Low risk ({demand_source}): {current_stock} {unit} covers ~{days_remaining} days "
                f"at {avg_daily_demand:.1f} {unit}/day (reorder point: {reorder_point:.0f} {unit})."
            )

    return {
        "product_id": product.id,
        "product_name": product.name,
        "sku": product.sku,
        "category": product.category,
        "unit": unit,
        "supplier_id": supplier.id if supplier else None,
        "supplier_name": supplier.name if supplier else "Unassigned Supplier",
        "lead_time_days": lead_time_days,
        "current_stock": current_stock,
        "minimum_threshold": min_threshold,
        "safety_stock": safety_stock,
        "avg_daily_demand": avg_daily_demand,
        "reorder_point": reorder_point,
        "days_remaining": days_remaining,
        "expected_shortage_date": expected_shortage_date.isoformat() if expected_shortage_date else None,
        "order_by_date": order_by_date.isoformat() if order_by_date else None,
        "risk_level": risk_level,
        "needs_restock": needs_restock and recommended_qty > 0,
        "recommended_qty": recommended_qty,
        "forecast_confidence": forecast_confidence,
        "demand_history_count": history_count,
        "has_simulated_history": has_simulated,
        "explanation": explanation,
    }


def sync_restock_recommendation(product) -> tuple[dict, RestockRecommendation | None]:
    """Recalculate forecast and create/update the product's pending RestockRecommendation."""
    forecast = calculate_forecast(product)

    pending = RestockRecommendation.query.filter_by(
        product_id=product.id,
        status="pending",
    ).first()

    if forecast["needs_restock"]:
        exp_date = (
            date.fromisoformat(forecast["expected_shortage_date"])
            if forecast["expected_shortage_date"]
            else None
        )
        ord_date = (
            date.fromisoformat(forecast["order_by_date"])
            if forecast["order_by_date"]
            else None
        )
        if not pending:
            pending = RestockRecommendation(
                product_id=product.id,
                supplier_id=forecast["supplier_id"],
                current_stock=forecast["current_stock"],
                avg_daily_demand=forecast["avg_daily_demand"],
                days_remaining=forecast["days_remaining"],
                risk_level=forecast["risk_level"],
                recommended_qty=forecast["recommended_qty"],
                order_by_date=ord_date,
                expected_shortage_date=exp_date,
                forecast_confidence=forecast["forecast_confidence"],
                explanation=forecast["explanation"],
                status="pending",
            )
            db.session.add(pending)
        else:
            pending.supplier_id = forecast["supplier_id"]
            pending.current_stock = forecast["current_stock"]
            pending.avg_daily_demand = forecast["avg_daily_demand"]
            pending.days_remaining = forecast["days_remaining"]
            pending.risk_level = forecast["risk_level"]
            pending.recommended_qty = forecast["recommended_qty"]
            pending.order_by_date = ord_date
            pending.expected_shortage_date = exp_date
            pending.forecast_confidence = forecast["forecast_confidence"]
            pending.explanation = forecast["explanation"]
            pending.updated_at = utc_now()
    elif pending:
        # Stock was replenished above reorder risk; resolve stale pending alert
        pending.status = "dismissed"
        pending.explanation = (
            f"Automatically closed: stock ({forecast['current_stock']}) is now above reorder risk."
        )
        pending.updated_at = utc_now()

    return forecast, pending
