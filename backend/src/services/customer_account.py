"""Customer account (credit) balances and statements.

A customer's outstanding balance is worked out from their invoices: every
invoice that is not cancelled or void adds its total, and every payment
recorded against those invoices takes it down. Drafts count, because in
workshops a draft invoice is usually the real bill for work already done.

Nothing here is stored: balances are calculated when asked for, so they
always match the invoices and payments as they are now.
"""

import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from ..models.invoices import Invoice, Payment

EXCLUDED_STATUSES = ("cancelled", "void")


def invoice_outstanding(inv: Invoice) -> float:
    """What is still owed on one invoice (never below zero)."""
    if (inv.status or "").lower() in EXCLUDED_STATUSES:
        return 0.0
    owed = float(inv.total or 0) - float(inv.totalPaid or 0)
    return round(max(owed, 0.0), 2)


def _digits(phone: Optional[str]) -> str:
    return re.sub(r"\D", "", phone or "")


def _customer_phones(customer) -> List[str]:
    out: List[str] = []
    for p in [getattr(customer, "phone", None), getattr(customer, "mobile", None)]:
        d = _digits(p)
        if len(d) >= 7:
            out.append(d)
    for item in getattr(customer, "phones", None) or []:
        if isinstance(item, dict):
            d = _digits(item.get("value"))
            if len(d) >= 7:
                out.append(d)
    return list(dict.fromkeys(out))


def _customer_invoices(db: Session, tenant_id: str, customer) -> List[Invoice]:
    """Invoices linked to the customer, plus unlinked invoices with the same phone."""
    linked = (
        db.query(Invoice)
        .filter(Invoice.tenant_id == tenant_id, Invoice.customerId == str(customer.id))
        .all()
    )
    phones = _customer_phones(customer)
    if phones:
        unlinked = (
            db.query(Invoice)
            .filter(
                Invoice.tenant_id == tenant_id,
                or_(Invoice.customerId.is_(None), Invoice.customerId == ""),
                Invoice.customerPhone.isnot(None),
            )
            .all()
        )
        seen = {inv.id for inv in linked}
        for inv in unlinked:
            if inv.id not in seen and _digits(inv.customerPhone) in phones:
                linked.append(inv)
    return linked


def batch_outstanding(db: Session, tenant_id: str, customers: List[Any]) -> Dict[str, float]:
    """Outstanding balance for many customers at once (same rules as build_account)."""
    if not customers:
        return {}
    ids = [str(c.id) for c in customers]
    rows = (
        db.query(
            Invoice.customerId,
            func.coalesce(func.sum(Invoice.total), 0.0),
            func.coalesce(func.sum(Invoice.totalPaid), 0.0),
        )
        .filter(
            Invoice.tenant_id == tenant_id,
            Invoice.customerId.in_(ids),
            or_(Invoice.status.is_(None), ~func.lower(Invoice.status).in_(EXCLUDED_STATUSES)),
            # Ignore overpaid invoices so they can't hide money owed on others.
            func.coalesce(Invoice.total, 0.0) > func.coalesce(Invoice.totalPaid, 0.0),
        )
        .group_by(Invoice.customerId)
        .all()
    )
    out = {cid: 0.0 for cid in ids}
    for cid, total, paid in rows:
        out[str(cid)] = round(max(float(total) - float(paid), 0.0), 2)

    # Unlinked invoices (no customer picked) count where the phone number matches.
    phone_owner: Dict[str, str] = {}
    for c in customers:
        for ph in _customer_phones(c):
            phone_owner.setdefault(ph, str(c.id))
    if phone_owner:
        unlinked = (
            db.query(Invoice)
            .filter(
                Invoice.tenant_id == tenant_id,
                or_(Invoice.customerId.is_(None), Invoice.customerId == ""),
                Invoice.customerPhone.isnot(None),
                func.coalesce(Invoice.total, 0.0) > func.coalesce(Invoice.totalPaid, 0.0),
            )
            .all()
        )
        for inv in unlinked:
            owner = phone_owner.get(_digits(inv.customerPhone))
            if owner:
                out[owner] = round(out[owner] + invoice_outstanding(inv), 2)
    return out


