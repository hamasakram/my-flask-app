"""Ready Material module: material ready at each stage (Print, 2 Layer, Ready Maal, After
Slitting …) with its KG — the owner's running list, kept here instead of a phone note.

A stage holds items (a name, which may be blank, and KG). Items can be added one by one,
several at once, or by pasting a list written like the owner's note:

    Print:
    Rajni Thelli 34kg
    Miska 20kg
    2 Layer:
    Achaar 56.3kg
    After Slitting:
    54kg

A line ending in ":" switches the stage (made if it doesn't exist yet); every other line is
"name KG" (the last number on the line is the KG; "kg" after it is optional).
"""

from __future__ import annotations

import re
from datetime import date

from app.models import AppSetting, ReadyItem, ReadyStage, db

DEFAULT_STAGES = ("Print", "2 Layer", "Ready Maal", "After Slitting")
MAX_LINES = 100

# "Rajni Thelli 34kg", "Red chilli 18.5", "Mazydaar Nimko 20.35", "54kg", "Shola - 126.4 KG"
_ITEM_LINE = re.compile(
    r"^(?P<name>.*?)[\s:=\-–,]*(?P<kg>\d[\d,]*(?:\.\d+)?)\s*(?:k\.?g\.?s?|kgs?)?\.?\s*$",
    re.IGNORECASE,
)


def fmt_kg(value) -> str:
    """34 / 31.1 / 20.35 / 1,250.5 — KG without trailing zeros (up to 3 decimals)."""
    text = f"{float(value or 0):,.3f}".rstrip("0").rstrip(".")
    return text or "0"


# ---------------------------------------------------------------- stages

def all_stages() -> list[ReadyStage]:
    return ReadyStage.query.order_by(ReadyStage.position, ReadyStage.id).all()


def find_stage(name: str) -> ReadyStage | None:
    clean = " ".join((name or "").split())
    if not clean:
        return None
    return ReadyStage.query.filter(db.func.lower(ReadyStage.name) == clean.lower()).first()


def _next_stage_position() -> int:
    return (db.session.query(db.func.max(ReadyStage.position)).scalar() or 0) + 1


def add_stage(name: str) -> ReadyStage:
    clean = " ".join((name or "").split())
    if not clean:
        raise ValueError("Stage name is required.")
    if len(clean) > 80:
        raise ValueError("Stage name is too long (80 letters at most).")
    if find_stage(clean):
        raise ValueError(f'There is already a stage called "{clean}".')
    stage = ReadyStage(name=clean, position=_next_stage_position())
    db.session.add(stage)
    db.session.flush()
    return stage


def rename_stage(stage: ReadyStage, name: str) -> None:
    clean = " ".join((name or "").split())
    if not clean:
        raise ValueError("Stage name is required.")
    if len(clean) > 80:
        raise ValueError("Stage name is too long (80 letters at most).")
    clash = find_stage(clean)
    if clash and clash.id != stage.id:
        raise ValueError(f'There is already a stage called "{clean}".')
    stage.name = clean


def move_stage(stage: ReadyStage, direction: str) -> None:
    """Swap the stage with its neighbour (direction "up" or "down")."""
    stages = all_stages()
    index = next(i for i, s in enumerate(stages) if s.id == stage.id)
    other = index - 1 if direction == "up" else index + 1
    if other < 0 or other >= len(stages):
        return
    stages[index], stages[other] = stages[other], stages[index]
    for position, item in enumerate(stages, start=1):
        item.position = position


def delete_stage(stage: ReadyStage) -> None:
    if ReadyItem.query.filter_by(stage_id=stage.id).count():
        raise ValueError(f'"{stage.name}" still has items. Move or delete them first.')
    db.session.delete(stage)


# ---------------------------------------------------------------- items

def _next_item_position() -> int:
    return (db.session.query(db.func.max(ReadyItem.position)).scalar() or 0) + 1


def parse_kg(raw, label: str = "KG") -> float:
    text = str(raw or "").strip().replace(",", "")
    text = re.sub(r"\s*(k\.?g\.?s?|kgs?)\.?$", "", text, flags=re.IGNORECASE)
    if not text:
        raise ValueError(f"{label} is required.")
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f'{label}: "{raw}" is not a number.') from None
    if value <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    if value > 1_000_000:
        raise ValueError(f"{label} looks too large.")
    return round(value, 3)


def parse_lines(form) -> list[dict]:
    """The repeated name / kg fields of the add form. Blank lines are skipped."""
    names = form.getlist("item_name")
    kgs = form.getlist("item_kg")
    count = max(len(names), len(kgs))
    several = count > 1
    lines = []
    for index in range(count):
        name = " ".join((names[index] if index < len(names) else "").split())
        kg_raw = (kgs[index] if index < len(kgs) else "").strip()
        if not name and not kg_raw:
            continue
        label = f"Line {index + 1}: KG" if several else "KG"
        lines.append({"name": name[:150], "kg": parse_kg(kg_raw, label)})
    if not lines:
        raise ValueError("Add at least one item with its KG.")
    if len(lines) > MAX_LINES:
        raise ValueError(f"At most {MAX_LINES} items at a time.")
    return lines


