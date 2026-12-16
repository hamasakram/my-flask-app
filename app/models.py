from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app import db


def utcnow():
    return datetime.now(timezone.utc)


class Company(db.Model):
    __tablename__ = "companies"

    SCOPE_INK = "ink"
    SCOPE_MATERIALS = "materials"
    SCOPE_GLUE = "glue"
    SCOPE_CHEMICALS = "chemicals"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    scope = db.Column(db.String(20), nullable=False, default=SCOPE_INK)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    ink_types = db.relationship("InkType", back_populates="company", lazy="dynamic")
    opening_stocks = db.relationship("OpeningStock", back_populates="company", lazy="dynamic")
    transactions = db.relationship("InventoryTransaction", back_populates="company", lazy="dynamic")
    materials = db.relationship("Material", back_populates="company", lazy="dynamic")
    material_transactions = db.relationship(
        "MaterialTransaction", back_populates="company", lazy="dynamic"
    )
    glue_items = db.relationship("GlueItem", back_populates="company", lazy="dynamic")
    glue_opening_stocks = db.relationship(
        "GlueOpeningStock", back_populates="company", lazy="dynamic"
    )
    glue_transactions = db.relationship(
        "GlueTransaction", back_populates="company", lazy="dynamic"
    )
    chemical_items = db.relationship("ChemicalItem", back_populates="company", lazy="dynamic")
    chemical_opening_stocks = db.relationship(
        "ChemicalOpeningStock", back_populates="company", lazy="dynamic"
    )
    chemical_transactions = db.relationship(
        "ChemicalTransaction", back_populates="company", lazy="dynamic"
    )


class InkType(db.Model):
    __tablename__ = "ink_types"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    ink_company = db.Column(db.String(100), nullable=False, default="")
    name = db.Column(db.String(150), nullable=False)
    color_code = db.Column(db.String(50))
    initial_cans = db.Column(db.Float, nullable=False, default=0)
    weight_per_can = db.Column(db.Float, nullable=False, default=0)
    unit_type = db.Column(db.String(20))
    low_stock_threshold = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="ink_types")
    opening_stocks = db.relationship("OpeningStock", back_populates="ink_type", lazy="dynamic")
    transactions = db.relationship("InventoryTransaction", back_populates="ink_type", lazy="dynamic")

    @property
    def display_name(self):
        parts = [self.ink_company, self.color_code, self.name]
        return " · ".join(p for p in parts if p)

    @property
    def initial_total_weight(self) -> float:
        return float(self.initial_cans) * float(self.weight_per_can)


class OpeningStock(db.Model):
    __tablename__ = "opening_stock"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    ink_type_id = db.Column(db.Integer, db.ForeignKey("ink_types.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False, default=0)
    as_of_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="opening_stocks")
    ink_type = db.relationship("InkType", back_populates="opening_stocks")
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    __table_args__ = (db.UniqueConstraint("company_id", "ink_type_id", name="uq_opening_stock"),)


class InventoryTransaction(db.Model):
    __tablename__ = "inventory_transactions"

    TRANSACTION_CANS_IN = "Cans In"
    TRANSACTION_CANS_OUT = "Cans Out"
    TRANSACTION_CANS_LEFT = TRANSACTION_CANS_OUT
    TRANSACTION_RECEIVED = TRANSACTION_CANS_IN
    TRANSACTION_ISSUED = "Issued to Use"
    TRANSACTION_USED = TRANSACTION_CANS_OUT
    TRANSACTION_TYPES = (TRANSACTION_CANS_IN, TRANSACTION_CANS_OUT)

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    ink_type_id = db.Column(db.Integer, db.ForeignKey("ink_types.id"), nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    quantity_left = db.Column(db.Float, nullable=True)
    weight_per_quantity = db.Column(db.Float, nullable=True)
    gross_weight = db.Column(db.Float, nullable=True)
    tw = db.Column(db.Float, nullable=True)
    net_weight = db.Column(db.Float, nullable=True)
    where_used = db.Column(db.Text)
    transaction_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="transactions")
    ink_type = db.relationship("InkType", back_populates="transactions")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class UsedInkName(db.Model):
    """Saved ink names for Used Inks Stock dropdown."""

    __tablename__ = "used_ink_names"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class UsedInkShade(db.Model):
    """Saved shade names for Used Inks Stock dropdown."""

    __tablename__ = "used_ink_shades"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class UsedInkStock(db.Model):
    """Tracks used/opened ink stock separately from current inventory."""

    __tablename__ = "used_ink_stock"

    ENTRY_ADD = "add"
    ENTRY_USE = "use"

    id = db.Column(db.Integer, primary_key=True)
    ink_name = db.Column(db.String(150), nullable=False)
    shade_name = db.Column(db.String(150), nullable=False, default="")
    quantity_total = db.Column(db.Float, nullable=False, default=0)
    entry_type = db.Column(db.String(10), nullable=False, default=ENTRY_ADD)
    entry_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    source_transaction_id = db.Column(
        db.Integer, db.ForeignKey("inventory_transactions.id"), nullable=True
    )
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    source_transaction = db.relationship("InventoryTransaction", foreign_keys=[source_transaction_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class Material(db.Model):
    __tablename__ = "materials"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    category = db.Column(db.String(100), nullable=False, default="")
    name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), nullable=False, default="")
    micron = db.Column(db.String(50))
    initial_kg = db.Column(db.Float, nullable=False, default=0)
    low_stock_threshold = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="materials")
    transactions = db.relationship(
        "MaterialTransaction", back_populates="material", lazy="dynamic"
    )

    @property
    def display_name(self):
        parts = [self.category, self.name]
        if self.size:
            parts.append(self.size)
        if self.micron:
            parts.append(f"{self.micron}μ")
        return " · ".join(p for p in parts if p)


class MaterialOpeningStock(db.Model):
    __tablename__ = "material_opening_stock"

    id = db.Column(db.Integer, primary_key=True)
    material_name = db.Column(db.String(255), nullable=False)
    quantity = db.Column(db.Float, nullable=False, default=0)
    as_of_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    created_by = db.relationship("User", foreign_keys=[created_by_id])

    __table_args__ = (
        db.UniqueConstraint("material_name", name="uq_material_opening_stock_name"),
    )


