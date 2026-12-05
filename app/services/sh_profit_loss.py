import json
from datetime import date, timedelta
from typing import Optional

from app import db
from app.models import ShProfitLossRecord
from app.services.sh_bank import filter_by_bank, get_current_sh_bank


def line_total(quantity: float, rate: float) -> float:
    if not quantity or not rate:
        return 0.0
    return float(quantity) * float(rate)


def compute_profit_loss(
    purchase_kg: float,
    purchase_rate_per_kg: float,
    sold_kg: float,
    sold_rate_per_kg: float,
    extra_charges_total: float = 0.0,
) -> dict:
    """Profit = sold total − purchase total; extra charges are then taken off it.

    profit_amount / loss_amount are the FINAL figures (after the charges), so every
    total, summary and PDF that adds them up shows the final profit.
    """
    purchase_total = line_total(purchase_kg, purchase_rate_per_kg)
    sold_total = line_total(sold_kg, sold_rate_per_kg)
    charges = round(float(extra_charges_total or 0), 2)
    net = sold_total - purchase_total - charges
    if net >= 0:
        return {
            "purchase_total": purchase_total,
            "sold_total": sold_total,
            "extra_charges_total": charges,
            "profit_amount": net,
            "loss_amount": 0.0,
        }
    return {
        "purchase_total": purchase_total,
        "sold_total": sold_total,
        "extra_charges_total": charges,
        "profit_amount": 0.0,
        "loss_amount": abs(net),
    }


def parse_extra_charges(form) -> list[dict]:
    """Read the repeated charge_label / charge_amount fields; blank lines are skipped."""
    labels = form.getlist("charge_label")
    amounts = form.getlist("charge_amount")
    charges = []
    for index in range(max(len(labels), len(amounts))):
        label = (labels[index] if index < len(labels) else "").strip()
        raw = (amounts[index] if index < len(amounts) else "").strip().replace(",", "")
        if not label and not raw:
            continue
        if not raw:
            raise ValueError(f"Enter the amount for the extra charge \"{label}\".")
        try:
            amount = float(raw)
        except ValueError:
            raise ValueError(f"Extra charge amount \"{raw}\" is not a number.") from None
        if amount <= 0:
            raise ValueError("Extra charge amounts must be greater than zero.")
        charges.append({"label": label[:120] or "Extra charge", "amount": round(amount, 2)})
    return charges


def broker_choices(current: Optional[str] = None) -> dict:
    """Broker options for a form: DT, Akram, Awais — plus the record's own old broker
    (Hamas Broker) when editing a record that still has it."""
    labels = ShProfitLossRecord.BROKER_LABELS
    choices = {key: labels[key] for key in ShProfitLossRecord.BROKER_CHOICES}
    if current and current not in choices and current in labels:
        choices[current] = f"{labels[current]} (old)"
    return choices


def parse_broker(raw: str, current: Optional[str] = None) -> str:
    broker = (raw or "").strip().lower()
    if broker not in broker_choices(current):
        names = ", ".join(ShProfitLossRecord.BROKER_LABELS[k] for k in ShProfitLossRecord.BROKER_CHOICES)
        raise ValueError(f"Select who purchased the stock: {names}.")
    return broker


def build_record_from_form(form, current_broker: Optional[str] = None) -> dict:
    material_name = form.get("material_name", "").strip()
    size = form.get("size", "").strip()
    record_date = form.get("record_date")
    broker = parse_broker(form.get("broker"), current_broker)
    notes = form.get("notes", "").strip()

    purchase_kg = form.get("purchase_kg", type=float)
    purchase_rate = form.get("purchase_rate_per_kg", type=float)
    sold_kg = form.get("sold_kg", type=float)
    sold_rate = form.get("sold_rate_per_kg", type=float)

    if not record_date:
        raise ValueError("Date is required.")
    if not material_name:
        raise ValueError("Material name is required.")
    if not purchase_kg or purchase_kg <= 0:
        raise ValueError("Quantity purchased (KG) must be greater than zero.")
    if not purchase_rate or purchase_rate <= 0:
        raise ValueError("Purchase rate per KG must be greater than zero.")
    if not sold_kg or sold_kg <= 0:
        raise ValueError("Total sold (KG) must be greater than zero.")
    if not sold_rate or sold_rate <= 0:
        raise ValueError("Sold rate per KG must be greater than zero.")

    charges = parse_extra_charges(form)
    amounts = compute_profit_loss(
        purchase_kg, purchase_rate, sold_kg, sold_rate, sum(c["amount"] for c in charges)
    )
    return {
        "extra_charges": json.dumps(charges) if charges else None,
        "record_date": record_date,
        "material_name": material_name,
        "size": size,
        "purchase_kg": purchase_kg,
        "purchase_rate_per_kg": purchase_rate,
        "sold_kg": sold_kg,
        "sold_rate_per_kg": sold_rate,
        "broker": broker,
        "notes": notes or None,
        **amounts,
    }


