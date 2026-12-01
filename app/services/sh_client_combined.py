"""Combined payments in the CLIENT ledger views (see ``sh_combined_payments``).

A client who pays on one date into two bank accounts can be shown as ONE receipt on the Client
Ledger page, the Ledger Report Complete page and their PDFs, once the owner presses
"Combine into one payment". Display only: amounts, totals and balances are unchanged — the
joined row carries the sum of its parts and the running balance after the last part.
"""
from app.services.sh_combined_payments import KIND_CLIENT, combined_days, payment_runs

ENTRY_PAYMENT = "payment"


def _money(value: float) -> str:
    amount = float(value or 0)
    return f"{int(amount):,}" if amount.is_integer() else f"{amount:,.2f}"


def client_combined_days(client_id: int | None = None) -> set:
    """{(client_id, date)} the owner combined (one query)."""
    return combined_days(KIND_CLIENT, client_id)


# ---------------------------------------------------------------------------------------------
# Client Ledger page + its PDFs (rows are ShClientLedgerEntry / ClientLedgerRowView objects)
# ---------------------------------------------------------------------------------------------


class CombinedClientLedgerRow:
    """Same-day payments of one client (from any banks) shown as one Payment row.

    Has the attributes the Client Ledger page and ``_build_grouped_ledger_pdf`` read from a
    ledger entry; ``parts`` are the original rows (each keeps its own edit/delete on screen).
    PDFs read it like ONE ordinary payment: ``reference_number`` is the first part's reference and
    nothing says "combined" (owner's choice); the page shows ``reference_display``.
    """

    is_combined = True
    entry_type = ENTRY_PAYMENT
    lines = ()
    id = None
    bank_id = None
    source_bank_ledger_id = None
    factory_challan_no = None

    def __init__(self, parts: list):
        first, last = parts[0], parts[-1]
        self.parts = parts
        self.entry_date = first.entry_date
        self.sold_to_client_id = first.sold_to_client_id
        self.reference_display = " + ".join(part.reference_number for part in parts)
        self.reference_number = first.reference_number
        self.total_amount = sum(float(part.total_amount or 0) for part in parts)
        self.previous_balance = first.previous_balance
        self.previous_balance_type = first.previous_balance_type
        self.current_balance = last.current_balance
        self.current_balance_type = last.current_balance_type
        notes = [(part.notes or "").strip() for part in parts]
        self.notes = "; ".join(dict.fromkeys(note for note in notes if note))


def _is_ledger_payment(entry) -> bool:
    return (getattr(entry, "entry_type", None) or "sale") == ENTRY_PAYMENT


def merge_client_ledger_rows(entries: list, combined: set) -> tuple[list, dict]:
    """Rows for the Client Ledger page / PDF with combined days joined.

    Returns (rows, combine_starts): ``combine_starts`` maps the id of the first row of every
    run of 2+ same-day payments that is NOT combined to its date (the page shows the
    "Combine into one payment" button there). With nothing to join, ``rows`` is ``entries``.
    """
    runs = payment_runs(
        entries,
        party_of=lambda entry: entry.sold_to_client_id,
        date_of=lambda entry: entry.entry_date,
        is_payment=_is_ledger_payment,
    )
    rows: list = []
    combine_starts: dict = {}
    for run in runs:
        if len(run) >= 2:
            if (run[0].sold_to_client_id, run[0].entry_date) in combined:
                rows.append(CombinedClientLedgerRow(run))
                continue
            combine_starts[run[0].id] = run[0].entry_date
        rows.extend(run)
    return rows, combine_starts


# ---------------------------------------------------------------------------------------------
# Ledger Report Complete (+ PDF): rows are dicts built by build_client_ledger_timeline
# ---------------------------------------------------------------------------------------------


def _report_part_label(row: dict) -> str:
    if row.get("source_bank_ledger_id"):
        return f"Bank ledger #{row['source_bank_ledger_id']}"
    return row.get("number") or "Payment"


def merge_client_report_rows(client_id: int, rows: list[dict], combined: set) -> list[dict]:
    """Timeline rows with combined days joined into one BR row (sum of the parts, balance after
    the last part). The first row of a run of 2+ same-day payments that is not combined gets
    ``combine_start = True`` (screen button only; the PDF ignores the key)."""
    runs = payment_runs(
        rows,
        party_of=lambda row: client_id,
        date_of=lambda row: row["date"],
        is_payment=lambda row: row.get("type") == "BR" and not row.get("is_opening"),
    )
    merged: list[dict] = []
    for run in runs:
        if len(run) < 2:
            merged.extend(run)
            continue
        if (client_id, run[0]["date"]) not in combined:
            run[0]["combine_start"] = True
            merged.extend(run)
            continue
        last = run[-1]
        types = []
        for row in run:
            if row["type"] not in types:
                types.append(row["type"])
        # PDF: one ordinary payment (first part's type and number; the parts' own notes, else the
        # first part's usual narration) — no "combined" and no parts. The screen keeps the parts.
        notes = list(dict.fromkeys(row["notes"].strip() for row in run if (row.get("notes") or "").strip()))
        merged.append(
            {
                "sort_key": run[0].get("sort_key"),
                "date": run[0]["date"],
                "type": "+".join(types),
                "number": " + ".join(row["number"] for row in run if row["number"]),
                "pdf_type": run[0]["type"],
                "pdf_number": run[0]["number"],
                "pdf_narration": "; ".join(notes) if notes else run[0]["narration"],
                "extra": "",
                "narration": f"Combined payment ({len(run)} parts) — "
                + " + ".join(f"{_report_part_label(row)}: {_money(row['credit'])}" for row in run),
                "debit": sum(row["debit"] for row in run),
                "credit": sum(row["credit"] for row in run),
                "bank_id": None,
                "balance": last["balance"],
                "balance_type": last["balance_type"],
                "is_opening": False,
                "is_combined": True,
                "parts": run,
            }
        )
    return merged