class MaterialTransaction(db.Model):
    __tablename__ = "material_transactions"

    TRANSACTION_STOCK_IN = "Stock In"
    TRANSACTION_STOCK_LEFT = "Stock Left"
    TRANSACTION_RECEIVED = TRANSACTION_STOCK_IN
    TRANSACTION_USED = TRANSACTION_STOCK_LEFT
    TRANSACTION_TYPES = (TRANSACTION_STOCK_IN, TRANSACTION_STOCK_LEFT)

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=True)
    material_id = db.Column(db.Integer, db.ForeignKey("materials.id"), nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    quantity_left = db.Column(db.Float, nullable=True)
    weight_per_quantity = db.Column(db.Float, nullable=True)
    gross_weight = db.Column(db.Float, nullable=True)
    tw = db.Column(db.Float, nullable=True)
    net_weight = db.Column(db.Float, nullable=True)
    micron = db.Column(db.String(50))
    where_used = db.Column(db.Text)
    used_in_printing = db.Column(db.Boolean, default=False, nullable=False)
    used_in_lamination = db.Column(db.Boolean, default=False, nullable=False)
    printing_production = db.Column(db.Float, nullable=True)
    lamination_production = db.Column(db.Float, nullable=True)
    transaction_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="material_transactions")
    material = db.relationship("Material", back_populates="transactions")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class HallStockItem(db.Model):
    """In-hall or machine-hall material balance. Separate from printing stock ledgers."""

    __tablename__ = "hall_stock_items"

    LOCATION_IN_HALL = "in_hall"
    LOCATION_MACHINE = "machine_hall"

    id = db.Column(db.Integer, primary_key=True)
    location = db.Column(db.String(20), nullable=False)
    material_name = db.Column(db.String(150), nullable=False)
    material_type = db.Column(db.String(100), nullable=False, default="")
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50), default="")
    rolls_left = db.Column(db.Float, nullable=True)
    kg = db.Column(db.Float, nullable=True)
    # Optional weight of each roll in KG, as a JSON list, e.g. [168.8, 168.8, 30].
    # It may cover only part of the stock: kg stays the authoritative total.
    roll_weights = db.Column(db.Text, nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def location_label(self) -> str:
        if self.location == self.LOCATION_MACHINE:
            return "Machine Hall"
        return "In Hall"

    @property
    def roll_list(self) -> list:
        from app.services.hall_stock import load_rolls

        return load_rolls(self.roll_weights)

    @property
    def roll_groups(self) -> list:
        """[(weight, count), ...] in first-seen order, e.g. [(168.8, 5), (30.0, 1)]."""
        from app.services.hall_stock import group_rolls

        return group_rolls(self.roll_list)

    @property
    def roll_spec(self) -> str:
        """The roll weights in the shorthand people type: '168.8x5 + 30x1'."""
        from app.services.hall_stock import format_roll_spec

        return format_roll_spec(self.roll_list)

    @property
    def untracked_kg(self) -> float:
        """KG not covered by the listed roll weights (0 when every roll is listed)."""
        rolls = self.roll_list
        if not rolls:
            return 0.0
        extra = float(self.kg or 0) - sum(rolls)
        return extra if extra > 0.01 else 0.0

    @property
    def roll_excess_kg(self) -> float:
        """KG by which the listed rolls exceed the stock (after a part-roll transfer or use)."""
        rolls = self.roll_list
        if not rolls:
            return 0.0
        extra = sum(rolls) - float(self.kg or 0)
        return extra if extra > 0.05 else 0.0


class HallStockMovement(db.Model):
    """Transfer into machine hall, material used from machine hall, or material moved back
    from machine hall to in hall (return)."""

    __tablename__ = "hall_stock_movements"

    TYPE_TRANSFER = "transfer"
    TYPE_USED = "used"
    # Machine Hall -> In Hall: source_item_id = the Machine Hall row, dest_item_id = In Hall.
    TYPE_RETURN = "return"

    id = db.Column(db.Integer, primary_key=True)
    movement_type = db.Column(db.String(20), nullable=False)
    movement_date = db.Column(db.Date, nullable=False)
    source_item_id = db.Column(db.Integer, db.ForeignKey("hall_stock_items.id"), nullable=True)
    dest_item_id = db.Column(db.Integer, db.ForeignKey("hall_stock_items.id"), nullable=True)
    material_name = db.Column(db.String(150), nullable=False)
    material_type = db.Column(db.String(100), default="")
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50), default="")
    gross_kg = db.Column(db.Float, nullable=True)
    rolls = db.Column(db.Float, nullable=True)
    # Weights of the specific rolls moved (JSON list), so deleting a transfer can put them back.
    roll_weights = db.Column(db.Text, nullable=True)
    where_used = db.Column(db.Text)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    @property
    def roll_groups(self) -> list:
        """Weights of the rolls moved, grouped: [(168.8, 5), (30.0, 1)]."""
        from app.services.hall_stock import group_rolls, load_rolls

        return group_rolls(load_rolls(self.roll_weights))

    @property
    def before_stock_count(self) -> bool:
        """Recorded before the last stock count: deleting it doesn't move stock."""
        from app.services.hall_stock import is_before_stock_count

        return is_before_stock_count(self)

    @property
    def before_in_hall_count(self) -> bool:
        """Transfer made before the In Hall-only count: deleting it only changes Machine Hall."""
        from app.services.hall_stock import is_before_in_hall_count

        return is_before_in_hall_count(self)

    @property
    def before_machine_count(self) -> bool:
        """Transfer made before a Machine Hall count: deleting it doesn't change Machine Hall."""
        from app.services.hall_stock import is_before_machine_count

        return is_before_machine_count(self)

    source_item = db.relationship("HallStockItem", foreign_keys=[source_item_id])
    dest_item = db.relationship("HallStockItem", foreign_keys=[dest_item_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class HallStockPurchase(db.Model):
    """A purchase of printing material received straight into In Hall or Machine Hall.

    Saving one adds its KG / rolls / roll weights to the matching hall stock row (same rules as
    "Add Stock"), and the purchase itself stays here as a separate record. Deleting it takes
    that stock back out of the hall.
    """

    __tablename__ = "hall_stock_purchases"

    id = db.Column(db.Integer, primary_key=True)
    location = db.Column(db.String(20), nullable=False)
    purchase_date = db.Column(db.Date, nullable=False)
    supplier_name = db.Column(db.String(200), default="")
    bill_no = db.Column(db.String(100), default="")
    item_id = db.Column(db.Integer, db.ForeignKey("hall_stock_items.id"), nullable=True)
    material_name = db.Column(db.String(150), nullable=False)
    material_type = db.Column(db.String(100), default="")
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50), default="")
    kg = db.Column(db.Float, nullable=False)
    rolls = db.Column(db.Float, nullable=True)
    roll_weights = db.Column(db.Text, nullable=True)
    rate_per_kg = db.Column(db.Float, nullable=True)
    amount = db.Column(db.Float, nullable=True)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    @property
    def before_count(self) -> bool:
        """Recorded before the latest stock count of its hall (3 Dec 2026): the counted rows
        already include it, so deleting it removes the record only."""
        from app.services.hall_stock import in_hall_count_last_purchase_id, machine_count_last_purchase_id

        # The count imports unlinked every earlier purchase of that hall (item_id None); new
        # purchases are always linked to their row, so an id reused by SQLite can't qualify.
        if self.item_id is not None or not self.id:
            return False
        if self.location == HallStockItem.LOCATION_IN_HALL:
            return self.id <= in_hall_count_last_purchase_id()
        if self.location == HallStockItem.LOCATION_MACHINE:
            return self.id <= machine_count_last_purchase_id()
        return False

    item = db.relationship("HallStockItem", foreign_keys=[item_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def location_label(self) -> str:
        return "Machine Hall" if self.location == HallStockItem.LOCATION_MACHINE else "In Hall"

    @property
    def roll_list(self) -> list:
        from app.services.hall_stock import load_rolls

        return load_rolls(self.roll_weights)

    @property
    def roll_spec(self) -> str:
        from app.services.hall_stock import format_roll_spec

        return format_roll_spec(self.roll_list)


class ProductionJob(db.Model):
    """Saved job names for Stock Left 'Where Used' autocomplete."""

    __tablename__ = "production_jobs"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class StockPurchaseReceipt(db.Model):
    """Purchase receipt screenshot for ink or materials stock received."""

    __tablename__ = "stock_purchase_receipts"

    MODULE_INK = "ink"
    MODULE_MATERIALS = "materials"

    id = db.Column(db.Integer, primary_key=True)
    module = db.Column(db.String(20), nullable=False)
    receipt_date = db.Column(db.Date, nullable=False)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=True)
    inventory_transaction_id = db.Column(
        db.Integer, db.ForeignKey("inventory_transactions.id"), nullable=True
    )
    material_transaction_id = db.Column(
        db.Integer, db.ForeignKey("material_transactions.id"), nullable=True
    )
    title = db.Column(db.String(200))
    amount = db.Column(db.Float)
    screenshot_filename = db.Column(db.String(255), nullable=False)
    # deferred: the image bytes load only when the file is opened, not for every list/query
    screenshot_data = db.deferred(db.Column(db.LargeBinary))
    screenshot_mimetype = db.Column(db.String(100))
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company")
    inventory_transaction = db.relationship("InventoryTransaction")
    material_transaction = db.relationship("MaterialTransaction")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class GlueItem(db.Model):
    __tablename__ = "glue_items"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    unit_type = db.Column(db.String(20), nullable=False, default="Kg")
    low_stock_threshold = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="glue_items")
    opening_stocks = db.relationship("GlueOpeningStock", back_populates="item", lazy="dynamic")
    transactions = db.relationship("GlueTransaction", back_populates="item", lazy="dynamic")

    __table_args__ = (db.UniqueConstraint("company_id", "name", name="uq_company_glue"),)

    @property
    def display_name(self):
        return f"{self.name} ({self.unit_type})"


