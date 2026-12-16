import logging
from sqlalchemy import inspect, text

from app import db

COLUMN_MIGRATIONS = {
    "ink_types": {
        "color_code": "VARCHAR(50)",
        "unit_type": "VARCHAR(20)",
        "ink_company": "VARCHAR(100)",
        "initial_cans": "FLOAT DEFAULT 0",
        "weight_per_can": "FLOAT DEFAULT 0",
    },
    "inventory_transactions": {
        "quantity_left": "FLOAT",
        "weight_per_quantity": "FLOAT",
        "gross_weight": "FLOAT",
        "tw": "FLOAT",
        "net_weight": "FLOAT",
        "where_used": "TEXT",
    },
    "materials": {
        "category": "VARCHAR(100)",
        "micron": "VARCHAR(50)",
        "initial_kg": "FLOAT DEFAULT 0",
    },
    "material_transactions": {
        "weight_per_quantity": "FLOAT",
        "gross_weight": "FLOAT",
        "tw": "FLOAT",
        "net_weight": "FLOAT",
        "micron": "VARCHAR(50)",
        "where_used": "TEXT",
        "used_in_printing": "BOOLEAN DEFAULT FALSE",
        "used_in_lamination": "BOOLEAN DEFAULT FALSE",
        "printing_production": "FLOAT",
        "lamination_production": "FLOAT",
    },
    "material_opening_stock": {
        "material_name": "VARCHAR(255)",
    },
    "companies": {
        "scope": "VARCHAR(20) DEFAULT 'ink'",
    },
    "glue_transactions": {
        "gross_weight": "FLOAT",
        "tw": "FLOAT",
        "net_weight": "FLOAT",
    },
    "chemical_transactions": {
        "gross_weight": "FLOAT",
        "tw": "FLOAT",
        "net_weight": "FLOAT",
    },
    "sh_gate_passes": {
        "rolls": "FLOAT",
        "gross_weight_per_roll": "FLOAT",
        "net_weight_per_roll": "FLOAT",
        "cone_weight_per_roll": "FLOAT",
        "bank_id": "INTEGER",
    },
    "sh_purchases": {
        "client_rate_per_kg": "FLOAT",
        "client_total_amount": "FLOAT",
        "has_partnership": "BOOLEAN DEFAULT FALSE",
        "bank_id": "INTEGER",
    },
    "sh_opening_balance": {
        "bank_id": "INTEGER",
    },
    "sh_ledger_entries": {
        "supplier_company_id": "INTEGER",
        "client_company_id": "INTEGER",
        "partner_company_id": "INTEGER",
        "purchase_id": "INTEGER",
        "bank_id": "INTEGER",
    },
    "sh_payment_screenshots": {
        "bank_id": "INTEGER",
    },
    "sh_gate_pass_screenshots": {
        "bank_id": "INTEGER",
    },
    "sh_sale_invoices": {
        "bank_id": "INTEGER",
    },
    "sh_client_ledger_entries": {
        "entry_type": "VARCHAR(20) DEFAULT 'sale'",
        "source_bank_ledger_id": "INTEGER",
    },
    "sh_supplier_ledger_entries": {
        "entry_type": "VARCHAR(20) DEFAULT 'sale'",
        "source_bank_ledger_id": "INTEGER",
    },
    "sh_payment_receipts": {
        "sale_invoice_id": "INTEGER",
    },
    "bank_ledger_entries": {
        "entry_type": "VARCHAR(20) DEFAULT 'standard'",
        "transfer_id": "INTEGER",
        "expense_category": "VARCHAR(30) DEFAULT ''",
        "dasti_by": "VARCHAR(100) DEFAULT ''",
    },
    "used_ink_stock": {
        "entry_type": "VARCHAR(10) DEFAULT 'add'",
    },
    "sh_profit_loss_records": {
        "extra_charges": "TEXT",
        "extra_charges_total": "FLOAT DEFAULT 0",
    },
    "account_purchases": {
        "entry_group": "VARCHAR(32)",
    },
    "hall_stock_items": {
        "roll_weights": "TEXT",
    },
    "hall_stock_movements": {
        "roll_weights": "TEXT",
    },
    "print_job_materials": {
        "status_at_save": "VARCHAR(20)",
    },
    "print_jobs": {
        "production_qty": "FLOAT",
        "production_unit": "VARCHAR(20) DEFAULT 'KG'",
        "form_token": "VARCHAR(64)",
    },
}


