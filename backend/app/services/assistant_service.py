"""Agentic AI Inventory Assistant with explainable reasoning and admin approval gates."""

import logging
import os

from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.product import Product
from app.models.restock_recommendation import RestockRecommendation
from app.models.shipment import Shipment
from app.models.user import utc_now
from app.services.forecasting_service import calculate_forecast
from app.services.shipment_service import DatabaseError, NotFoundError
from app.utils.validators import ValidationError

logger = logging.getLogger(__name__)


def _severity_rank(risk: str) -> int:
    return {"High": 0, "Medium": 1, "Low": 2}.get(risk, 3)


def generate_inventory_briefing() -> dict:
    """Analyze live inventory + recommendations and produce an actionable executive briefing."""
    try:
        products = Product.query.order_by(Product.name.asc()).all()
        forecasts = [calculate_forecast(p) for p in products if p.inventory]
        forecasts.sort(
            key=lambda f: (
                _severity_rank(f["risk_level"]),
                f["days_remaining"] if f["days_remaining"] is not None else 9999.0,
            )
        )

        urgent = [f for f in forecasts if f["risk_level"] == "High"]
        watch = [f for f in forecasts if f["risk_level"] == "Medium"]
        insufficient = [f for f in forecasts if f["forecast_confidence"] == "insufficient"]

        pending_recs = (
            RestockRecommendation.query.filter_by(status="pending")
            .order_by(RestockRecommendation.created_at.desc())
            .all()
        )

        lines = []
        if urgent:
            urgent_names = ", ".join(
                f"{f['product_name']} ({f['current_stock']} {f['unit']}, "
                f"{'~' + str(f['days_remaining']) + 'd left' if f['days_remaining'] is not None else 'below threshold'})"
                for f in urgent
            )
            lines.append(f"URGENT ATTENTION ({len(urgent)} High-Risk): {urgent_names}.")
        else:
            lines.append("No High-Risk stock shortages detected right now.")

        if watch:
            watch_names = ", ".join(f"{f['product_name']} (~{f['days_remaining']}d)" for f in watch)
            lines.append(f"WATCHLIST ({len(watch)} Medium-Risk): {watch_names}.")

        if insufficient:
            ins_names = ", ".join(f["product_name"] for f in insufficient)
            lines.append(
                f"DATA GAPS ({len(insufficient)}): {ins_names} lack enough consumption logs for a statistical forecast."
            )

        if pending_recs:
            lines.append(
                f"ACTION REQUIRED: {len(pending_recs)} restock recommendation(s) await explicit Administrator approval before any supplier order is confirmed."
            )

        return {
            "summary": " ".join(lines),
            "urgent_products": urgent,
            "medium_risk_products": watch,
            "insufficient_data_products": insufficient,
            "pending_recommendations": [r.to_dict() for r in pending_recs],
        }
    except SQLAlchemyError as exc:
        logger.exception("Database error generating AI inventory briefing.")
        raise DatabaseError("Unable to analyze inventory data.") from exc