class GlueOpeningStock(db.Model):
    __tablename__ = "glue_opening_stock"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("glue_items.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False, default=0)
    as_of_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="glue_opening_stocks")
    item = db.relationship("GlueItem", back_populates="opening_stocks")
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    __table_args__ = (db.UniqueConstraint("company_id", "item_id", name="uq_glue_opening_stock"),)


class GlueTransaction(db.Model):
    __tablename__ = "glue_transactions"

    TRANSACTION_RECEIVED = "Stock Received"
    TRANSACTION_USED = "Stock Used"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("glue_items.id"), nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    quantity_left = db.Column(db.Float, nullable=True)
    weight_per_quantity = db.Column(db.Float, nullable=True)
    gross_weight = db.Column(db.Float, nullable=True)
    tw = db.Column(db.Float, nullable=True)
    net_weight = db.Column(db.Float, nullable=True)
    transaction_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="glue_transactions")
    item = db.relationship("GlueItem", back_populates="transactions")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ChemicalItem(db.Model):
    __tablename__ = "chemical_items"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    unit_type = db.Column(db.String(20), nullable=False, default="Kg")
    low_stock_threshold = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="chemical_items")
    opening_stocks = db.relationship("ChemicalOpeningStock", back_populates="item", lazy="dynamic")
    transactions = db.relationship("ChemicalTransaction", back_populates="item", lazy="dynamic")

    __table_args__ = (db.UniqueConstraint("company_id", "name", name="uq_company_chemical"),)

    @property
    def display_name(self):
        return f"{self.name} ({self.unit_type})"


class ChemicalOpeningStock(db.Model):
    __tablename__ = "chemical_opening_stock"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("chemical_items.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False, default=0)
    as_of_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="chemical_opening_stocks")
    item = db.relationship("ChemicalItem", back_populates="opening_stocks")
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    __table_args__ = (
        db.UniqueConstraint("company_id", "item_id", name="uq_chemical_opening_stock"),
    )


class ChemicalTransaction(db.Model):
    __tablename__ = "chemical_transactions"

    TRANSACTION_RECEIVED = "Stock Received"
    TRANSACTION_USED = "Stock Used"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("chemical_items.id"), nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    quantity_left = db.Column(db.Float, nullable=True)
    weight_per_quantity = db.Column(db.Float, nullable=True)
    gross_weight = db.Column(db.Float, nullable=True)
    tw = db.Column(db.Float, nullable=True)
    net_weight = db.Column(db.Float, nullable=True)
    transaction_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    company = db.relationship("Company", back_populates="chemical_transactions")
    item = db.relationship("ChemicalItem", back_populates="transactions")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class User(UserMixin, db.Model):
    __tablename__ = "users"

    ROLE_ADMIN = "admin"
    ROLE_MANAGER = "manager"
    ROLE_VIEWER = "viewer"
    ROLE_DASHBOARD = "dashboard"
    ROLES = (ROLE_ADMIN, ROLE_MANAGER, ROLE_VIEWER, ROLE_DASHBOARD)

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=ROLE_VIEWER)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def can_edit(self):
        return self.role in (self.ROLE_ADMIN, self.ROLE_MANAGER)

    def is_dashboard_only(self):
        return self.role == self.ROLE_DASHBOARD

    def can_view_sensitive(self):
        return not self.is_dashboard_only()

    def is_admin(self):
        return self.role == self.ROLE_ADMIN


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(50), nullable=False)
    entity_type = db.Column(db.String(50), nullable=False)
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User", foreign_keys=[user_id])


class AppSetting(db.Model):
    __tablename__ = "app_settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.String(255), nullable=False)


