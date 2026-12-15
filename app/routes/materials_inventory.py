from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models import HallStockItem, HallStockMovement, HallStockPurchase, Material, MaterialTransaction
from app.services.hall_stock import (
    add_or_increase_stock,
    list_items,
    list_movements,
    parse_stock_fields,
    record_machine_usage,
    return_to_in_hall,
    transfer_to_machine_hall,
    undo_machine_usage,
    undo_return,
    undo_transfer,
    update_item_fields,
)
from app.services.hall_purchases import (
    LOCATIONS as PURCHASE_LOCATIONS,
    delete_purchase,
    detach_item,
    list_purchases,
    parse_optional_date,
    record_purchase,
    summarize,
    supplier_names,
)
from app.services.hall_stock_pdf import generate_hall_stock_pdf
from app.services.inventory import log_audit
from app.services.materials_inventory import (
    calculate_live_stock,
    calculate_used_from_left,
    create_material,
    ensure_production_job,
    get_current_stock,
    get_material_options,
    list_materials,
    list_production_job_names,
    parse_stock_left_usage_fields,
)

materials_bp = Blueprint("materials", __name__, url_prefix="/materials/inventory")


def require_edit_access():
    if not current_user.can_edit():
        abort(403)


@materials_bp.route("/materials", methods=["GET", "POST"])
@login_required
def materials_list():
    if request.method == "POST":
        require_edit_access()
        category = request.form.get("category", "").strip()
        material_name = request.form.get("material_name", "").strip()
        size = request.form.get("size", "").strip()
        micron = request.form.get("micron", "").strip()
        initial_kg = request.form.get("left_kg", type=float)
        if initial_kg is None:
            initial_kg = request.form.get("initial_kg", type=float) or 0

        try:
            material = create_material(category, material_name, size, micron, initial_kg)
            log_audit(
                current_user.id,
                "CREATE",
                "Material",
                material.id,
                f"Material added: {material.display_name} ({initial_kg:.1f} kg left)",
            )
            db.session.commit()
            flash(f"Material '{material.display_name}' added.", "success")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("materials.materials_list"))

    # calculate_live_stock lists every material in list_materials() order: no second query.
    stock_rows = calculate_live_stock()
    materials = [item["material"] for item in stock_rows]
    live_stock = {item["material"].id: item["current"] for item in stock_rows}
    return render_template(
        "materials/materials.html", materials=materials, live_stock=live_stock
    )