# Columns of every table, read ONCE for the COLUMN_MIGRATIONS loop at start-up. Checking each of the
# ~70 migration columns with a fresh inspector cost 3-4 database round trips per column, which
# made start-up take many seconds on a remote Postgres. Same checks, same ALTERs, fewer trips.
_column_cache: dict[str, set[str]] | None = None


def _load_column_cache() -> dict[str, set[str]]:
    cache: dict[str, set[str]] = {}
    if db.engine.dialect.name == "postgresql":
        with db.engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema()"
                )
            )
            for table_name, column_name in rows:
                cache.setdefault(table_name, set()).add(column_name)
    else:
        inspector = inspect(db.engine)
        for table_name in inspector.get_table_names():
            cache[table_name] = {col["name"] for col in inspector.get_columns(table_name)}
    return cache


def _add_column_if_missing(table: str, column: str, col_type: str):
    columns = _column_cache.get(table) if _column_cache is not None else None
    if columns is None:
        # Table not seen when the cache was built (e.g. created later in start-up):
        # check it live, exactly as before.
        inspector = inspect(db.engine)
        if not inspector.has_table(table):
            return
        columns = {col["name"] for col in inspector.get_columns(table)}
        if _column_cache is not None:
            _column_cache[table] = columns

    if column not in columns:
        try:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
        except Exception as exc:
            if "already exists" not in str(exc).lower() and "duplicatecolumn" not in str(exc).lower():
                raise
        columns.add(column)


def _drop_ink_unique_constraint():
    """Remove legacy unique index so duplicate color names are allowed."""
    inspector = inspect(db.engine)
    if not inspector.has_table("ink_types"):
        return

    dialect = db.engine.dialect.name

    if dialect == "postgresql":
        with db.engine.begin() as conn:
            exists = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM pg_constraint c
                    JOIN pg_class t ON c.conrelid = t.oid
                    WHERE t.relname = 'ink_types' AND c.conname = 'uq_company_ink'
                    """
                )
            ).fetchone()
            if exists:
                conn.execute(text("ALTER TABLE ink_types DROP CONSTRAINT uq_company_ink"))
        return

    if dialect == "sqlite":
        with db.engine.begin() as conn:
            table_sql = conn.execute(
                text(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='ink_types'"
                )
            ).scalar()
            if not table_sql or "uq_company_ink" not in table_sql:
                return

            conn.execute(
                text(
                    """
                    CREATE TABLE ink_types_new (
                        id INTEGER NOT NULL PRIMARY KEY,
                        company_id INTEGER NOT NULL,
                        ink_company VARCHAR(100) DEFAULT '',
                        name VARCHAR(150) NOT NULL,
                        color_code VARCHAR(50),
                        initial_cans FLOAT DEFAULT 0,
                        weight_per_can FLOAT DEFAULT 0,
                        unit_type VARCHAR(20),
                        low_stock_threshold INTEGER,
                        created_at DATETIME NOT NULL,
                        FOREIGN KEY(company_id) REFERENCES companies (id)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO ink_types_new (
                        id, company_id, ink_company, name, color_code,
                        initial_cans, weight_per_can, unit_type,
                        low_stock_threshold, created_at
                    )
                    SELECT
                        id, company_id,
                        COALESCE(ink_company, ''),
                        name, color_code,
                        COALESCE(initial_cans, 0),
                        COALESCE(weight_per_can, 0),
                        unit_type, low_stock_threshold, created_at
                    FROM ink_types
                    """
                )
            )
            conn.execute(text("DROP TABLE ink_types"))
            conn.execute(text("ALTER TABLE ink_types_new RENAME TO ink_types"))


def _drop_materials_unique_constraint():
    """Remove legacy unique index so duplicate item names are allowed."""
    inspector = inspect(db.engine)
    if not inspector.has_table("materials"):
        return

    dialect = db.engine.dialect.name

    if dialect == "postgresql":
        with db.engine.begin() as conn:
            exists = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM pg_constraint c
                    JOIN pg_class t ON c.conrelid = t.oid
                    WHERE t.relname = 'materials' AND c.conname = 'uq_company_material'
                    """
                )
            ).fetchone()
            if exists:
                conn.execute(text("ALTER TABLE materials DROP CONSTRAINT uq_company_material"))
        return

    if dialect == "sqlite":
        with db.engine.begin() as conn:
            table_sql = conn.execute(
                text(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='materials'"
                )
            ).scalar()
            if not table_sql or "uq_company_material" not in table_sql:
                return

            conn.execute(
                text(
                    """
                    CREATE TABLE materials_new (
                        id INTEGER NOT NULL PRIMARY KEY,
                        company_id INTEGER NOT NULL,
                        category VARCHAR(20) NOT NULL DEFAULT 'PET',
                        name VARCHAR(150) NOT NULL,
                        size VARCHAR(100) NOT NULL DEFAULT '',
                        micron VARCHAR(50),
                        low_stock_threshold INTEGER,
                        created_at DATETIME NOT NULL,
                        FOREIGN KEY(company_id) REFERENCES companies (id)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO materials_new
                        (id, company_id, category, name, size, micron, low_stock_threshold, created_at)
                    SELECT id, company_id, COALESCE(category, 'PET'), name, size, micron,
                           low_stock_threshold, created_at
                    FROM materials
                    """
                )
            )
            conn.execute(text("DROP TABLE materials"))
            conn.execute(text("ALTER TABLE materials_new RENAME TO materials"))