class ShBank(db.Model):
    """Bank context for SH Traders — each bank has separate records and opening balance."""

    __tablename__ = "sh_banks"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    opening_balance = db.Column(db.Float, nullable=False, default=0)
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class ShAccountLoan(db.Model):
    """Record-only note of money lent / returned between SH Traders accounts (banks).

    Kept for remembrance: it does NOT post anything to the bank ledgers or change balances.
    Money moved from_bank -> to_bank; entry_type labels it ("loan" given, or "return" of an
    earlier loan). What one account owes another = everything it received from that account
    minus everything it sent back.
    """

    __tablename__ = "sh_account_loans"

    TYPE_LOAN = "loan"
    TYPE_RETURN = "return"

    id = db.Column(db.Integer, primary_key=True)
    loan_date = db.Column(db.Date, nullable=False)
    from_bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=False)
    to_bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    entry_type = db.Column(db.String(20), nullable=False, default=TYPE_LOAN)
    reference = db.Column(db.String(150), default="")
    note = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    from_bank = db.relationship("ShBank", foreign_keys=[from_bank_id])
    to_bank = db.relationship("ShBank", foreign_keys=[to_bank_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def type_label(self) -> str:
        return "Loan returned" if self.entry_type == self.TYPE_RETURN else "Loan given"


class ShSupplierCompany(db.Model):
    """Supplier companies SH Traders purchases material from."""

    __tablename__ = "sh_supplier_companies"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    purchases = db.relationship("ShPurchase", back_populates="supplier", lazy="dynamic")


class ShClientCompany(db.Model):
    """Client companies — purchased on behalf of (Purchased For)."""

    __tablename__ = "sh_client_companies"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    purchases = db.relationship("ShPurchase", back_populates="client", lazy="dynamic")


class ShPartnerCompany(db.Model):
    """Business partners — co-investors on stock purchases with their own ledger."""

    __tablename__ = "sh_partner_companies"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    purchase_shares = db.relationship(
        "ShPurchasePartnerShare", back_populates="partner", lazy="dynamic"
    )


class ShProfitLossRecord(db.Model):
    """Standalone profit/loss record — does not affect bank or party ledgers."""

    __tablename__ = "sh_profit_loss_records"

    BROKER_DT = "dt"
    BROKER_AKRAM = "akram"
    BROKER_AWAIS = "awais"
    BROKER_HAMAS = "hamas"  # older records only — replaced by DT for new ones
    BROKER_LABELS = {
        BROKER_DT: "DT",
        BROKER_AKRAM: "Akram Broker (Askari)",
        BROKER_AWAIS: "Awais",
        BROKER_HAMAS: "Hamas Broker",
    }
    # What a new record can be saved as (the old Hamas Broker stays only on old records).
    BROKER_CHOICES = (BROKER_DT, BROKER_AKRAM, BROKER_AWAIS)
    BROKER_CHIPS = {
        BROKER_DT: "chip-blue",
        BROKER_AKRAM: "chip-violet",
        BROKER_AWAIS: "chip-amber",
        BROKER_HAMAS: "chip-gray",
    }
    # DT profit split: Hamas takes 30% of the profit; T and D share the remaining 70%
    # as 66.67% / 33.33% (2 : 1). Worked out from the FINAL profit (after extra charges).
    DT_HAMAS_PERCENT = 30.0
    DT_REST_SPLIT = (("T", 2, "66.67%"), ("D", 1, "33.33%"))

    @classmethod
    def split_dt_profit(cls, profit: float) -> list[dict]:
        """Shares of a DT profit; the last share takes the rounding so they add up exactly."""
        profit = round(float(profit or 0), 2)
        if profit <= 0:
            return []
        hamas = round(profit * cls.DT_HAMAS_PERCENT / 100, 2)
        rest = round(profit - hamas, 2)
        parts_total = sum(weight for _, weight, _ in cls.DT_REST_SPLIT)
        rest_pct = 100 - cls.DT_HAMAS_PERCENT
        shares = [
            {
                "name": "Hamas",
                "percent": f"{cls.DT_HAMAS_PERCENT:g}%",
                "basis": "of profit",
                "of_total": f"{cls.DT_HAMAS_PERCENT:g}%",
                "amount": hamas,
            }
        ]
        given = 0.0
        for index, (name, weight, label) in enumerate(cls.DT_REST_SPLIT):
            last = index == len(cls.DT_REST_SPLIT) - 1
            amount = round(rest - given, 2) if last else round(rest * weight / parts_total, 2)
            given += amount
            shares.append(
                {
                    "name": name,
                    "percent": label,
                    "basis": f"of remaining {rest_pct:g}%",
                    "of_total": f"{rest_pct * weight / parts_total:.2f}%",
                    "amount": amount,
                }
            )
        return shares

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    record_date = db.Column(db.Date, nullable=False)
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    purchase_kg = db.Column(db.Float, nullable=False)
    purchase_rate_per_kg = db.Column(db.Float, nullable=False)
    purchase_total = db.Column(db.Float, nullable=False)
    sold_kg = db.Column(db.Float, nullable=False)
    sold_rate_per_kg = db.Column(db.Float, nullable=False)
    sold_total = db.Column(db.Float, nullable=False)
    # profit_amount / loss_amount are the FINAL result, after extra charges.
    profit_amount = db.Column(db.Float, nullable=False, default=0)
    loss_amount = db.Column(db.Float, nullable=False, default=0)
    # Charges placed after the profit is worked out (freight, labour, commission …):
    # JSON list of {"label": str, "amount": float}; the total is taken off the profit.
    extra_charges = db.Column(db.Text)
    extra_charges_total = db.Column(db.Float, nullable=False, default=0)
    broker = db.Column(db.String(20), nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    # Several items (different sizes) in one record. Only stored when there are 2 or more;
    # the record's own material / size / KG / rate / total columns then hold the summary
    # (names and sizes joined, KG and totals added up, rates = total ÷ KG).
    items = db.relationship(
        "ShProfitLossItem",
        order_by="ShProfitLossItem.position",
        cascade="all, delete-orphan",
        back_populates="record",
    )

    @property
    def item_lines(self) -> list:
        """The record's items — or the record itself as its only item (single-item records)."""
        return list(self.items) if self.items else [self]

    @property
    def is_multi_item(self) -> bool:
        return len(self.items) > 1

    @property
    def broker_label(self) -> str:
        return self.BROKER_LABELS.get(self.broker, self.broker)

    @property
    def broker_chip(self) -> str:
        return self.BROKER_CHIPS.get(self.broker, "chip-gray")

    @property
    def profit_shares(self) -> list[dict]:
        """DT records: Hamas / T / D shares of the final profit. Others: []."""
        if self.broker != self.BROKER_DT:
            return []
        return self.split_dt_profit(self.profit_amount)

    @property
    def net_result(self) -> float:
        """Sold total minus purchase total — the profit BEFORE extra charges."""
        return float(self.sold_total or 0) - float(self.purchase_total or 0)

    @property
    def profit_before_charges(self) -> float:
        return self.net_result

    @property
    def charges_total(self) -> float:
        return float(self.extra_charges_total or 0)

    @property
    def charges_list(self) -> list[dict]:
        import json

        try:
            items = json.loads(self.extra_charges or "[]")
        except (TypeError, ValueError):
            return []
        out = []
        for item in items if isinstance(items, list) else []:
            try:
                amount = float(item.get("amount") or 0)
            except (AttributeError, TypeError, ValueError):
                continue
            if amount:
                out.append({"label": str(item.get("label") or "Extra charge"), "amount": amount})
        return out

    @property
    def final_result(self) -> float:
        """Profit after extra charges (negative = loss)."""
        return self.net_result - self.charges_total



class ShProfitLossItem(db.Model):
    """One item (material + size) of a multi-item profit/loss record."""

    __tablename__ = "sh_profit_loss_items"

    id = db.Column(db.Integer, primary_key=True)
    record_id = db.Column(
        db.Integer,
        db.ForeignKey("sh_profit_loss_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position = db.Column(db.Integer, nullable=False, default=0)
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    purchase_kg = db.Column(db.Float, nullable=False)
    purchase_rate_per_kg = db.Column(db.Float, nullable=False)
    purchase_total = db.Column(db.Float, nullable=False)
    sold_kg = db.Column(db.Float, nullable=False)
    sold_rate_per_kg = db.Column(db.Float, nullable=False)
    sold_total = db.Column(db.Float, nullable=False)

    record = db.relationship("ShProfitLossRecord", back_populates="items")

    @property
    def profit_before_charges(self) -> float:
        return float(self.sold_total or 0) - float(self.purchase_total or 0)

class ShInvestorPurchase(db.Model):
    """Investor stock purchase — internal record only, no ledger impact."""

    __tablename__ = "sh_investor_purchases"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    purchase_date = db.Column(db.Date, nullable=False)
    partner_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_partner_companies.id"), nullable=False
    )
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    quantity_kg = db.Column(db.Float, nullable=False)
    rate_per_kg = db.Column(db.Float, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    investment_amount = db.Column(db.Float, nullable=False)
    supplier_name = db.Column(db.String(150))
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    partner = db.relationship("ShPartnerCompany")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    sales = db.relationship("ShInvestorSale", back_populates="purchase", lazy="dynamic")


class ShInvestorSale(db.Model):
    """Investor-attributed sale bill — internal record only."""

    __tablename__ = "sh_investor_sales"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    sale_date = db.Column(db.Date, nullable=False)
    invoice_number = db.Column(db.String(30), nullable=False)
    partner_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_partner_companies.id"), nullable=False
    )
    client_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    purchase_id = db.Column(db.Integer, db.ForeignKey("sh_investor_purchases.id"))
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    quantity_kg = db.Column(db.Float, nullable=False)
    rate_per_kg = db.Column(db.Float, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    partner = db.relationship("ShPartnerCompany")
    client = db.relationship("ShClientCompany")
    purchase = db.relationship("ShInvestorPurchase", back_populates="sales")
    payments = db.relationship(
        "ShInvestorSalePayment",
        back_populates="sale",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ShInvestorSalePayment(db.Model):
    """Payment received against an investor sale invoice — internal record only."""

    __tablename__ = "sh_investor_sale_payments"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    payment_date = db.Column(db.Date, nullable=False)
    partner_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_partner_companies.id"), nullable=False
    )
    client_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    sale_id = db.Column(
        db.Integer, db.ForeignKey("sh_investor_sales.id", ondelete="CASCADE"), nullable=False
    )
    amount_received = db.Column(db.Float, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    partner = db.relationship("ShPartnerCompany")
    client = db.relationship("ShClientCompany")
    sale = db.relationship("ShInvestorSale", back_populates="payments")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ShPurchase(db.Model):
    __tablename__ = "sh_purchases"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    date_purchased = db.Column(db.Date, nullable=False)
    supplier_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_supplier_companies.id"), nullable=False
    )
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50))
    total_kg = db.Column(db.Float, nullable=False)
    rate_per_1000_kg = db.Column(db.Float, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    paid_amount = db.Column(db.Float, nullable=False, default=0)
    client_rate_per_kg = db.Column(db.Float, nullable=True)
    client_total_amount = db.Column(db.Float, nullable=True)
    client_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    has_partnership = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    supplier = db.relationship("ShSupplierCompany", back_populates="purchases")
    client = db.relationship("ShClientCompany", back_populates="purchases")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    partner_shares = db.relationship(
        "ShPurchasePartnerShare",
        back_populates="purchase",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def amount_due(self) -> float:
        return float(self.total_amount or 0) - float(self.paid_amount or 0)

    @property
    def estimated_profit(self) -> float:
        if self.client_total_amount is None:
            return 0.0
        return float(self.client_total_amount or 0) - float(self.total_amount or 0)


class ShPurchasePartnerShare(db.Model):
    """Partner investment and profit share for a specific purchase."""

    __tablename__ = "sh_purchase_partner_shares"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(
        db.Integer, db.ForeignKey("sh_purchases.id", ondelete="CASCADE"), nullable=False
    )
    partner_id = db.Column(
        db.Integer, db.ForeignKey("sh_partner_companies.id"), nullable=False
    )
    investment_amount = db.Column(db.Float, nullable=False, default=0)
    investment_percent = db.Column(db.Float, nullable=False, default=0)
    profit_percent = db.Column(db.Float, nullable=False, default=0)

    purchase = db.relationship("ShPurchase", back_populates="partner_shares")
    partner = db.relationship("ShPartnerCompany", back_populates="purchase_shares")


class ShOpeningBalance(db.Model):
    __tablename__ = "sh_opening_balance"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    amount = db.Column(db.Float, nullable=False, default=0)
    notes = db.Column(db.Text)
    set_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    set_by = db.relationship("User", foreign_keys=[set_by_id])


class ShLedgerEntry(db.Model):
    __tablename__ = "sh_ledger_entries"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    entry_date = db.Column(db.Date, nullable=False)
    debit = db.Column(db.Float, nullable=False, default=0)
    credit = db.Column(db.Float, nullable=False, default=0)
    supplier_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_supplier_companies.id"), nullable=True
    )
    client_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=True
    )
    partner_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_partner_companies.id"), nullable=True
    )
    purchase_id = db.Column(db.Integer, db.ForeignKey("sh_purchases.id"), nullable=True)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    supplier = db.relationship("ShSupplierCompany")
    client = db.relationship("ShClientCompany")
    partner = db.relationship("ShPartnerCompany")
    purchase = db.relationship("ShPurchase", foreign_keys=[purchase_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ShCombinedPayment(db.Model):
    """A party's payments on one date shown as ONE payment in the party ledgers (pages + PDFs),
    e.g. MACPAC paid Rs 137,608 from one bank and Rs 562,392 from another on 27-Nov -> one
    Rs 700,000 payment. Display only: amounts, balances and each bank's own records are unchanged.
    Stored per (party, date) — not per row — because bank-payment rows in the party ledgers are
    recreated whenever their bank entry is edited. party_kind: "supplier" | "client"."""

    __tablename__ = "sh_combined_payments"
    __table_args__ = (
        db.UniqueConstraint("party_kind", "party_id", "pay_date", name="uq_sh_combined_payment"),
    )

    id = db.Column(db.Integer, primary_key=True)
    party_kind = db.Column(db.String(10), nullable=False)
    party_id = db.Column(db.Integer, nullable=False)
    pay_date = db.Column(db.Date, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class ShPaymentScreenshot(db.Model):
    """Payment proof screenshot uploaded for supplier payments."""

    __tablename__ = "sh_payment_screenshots"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    payment_date = db.Column(db.Date, nullable=False)
    supplier_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_supplier_companies.id"), nullable=False
    )
    amount_paid = db.Column(db.Float)
    purchase_id = db.Column(db.Integer, db.ForeignKey("sh_purchases.id"))
    screenshot_filename = db.Column(db.String(255), nullable=False)
    # deferred: the image bytes load only when the file is opened, not for every list/query
    screenshot_data = db.deferred(db.Column(db.LargeBinary))
    screenshot_mimetype = db.Column(db.String(100))
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    supplier = db.relationship("ShSupplierCompany")
    purchase = db.relationship("ShPurchase")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ShGatePassScreenshot(db.Model):
    """Gate pass photo/screenshot uploaded for a specific day."""

    __tablename__ = "sh_gate_pass_screenshots"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    gate_pass_date = db.Column(db.Date, nullable=False)
    sold_to_client_id = db.Column(db.Integer, db.ForeignKey("sh_client_companies.id"))
    sale_invoice_id = db.Column(db.Integer, db.ForeignKey("sh_sale_invoices.id"))
    title = db.Column(db.String(150))
    screenshot_filename = db.Column(db.String(255), nullable=False)
    # deferred: the image bytes load only when the file is opened, not for every list/query
    screenshot_data = db.deferred(db.Column(db.LargeBinary))
    screenshot_mimetype = db.Column(db.String(100))
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    sold_to = db.relationship("ShClientCompany")
    sale_invoice = db.relationship("ShSaleInvoice")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ShGatePass(db.Model):
    __tablename__ = "sh_gate_passes"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    gate_pass_number = db.Column(db.String(30), unique=True, nullable=False)
    issued_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    sold_to_client_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    supplier_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_supplier_companies.id"), nullable=False
    )
    purchase_id = db.Column(db.Integer, db.ForeignKey("sh_purchases.id"))
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50))
    rolls = db.Column(db.Float)
    gross_weight_per_roll = db.Column(db.Float)
    net_weight_per_roll = db.Column(db.Float)
    cone_weight_per_roll = db.Column(db.Float)
    gross_weight = db.Column(db.Float, nullable=False)
    net_weight = db.Column(db.Float, nullable=False)
    amount_per_kg = db.Column(db.Float, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    sold_to = db.relationship("ShClientCompany")
    supplier = db.relationship("ShSupplierCompany")
    purchase = db.relationship("ShPurchase")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    roll_items = db.relationship(
        "ShGatePassRoll",
        back_populates="gate_pass",
        lazy="joined",
        cascade="all, delete-orphan",
        order_by="ShGatePassRoll.roll_number",
    )


class ShGatePassRoll(db.Model):
    __tablename__ = "sh_gate_pass_rolls"

    id = db.Column(db.Integer, primary_key=True)
    gate_pass_id = db.Column(
        db.Integer,
        db.ForeignKey("sh_gate_passes.id", ondelete="CASCADE"),
        nullable=False,
    )
    roll_number = db.Column(db.Integer, nullable=False)
    gross_weight = db.Column(db.Float, nullable=False)

    gate_pass = db.relationship("ShGatePass", back_populates="roll_items")

    __table_args__ = (
        db.UniqueConstraint("gate_pass_id", "roll_number", name="uq_gate_pass_roll"),
    )


class ShSaleInvoice(db.Model):
    __tablename__ = "sh_sale_invoices"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=True)
    invoice_number = db.Column(db.String(30), unique=True, nullable=False)
    invoice_date = db.Column(db.Date, nullable=False)
    factory_challan_no = db.Column(db.String(50))
    sold_to_client_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    location = db.Column(db.String(100), nullable=False, default="MULTAN")
    previous_balance = db.Column(db.Float, nullable=False, default=0)
    previous_balance_type = db.Column(db.String(2), nullable=False, default="DR")
    current_balance = db.Column(db.Float, nullable=False, default=0)
    current_balance_type = db.Column(db.String(2), nullable=False, default="DR")
    total_amount = db.Column(db.Float, nullable=False, default=0)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    sold_to = db.relationship("ShClientCompany")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    lines = db.relationship(
        "ShSaleInvoiceLine",
        back_populates="invoice",
        lazy="joined",
        cascade="all, delete-orphan",
        order_by="ShSaleInvoiceLine.line_number",
    )


class ShSaleInvoiceLine(db.Model):
    __tablename__ = "sh_sale_invoice_lines"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(
        db.Integer,
        db.ForeignKey("sh_sale_invoices.id", ondelete="CASCADE"),
        nullable=False,
    )
    line_number = db.Column(db.Integer, nullable=False)
    item_name = db.Column(db.String(200), nullable=False)
    size = db.Column(db.String(100), default="")
    qty = db.Column(db.Float, nullable=False, default=0)
    qty_unit = db.Column(db.String(30), nullable=False, default="Roll/Reel")
    gross_weight = db.Column(db.Float, nullable=False, default=0)
    net_weight = db.Column(db.Float, nullable=False, default=0)
    unit_price = db.Column(db.Float, nullable=False, default=0)
    line_total = db.Column(db.Float, nullable=False, default=0)

    invoice = db.relationship("ShSaleInvoice", back_populates="lines")

    __table_args__ = (
        db.UniqueConstraint("invoice_id", "line_number", name="uq_sale_invoice_line"),
    )


class ShClientLedgerEntry(db.Model):
    """Manual client ledger entry — same field options as sale invoice."""

    __tablename__ = "sh_client_ledger_entries"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=False)
    entry_date = db.Column(db.Date, nullable=False)
    reference_number = db.Column(db.String(30), nullable=False)
    factory_challan_no = db.Column(db.String(50))
    sold_to_client_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    location = db.Column(db.String(100), nullable=False, default="MULTAN")
    previous_balance = db.Column(db.Float, nullable=False, default=0)
    previous_balance_type = db.Column(db.String(2), nullable=False, default="DR")
    current_balance = db.Column(db.Float, nullable=False, default=0)
    current_balance_type = db.Column(db.String(2), nullable=False, default="DR")
    total_amount = db.Column(db.Float, nullable=False, default=0)
    entry_type = db.Column(db.String(20), nullable=False, default="sale")
    source_bank_ledger_id = db.Column(
        db.Integer, db.ForeignKey("sh_ledger_entries.id"), nullable=True
    )
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    sold_to = db.relationship("ShClientCompany")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    lines = db.relationship(
        "ShClientLedgerLine",
        back_populates="entry",
        lazy="joined",
        cascade="all, delete-orphan",
        order_by="ShClientLedgerLine.line_number",
    )