@materials_bp.route("/stock-in", methods=["GET", "POST"])
@login_required
def stock_in():
    if request.method == "POST":
        require_edit_access()
        material_id = request.form.get("material_id", type=int)
        quantity = request.form.get("quantity", type=float)
        transaction_date = request.form.get("transaction_date")
        notes = request.form.get("notes", "").strip()

        if not material_id or not quantity or quantity <= 0 or not transaction_date:
            flash("Material, quantity (kg), and date are required.", "danger")
            return redirect(url_for("materials.stock_in"))

        material = db.session.get(Material, material_id)
        if not material:
            flash("Invalid material.", "danger")
            return redirect(url_for("materials.stock_in"))

        parsed_date = datetime.strptime(transaction_date, "%Y-%m-%d").date()
        txn = MaterialTransaction(
            company_id=material.company_id,
            material_id=material.id,
            transaction_type=MaterialTransaction.TRANSACTION_STOCK_IN,
            quantity=quantity,
            transaction_date=parsed_date,
            notes=notes,
            created_by_id=current_user.id,
        )
        db.session.add(txn)
        db.session.flush()
        log_audit(
            current_user.id,
            "CREATE",
            "MaterialTransaction",
            txn.id,
            f"Stock In {quantity} kg of {material.display_name}",
        )
        db.session.commit()
        flash(f"Stock In recorded: {quantity} kg of '{material.display_name}'.", "success")
        return redirect(url_for("materials.stock_in"))

    recent = (
        MaterialTransaction.query.filter_by(
            transaction_type=MaterialTransaction.TRANSACTION_STOCK_IN
        )
        .order_by(MaterialTransaction.transaction_date.desc(), MaterialTransaction.id.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "materials/stock_in.html", materials=list_materials(), recent=recent
    )


@materials_bp.route("/stock-left", methods=["GET", "POST"])
@login_required
def stock_left():
    if request.method == "POST":
        require_edit_access()
        material_id = request.form.get("material_id", type=int)
        quantity_left = request.form.get("quantity_left", type=float)
        transaction_date = request.form.get("transaction_date")
        notes = request.form.get("notes", "").strip()
        usage_fields = parse_stock_left_usage_fields(request.form)
        where_used = usage_fields["where_used"]

        if (
            material_id is None
            or quantity_left is None
            or quantity_left < 0
            or not transaction_date
        ):
            flash("Material, stock left (kg), and date are required.", "danger")
            return redirect(url_for("materials.stock_left"))

        material = db.session.get(Material, material_id)
        if not material:
            flash("Invalid material.", "danger")
            return redirect(url_for("materials.stock_left"))

        try:
            quantity_used = calculate_used_from_left(material.id, quantity_left)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("materials.stock_left"))

        if quantity_used <= 0:
            flash("No stock was used — left quantity matches current stock.", "info")
            return redirect(url_for("materials.stock_left"))

        parsed_date = datetime.strptime(transaction_date, "%Y-%m-%d").date()
        ensure_production_job(where_used)
        txn = MaterialTransaction(
            company_id=material.company_id,
            material_id=material.id,
            transaction_type=MaterialTransaction.TRANSACTION_STOCK_LEFT,
            quantity=quantity_used,
            quantity_left=quantity_left,
            where_used=where_used,
            used_in_printing=usage_fields["used_in_printing"],
            used_in_lamination=usage_fields["used_in_lamination"],
            printing_production=usage_fields["printing_production"],
            lamination_production=usage_fields["lamination_production"],
            transaction_date=parsed_date,
            notes=notes,
            created_by_id=current_user.id,
        )
        db.session.add(txn)
        db.session.flush()
        log_audit(
            current_user.id,
            "CREATE",
            "MaterialTransaction",
            txn.id,
            f"Stock Left {quantity_left} kg ({quantity_used} kg used) of {material.display_name}",
        )
        db.session.commit()
        flash(
            f"Stock Left recorded: {quantity_used:.1f} kg used, {quantity_left:.1f} kg remaining.",
            "success",
        )
        return redirect(url_for("materials.stock_left"))

    recent = (
        MaterialTransaction.query.filter_by(
            transaction_type=MaterialTransaction.TRANSACTION_STOCK_LEFT
        )
        .order_by(MaterialTransaction.transaction_date.desc(), MaterialTransaction.id.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "materials/stock_left.html",
        materials=list_materials(),
        recent=recent,
        job_names=list_production_job_names(),
    )


@materials_bp.route("/api/materials")
@login_required
def api_materials():
    return jsonify(get_material_options())


@materials_bp.route("/api/stock/<int:material_id>")
@login_required
def api_stock(material_id):
    material = db.session.get(Material, material_id)
    if not material:
        return jsonify({"error": "Material not found"}), 404
    return jsonify(
        {
            "current_stock": get_current_stock(material),
            "material_name": material.display_name,
        }
    )


def _save_hall_entry(location: str, redirect_endpoint: str):
    data = parse_stock_fields(request.form)
    item, created = add_or_increase_stock(location, data, current_user.id)
    db.session.flush()
    log_audit(
        current_user.id,
        "CREATE" if created else "UPDATE",
        "HallStockItem",
        item.id,
        f"{item.location_label}: {item.material_name}",
    )
    db.session.commit()
    if created:
        flash(f"{item.material_name} added to {item.location_label}.", "success")
    else:
        flash(f"Added onto existing {item.material_name} in {item.location_label}.", "success")
    _flash_job_notice(item.material_name, item.size, item.micron, item.material_type)
    return redirect(url_for(redirect_endpoint))


def _flash_job_notice(name, size, micron, material_type=""):
    """Tell the user which open Job Planning jobs this hall stock helps."""
    try:
        from app.services.print_jobs import hall_stock_job_notice

        message = hall_stock_job_notice(name, size or "", micron or "", material_type or "")
    except Exception:  # never block saving stock because of the jobs module
        db.session.rollback()
        return
    if message:
        flash(message, "info")


def _job_suggestions():
    try:
        from app.services.print_jobs import hall_material_suggestions

        return hall_material_suggestions()
    except Exception:
        db.session.rollback()
        return []


@materials_bp.route("/in-hall-stock", methods=["GET", "POST"])
@login_required
def in_hall_stock():
    if request.method == "POST":
        require_edit_access()
        action = request.form.get("action", "add")
        try:
            if action == "transfer":
                movement = transfer_to_machine_hall(request.form, current_user.id)
                db.session.flush()
                log_audit(
                    current_user.id,
                    "CREATE",
                    "HallStockMovement",
                    movement.id,
                    f"Transferred {movement.gross_kg} kg of {movement.material_name} to Machine Hall",
                )
                db.session.commit()
                flash(
                    f"Transferred {movement.gross_kg:,.3f} kg of {movement.material_name} to Machine Hall.",
                    "success",
                )
            else:
                return _save_hall_entry(HallStockItem.LOCATION_IN_HALL, "materials.in_hall_stock")
        except ValueError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("materials.in_hall_stock"))

    import re

    from app.services.hall_stock import format_roll_spec, group_rolls, load_rolls

    items = list_items(HallStockItem.LOCATION_IN_HALL)
    transfers = list_movements(HallStockMovement.TYPE_TRANSFER)

    # Page summary: material families (base film first, e.g. "LD · Natural", "OPP · Metalize").
    films = {
        "PET", "MPET", "METPET", "OPP", "BOPP", "MOPP", "CPP", "MCPP", "LD", "LDPE", "LLDPE",
        "HD", "HDPE", "PE", "PP", "NYLON", "PVC", "PEARL", "PAPER", "FOIL", "ALU",
    }
    palette = ["#2f5fb3", "#0f8a7e", "#7353ba", "#c27c0e", "#56657a", "#b8476e", "#5f8f23", "#1b87a6"]

    def family_of(item):
        mtype = (item.material_type or "").strip()
        name = (item.material_name or "").strip()
        if mtype.upper() in films:
            base, finish = mtype, name
        elif name.upper() in films:
            base, finish = name, mtype
        else:
            base, finish = (mtype, name) if mtype else (name, "")
        if finish.casefold() == base.casefold():
            finish = ""
        return base, finish

    def size_key(item):
        match = re.match(r"\s*(\d+(?:\.\d+)?)", item.size or "")
        micron = re.match(r"\s*(\d+(?:\.\d+)?)", item.micron or "")
        return (
            float(match.group(1)) if match else float("inf"),
            (item.size or "").casefold(),
            float(micron.group(1)) if micron else -1.0,
            (item.micron or "").casefold(),
        )

    families: dict[str, dict] = {}
    groups: dict[tuple, dict] = {}
    item_data = []
    for item in items:
        base, finish = family_of(item)
        fam = families.setdefault(
            base.casefold(), {"key": base.casefold(), "name": base, "kg": 0.0, "rolls": 0.0, "count": 0}
        )
        fam["kg"] += float(item.kg or 0)
        fam["rolls"] += float(item.rolls_left or 0)
        fam["count"] += 1
        group = groups.setdefault(
            (base.casefold(), finish.casefold()),
            {
                "family": base.casefold(),
                "label": f"{base} · {finish}" if finish else base,
                "items": [],
                "kg": 0.0,
                "rolls": 0.0,
            },
        )
        group["items"].append(item)
        group["kg"] += float(item.kg or 0)
        group["rolls"] += float(item.rolls_left or 0)
        item_data.append(
            {
                "id": item.id,
                "label": group["label"],
                "size": item.size or "",
                "micron": item.micron or "",
                "kg": float(item.kg or 0),
                "rolls": float(item.rolls_left or 0),
                "roll_list": item.roll_list,
            }
        )
    family_list = sorted(families.values(), key=lambda f: (-f["kg"], f["key"]))
    for index, fam in enumerate(family_list):
        fam["color"] = palette[index % len(palette)]
    family_rank = {fam["key"]: index for index, fam in enumerate(family_list)}
    group_list = sorted(groups.values(), key=lambda g: (family_rank[g["family"]], g["label"].casefold()))
    for group in group_list:
        group["items"].sort(key=size_key)
        group["color"] = families[group["family"]]["color"]
    summary = {
        "kg": sum(f["kg"] for f in family_list),
        "rolls": sum(f["rolls"] for f in family_list),
        "count": len(items),
        "families": family_list,
        "groups": group_list,
    }
    transfer_info = {}
    for movement in transfers:
        base, finish = family_of(movement)
        moved = load_rolls(movement.roll_weights)
        transfer_info[movement.id] = {
            "label": f"{base} · {finish}" if finish else base,
            "roll_spec": format_roll_spec(moved),
            "roll_groups": group_rolls(moved),
        }

    returns = list_movements(HallStockMovement.TYPE_RETURN)
    return_info = {}
    for movement in returns:
        base, finish = family_of(movement)
        moved = load_rolls(movement.roll_weights)
        return_info[movement.id] = {
            "label": f"{base} · {finish}" if finish else base,
            "roll_groups": group_rolls(moved),
        }

    return render_template(
        "materials/in_hall_stock.html",
        items=items,
        transfers=transfers,
        returns=returns,
        return_info=return_info,
        job_suggestions=_job_suggestions(),
        summary=summary,
        item_data=item_data,
        transfer_info=transfer_info,
    )


