from datetime import date

from flask import Blueprint, render_template
from flask_login import login_required
from sqlalchemy import func, or_

from app import db
from app.models import HallStockItem
from app.services.materials_inventory import get_dashboard_stats

materials_main_bp = Blueprint("materials_main", __name__, url_prefix="/materials")


def _hall_totals() -> dict:
    """KG, rolls and item count per hall (In Hall / Machine Hall) for the dashboard notes.

    One grouped read-only query; items with nothing left are not counted.
    """
    kg = func.coalesce(HallStockItem.kg, 0)
    rolls = func.coalesce(HallStockItem.rolls_left, 0)
    rows = (
        db.session.query(HallStockItem.location, func.count(HallStockItem.id), func.sum(kg), func.sum(rolls))
        .filter(or_(kg > 0, rolls > 0))
        .group_by(HallStockItem.location)
        .all()
    )
    totals = {
        loc: {"items": 0, "kg": 0.0, "rolls": 0.0}
        for loc in (HallStockItem.LOCATION_IN_HALL, HallStockItem.LOCATION_MACHINE)
    }
    for location, items, kg_sum, roll_sum in rows:
        if location in totals:
            totals[location] = {"items": int(items or 0), "kg": float(kg_sum or 0), "rolls": float(roll_sum or 0)}
    return totals


@materials_main_bp.route("/")
@login_required
def dashboard():
    stats = get_dashboard_stats(date.today())
    return render_template(
        "materials/dashboard.html",
        stats=stats,
        hall=_hall_totals(),
        today=date.today(),
    )