class ShClientLedgerLine(db.Model):
    __tablename__ = "sh_client_ledger_lines"

    id = db.Column(db.Integer, primary_key=True)
    entry_id = db.Column(
        db.Integer,
        db.ForeignKey("sh_client_ledger_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    line_number = db.Column(db.Integer, nullable=False)
    item_name = db.Column(db.String(200), nullable=False)
    size = db.Column(db.String(100), default="")
    qty = db.Column(db.Float, nullable=False, default=0)
    qty_unit = db.Column(db.String(30), nullable=False, default="Roll/Reel")
    gross_weight = db.Column(db.Float, nullable=False, default=0)
    net_weight = db.Column(db.Float, nullable=False, default=0)
    unit_price = db.Column(db.Float, nullable=False, default=0)
    line_total = db.Column(db.Float, nullable=False, default=0)

    entry = db.relationship("ShClientLedgerEntry", back_populates="lines")

    __table_args__ = (
        db.UniqueConstraint("entry_id", "line_number", name="uq_client_ledger_line"),
    )


class ShSupplierLedgerEntry(db.Model):
    """Manual supplier ledger entry — same field options as sale invoice."""

    __tablename__ = "sh_supplier_ledger_entries"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=False)
    entry_date = db.Column(db.Date, nullable=False)
    reference_number = db.Column(db.String(30), nullable=False)
    factory_challan_no = db.Column(db.String(50))
    supplier_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_supplier_companies.id"), nullable=False
    )
    location = db.Column(db.String(100), nullable=False, default="MULTAN")
    previous_balance = db.Column(db.Float, nullable=False, default=0)
    previous_balance_type = db.Column(db.String(2), nullable=False, default="DR")
    current_balance = db.Column(db.Float, nullable=False, default=0)
    current_balance_type = db.Column(db.String(2), nullable=False, default="DR")
    total_amount = db.Column(db.Float, nullable=False, default=0)
    entry_type = db.Column(db.String(20), nullable=False, default="sale")
    source_bank_ledger_id = db.Column(
        db.Integer, db.ForeignKey("sh_ledger_entries.id"), nullable=True
    )
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    supplier = db.relationship("ShSupplierCompany")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    lines = db.relationship(
        "ShSupplierLedgerLine",
        back_populates="entry",
        lazy="joined",
        cascade="all, delete-orphan",
        order_by="ShSupplierLedgerLine.line_number",
    )