def _migrate_material_opening_stock():
    """Move material opening stock to manual material names without company."""
    inspector = inspect(db.engine)
    table = "material_opening_stock"
    if not inspector.has_table(table):
        return

    columns = {col["name"] for col in inspector.get_columns(table)}
    if "material_name" not in columns:
        _add_column_if_missing(table, "material_name", "VARCHAR(255)")
        columns.add("material_name")

    if "material_id" in columns:
        from app.models import Material

        rows = db.session.execute(
            text(
                """
                SELECT id, material_id
                FROM material_opening_stock
                WHERE material_name IS NULL OR TRIM(material_name) = ''
                """
            )
        ).fetchall()
        for row_id, material_id in rows:
            material = Material.query.get(material_id)
            if material:
                db.session.execute(
                    text(
                        "UPDATE material_opening_stock SET material_name = :name WHERE id = :id"
                    ),
                    {"name": material.display_name, "id": row_id},
                )
        db.session.commit()

    if "material_name" in columns:
        with db.engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE material_opening_stock
                    SET material_name = 'Unknown'
                    WHERE material_name IS NULL OR TRIM(material_name) = ''
                    """
                )
            )

    dialect = db.engine.dialect.name
    if dialect == "postgresql":
        with db.engine.begin() as conn:
            exists = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM pg_constraint c
                    JOIN pg_class t ON c.conrelid = t.oid
                    WHERE t.relname = 'material_opening_stock'
                      AND c.conname = 'uq_material_opening_stock'
                    """
                )
            ).fetchone()
            if exists:
                conn.execute(
                    text(
                        "ALTER TABLE material_opening_stock "
                        "DROP CONSTRAINT uq_material_opening_stock"
                    )
                )

            columns = {col["name"] for col in inspector.get_columns(table)}
            if "company_id" in columns:
                conn.execute(
                    text("ALTER TABLE material_opening_stock DROP COLUMN company_id")
                )
            if "material_id" in columns:
                conn.execute(
                    text("ALTER TABLE material_opening_stock DROP COLUMN material_id")
                )

            name_unique = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM pg_constraint c
                    JOIN pg_class t ON c.conrelid = t.oid
                    WHERE t.relname = 'material_opening_stock'
                      AND c.conname = 'uq_material_opening_stock_name'
                    """
                )
            ).fetchone()
            if not name_unique:
                conn.execute(
                    text(
                        "ALTER TABLE material_opening_stock "
                        "ADD CONSTRAINT uq_material_opening_stock_name "
                        "UNIQUE (material_name)"
                    )
                )


def _remove_auto_synced_purchase_ledger_entries():
    from app.services.sh_traders import remove_auto_synced_purchase_ledger_entries

    remove_auto_synced_purchase_ledger_entries()


def _make_materials_company_id_nullable():
    """Allow materials stock records without a company."""
    inspector = inspect(db.engine)
    if not inspector.has_table("materials"):
        return

    dialect = db.engine.dialect.name

    if dialect == "postgresql":
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE materials ALTER COLUMN company_id DROP NOT NULL"))
        if inspector.has_table("material_transactions"):
            with db.engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE material_transactions ALTER COLUMN company_id DROP NOT NULL")
                )
        if inspector.has_table("stock_purchase_receipts"):
            with db.engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE stock_purchase_receipts ALTER COLUMN company_id DROP NOT NULL")
                )
        return

    if dialect != "sqlite":
        return

    with db.engine.begin() as conn:
        table_sql = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='materials'")
        ).scalar()
        if table_sql and "company_id INTEGER NOT NULL" in table_sql:
            conn.execute(
                text(
                    """
                    CREATE TABLE materials_new (
                        id INTEGER NOT NULL PRIMARY KEY,
                        company_id INTEGER,
                        category VARCHAR(20) NOT NULL DEFAULT 'PET',
                        name VARCHAR(150) NOT NULL,
                        size VARCHAR(100) NOT NULL DEFAULT '',
                        micron VARCHAR(50),
                        low_stock_threshold INTEGER,
                        created_at DATETIME NOT NULL,
                        FOREIGN KEY(company_id) REFERENCES companies (id)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO materials_new
                        (id, company_id, category, name, size, micron, low_stock_threshold, created_at)
                    SELECT id, company_id, COALESCE(category, 'PET'), name, size, micron,
                           low_stock_threshold, created_at
                    FROM materials
                    """
                )
            )
            conn.execute(text("DROP TABLE materials"))
            conn.execute(text("ALTER TABLE materials_new RENAME TO materials"))

        txn_sql = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='material_transactions'")
        ).scalar()
        if txn_sql and "company_id INTEGER NOT NULL" in txn_sql:
            conn.execute(
                text(
                    """
                    CREATE TABLE material_transactions_new (
                        id INTEGER NOT NULL PRIMARY KEY,
                        company_id INTEGER,
                        material_id INTEGER NOT NULL,
                        transaction_type VARCHAR(50) NOT NULL,
                        quantity FLOAT NOT NULL,
                        quantity_left FLOAT,
                        weight_per_quantity FLOAT,
                        gross_weight FLOAT,
                        tw FLOAT,
                        net_weight FLOAT,
                        micron VARCHAR(50),
                        transaction_date DATE NOT NULL,
                        notes TEXT,
                        created_by_id INTEGER,
                        created_at DATETIME NOT NULL,
                        FOREIGN KEY(company_id) REFERENCES companies (id),
                        FOREIGN KEY(material_id) REFERENCES materials (id),
                        FOREIGN KEY(created_by_id) REFERENCES users (id)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO material_transactions_new
                        (id, company_id, material_id, transaction_type, quantity, quantity_left,
                         weight_per_quantity, gross_weight, tw, net_weight, micron,
                         transaction_date, notes, created_by_id, created_at)
                    SELECT id, company_id, material_id, transaction_type, quantity, quantity_left,
                           weight_per_quantity, gross_weight, tw, net_weight, micron,
                           transaction_date, notes, created_by_id, created_at
                    FROM material_transactions
                    """
                )
            )
            conn.execute(text("DROP TABLE material_transactions"))
            conn.execute(text("ALTER TABLE material_transactions_new RENAME TO material_transactions"))

        receipt_sql = conn.execute(
            text(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='stock_purchase_receipts'"
            )
        ).scalar()
        if receipt_sql and "company_id INTEGER NOT NULL" in receipt_sql:
            conn.execute(
                text(
                    """
                    CREATE TABLE stock_purchase_receipts_new (
                        id INTEGER NOT NULL PRIMARY KEY,
                        module VARCHAR(20) NOT NULL,
                        receipt_date DATE NOT NULL,
                        company_id INTEGER,
                        inventory_transaction_id INTEGER,
                        material_transaction_id INTEGER,
                        title VARCHAR(200),
                        amount FLOAT,
                        notes TEXT,
                        screenshot_filename VARCHAR(255),
                        screenshot_data BLOB,
                        screenshot_mimetype VARCHAR(100),
                        created_by_id INTEGER,
                        created_at DATETIME NOT NULL,
                        FOREIGN KEY(company_id) REFERENCES companies (id),
                        FOREIGN KEY(inventory_transaction_id) REFERENCES inventory_transactions (id),
                        FOREIGN KEY(material_transaction_id) REFERENCES material_transactions (id),
                        FOREIGN KEY(created_by_id) REFERENCES users (id)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO stock_purchase_receipts_new
                        (id, module, receipt_date, company_id, inventory_transaction_id,
                         material_transaction_id, title, amount, notes, screenshot_filename,
                         screenshot_data, screenshot_mimetype, created_by_id, created_at)
                    SELECT id, module, receipt_date, company_id, inventory_transaction_id,
                           material_transaction_id, title, amount, notes, screenshot_filename,
                           screenshot_data, screenshot_mimetype, created_by_id, created_at
                    FROM stock_purchase_receipts
                    """
                )
            )
            conn.execute(text("DROP TABLE stock_purchase_receipts"))
            conn.execute(text("ALTER TABLE stock_purchase_receipts_new RENAME TO stock_purchase_receipts"))


def _ensure_materials_company_id_nullable():
    """Ensure materials tables allow null company_id even if prior migrations ran."""
    from app.models import AppSetting

    flag_key = "materials_company_id_nullable_v1"
    if AppSetting.query.filter_by(key=flag_key).first():
        return

    _make_materials_company_id_nullable()
    db.session.add(AppSetting(key=flag_key, value="done"))
    db.session.commit()


def _remove_materials_companies():
    """Clear materials opening stock and detach materials from companies."""
    from app.models import AppSetting, Company

    flag_key = "materials_no_companies_v1"
    if AppSetting.query.filter_by(key=flag_key).first():
        return

    with db.engine.begin() as conn:
        if inspect(db.engine).has_table("material_opening_stock"):
            conn.execute(text("DELETE FROM material_opening_stock"))
        if inspect(db.engine).has_table("material_transactions"):
            conn.execute(text("UPDATE material_transactions SET company_id = NULL"))
        if inspect(db.engine).has_table("materials"):
            conn.execute(text("UPDATE materials SET company_id = NULL"))
        if inspect(db.engine).has_table("stock_purchase_receipts"):
            conn.execute(
                text(
                    "UPDATE stock_purchase_receipts SET company_id = NULL "
                    "WHERE module = 'materials'"
                )
            )

    Company.query.filter_by(scope=Company.SCOPE_MATERIALS).delete(synchronize_session=False)
    db.session.add(AppSetting(key=flag_key, value="done"))
    db.session.commit()


def _clear_materials_opening_stock():
    """One-time wipe of all materials opening stock records."""
    from app.models import AppSetting, MaterialOpeningStock

    flag_key = "materials_clear_opening_stock_v2"
    if AppSetting.query.filter_by(key=flag_key).first():
        return

    if not inspect(db.engine).has_table("material_opening_stock"):
        db.session.add(AppSetting(key=flag_key, value="no_table"))
        db.session.commit()
        return

    deleted = MaterialOpeningStock.query.delete(synchronize_session=False)
    db.session.add(AppSetting(key=flag_key, value=f"cleared_{deleted}"))
    db.session.commit()


def _seed_production_jobs_from_transactions():
    """Backfill saved job names from existing Stock Left records."""
    from app.models import MaterialTransaction, ProductionJob

    if not inspect(db.engine).has_table("production_jobs"):
        return
    if not inspect(db.engine).has_table("material_transactions"):
        return

    existing = {
        name.lower()
        for (name,) in db.session.query(ProductionJob.name).all()
        if name
    }
    names = (
        db.session.query(MaterialTransaction.where_used)
        .filter(
            MaterialTransaction.transaction_type == MaterialTransaction.TRANSACTION_STOCK_LEFT,
            MaterialTransaction.where_used.isnot(None),
            MaterialTransaction.where_used != "",
        )
        .distinct()
        .all()
    )
    added = False
    for (raw_name,) in names:
        cleaned = (raw_name or "").strip()
        if not cleaned or cleaned.lower() in existing:
            continue
        db.session.add(ProductionJob(name=cleaned))
        existing.add(cleaned.lower())
        added = True

    if added:
        db.session.commit()


def _migrate_cans_left_to_cans_out():
    if not inspect(db.engine).has_table("inventory_transactions"):
        return

    with db.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE inventory_transactions SET transaction_type = 'Cans Out' "
                "WHERE transaction_type = 'Cans Left'"
            )
        )


def _seed_used_ink_catalog_from_inks():
    from app.models import InkType, UsedInkName, UsedInkShade

    if not inspect(db.engine).has_table("used_ink_names"):
        return
    if not inspect(db.engine).has_table("ink_types"):
        return

    existing_names = {
        name.lower()
        for (name,) in db.session.query(UsedInkName.name).all()
        if name
    }
    existing_shades = {
        name.lower()
        for (name,) in db.session.query(UsedInkShade.name).all()
        if name
    }
    added = False
    for ink in InkType.query.all():
        if ink.name and ink.name.lower() not in existing_names:
            db.session.add(UsedInkName(name=ink.name.strip()))
            existing_names.add(ink.name.lower())
            added = True
        shade = (ink.color_code or "").strip()
        if shade and shade.lower() not in existing_shades:
            db.session.add(UsedInkShade(name=shade))
            existing_shades.add(shade.lower())
            added = True

    if added:
        db.session.commit()


def _seed_sh_banks_and_backfill():
    """Seed default Askari Bank and assign existing SH records to it."""
    from app.models import AppSetting, ShBank, ShOpeningBalance

    flag_key = "sh_banks_v1"
    if not inspect(db.engine).has_table("sh_banks"):
        return

    existing_flag = AppSetting.query.filter_by(key=flag_key).first()
    if existing_flag and str(existing_flag.value).startswith("seeded_"):
        return

    askari = ShBank.query.filter(
        db.func.lower(ShBank.name) == "askari bank"
    ).first()
    if not askari:
        opening_amount = 0.0
        legacy_opening = ShOpeningBalance.query.order_by(ShOpeningBalance.id.asc()).first()
        if legacy_opening:
            opening_amount = float(legacy_opening.amount or 0)

        askari = ShBank(
            name="Askari Bank",
            opening_balance=opening_amount,
            is_default=True,
        )
        db.session.add(askari)
        db.session.flush()
    elif askari.is_default is False and ShBank.query.filter_by(is_default=True).count() == 0:
        askari.is_default = True

    bank_id = askari.id
    inspector = inspect(db.engine)
    tables_with_bank = [
        "sh_purchases",
        "sh_opening_balance",
        "sh_ledger_entries",
        "sh_payment_screenshots",
        "sh_gate_pass_screenshots",
        "sh_gate_passes",
        "sh_sale_invoices",
        "sh_client_ledger_entries",
        "sh_supplier_ledger_entries",
        "sh_order_confirmations",
        "sh_payment_receipts",
    ]
    for table in tables_with_bank:
        if inspector.has_table(table):
            columns = {col["name"] for col in inspector.get_columns(table)}
            if "bank_id" in columns:
                db.session.execute(
                    text(f"UPDATE {table} SET bank_id = :bank_id WHERE bank_id IS NULL"),
                    {"bank_id": bank_id},
                )

    flag_value = f"seeded_{bank_id}"
    if existing_flag:
        existing_flag.value = flag_value
    else:
        db.session.add(AppSetting(key=flag_key, value=flag_value))
    db.session.commit()


def ensure_schema():
    import app.models  # noqa: F401 — register all models before create_all

    db.create_all()

    global _column_cache
    _column_cache = _load_column_cache()  # read all columns once for the migration loop
    try:
        for table, columns in COLUMN_MIGRATIONS.items():
            for column, col_type in columns.items():
                _add_column_if_missing(table, column, col_type)
    finally:
        _column_cache = None  # later start-up steps may rebuild tables: check them live

    _drop_ink_unique_constraint()
    _drop_materials_unique_constraint()
    _migrate_material_opening_stock()
    _ensure_materials_company_id_nullable()
    _remove_materials_companies()
    _clear_materials_opening_stock()
    _remove_auto_synced_purchase_ledger_entries()
    _seed_production_jobs_from_transactions()
    _migrate_cans_left_to_cans_out()
    _seed_used_ink_catalog_from_inks()
    _seed_sh_banks_and_backfill()
    from app.services.sh_ledger_sync import (
        backfill_unsynced_bank_payments,
        fix_mashaallah_packages_bill,
    )

    backfill_unsynced_bank_payments()
    fix_mashaallah_packages_bill()

    from app.services.print_jobs import backfill_status_snapshots

    backfill_status_snapshots()

    from app.services.hall_stock_import import (
        replace_in_hall_stock_dec_2026,
        replace_in_hall_stock_nov_2026,
        replace_machine_hall_stock_dec_2026,
        replace_machine_hall_stock_nov_2026,
    )

    from app.services.ink_stock_import import replace_ink_stock_nov_2026

    # One-time stock replacements: a failure here must never stop the app from starting.
    for one_time in (
        replace_in_hall_stock_nov_2026,
        replace_machine_hall_stock_nov_2026,
        replace_ink_stock_nov_2026,
        replace_in_hall_stock_dec_2026,  # after the Nov steps: In Hall count of 3 Dec 2026
        replace_machine_hall_stock_dec_2026,  # Machine Hall count of 3 Dec 2026
    ):
        try:
            one_time()
        except Exception:  # noqa: BLE001 - logged, app keeps booting
            db.session.rollback()
            logging.getLogger(__name__).exception("One-time data step %s failed", one_time.__name__)

    # Rana Enterprises module: make sure its account exists (18% markup, 4,000 kg a month).
    try:
        from app.services.rana_account import ensure_default_account

        ensure_default_account()
    except Exception:  # noqa: BLE001 - logged, app keeps booting
        db.session.rollback()
        logging.getLogger(__name__).exception("Rana Enterprises account setup failed")

    # Ready Material module: default stages and (once) the owner's list of 15 Dec 2026.
    try:
        from app.services.ready_material import ensure_ready_material

        ensure_ready_material()
    except Exception:  # noqa: BLE001 - logged, app keeps booting
        db.session.rollback()
        logging.getLogger(__name__).exception("Ready Material setup failed")

    blob_type = "BYTEA" if db.engine.dialect.name == "postgresql" else "BLOB"
    _add_column_if_missing("sh_payment_screenshots", "screenshot_data", blob_type)
    _add_column_if_missing("sh_payment_screenshots", "screenshot_mimetype", "VARCHAR(100)")
    _add_column_if_missing("sh_gate_pass_screenshots", "screenshot_data", blob_type)
    _add_column_if_missing("sh_gate_pass_screenshots", "screenshot_mimetype", "VARCHAR(100)")
    _add_column_if_missing("stock_purchase_receipts", "screenshot_data", blob_type)
    _add_column_if_missing("stock_purchase_receipts", "screenshot_mimetype", "VARCHAR(100)")

    inspector = inspect(db.engine)
    if inspector.has_table("companies"):
        columns = {col["name"] for col in inspector.get_columns("companies")}
        if "scope" in columns:
            with db.engine.begin() as conn:
                conn.execute(text("UPDATE companies SET scope = 'ink' WHERE scope IS NULL"))
