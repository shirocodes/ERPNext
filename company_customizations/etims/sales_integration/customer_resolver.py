import frappe


CUSTOMER_REFERENCE_FIELD = "custom_chui_customer_reference_id"

CUSTOMER_TYPES = {
    "C2C": "Individual",
    "B2C": "Company",
}


def review_required(code, message):
    return {
        "status": "Review Required",
        "customer": None,
        "code": code,
        "message": message,
    }


def resolve_customer(transaction_name):
    """Resolve an existing ERPNext customer without modifying master data."""

    transaction = frappe.get_doc(
        "CHUI Sales Transaction",
        transaction_name,
    )

    customer_type = CUSTOMER_TYPES.get(transaction.customer_type)

    if not customer_type:
        return review_required(
            "UNSUPPORTED_CUSTOMER_TYPE",
            "Unsupported customer category",
        )

    customer_name = transaction.customer

    # Prefer an explicitly assigned ERPNext customer.
    if not customer_name:
        meta = frappe.get_meta("Customer")

        if not meta.has_field(CUSTOMER_REFERENCE_FIELD):
            return review_required(
                "CUSTOMER_MAPPING_UNAVAILABLE",
                "No customer reference field configured",
            )

        reference = transaction.external_customer_id

        if not reference:
            return review_required(
                "MISSING_CUSTOMER_REFERENCE",
                "External customer reference is missing",
            )

        matches = frappe.get_all(
            "Customer",
            filters={CUSTOMER_REFERENCE_FIELD: reference},
            pluck="name",
            limit_page_length=2,
        )

        if not matches:
            return review_required(
                "CUSTOMER_NOT_FOUND",
                "No matching ERPNext customer",
            )

        if len(matches) > 1:
            return review_required(
                "AMBIGUOUS_CUSTOMER",
                "Multiple matching customers",
            )

        customer_name = matches[0]

    customer = frappe.db.get_value(
        "Customer",
        customer_name,
        ["name", "customer_type", "disabled"],
        as_dict=True,
    )

    if not customer:
        return review_required(
            "CUSTOMER_NOT_FOUND",
            "Customer record does not exist",
        )

    if customer.disabled:
        return review_required(
            "CUSTOMER_DISABLED",
            "Customer is disabled",
        )

    if customer.customer_type != customer_type:
        return review_required(
            "CUSTOMER_TYPE_MISMATCH",
            "ERPNext customer category does not match CHUI",
        )

    return {
        "status": "Resolved",
        "customer": customer.name,
        "code": None,
        "message": None,
    }