def build_account(db: Session, tenant_id: str, customer) -> Dict[str, Any]:
    """Summary, open invoices and a running statement for one customer."""
    invoices = [
        inv
        for inv in _customer_invoices(db, tenant_id, customer)
        if (inv.status or "").lower() not in EXCLUDED_STATUSES
    ]
    inv_ids = [inv.id for inv in invoices]
    inv_by_id = {inv.id: inv for inv in invoices}
    payments: List[Payment] = []
    if inv_ids:
        payments = (
            db.query(Payment)
            .filter(Payment.tenant_id == tenant_id, Payment.invoiceId.in_(inv_ids))
            .all()
        )
    payments = [p for p in payments if (p.status or "completed").lower() not in ("failed", "cancelled", "refunded")]

    entries: List[Dict[str, Any]] = []
    for inv in invoices:
        entries.append(
            {
                "date": inv.issueDate or inv.createdAt,
                "sort": inv.createdAt or inv.issueDate,
                "type": "invoice",
                "reference": inv.invoiceNumber,
                "description": (
                    f"Invoice {inv.invoiceNumber}"
                    + (f" ({inv.vehicleReg})" if inv.vehicleReg else "")
                ),
                "invoiceId": str(inv.id),
                "debit": round(float(inv.total or 0), 2),
                "credit": 0.0,
            }
        )
    for p in payments:
        inv = inv_by_id.get(p.invoiceId)
        method = (p.paymentMethod or "").replace("_", " ")
        entries.append(
            {
                "date": p.paymentDate or p.createdAt,
                "sort": p.createdAt or p.paymentDate,
                "type": "payment",
                "reference": p.reference or "",
                "description": (
                    f"Payment ({method})" + (f" for {inv.invoiceNumber}" if inv else "")
                ),
                "invoiceId": str(p.invoiceId),
                "debit": 0.0,
                "credit": round(float(p.amount or 0), 2),
            }
        )
    # Invoices before payments on the same day, so the balance never dips below zero mid-day.
    entries.sort(
        key=lambda e: (
            (e["date"] or datetime.min).date(),
            0 if e["type"] == "invoice" else 1,
            e["sort"] or datetime.min,
        )
    )
    running = 0.0
    for e in entries:
        running = round(running + e["debit"] - e["credit"], 2)
        e["balance"] = running
        e.pop("sort", None)

    total_invoiced = round(sum(float(i.total or 0) for i in invoices), 2)
    total_paid = round(sum(float(p.amount or 0) for p in payments), 2)
    outstanding = round(sum(invoice_outstanding(i) for i in invoices), 2)
    now = datetime.utcnow()
    open_invoices = sorted(
        [i for i in invoices if invoice_outstanding(i) > 0],
        key=lambda i: (i.issueDate or i.createdAt or now),
    )
    overdue = round(
        sum(invoice_outstanding(i) for i in open_invoices if i.dueDate and i.dueDate < now), 2
    )
    credit_limit = float(getattr(customer, "creditLimit", 0) or 0)

    return {
        "customerId": str(customer.id),
        "customerName": f"{customer.firstName or ''} {customer.lastName or ''}".strip(),
        "creditLimit": round(credit_limit, 2),
        "totalInvoiced": total_invoiced,
        "totalPaid": total_paid,
        "outstanding": outstanding,
        "overdue": overdue,
        "availableCredit": round(credit_limit - outstanding, 2) if credit_limit > 0 else None,
        "openInvoices": [
            {
                "id": str(i.id),
                "invoiceNumber": i.invoiceNumber,
                "issueDate": i.issueDate,
                "dueDate": i.dueDate,
                "status": i.status,
                "total": round(float(i.total or 0), 2),
                "paid": round(float(i.totalPaid or 0), 2),
                "outstanding": invoice_outstanding(i),
                "vehicleReg": i.vehicleReg,
            }
            for i in open_invoices
        ],
        "statement": entries,
    }


def allocate_payment(db: Session, tenant_id: str, customer, amount: float) -> List[Dict[str, Any]]:
    """Split a customer payment across their open invoices, oldest first."""
    invoices = [
        inv
        for inv in _customer_invoices(db, tenant_id, customer)
        if invoice_outstanding(inv) > 0
    ]
    invoices.sort(key=lambda i: (i.issueDate or i.createdAt or datetime.utcnow(), i.createdAt or datetime.utcnow()))
    remaining = round(amount, 2)
    plan: List[Dict[str, Any]] = []
    for inv in invoices:
        if remaining <= 0:
            break
        share = round(min(remaining, invoice_outstanding(inv)), 2)
        if share <= 0:
            continue
        plan.append({"invoiceId": str(inv.id), "invoiceNumber": inv.invoiceNumber, "amount": share})
        remaining = round(remaining - share, 2)
    return plan