def _optional_gemini_polish(question: str, grounded_answer: str, briefing: dict) -> str:
    """Optionally polish grounded facts via Gemini if GEMINI_API_KEY is configured."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return grounded_answer
    try:
        import google.generativeai as genai  # optional enhancement

        genai.configure(api_key=api_key)
        model = genai.GenerativeModel("gemini-1.5-flash")
        prompt = (
            "You are the Dunder Mifflin Inventory AI Assistant. "
            "Rewrite or clarify the grounded facts below to directly answer the user's question. "
            "NEVER invent numbers, dates, or claim orders were auto-placed. "
            "Always remind that administrator approval is required before placing orders.\n\n"
            f"User Question: {question}\n"
            f"Grounded Facts: {grounded_answer}\n"
            f"Briefing Summary: {briefing['summary']}"
        )
        response = model.generate_content(prompt)
        text = (getattr(response, "text", "") or "").strip()
        return text or grounded_answer
    except Exception:
        return grounded_answer


def answer_inventory_question(question: str) -> dict:
    """Answer natural-language inventory, shortage, and reorder questions using live DB facts."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValidationError("Please enter a question for the inventory assistant.")

    briefing = generate_inventory_briefing()
    q_lower = clean_q.lower()

    # Check if user is asking about a specific product
    products = Product.query.all()
    matched = [
        p for p in products
        if p.name.lower() in q_lower or p.sku.lower() in q_lower
    ]

    if matched:
        explanations = []
        for p in matched:
            if not p.inventory:
                continue
            f = calculate_forecast(p)
            explanations.append(
                f"{p.name} ({p.sku}): {f['explanation']}\n"
                f"Note: Administrator approval is required before confirming any reorder."
            )
        answer = "\n\n".join(explanations)
    elif any(k in q_lower for k in ("incoming", "shipment", "delivery", "en route", "transit", "on the way")):
        incoming_ships = (
            Shipment.query.filter(
                Shipment.shipment_type == "incoming",
                Shipment.current_status != "Delivered",
            )
            .order_by(Shipment.updated_at.desc())
            .all()
        )
        if not incoming_ships:
            answer = "No incoming restock shipments are currently in transit. " + briefing["summary"]
        else:
            bullets = [
                f"- {s.tracking_id}: {s.quantity} units of {s.product_name} ({s.current_status} at {s.current_location})"
                for s in incoming_ships
            ]
            answer = "Active incoming restock shipments:\n" + "\n".join(bullets)
    elif any(k in q_lower for k in ("urgent", "critical", "first", "priority", "high risk", "run out", "shortage", "plan")):
        urgent = briefing["urgent_products"]
        if not urgent:
            answer = "No products are currently at High shortage risk. " + briefing["summary"]
        else:
            bullets = [
                f"- {f['product_name']}: {f['explanation']}"
                for f in urgent
            ]
            answer = "Products requiring urgent attention:\n" + "\n".join(bullets)
    elif any(k in q_lower for k in ("reorder", "order", "recommend", "approve", "how much", "quantity")):
        pending = briefing["pending_recommendations"]
        if not pending:
            answer = "There are currently no pending restock recommendations requiring approval."
        else:
            bullets = [
                f"- {r['product_name']}: Recommend {r['recommended_qty']} {r['unit']} from {r['supplier_name']} "
                f"(Risk: {r['risk_level']}, Order by: {r['order_by_date'] or 'Immediately'}). Reason: {r['explanation']}"
                for r in pending
            ]
            answer = (
                "Pending restock recommendations (require Administrator approval before ordering):\n"
                + "\n".join(bullets)
            )
    else:
        answer = briefing["summary"]

    final_answer = _optional_gemini_polish(clean_q, answer, briefing)
    return {
        "question": clean_q,
        "answer": final_answer,
        "briefing": briefing,
    }


def decide_recommendation(rec_id: int, action: str, user_id: int) -> dict:
    """Require explicit administrator approval or dismissal on a restock recommendation."""
    clean_action = (action or "").strip().lower()
    if clean_action not in ("approve", "dismiss"):
        raise ValidationError("Action must be 'approve' or 'dismiss'.")

    try:
        rec = db.session.get(RestockRecommendation, rec_id)
        if not rec:
            raise NotFoundError(f"Recommendation #{rec_id} not found.")
        if rec.status != "pending":
            raise ValidationError(f"Recommendation #{rec_id} has already been {rec.status}.")

        rec.status = "approved" if clean_action == "approve" else "dismissed"
        rec.approved_by = user_id
        rec.approved_at = utc_now()
        db.session.commit()
        db.session.refresh(rec)
        return rec.to_dict()
    except (NotFoundError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error updating recommendation #%s", rec_id)
        raise DatabaseError("Unable to update recommendation status.") from exc