class ShSupplierLedgerLine(db.Model):
    __tablename__ = "sh_supplier_ledger_lines"

    id = db.Column(db.Integer, primary_key=True)
    entry_id = db.Column(
        db.Integer,
        db.ForeignKey("sh_supplier_ledger_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    line_number = db.Column(db.Integer, nullable=False)
    item_name = db.Column(db.String(200), nullable=False)
    size = db.Column(db.String(100), default="")
    qty = db.Column(db.Float, nullable=False, default=0)
    qty_unit = db.Column(db.String(30), nullable=False, default="Roll/Reel")
    gross_weight = db.Column(db.Float, nullable=False, default=0)
    net_weight = db.Column(db.Float, nullable=False, default=0)
    unit_price = db.Column(db.Float, nullable=False, default=0)
    line_total = db.Column(db.Float, nullable=False, default=0)

    entry = db.relationship("ShSupplierLedgerEntry", back_populates="lines")

    __table_args__ = (
        db.UniqueConstraint("entry_id", "line_number", name="uq_supplier_ledger_line"),
    )


class ShOrderConfirmation(db.Model):
    """Order confirmation slip for client material orders."""

    __tablename__ = "sh_order_confirmations"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=False)
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50))
    total_kg = db.Column(db.Float, nullable=False)
    client_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    client = db.relationship("ShClientCompany")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class ShPaymentReceipt(db.Model):
    """Payment received confirmation slip for clients."""

    __tablename__ = "sh_payment_receipts"

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("sh_banks.id"), nullable=False)
    receipt_number = db.Column(db.String(30), nullable=False)
    receipt_date = db.Column(db.Date, nullable=False)
    client_company_id = db.Column(
        db.Integer, db.ForeignKey("sh_client_companies.id"), nullable=False
    )
    amount_received = db.Column(db.Float, nullable=False)
    total_received = db.Column(db.Float, nullable=False)
    total_due = db.Column(db.Float, nullable=False)
    sale_invoice_id = db.Column(
        db.Integer, db.ForeignKey("sh_sale_invoices.id"), nullable=True
    )
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("ShBank")
    client = db.relationship("ShClientCompany")
    sale_invoice = db.relationship("ShSaleInvoice")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class HomeParty(db.Model):
    """Party in Home Ledger — person or entity for payments to give or receive."""

    __tablename__ = "home_parties"

    KIND_TO_PAY = "to_pay"
    KIND_TO_RECEIVE = "to_receive"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    balance_kind = db.Column(db.String(20), nullable=False, default=KIND_TO_PAY)
    opening_amount = db.Column(db.Float, nullable=False, default=0)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    entries = db.relationship(
        "HomeLedgerEntry", back_populates="party", lazy="dynamic", cascade="all, delete-orphan"
    )
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def kind_label(self) -> str:
        if self.balance_kind == self.KIND_TO_RECEIVE:
            return "To Receive"
        return "To Pay"