@materials_bp.route("/in-hall-stock/pdf")
@login_required
def in_hall_stock_pdf():
    output = generate_hall_stock_pdf(
        "In Hall Stock",
        list_items(HallStockItem.LOCATION_IN_HALL),
        [],
        None,  # stock only: transfers are left out of the In Hall PDF
    )
    return send_file(
        output,
        as_attachment=True,
        download_name=f"in_hall_stock_{datetime.now().strftime('%Y%m%d')}.pdf",
        mimetype="application/pdf",
    )


@materials_bp.route("/machine-hall-stock", methods=["GET", "POST"])
@login_required
def machine_hall_stock():
    if request.method == "POST":
        require_edit_access()
        action = request.form.get("action", "add")
        try:
            if action == "use":
                movement = record_machine_usage(request.form, current_user.id)
                db.session.flush()
                log_audit(
                    current_user.id,
                    "CREATE",
                    "HallStockMovement",
                    movement.id,
                    f"Used {movement.material_name} at {movement.where_used}",
                )
                db.session.commit()
                flash(f"Usage recorded for {movement.material_name}.", "success")
            elif action == "return":
                movement = return_to_in_hall(request.form, current_user.id)
                db.session.flush()
                log_audit(
                    current_user.id,
                    "CREATE",
                    "HallStockMovement",
                    movement.id,
                    f"Moved {movement.gross_kg} kg of {movement.material_name} back to In Hall",
                )
                db.session.commit()
                rolls = f" ({movement.rolls:,.2f} roll(s))" if movement.rolls else ""
                flash(
                    f"Moved {movement.gross_kg:,.3f} kg{rolls} of {movement.material_name} back to In Hall.",
                    "success",
                )
            else:
                return _save_hall_entry(
                    HallStockItem.LOCATION_MACHINE, "materials.machine_hall_stock"
                )
        except ValueError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("materials.machine_hall_stock"))

    return render_template(
        "materials/machine_hall_stock.html",
        items=list_items(HallStockItem.LOCATION_MACHINE),
        usages=list_movements(HallStockMovement.TYPE_USED),
        returns=list_movements(HallStockMovement.TYPE_RETURN),
        job_suggestions=_job_suggestions(),
    )