def apply_record_fields(record: ShProfitLossRecord, data: dict, record_date) -> None:
    from datetime import datetime

    record.record_date = (
        record_date
        if hasattr(record_date, "year")
        else datetime.strptime(str(record_date), "%Y-%m-%d").date()
    )
    record.material_name = data["material_name"]
    record.size = data["size"]
    record.purchase_kg = data["purchase_kg"]
    record.purchase_rate_per_kg = data["purchase_rate_per_kg"]
    record.purchase_total = data["purchase_total"]
    record.sold_kg = data["sold_kg"]
    record.sold_rate_per_kg = data["sold_rate_per_kg"]
    record.sold_total = data["sold_total"]
    record.extra_charges = data["extra_charges"]
    record.extra_charges_total = data["extra_charges_total"]
    record.profit_amount = data["profit_amount"]
    record.loss_amount = data["loss_amount"]
    record.broker = data["broker"]
    record.notes = data["notes"]


def scoped_records_query():
    return filter_by_bank(ShProfitLossRecord.query, ShProfitLossRecord).order_by(
        ShProfitLossRecord.record_date.desc(), ShProfitLossRecord.id.desc()
    )


def get_broker_summaries(records: list[ShProfitLossRecord]) -> dict:
    """One bucket per broker: DT, Akram, Awais always; old Hamas Broker only if used.

    DT buckets also total the Hamas / T / D shares of each record's profit.
    """
    labels = ShProfitLossRecord.BROKER_LABELS

    def bucket(key: str) -> dict:
        return {
            "label": labels.get(key, key) + (" (old)" if key == ShProfitLossRecord.BROKER_HAMAS else ""),
            "short": labels.get(key, key).split(" ")[0],
            "chip": ShProfitLossRecord.BROKER_CHIPS.get(key, "chip-gray"),
            "profit": 0.0,
            "loss": 0.0,
            "charges": 0.0,
            "count": 0,
            "shares": [],
        }

    summary = {key: bucket(key) for key in ShProfitLossRecord.BROKER_CHOICES}
    for record in records:
        item = summary.get(record.broker)
        if item is None:
            if record.broker not in labels:
                continue
            item = summary[record.broker] = bucket(record.broker)
        item["profit"] += float(record.profit_amount or 0)
        item["loss"] += float(record.loss_amount or 0)
        item["charges"] += record.charges_total
        item["count"] += 1
        for share in record.profit_shares:
            match = next((s for s in item["shares"] if s["name"] == share["name"]), None)
            if match is None:
                match = dict(share, amount=0.0)
                item["shares"].append(match)
            match["amount"] = round(match["amount"] + share["amount"], 2)
    return summary


def old_broker_records(records: list[ShProfitLossRecord]) -> list[ShProfitLossRecord]:
    """Records still under the old Hamas Broker (can be moved to DT)."""
    return [r for r in records if r.broker == ShProfitLossRecord.BROKER_HAMAS]


def shares_text(record: ShProfitLossRecord, sep: str = " · ") -> str:
    return sep.join(f"{s['name']} {s['amount']:,.2f}" for s in record.profit_shares)


def get_dashboard_stats(today: date) -> dict:
    month_start = today.replace(day=1)
    query = scoped_records_query()
    all_records = query.all()
    # Same rows and order as query.filter(record_date >= month_start) — without a 2nd query.
    month_records = [r for r in all_records if r.record_date >= month_start]

    month_profit = sum(float(r.profit_amount or 0) for r in month_records)
    month_loss = sum(float(r.loss_amount or 0) for r in month_records)
    total_profit = sum(float(r.profit_amount or 0) for r in all_records)
    total_loss = sum(float(r.loss_amount or 0) for r in all_records)

    broker_summaries = get_broker_summaries(all_records)
    bank = get_current_sh_bank()

    return {
        "month_label": month_start.strftime("%B %Y"),
        "month_profit": month_profit,
        "month_loss": month_loss,
        "month_net": month_profit - month_loss,
        "month_count": len(month_records),
        "total_profit": total_profit,
        "total_loss": total_loss,
        "total_net": total_profit - total_loss,
        "record_count": len(all_records),
        "broker_summaries": broker_summaries,
        "recent_records": all_records[:10],
        "latest_record": all_records[0] if all_records else None,
        "current_bank": bank,
    }


def get_profit_loss_pdf_rows(broker: Optional[str] = None) -> list[dict]:
    query = scoped_records_query()
    if broker:
        query = query.filter(ShProfitLossRecord.broker == broker)
    rows = []
    for record in query.all():
        rows.append(
            {
                "date": record.record_date.strftime("%d-%m-%Y"),
                "material": record.material_name,
                "size": record.size or "—",
                "purchase_kg": f"{record.purchase_kg:,.1f}",
                "purchase_rate": f"{record.purchase_rate_per_kg:,.2f}",
                "purchase_total": f"{record.purchase_total:,.2f}",
                "sold_kg": f"{record.sold_kg:,.1f}",
                "sold_rate": f"{record.sold_rate_per_kg:,.2f}",
                "sold_total": f"{record.sold_total:,.2f}",
                "before_charges": f"{record.profit_before_charges:,.2f}",
                "charges": f"{record.charges_total:,.2f}" if record.charges_total else "—",
                "profit": f"{record.profit_amount:,.2f}" if record.profit_amount else "—",
                "loss": f"{record.loss_amount:,.2f}" if record.loss_amount else "—",
                "broker": record.broker_label,
                "shares": shares_text(record, " / ") or "—",
                "notes": record.notes or "—",
            }
        )
    return rows
