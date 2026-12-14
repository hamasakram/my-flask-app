import json
from datetime import date, timedelta
from typing import Optional

from app import db
from app.models import ShProfitLossItem, ShProfitLossRecord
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
    return compute_from_totals(
        line_total(purchase_kg, purchase_rate_per_kg),
        line_total(sold_kg, sold_rate_per_kg),
        extra_charges_total,
    )


def compute_from_totals(purchase_total: float, sold_total: float, extra_charges_total: float = 0.0) -> dict:
    """``compute_profit_loss`` from the purchase / sold totals (all items added up)."""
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


MAX_ITEMS = 30
ITEM_FIELDS = (
    "material_name",
    "size",
    "purchase_kg",
    "purchase_rate_per_kg",
    "sold_kg",
    "sold_rate_per_kg",
)


def _join_short(values, sep: str, limit: int) -> str:
    """Distinct values in order, joined; cut to the column's length."""
    seen = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    text = sep.join(seen)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_items(form) -> list[dict]:
    """Read the repeated item fields (one line per material / size).

    Blank lines are skipped; a half-filled line is an error naming the item. Each item gets
    its own purchase / sold totals (KG × rate, same as a single record).
    """
    columns = {name: form.getlist(name) for name in ITEM_FIELDS}
    count = max(len(values) for values in columns.values())
    several = count > 1
    items = []
    for index in range(count):
        raw = {
            name: (values[index] if index < len(values) else "").strip()
            for name, values in columns.items()
        }
        if not any(raw.values()):
            continue
        prefix = f"Item {index + 1}: " if several else ""

        def number(name: str, message: str) -> float:
            text = raw[name].replace(",", "")
            try:
                value = float(text) if text else 0.0
            except ValueError:
                raise ValueError(f"{prefix}\"{raw[name]}\" is not a number.") from None
            if value <= 0:
                raise ValueError(prefix + message)
            return value

        if not raw["material_name"]:
            raise ValueError(prefix + "Material name is required.")
        purchase_kg = number("purchase_kg", "Quantity purchased (KG) must be greater than zero.")
        purchase_rate = number("purchase_rate_per_kg", "Purchase rate per KG must be greater than zero.")
        sold_kg = number("sold_kg", "Total sold (KG) must be greater than zero.")
        sold_rate = number("sold_rate_per_kg", "Sold rate per KG must be greater than zero.")
        items.append(
            {
                "material_name": raw["material_name"][:150],
                "size": raw["size"][:100],
                "purchase_kg": purchase_kg,
                "purchase_rate_per_kg": purchase_rate,
                "purchase_total": line_total(purchase_kg, purchase_rate),
                "sold_kg": sold_kg,
                "sold_rate_per_kg": sold_rate,
                "sold_total": line_total(sold_kg, sold_rate),
            }
        )
    if not items:
        raise ValueError("Add at least one item: material name, KG and rates.")
    if len(items) > MAX_ITEMS:
        raise ValueError(f"A record can have at most {MAX_ITEMS} items.")
    return items


def build_record_from_form(form, current_broker: Optional[str] = None) -> dict:
    record_date = form.get("record_date")
    broker = parse_broker(form.get("broker"), current_broker)
    notes = form.get("notes", "").strip()

    if not record_date:
        raise ValueError("Date is required.")
    items = parse_items(form)

    if len(items) == 1:
        # One item: saved exactly as before (no item rows).
        only = items[0]
        summary = {key: only[key] for key in only}
        items = []
    else:
        purchase_kg = sum(item["purchase_kg"] for item in items)
        sold_kg = sum(item["sold_kg"] for item in items)
        purchase_total = sum(item["purchase_total"] for item in items)
        sold_total = sum(item["sold_total"] for item in items)
        summary = {
            "material_name": _join_short((i["material_name"] for i in items), " + ", 150),
            "size": _join_short((i["size"] for i in items), " / ", 100),
            "purchase_kg": purchase_kg,
            # Average rates (total ÷ KG); each item keeps its own rate.
            "purchase_rate_per_kg": purchase_total / purchase_kg,
            "purchase_total": purchase_total,
            "sold_kg": sold_kg,
            "sold_rate_per_kg": sold_total / sold_kg,
            "sold_total": sold_total,
        }

    charges = parse_extra_charges(form)
    amounts = compute_from_totals(
        summary["purchase_total"], summary["sold_total"], sum(c["amount"] for c in charges)
    )
    return {
        "extra_charges": json.dumps(charges) if charges else None,
        "record_date": record_date,
        "material_name": summary["material_name"],
        "size": summary["size"],
        "purchase_kg": summary["purchase_kg"],
        "purchase_rate_per_kg": summary["purchase_rate_per_kg"],
        "sold_kg": summary["sold_kg"],
        "sold_rate_per_kg": summary["sold_rate_per_kg"],
        "broker": broker,
        "notes": notes or None,
        "items": items,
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
    # Item rows only for 2+ items; going back to one item removes them (delete-orphan).
    record.items = [
        ShProfitLossItem(position=position, **item)
        for position, item in enumerate(data.get("items") or [])
    ]


def scoped_records_query(with_items: bool = False):
    query = filter_by_bank(ShProfitLossRecord.query, ShProfitLossRecord).order_by(
        ShProfitLossRecord.record_date.desc(), ShProfitLossRecord.id.desc()
    )
    if with_items:
        # Pages that list each record's items load them in one extra query.
        from sqlalchemy.orm import selectinload

        query = query.options(selectinload(ShProfitLossRecord.items))
    return query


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