@materials_bp.route("/machine-hall-stock/pdf")
@login_required
def machine_hall_stock_pdf():
    output = generate_hall_stock_pdf(
        "Machine Hall Stock",
        list_items(HallStockItem.LOCATION_MACHINE),
        [],
        None,  # stock only: the Material Used list is left out of the PDF
    )
    return send_file(
        output,
        as_attachment=True,
        download_name=f"machine_hall_stock_{datetime.now().strftime('%Y%m%d')}.pdf",
        mimetype="application/pdf",
    )


@materials_bp.route("/hall-transfer/<int:movement_id>/delete", methods=["POST"])
@login_required
def delete_hall_transfer(movement_id):
    require_edit_access()
    movement = db.session.get(HallStockMovement, movement_id)
    if movement is None or movement.movement_type != HallStockMovement.TYPE_TRANSFER:
        abort(404)
    summary = (
        f"Deleted transfer #{movement_id}: {movement.gross_kg or 0:,.3f} kg of "
        f"{movement.material_name} moved back from Machine Hall to In Hall"
    )
    try:
        result = undo_transfer(movement, current_user.id)
        log_audit(current_user.id, "DELETE", "HallStockMovement", movement_id, summary)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("materials.in_hall_stock"))
    rolls = f" and {result['rolls']:,.2f} roll(s)" if result["rolls"] else ""
    if result.get("history_only"):
        flash(
            f"Transfer record deleted ({result['name']}). It was made before the stock count, "
            "so the counted In Hall and Machine Hall stock was not changed.",
            "success",
        )
        return redirect(url_for("materials.in_hall_stock"))
    if result.get("machine_unchanged"):
        flash(
            f"Transfer deleted: {result['kg']:,.3f} kg{rolls} of {result['name']} moved back to In Hall. "
            "It was made before the Machine Hall stock count, so Machine Hall stock was not changed.",
            "success",
        )
        return redirect(url_for("materials.in_hall_stock"))
    if result.get("in_hall_unchanged"):
        flash(
            f"Transfer deleted: {result['kg']:,.3f} kg{rolls} of {result['name']} removed from Machine Hall. "
            "It was made before the In Hall stock count, so In Hall stock was not changed.",
            "success",
        )
        return redirect(url_for("materials.in_hall_stock"))
    flash(
        f"Transfer deleted: {result['kg']:,.3f} kg{rolls} of {result['name']} moved back to In Hall "
        "and removed from Machine Hall.",
        "success",
    )
    return redirect(url_for("materials.in_hall_stock"))