class HomeLedgerEntry(db.Model):
    __tablename__ = "home_ledger_entries"

    id = db.Column(db.Integer, primary_key=True)
    party_id = db.Column(db.Integer, db.ForeignKey("home_parties.id"), nullable=False)
    entry_date = db.Column(db.Date, nullable=False)
    given = db.Column(db.Float, nullable=False, default=0)
    received = db.Column(db.Float, nullable=False, default=0)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    party = db.relationship("HomeParty", back_populates="entries")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class BankAccount(db.Model):
    """Bank account in Bank Ledger — each account gets its own ledger page."""

    __tablename__ = "bank_accounts"

    id = db.Column(db.Integer, primary_key=True)
    bank_name = db.Column(db.String(150), nullable=False)
    account_title = db.Column(db.String(150))
    account_number = db.Column(db.String(50))
    branch = db.Column(db.String(150))
    opening_balance = db.Column(db.Float, nullable=False, default=0)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    entries = db.relationship(
        "BankLedgerEntry", back_populates="bank", lazy="dynamic", cascade="all, delete-orphan"
    )
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def display_name(self) -> str:
        if self.account_number:
            return f"{self.bank_name} — {self.account_number}"
        return self.bank_name


class BankLedgerEntry(db.Model):
    __tablename__ = "bank_ledger_entries"

    TYPE_STANDARD = "standard"
    TYPE_TRANSFER_IN = "transfer_in"
    TYPE_TRANSFER_OUT = "transfer_out"

    CATEGORY_GENERAL = ""
    CATEGORY_BILTY = "bilty"
    CATEGORY_EXTRA_EXPENSES = "extra_expenses"
    CATEGORY_LOADING_KHARCHA = "loading_kharcha"
    # Cash taken by hand by a person (e.g. "DASTI TAKEN by SAMI"); the person is in dasti_by.
    CATEGORY_DASTI = "dasti_taken"
    # Dasti money given back by that person (a deposit). It only reduces that person's Dasti
    # ("still with SAMI"); Extra Expenses are not touched.
    CATEGORY_DASTI_RETURNED = "dasti_returned"
    DASTI_CATEGORIES = (CATEGORY_DASTI, CATEGORY_DASTI_RETURNED)

    EXPENSE_CATEGORIES = (
        (CATEGORY_GENERAL, "General"),
        (CATEGORY_BILTY, "Bilty"),
        (CATEGORY_EXTRA_EXPENSES, "Extra Expenses"),
        (CATEGORY_LOADING_KHARCHA, "Loading Kharcha"),
        (CATEGORY_DASTI, "Dasti Taken"),
        (CATEGORY_DASTI_RETURNED, "Dasti Returned"),
    )

    id = db.Column(db.Integer, primary_key=True)
    bank_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id"), nullable=False)
    entry_date = db.Column(db.Date, nullable=False)
    deposit = db.Column(db.Float, nullable=False, default=0)
    withdrawal = db.Column(db.Float, nullable=False, default=0)
    entry_type = db.Column(db.String(20), nullable=False, default=TYPE_STANDARD)
    transfer_id = db.Column(db.Integer, db.ForeignKey("bank_transfers.id", ondelete="CASCADE"))
    expense_category = db.Column(db.String(30), nullable=False, default="")
    dasti_by = db.Column(db.String(100), default="")  # who took / returned the Dasti (DASTI_CATEGORIES only)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    bank = db.relationship("BankAccount", back_populates="entries")
    transfer = db.relationship("BankTransfer", back_populates="entries")
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def is_transfer(self) -> bool:
        return self.transfer_id is not None

    @property
    def type_label(self) -> str:
        if self.entry_type == self.TYPE_TRANSFER_IN:
            return "Transfer In"
        if self.entry_type == self.TYPE_TRANSFER_OUT:
            return "Transfer Out"
        return "Standard"

    @property
    def expense_category_label(self) -> str:
        if self.expense_category == self.CATEGORY_DASTI:
            return f"Dasti Taken by {self.dasti_by}" if self.dasti_by else "Dasti Taken"
        if self.expense_category == self.CATEGORY_DASTI_RETURNED:
            return f"Dasti Returned by {self.dasti_by}" if self.dasti_by else "Dasti Returned"
        labels = {
            self.CATEGORY_BILTY: "Bilty",
            self.CATEGORY_EXTRA_EXPENSES: "Extra Expenses",
            self.CATEGORY_LOADING_KHARCHA: "Loading Kharcha",
        }
        return labels.get(self.expense_category or "", "General")

    @property
    def counterparty_bank(self):
        if not self.transfer:
            return None
        if self.entry_type == self.TYPE_TRANSFER_OUT:
            return self.transfer.to_bank
        if self.entry_type == self.TYPE_TRANSFER_IN:
            return self.transfer.from_bank
        return None


class BankTransfer(db.Model):
    """Cross-bank transfer — creates matching withdrawal and deposit entries."""

    __tablename__ = "bank_transfers"

    id = db.Column(db.Integer, primary_key=True)
    transfer_date = db.Column(db.Date, nullable=False)
    from_bank_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id"), nullable=False)
    to_bank_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id"), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    reference = db.Column(db.String(100))
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    from_bank = db.relationship("BankAccount", foreign_keys=[from_bank_id])
    to_bank = db.relationship("BankAccount", foreign_keys=[to_bank_id])
    entries = db.relationship(
        "BankLedgerEntry",
        back_populates="transfer",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class PrintJob(db.Model):
    """Planned printing job with the materials and inks it needs."""

    __tablename__ = "print_jobs"

    STATUS_PENDING = "pending"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUSES = (STATUS_PENDING, STATUS_IN_PROGRESS, STATUS_COMPLETED, STATUS_CANCELLED)
    OPEN_STATUSES = (STATUS_PENDING, STATUS_IN_PROGRESS)
    STATUS_LABELS = {
        STATUS_PENDING: "Pending",
        STATUS_IN_PROGRESS: "In Printing",
        STATUS_COMPLETED: "Completed",
        STATUS_CANCELLED: "Cancelled",
    }

    id = db.Column(db.Integer, primary_key=True)
    job_number = db.Column(db.String(30), unique=True, nullable=False)
    job_date = db.Column(db.Date, nullable=False)
    job_name = db.Column(db.String(200), nullable=False)
    customer_name = db.Column(db.String(150))
    production_qty = db.Column(db.Float, nullable=True)
    production_unit = db.Column(db.String(20), nullable=True, default="KG")
    # One-time token from the Add Job form, so a retried save never creates a duplicate job.
    form_token = db.Column(db.String(64), nullable=True, index=True)
    status = db.Column(db.String(20), nullable=False, default=STATUS_PENDING)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)

    created_by = db.relationship("User", foreign_keys=[created_by_id])
    materials = db.relationship(
        "PrintJobMaterial",
        back_populates="job",
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="PrintJobMaterial.position",
    )
    inks = db.relationship(
        "PrintJobInk",
        back_populates="job",
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="PrintJobInk.line_number",
    )

    @property
    def status_label(self) -> str:
        return self.STATUS_LABELS.get(self.status, self.status)

    @property
    def is_open(self) -> bool:
        return self.status in self.OPEN_STATUSES

    @property
    def production_label(self) -> str:
        """Total to produce, e.g. '5,000 KG'; empty string when not set."""
        if self.production_qty is None:
            return ""
        qty = float(self.production_qty)
        text = f"{qty:,.0f}" if qty == int(qty) else f"{qty:,.2f}".rstrip("0").rstrip(".")
        return f"{text} {self.production_unit or 'KG'}"


