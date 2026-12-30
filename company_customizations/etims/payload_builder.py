from decimal import Decimal, ROUND_HALF_UP


def money(value):
    return str(
        Decimal(str(value)).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
    )


def build_payload(transaction, invoice, test_mode=True):
    """Build a normalized tax submission payload."""

    return {
        "test_mode": test_mode,
        "company": invoice.company,
        "sales_invoice": invoice.name,
        "sales_transaction": transaction.name,
        "parcel_id": transaction.parcel_id,
        "transaction_id": transaction.transaction_id,
        "posting_date": str(invoice.posting_date),
        "currency": invoice.currency,

        "customer": {
            "name": invoice.customer_name,
            "reference": transaction.external_customer_id,
            "type": transaction.customer_type,
            "kra_pin": invoice.tax_id or None,
        },

        "items": [{
            "item_code": item.item_code,
            "description": item.description,
            "quantity": item.qty,
            "net_amount": money(item.net_amount),
        } for item in invoice.items],

        "totals": {
            "net_amount": money(invoice.net_total),
            "vat_rate": str(transaction.vat_rate),
            "vat_amount": money(invoice.total_taxes_and_charges),
            "gross_amount": money(invoice.grand_total),
        },
    }