def _hall_next(default_endpoint: str) -> str:
    """Local page to go back to after a delete (the In Hall or Machine Hall page)."""
    target = (request.form.get("next") or "").strip()
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for(default_endpoint)


@materials_bp.route("/hall-return/<int:movement_id>/delete", methods=["POST"])
@login_required
def delete_hall_return(movement_id):
    require_edit_access()
    movement = db.session.get(HallStockMovement, movement_id)
    if movement is None or movement.movement_type != HallStockMovement.TYPE_RETURN:
        abort(404)
    back = _hall_next("materials.machine_hall_stock")
    summary = (
        f"Deleted move back #{movement_id}: {movement.gross_kg or 0:,.3f} kg of "
        f"{movement.material_name} taken off In Hall and put back on Machine Hall"
    )
    try:
        result = undo_return(movement, current_user.id)
        log_audit(current_user.id, "DELETE", "HallStockMovement", movement_id, summary)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(back)
    rolls = f" and {result['rolls']:,.2f} roll(s)" if result["rolls"] else ""
    if result.get("history_only"):
        flash(
            f"Record deleted ({result['name']}). It was made before the stock count, "
            "so the counted In Hall and Machine Hall stock was not changed.",
            "success",
        )
    elif result.get("in_hall_unchanged"):
        flash(
            f"Record deleted: {result['kg']:,.3f} kg{rolls} of {result['name']} put back on Machine Hall. "
            "It was made before the In Hall stock count, so In Hall stock was not changed.",
            "success",
        )
    elif result.get("machine_unchanged"):
        flash(
            f"Record deleted: {result['kg']:,.3f} kg{rolls} of {result['name']} taken off In Hall. "
            "It was made before the Machine Hall stock count, so Machine Hall stock was not changed.",
            "success",
        )
    else:
        flash(
            f"Record deleted: {result['kg']:,.3f} kg{rolls} of {result['name']} taken off In Hall "
            "and put back on Machine Hall.",
            "success",
        )
    return redirect(back)