class PrintJobMaterial(db.Model):
    """Material slot (1-3) on a print job. Stock is matched by material_key."""

    __tablename__ = "print_job_materials"

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(
        db.Integer, db.ForeignKey("print_jobs.id", ondelete="CASCADE"), nullable=False
    )
    position = db.Column(db.Integer, nullable=False)
    material_key = db.Column(db.String(300), nullable=False)
    category = db.Column(db.String(100), default="")
    material_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(100), default="")
    micron = db.Column(db.String(50), default="")
    required_kg = db.Column(db.Float, nullable=True)
    # Stock status when the job was saved (ok/short/out/unlisted) — lets the app show
    # "Now available" once In Hall / Machine Hall stock arrives later.
    status_at_save = db.Column(db.String(20), nullable=True)

    job = db.relationship("PrintJob", back_populates="materials")

    __table_args__ = (
        db.UniqueConstraint("job_id", "position", name="uq_print_job_material_position"),
    )


class PrintJobInk(db.Model):
    """Ink needed by a print job. ink_type_id points at InkType when chosen from stock."""

    __tablename__ = "print_job_inks"

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(
        db.Integer, db.ForeignKey("print_jobs.id", ondelete="CASCADE"), nullable=False
    )
    line_number = db.Column(db.Integer, nullable=False)
    ink_type_id = db.Column(db.Integer, nullable=True)
    ink_company = db.Column(db.String(100), default="")
    ink_name = db.Column(db.String(150), nullable=False)
    shade = db.Column(db.String(50), default="")
    required_kg = db.Column(db.Float, nullable=True)

    job = db.relationship("PrintJob", back_populates="inks")


class SubmitToken(db.Model):
    """One-time form token (see app/services/submit_guard.py) so a form is never saved twice."""

    __tablename__ = "submit_tokens"

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), unique=True, nullable=False)
    user_id = db.Column(db.Integer, nullable=True)
    endpoint = db.Column(db.String(120))
    location = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)


class DataBackup(db.Model):
    """Copy of rows removed by a one-time data change, kept so they can be restored."""

    __tablename__ = "data_backups"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    payload = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# Rana Enterprises module: a buying account (Rana Enterprises) where every
# purchase costs base rate + 18%, with a monthly quantity limit (4,000 kg),
# and the payments made against it. Built for more than one account, though
# the app currently has one.
# ---------------------------------------------------------------------------


class PurchaseAccount(db.Model):
    __tablename__ = "purchase_accounts"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    # Added on top of the base rate of every purchase (18 = base rate × 1.18).
    markup_percent = db.Column(db.Float, nullable=False, default=18.0)
    # Most that can be bought through the account in one calendar month.
    monthly_limit_kg = db.Column(db.Float, nullable=False, default=4000.0)
    # Amount already owed to the account before records started here (0 = none).
    opening_balance = db.Column(db.Float, nullable=False, default=0.0)
    opening_date = db.Column(db.Date)
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    @property
    def multiplier(self) -> float:
        return 1 + float(self.markup_percent or 0) / 100

    @property
    def markup_label(self) -> str:
        return f"{float(self.markup_percent or 0):g}%"


class AccountPurchase(db.Model):
    __tablename__ = "account_purchases"

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey("purchase_accounts.id"), nullable=False, index=True)
    purchase_date = db.Column(db.Date, nullable=False, index=True)
    item_name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.String(60))
    bill_no = db.Column(db.String(60))
    quantity_kg = db.Column(db.Float, nullable=False)
    base_rate = db.Column(db.Float, nullable=False)  # per KG, before the markup
    # The account's markup when this purchase was saved (kept, so a later change of the
    # account's % never alters old purchases).
    markup_percent = db.Column(db.Float, nullable=False, default=18.0)
    base_amount = db.Column(db.Float, nullable=False)  # kg × base rate
    markup_amount = db.Column(db.Float, nullable=False)  # the 18% on the base amount
    total_amount = db.Column(db.Float, nullable=False)  # base amount + markup = what is owed
    notes = db.Column(db.Text)
    # Items saved together from one multi-item purchase share this id (None = single item).
    entry_group = db.Column(db.String(32), index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    account = db.relationship("PurchaseAccount")

    @property
    def rate_with_markup(self) -> float:
        return round(float(self.base_rate or 0) * (1 + float(self.markup_percent or 0) / 100), 4)

    @property
    def markup_label(self) -> str:
        return f"{float(self.markup_percent or 0):g}%"


class AccountPayment(db.Model):
    __tablename__ = "account_payments"

    METHODS = ("Bank Transfer", "Cheque", "Cash", "Online")

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey("purchase_accounts.id"), nullable=False, index=True)
    payment_date = db.Column(db.Date, nullable=False, index=True)
    amount = db.Column(db.Float, nullable=False)
    method = db.Column(db.String(30), nullable=False, default="Bank Transfer")
    paid_from = db.Column(db.String(120))  # which bank / account the money came from (text)
    reference = db.Column(db.String(80))  # cheque no. / transaction id
    notes = db.Column(db.Text)
    # Optional proof (image or PDF), stored in the database like the other screenshots.
    screenshot_filename = db.Column(db.String(255))
    screenshot_data = db.deferred(db.Column(db.LargeBinary))
    screenshot_mimetype = db.Column(db.String(100))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    account = db.relationship("PurchaseAccount")

    @property
    def has_proof(self) -> bool:
        return bool(self.screenshot_filename)


class ReadyStage(db.Model):
    """Ready Material module: a stage the material is at (Print, 2 Layer, Ready Maal, After Slitting…)."""

    __tablename__ = "ready_stages"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    items = db.relationship(
        "ReadyItem",
        back_populates="stage",
        order_by="(ReadyItem.position, ReadyItem.id)",
    )


class ReadyItem(db.Model):
    """One line of ready material: a name (job / product, may be blank) and its KG at a stage."""

    __tablename__ = "ready_items"

    id = db.Column(db.Integer, primary_key=True)
    stage_id = db.Column(db.Integer, db.ForeignKey("ready_stages.id"), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False, default="")
    kg = db.Column(db.Float, nullable=False)
    entry_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.String(255))
    # Order inside a stage: new and moved-in items go to the end.
    position = db.Column(db.Integer, nullable=False, default=0)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    stage = db.relationship("ReadyStage", back_populates="items")
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    @property
    def label(self) -> str:
        return self.name or "(no name)"
