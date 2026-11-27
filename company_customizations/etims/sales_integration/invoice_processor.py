import frappe

from decimal import Decimal, ROUND_HALF_UP
from frappe.utils import getdate

from .customer_resolver import resolve_customer
from .accounting_resolver import resolve_accounting


DOCTYPE = "CHUI Sales Transaction"
SETTINGS = "CHUI Sales Integration Settings"
REFERENCE_FIELD = "custom_chui_sales_transaction"


def money(value):
    return Decimal(str(value)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def flag_review(transaction, reason):
    transaction.invoice_status = "Review Required"
    transaction.last_error = reason
    transaction.save()

    return {
        "status": "Review Required",
        "reason": reason,
    }


def validate_totals(invoice, transaction):
    """Ensure invoice amounts match the validated transaction."""

    comparisons = {
        "Net Amount": (
            invoice.net_total,
            transaction.net_amount,
        ),
        "VAT Amount": (
            invoice.total_taxes_and_charges,
            transaction.vat_amount,
        ),
        "Grand Total": (
            invoice.grand_total,
            transaction.gross_amount,
        ),
    }

    for label, (actual, expected) in comparisons.items():
        if money(actual) != money(expected):
            raise ValueError(
                f"{label} mismatch: "
                f"expected {expected}, received {actual}"
            )


def create_invoice(transaction_name):
    """Create a draft Sales Invoice from a validated ledger record."""

    settings = frappe.get_single(SETTINGS)

    if not settings.enabled:
        return {"status": "Disabled"}

    transaction = frappe.get_doc(
        DOCTYPE,
        transaction_name,
        for_update=True,
    )

    # Prevent duplicate invoice creation.
    existing = frappe.db.exists(
        "Sales Invoice",
        {REFERENCE_FIELD: transaction.name},
    )

    if transaction.sales_invoice or existing:
        return {
            "status": "Already Exists",
            "sales_invoice": transaction.sales_invoice or existing,
        }

    if transaction.etims_submission:
        return flag_review(
            transaction,
            "Transaction already linked to eTIMS submission",
        )

    if transaction.payment_status != "PAID":
        return flag_review(
            transaction,
            "Payment is not confirmed",
        )

    # Read-only customer resolution.
    customer = resolve_customer(transaction.name)

    if customer["status"] != "Resolved":
        return flag_review(
            transaction,
            customer["message"],
        )

    # Accounting resolution.
    try:
        config = resolve_accounting(transaction)
    except ValueError as exc:
        return flag_review(transaction, str(exc))

    frappe.db.savepoint("chui_invoice_creation")

    try:
        invoice = frappe.get_doc({
            "doctype": "Sales Invoice",
            "customer": customer["customer"],
            "company": config["company"],
            "currency": transaction.currency,
            "posting_date": getdate(transaction.payment_date),
            "set_posting_time": 1,
            "debit_to": config["debit_to"],
            "cost_center": config["cost_center"],
            "taxes_and_charges": config["taxes_and_charges"],
            "disable_rounded_total": 1,
            "is_pos": 0,
            "update_stock": 0,
            REFERENCE_FIELD: transaction.name,
        })

        invoice.append("items", {
            "item_code": config["item_code"],
            "qty": 1,
            "rate": transaction.net_amount,
            "income_account": config["income_account"],
            "cost_center": config["cost_center"],
        })

        invoice.set_missing_values()

        # Explicitly apply the configured tax template.
        template = frappe.get_doc(
            "Sales Taxes and Charges Template",
            config["taxes_and_charges"],
        )

        invoice.set("taxes", [])

        for tax in template.taxes:
            invoice.append("taxes", {
                "charge_type": tax.charge_type,
                "account_head": tax.account_head,
                "description": tax.description,
                "rate": tax.rate,
                "included_in_print_rate":
                    tax.included_in_print_rate,
                "cost_center": config["cost_center"],
            })

        invoice.calculate_taxes_and_totals()

        validate_totals(invoice, transaction)

        invoice.insert()

        # Verify again after ERPNext document validation.
        validate_totals(invoice, transaction)

        transaction.customer = customer["customer"]
        transaction.sales_invoice = invoice.name
        transaction.invoice_status = "Draft Created"
        transaction.last_error = None
        transaction.save()

        return {
            "status": "Draft Created",
            "sales_invoice": invoice.name,
            "grand_total": invoice.grand_total,
        }

    except Exception as exc:
        frappe.db.rollback(
            save_point="chui_invoice_creation"
        )

        transaction.reload()

        return flag_review(transaction, str(exc))

def submit_invoice(transaction_name):
    """Submit an existing CHUI draft Sales Invoice."""

    settings = frappe.get_single(SETTINGS)

    if not settings.enabled:
        return {"status": "Disabled"}

    transaction = frappe.get_doc(
        DOCTYPE,
        transaction_name,
        for_update=True,
    )

    if not transaction.sales_invoice:
        return flag_review(
            transaction,
            "No linked Sales Invoice",
        )

    invoice = frappe.get_doc(
        "Sales Invoice",
        transaction.sales_invoice,
        for_update=True,
    )

    if invoice.get(REFERENCE_FIELD) != transaction.name:
        return flag_review(
            transaction,
            "Invoice reference mismatch",
        )

    if invoice.docstatus == 1:
        return {
            "status": "Already Submitted",
            "sales_invoice": invoice.name,
        }

    if invoice.docstatus != 0:
        return flag_review(
            transaction,
            "Invoice is not in draft state",
        )

    frappe.db.savepoint("chui_invoice_submission")

    try:
        customer = resolve_customer(transaction.name)

        if (
            customer["status"] != "Resolved"
            or customer["customer"] != invoice.customer
        ):
            raise ValueError("Customer resolution mismatch")

        validate_totals(invoice, transaction)

        invoice.submit()

        validate_totals(invoice, transaction)

        transaction.invoice_status = "Invoiced"
        transaction.last_error = None
        transaction.save()

        return {
            "status": "Invoiced",
            "sales_invoice": invoice.name,
            "grand_total": invoice.grand_total,
        }

    except Exception as exc:
        frappe.db.rollback(
            save_point="chui_invoice_submission"
        )

        transaction.reload()

        return flag_review(transaction, str(exc))