@materials_bp.route("/machine-usage/<int:movement_id>/delete", methods=["POST"])
@login_required
def delete_machine_usage(movement_id):
    require_edit_access()
    movement = db.session.get(HallStockMovement, movement_id)
    if movement is None or movement.movement_type != HallStockMovement.TYPE_USED:
        abort(404)
    summary = (
        f"Deleted usage #{movement_id}: {movement.gross_kg or 0:,.3f} kg / {movement.rolls or 0:,.2f} roll(s) "
        f"of {movement.material_name} (used at {movement.where_used or '-'}) returned to Machine Hall"
    )
    try:
        result = undo_machine_usage(movement, current_user.id)
        log_audit(current_user.id, "DELETE", "HallStockMovement", movement_id, summary)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("materials.machine_hall_stock"))
    if result.get("history_only"):
        flash(
            f"Usage record deleted ({result['name']}). It was made before the stock count, "
            "so the counted Machine Hall stock was not changed.",
            "success",
        )
        return redirect(url_for("materials.machine_hall_stock"))
    parts = []
    if result["kg"]:
        parts.append(f"{result['kg']:,.3f} kg")
    if result["rolls"]:
        parts.append(f"{result['rolls']:,.2f} roll(s)")
    flash(
        f"Usage deleted: {' and '.join(parts) or 'the amount'} of {result['name']} added back to Machine Hall stock.",
        "success",
    )
    item = result["item"]
    _flash_job_notice(item.material_name, item.size, item.micron, item.material_type)
    return redirect(url_for("materials.machine_hall_stock"))


