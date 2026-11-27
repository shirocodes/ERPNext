import frappe


SETTINGS_DOCTYPE = "CHUI Sales Integration Settings"


def resolve_accounting(transaction):
    """Resolve accounting configuration for a sales transaction."""

    settings = frappe.get_single(SETTINGS_DOCTYPE)

    if transaction.service_type != "SEND":
        raise ValueError("Unsupported service type")

    mappings = {
        "C2C": (
            settings.c2c_income_account,
            settings.c2c_cost_center,
        ),
        "B2C": (
            settings.b2c_income_account,
            settings.b2c_cost_center,
        ),
    }

    if transaction.customer_type not in mappings:
        raise ValueError("Unsupported customer category")

    income_account, cost_center = mappings[transaction.customer_type]

    config = {
        "company": settings.company,
        "item_code": settings.delivery_item,
        "debit_to": settings.receivable_account,
        "income_account": income_account,
        "cost_center": cost_center,
        "taxes_and_charges": settings.sales_tax_template,
    }

    for field, value in config.items():
        if not value:
            raise ValueError(
                f"Missing accounting configuration: {field}"
            )

    return config