def parse_list_text(text: str, default_stage: str | None) -> list[dict]:
    """Read a pasted list (see the module docstring). Returns [{stage, name, kg}] in order.

    ``default_stage`` is used for item lines before the first "Stage:" line. Raises
    ValueError naming every line it can't read.
    """
    stage = default_stage
    rows, problems = [], []
    for number, raw in enumerate((text or "").splitlines(), start=1):
        line = " ".join(raw.replace(" ", " ").split()).strip(" •*-–·")
        if not line:
            continue
        if line.endswith(":"):
            stage = " ".join(line[:-1].split())
            if not stage:
                problems.append(f"line {number}")
            continue
        match = _ITEM_LINE.match(line)
        if not match:
            problems.append(f'line {number} ("{line[:40]}")')
            continue
        if not stage:
            problems.append(f'line {number}: put a stage line such as "Print:" above it, or pick a stage')
            continue
        try:
            kg = parse_kg(match.group("kg"), f"Line {number}: KG")
        except ValueError as exc:
            problems.append(str(exc))
            continue
        rows.append({"stage": stage[:80], "name": match.group("name").strip(" :-–,")[:150], "kg": kg})
    if problems:
        raise ValueError("Couldn't read " + "; ".join(problems[:6]) + (" …" if len(problems) > 6 else "") + ".")
    if not rows:
        raise ValueError("The list has no items. Write one item per line, e.g. Rajni Thelli 34kg.")
    if len(rows) > MAX_LINES:
        raise ValueError(f"At most {MAX_LINES} items at a time.")
    return rows


def add_items(stage: ReadyStage, lines: list[dict], entry_date: date, notes: str | None, user_id) -> list[ReadyItem]:
    position = _next_item_position()
    created = []
    for offset, line in enumerate(lines):
        item = ReadyItem(
            stage_id=stage.id,
            name=line["name"],
            kg=line["kg"],
            entry_date=entry_date,
            notes=(notes or None),
            position=position + offset,
            created_by_id=user_id,
        )
        db.session.add(item)
        created.append(item)
    db.session.flush()
    return created


def add_pasted(rows: list[dict], entry_date: date, user_id) -> tuple[list[ReadyItem], list[str]]:
    """Save parsed paste rows; stages that don't exist yet are made. Returns (items, new stage names)."""
    position = _next_item_position()
    stages: dict[str, ReadyStage] = {}
    made = []
    created = []
    for offset, row in enumerate(rows):
        key = row["stage"].lower()
        stage = stages.get(key) or find_stage(row["stage"])
        if stage is None:
            stage = add_stage(row["stage"])
            made.append(stage.name)
        stages[key] = stage
        item = ReadyItem(
            stage_id=stage.id,
            name=row["name"],
            kg=row["kg"],
            entry_date=entry_date,
            position=position + offset,
            created_by_id=user_id,
        )
        db.session.add(item)
        created.append(item)
    db.session.flush()
    return created, made


def update_item(item: ReadyItem, form, parse_date) -> None:
    stage = db.session.get(ReadyStage, form.get("stage_id", type=int) or 0)
    if stage is None:
        raise ValueError("Pick a stage.")
    item.name = " ".join((form.get("name") or "").split())[:150]
    item.kg = parse_kg(form.get("kg"))
    item.entry_date = parse_date(form.get("entry_date"))
    item.notes = " ".join((form.get("notes") or "").split())[:255] or None
    if stage.id != item.stage_id:
        item.stage_id = stage.id
        item.position = _next_item_position()


def move_item(item: ReadyItem, stage: ReadyStage) -> None:
    if stage.id == item.stage_id:
        return
    item.stage_id = stage.id
    item.position = _next_item_position()


# ---------------------------------------------------------------- views

def stage_groups(stage_id: int | None = None, include_empty: bool = True) -> list[dict]:
    """Stages in order, each with its items (in list order), item count and KG total."""
    stages = all_stages()
    if stage_id:
        stages = [s for s in stages if s.id == stage_id]
    items = (
        ReadyItem.query.filter(ReadyItem.stage_id.in_([s.id for s in stages]))
        .order_by(ReadyItem.position, ReadyItem.id)
        .all()
        if stages
        else []
    )
    by_stage: dict[int, list] = {}
    for item in items:
        by_stage.setdefault(item.stage_id, []).append(item)
    groups = []
    for stage in stages:
        rows = by_stage.get(stage.id, [])
        if not rows and not include_empty:
            continue
        groups.append(
            {
                "stage": stage,
                "items": rows,
                "count": len(rows),
                "kg": round(sum(float(r.kg or 0) for r in rows), 3),
            }
        )
    return groups


def grand_totals(groups: list[dict]) -> dict:
    return {
        "count": sum(g["count"] for g in groups),
        "kg": round(sum(g["kg"] for g in groups), 3),
        "stages": sum(1 for g in groups if g["count"]),
    }


# ---------------------------------------------------------------- boot

OWNER_LIST_2026_12_15 = """\
Print:
Rajni Thelli 34kg
Miska 20kg
Achaar 150kg
Rajni 31.1kg
Rehmani Karak Zaiqa 48kg
Salt 9.6kg
Red Chilli 7.6kg
2 Layer:
Achaar 56.3kg
Red chilli 18.5
Sakoon 35.7kg
Ratni 18kg
Peanut 63.5kg
Samar chaye 39.4
Khyber chaye 45.4
Mazydaar Nimko 20.35
Sanwal Tea 51.2
Sakoon 93.8
Ready Maal:
Crispo karari 114.2
Shola 126.4
Sanwal Tea 105.5
After Slitting:
54kg
"""
_IMPORT_FLAG = "ready_material_imported_2026_12_15"


def ensure_ready_material() -> None:
    """Boot step: the four default stages, and (once) the owner's list of 15 Dec 2026."""
    if not ReadyStage.query.count():
        for position, name in enumerate(DEFAULT_STAGES, start=1):
            db.session.add(ReadyStage(name=name, position=position))
        db.session.flush()
    if AppSetting.query.filter_by(key=_IMPORT_FLAG).first() is None:
        if not ReadyItem.query.count():
            rows = parse_list_text(OWNER_LIST_2026_12_15, None)
            add_pasted(rows, date(2026, 12, 15), None)
        db.session.add(AppSetting(key=_IMPORT_FLAG, value="1"))
    db.session.commit()
