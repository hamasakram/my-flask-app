"""Folder-card figures for the SH Traders party lists (Suppliers / Clients pages).

Read-only. Built from the ledger services the ledger pages already use
(``group_supplier_ledger_by_party`` / ``group_client_ledger_by_party`` — 2–3 bulk queries,
whatever the number of parties), so a folder shows exactly the totals and remaining balance
the party's ledger shows: every bank combined by default, one bank with ``?bank=<id>``.
Parties without any entries still get a folder, with zeros.
"""

from app.services.sh_manual_ledger import (
    group_client_ledger_by_party,
    group_supplier_ledger_by_party,
)


def _entry_count(entries: list) -> int:
    """Ledger rows in a block; a combined same-day payment counts each of its parts."""
    count = 0
    for entry in entries:
        parts = getattr(entry, "parts", None) if getattr(entry, "is_combined", False) else None
        count += len(parts) if parts else 1
    return count


def _folder(party, block: dict | None) -> dict:
    if not block:
        return {
            "party": party,
            "active": False,
            "billed": 0.0,
            "settled": 0.0,
            "balance": 0.0,
            "balance_type": "",
            "settled_pct": 0,
            "entries": 0,
            "last_date": None,
        }
    billed = float(block.get("total_sales") or 0)
    settled = float(block.get("total_payments") or 0)
    entries = block.get("entries") or []
    last_date = max((getattr(e, "entry_date", None) for e in entries if getattr(e, "entry_date", None)), default=None)
    pct = 0
    if billed > 0:
        pct = max(0, min(100, round(settled * 100 / billed)))
    elif settled > 0:
        pct = 100
    return {
        "party": party,
        "active": True,
        "billed": billed,
        "settled": settled,
        "balance": float(block.get("remaining_balance") or 0),
        "balance_type": block.get("remaining_balance_type") or "",
        "settled_pct": pct,
        "entries": _entry_count(entries),
        "last_date": last_date,
    }


def _folders(parties: list, blocks: list) -> list[dict]:
    by_id = {block["party"].id: block for block in blocks}
    return [_folder(party, by_id.get(party.id)) for party in parties]


def supplier_folders(parties: list) -> list[dict]:
    """One folder per supplier: purchased (billed), paid (settled), remaining balance."""
    if not parties:
        return []
    return _folders(parties, group_supplier_ledger_by_party(parties=parties))


def client_folders(parties: list) -> list[dict]:
    """One folder per client: sold (billed), received (settled), remaining balance."""
    if not parties:
        return []
    return _folders(parties, group_client_ledger_by_party(parties=parties))