@materials_bp.route("/hall-stock/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_hall_stock(item_id):
    item = HallStockItem.query.get_or_404(item_id)
    back = (
        "materials.machine_hall_stock"
        if item.location == HallStockItem.LOCATION_MACHINE
        else "materials.in_hall_stock"
    )
    if request.method == "POST":
        require_edit_access()
        try:
            data = parse_stock_fields(request.form, require_quantity=False)
            update_item_fields(item, data)
            log_audit(
                current_user.id,
                "UPDATE",
                "HallStockItem",
                item.id,
                f"Updated {item.location_label} {item.material_name}",
            )
            db.session.commit()
            flash("Stock row updated.", "success")
            _flash_job_notice(item.material_name, item.size, item.micron, item.material_type)
            return redirect(url_for(back))
        except ValueError as exc:
            flash(str(exc), "danger")
    return render_template(
        "materials/edit_hall_stock.html",
        item=item,
        cancel_url=url_for(back),
    )


@materials_bp.route("/hall-stock/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_hall_stock(item_id):
    require_edit_access()
    item = HallStockItem.query.get_or_404(item_id)
    back = (
        "materials.machine_hall_stock"
        if item.location == HallStockItem.LOCATION_MACHINE
        else "materials.in_hall_stock"
    )
    HallStockMovement.query.filter(
        (HallStockMovement.source_item_id == item.id)
        | (HallStockMovement.dest_item_id == item.id)
    ).delete(synchronize_session=False)
    detach_item(item.id)  # purchase records stay as history
    log_audit(
        current_user.id,
        "DELETE",
        "HallStockItem",
        item.id,
        f"Deleted {item.location_label} {item.material_name}",
    )
    db.session.delete(item)
    db.session.commit()
    flash("Stock row deleted.", "success")
    return redirect(url_for(back))


# ---------------------------------------------------------------------------
# Material purchases received into In Hall / Machine Hall
# ---------------------------------------------------------------------------

PKT = timezone(timedelta(hours=5))


def _today_pk():
    return datetime.now(PKT).date()


def _purchase_filters(args) -> dict:
    """Filters from the query string. Default period: this month (Pakistan time)."""
    today = _today_pk()
    period = (args.get("period") or "").strip()
    date_from = parse_optional_date(args.get("from"))
    date_to = parse_optional_date(args.get("to"))
    if period == "all":
        date_from = date_to = None
    elif period == "last_month":
        first_this = today.replace(day=1)
        date_to = first_this - timedelta(days=1)
        date_from = date_to.replace(day=1)
    elif period == "today":
        date_from = date_to = today
    elif not args.get("from") and not args.get("to"):
        period = period or "this_month"
        date_from, date_to = today.replace(day=1), today
    else:
        period = "custom"
    location = (args.get("location") or "").strip()
    if location not in PURCHASE_LOCATIONS:
        location = ""
    return {
        "period": period or "this_month",
        "date_from": date_from,
        "date_to": date_to,
        "location": location,
        "q": (args.get("q") or "").strip(),
    }


def _purchase_filter_args(filters: dict) -> dict:
    """Query-string form of the filters (for links: PDF, redirects)."""
    args = {}
    if filters["period"] in ("all", "last_month", "today"):
        args["period"] = filters["period"]
    elif filters["period"] == "custom":
        if filters["date_from"]:
            args["from"] = filters["date_from"].isoformat()
        if filters["date_to"]:
            args["to"] = filters["date_to"].isoformat()
    if filters["location"]:
        args["location"] = filters["location"]
    if filters["q"]:
        args["q"] = filters["q"]
    return args


@materials_bp.route("/purchases", methods=["GET", "POST"])
@login_required
def hall_purchases():
    if request.method == "POST":
        require_edit_access()
        hall = request.form.get("location") or None
        try:
            purchase, item, created = record_purchase(request.form, current_user.id)
            log_audit(
                current_user.id,
                "CREATE",
                "HallStockPurchase",
                purchase.id,
                f"{purchase.location_label}: {purchase.material_name} {purchase.kg:g} kg"
                + (f" from {purchase.supplier_name}" if purchase.supplier_name else ""),
            )
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("materials.hall_purchases", hall=hall))
        size = f" {purchase.size} mm" if (purchase.size or "").isdigit() else (f" {purchase.size}" if purchase.size else "")
        where = "as a new row" if created else "onto the existing stock"
        flash(
            f"Purchase saved: {purchase.kg:,.3f} kg of {purchase.material_name}{size} added to "
            f"{purchase.location_label} {where}.",
            "success",
        )
        _flash_job_notice(item.material_name, item.size, item.micron, item.material_type)
        return redirect(url_for("materials.hall_purchases", hall=purchase.location))

    filters = _purchase_filters(request.args)
    purchases = list_purchases(filters["location"], filters["date_from"], filters["date_to"], filters["q"])
    form_hall = request.args.get("hall") or filters["location"] or HallStockItem.LOCATION_IN_HALL
    if form_hall not in PURCHASE_LOCATIONS:
        form_hall = HallStockItem.LOCATION_IN_HALL
    hall_items = HallStockItem.query.order_by(
        HallStockItem.material_type, HallStockItem.material_name, HallStockItem.size
    ).all()
    return render_template(
        "materials/hall_purchases.html",
        purchases=purchases,
        summary=summarize(purchases),
        filters=filters,
        filter_args=_purchase_filter_args(filters),
        locations=PURCHASE_LOCATIONS,
        form_hall=form_hall,
        today=_today_pk(),
        suppliers=supplier_names(),
        hall_items=hall_items,
    )


@materials_bp.route("/purchases/<int:purchase_id>/delete", methods=["POST"])
@login_required
def delete_hall_purchase(purchase_id):
    require_edit_access()
    purchase = HallStockPurchase.query.get_or_404(purchase_id)
    back_args = {k: v for k, v in request.form.items() if k in ("period", "from", "to", "location", "q") and v}
    try:
        result = delete_purchase(purchase)
        log_audit(
            current_user.id,
            "DELETE",
            "HallStockPurchase",
            purchase_id,
            f"Deleted purchase: {result['name']} {result['kg']:g} kg from {result['hall']}",
        )
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("materials.hall_purchases", **back_args))
    if result.get("before_count"):
        flash(
            f"Purchase record deleted ({result['name']}). It was recorded before the {result['hall']} "
            f"stock count, so {result['hall']} stock was not changed.",
            "success",
        )
    elif result.get("history_only"):
        flash(
            f"Purchase record deleted. {result['name']} is no longer in {result['hall']} stock, "
            "so no stock was changed.",
            "success",
        )
    else:
        flash(
            f"Purchase deleted: {result['kg']:,.3f} kg of {result['name']} taken back out of {result['hall']}.",
            "success",
        )
    return redirect(url_for("materials.hall_purchases", **back_args))


@materials_bp.route("/purchases/pdf")
@login_required
def hall_purchases_pdf():
    from app.services.hall_purchases_pdf import generate_hall_purchases_pdf

    filters = _purchase_filters(request.args)
    purchases = list_purchases(filters["location"], filters["date_from"], filters["date_to"], filters["q"])
    buffer = generate_hall_purchases_pdf(purchases, summarize(purchases), filters)
    stamp = _today_pk().strftime("%Y%m%d")
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"material_purchases_{stamp}.pdf",
    )
