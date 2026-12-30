from .sales_integration.invoice_processor import validate_totals


def validate_submission(transaction, invoice):
    """Validate eligibility before handing an invoice to eTIMS."""

    if transaction.payment_status != "PAID":
        raise ValueError("Payment is not confirmed")

    if transaction.service_type != "SEND":
        raise ValueError("Unsupported service type")

    if transaction.invoice_status != "Invoiced":
        raise ValueError("Transaction has not been invoiced")

    if invoice.docstatus != 1:
        raise ValueError("Sales Invoice must be submitted")

    if invoice.get("custom_chui_sales_transaction") != transaction.name:
        raise ValueError("Invoice reference mismatch")

    if invoice.customer != transaction.customer:
        raise ValueError("Customer reference mismatch")

    if invoice.get("sent_to_etims"):
        raise ValueError("Invoice already submitted to eTIMS")

    if invoice.get("prevent_etims_submission"):
        raise ValueError("eTIMS submission disabled for this invoice")

    if invoice.is_return:
        raise ValueError("Credit notes are outside current scope")

    validate_totals(invoice, transaction)

    return True