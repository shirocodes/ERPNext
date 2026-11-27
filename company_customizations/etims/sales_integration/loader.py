import frappe

from decimal import Decimal
from frappe.utils import get_datetime


DOCTYPE = "CHUI Sales Transaction"

FINANCIAL_FIELDS = (
    "gross_amount",
    "net_amount",
    "vat_rate",
    "vat_amount",
)


def snapshot_matches(doc, transaction):
    """Check whether an existing transaction matches incoming data."""

    for field in FINANCIAL_FIELDS:
        if Decimal(str(doc.get(field))) != Decimal(str(transaction[field])):
            return False

    return (
        doc.currency == transaction["currency"]
        and doc.service_type == transaction["service_type"]
        and doc.external_customer_id
        == transaction["customer"]["external_customer_id"]
    )


def load_transaction(transaction):
    """Persist a validated transaction without creating duplicates."""

    if transaction.get("validation_status") != "Validated":
        raise ValueError("Transaction has not been validated")

    key = transaction.get("idempotency_key")

    if not key:
        raise ValueError("Missing idempotency key")

    existing = frappe.db.exists(
        DOCTYPE,
        {"idempotency_key": key},
    )

    if existing:
        doc = frappe.get_doc(DOCTYPE, existing)

        return {
            "name": doc.name,
            "status": (
                "duplicate"
                if snapshot_matches(doc, transaction)
                else "conflict"
            ),
        }

    customer = transaction["customer"]

    doc = frappe.get_doc({
        "doctype": DOCTYPE,
        "idempotency_key": key,
        "parcel_id": str(transaction["parcel_id"]),
        "parcel_number": transaction.get("parcel_number"),
        "transaction_id": transaction["transaction_id"],
        "service_type": transaction["service_type"],

        "customer_type": customer["customer_type"],
        "external_customer_id": customer["external_customer_id"],
        "customer_snapshot": frappe.as_json(customer),

        "currency": transaction["currency"],
        "gross_amount": transaction["gross_amount"],
        "net_amount": transaction["net_amount"],
        "vat_rate": transaction["vat_rate"],
        "vat_amount": transaction["vat_amount"],

        "payment_channel": transaction["payment_channel"],
        "payment_status": transaction["payment_status"],
        "payment_date": get_datetime(transaction["payment_date"]),
        "is_postpaid": int(bool(transaction.get("is_postpaid"))),

        "invoice_status": "Pending",
        "transaction_snapshot": frappe.as_json(transaction),
    })

    doc.insert()

    return {
        "name": doc.name,
        "status": "created",
    }


def run_load(transactions):
    """Load a batch with per-transaction failure isolation."""

    result = {
        "created": [],
        "duplicate": [],
        "conflict": [],
        "failed": [],
    }

    for transaction in transactions:
        frappe.db.savepoint("sales_transaction_load")

        try:
            outcome = load_transaction(transaction)
            result[outcome["status"]].append(outcome["name"])

        except Exception as exc:
            frappe.db.rollback(save_point="sales_transaction_load")

            result["failed"].append({
                "parcel_id": transaction.get("parcel_id"),
                "reason": str(exc),
            })

    result["summary"] = {
        key: len(value)
        for key, value in result.items()
    }

    return result