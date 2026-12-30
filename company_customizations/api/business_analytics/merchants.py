
import frappe
from frappe.utils import now_datetime

from .helpers import (
    PARCEL_DOCTYPE,
    build_parcel_attribution_cte,
    build_parcel_conditions,
    check_parcel_read_permission,
    parse_filters,
)


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


def _build_conditions(filters):
    """
    Build parameterised filters against parcel_attribution (alias pa).

    The shared attribution CTE already excludes BTI and includes
    Customer matching and classification validation.
    """
    return build_parcel_conditions(filters, alias="pa")

def _get_attribution_summary(filters, conditions, values):
    """
    Summarise all physical parcels in the filtered scope.

    Includes:
    - Total physical parcels
    - B2C and C2C parcel totals, including excluded parcels
    - Eligible and excluded parcel totals
    - Merchant matching methods
    - Data-quality exclusion categories

    Merchant aggregates remain eligible-only.
    """
    cte = build_parcel_attribution_cte()

    merchant_condition = ""
    query_values = list(values)

    if filters.get("merchant"):
        merchant_condition = " AND pa.customer_id = %s"
        query_values.append(filters["merchant"])

    query = f"""
        {cte}

        SELECT
            COUNT(*) AS total_parcels,

            SUM(
                CASE WHEN pa.parcel_type = 'B2C'
                THEN 1 ELSE 0 END
            ) AS total_b2c_parcels,

            SUM(
                CASE WHEN pa.parcel_type = 'C2C'
                THEN 1 ELSE 0 END
            ) AS total_c2c_parcels,

            SUM(
                CASE WHEN pa.is_eligible = 1
                THEN 1 ELSE 0 END
            ) AS eligible_parcels,

            SUM(
                CASE WHEN pa.data_quality_status = 'CLASSIFICATION_MISMATCH'
                THEN 1 ELSE 0 END
            ) AS classification_mismatches,

            SUM(
                CASE WHEN pa.data_quality_status = 'AMBIGUOUS_PHONE'
                THEN 1 ELSE 0 END
            ) AS ambiguous_phone,

            SUM(
                CASE WHEN pa.data_quality_status = 'AMBIGUOUS_EMAIL'
                THEN 1 ELSE 0 END
            ) AS ambiguous_email,

            SUM(
                CASE WHEN pa.data_quality_status = 'UNMATCHED'
                THEN 1 ELSE 0 END
            ) AS unmatched_parcels,

            SUM(
                CASE WHEN pa.data_quality_status = 'UNCLASSIFIED_CUSTOMER'
                THEN 1 ELSE 0 END
            ) AS unclassified_customer,

            SUM(
                CASE
                    WHEN pa.is_eligible = 1
                     AND LOWER(COALESCE(pa.match_method, '')) LIKE '%%phone%%'
                    THEN 1 ELSE 0
                END
            ) AS matched_by_phone,

            SUM(
                CASE
                    WHEN pa.is_eligible = 1
                     AND LOWER(COALESCE(pa.match_method, '')) LIKE '%%email%%'
                    THEN 1 ELSE 0
                END
            ) AS matched_by_email

        FROM parcel_attribution pa

        WHERE {" AND ".join(conditions)}
        {merchant_condition}
    """

    result = frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )

    row = result[0] if result else {}

    total = int(row.get("total_parcels") or 0)
    eligible = int(row.get("eligible_parcels") or 0)
    excluded = total - eligible

    classification_mismatches = int(
        row.get("classification_mismatches") or 0
    )
    ambiguous_phone = int(row.get("ambiguous_phone") or 0)
    ambiguous_email = int(row.get("ambiguous_email") or 0)
    unmatched_parcels = int(row.get("unmatched_parcels") or 0)
    unclassified_customer = int(
        row.get("unclassified_customer") or 0
    )

    exclusion_categories_total = (
        classification_mismatches
        + ambiguous_phone
        + ambiguous_email
        + unmatched_parcels
        + unclassified_customer
    )

    return {
        "total_parcels": total,

        # All physical parcels, including excluded records.
        "total_b2c_parcels": int(
            row.get("total_b2c_parcels") or 0
        ),
        "total_c2c_parcels": int(
            row.get("total_c2c_parcels") or 0
        ),

        # Eligibility totals.
        "eligible_parcels": eligible,
        "excluded_parcels": excluded,
        "matched_parcels": eligible,

        # Eligible parcel matching methods.
        "matched_by_phone": int(
            row.get("matched_by_phone") or 0
        ),
        "matched_by_email": int(
            row.get("matched_by_email") or 0
        ),

        # Exclusion categories.
        "classification_mismatches": classification_mismatches,
        "ambiguous_phone": ambiguous_phone,
        "ambiguous_email": ambiguous_email,
        "unmatched_parcels": unmatched_parcels,
        "unclassified_customer": unclassified_customer,

        # Reconciliation.
        "exclusion_categories_total": exclusion_categories_total,
        "exclusion_reconciliation_difference": (
            excluded - exclusion_categories_total
        ),
        "exclusions_reconcile": (
            excluded == exclusion_categories_total
        ),
    }


def _get_merchant_aggregates(
    filters,
    conditions,
    values,
    page,
    page_size,
):
    """
    Return paginated merchant aggregates.

    Only eligible parcels are included.
    """
    cte = build_parcel_attribution_cte()

    merchant_condition = ""
    query_values = list(values)

    if filters.get("merchant"):
        merchant_condition = " AND pa.customer_id = %s"
        query_values.append(filters["merchant"])

    offset = (page - 1) * page_size

    query = f"""
        {cte}

        SELECT
            pa.customer_id AS merchant,
            c.customer_name AS merchant_name,

            COUNT(*) AS total_parcels,

            SUM(
                CASE WHEN pa.parcel_type = 'B2C'
                THEN 1 ELSE 0 END
            ) AS b2c_parcels,

            SUM(
                CASE WHEN pa.parcel_type = 'C2C'
                THEN 1 ELSE 0 END
            ) AS c2c_parcels,

            SUM(
                CASE
                    WHEN LOWER(COALESCE(pa.match_method, '')) LIKE '%%phone%%'
                    THEN 1 ELSE 0
                END
            ) AS matched_by_phone,

            SUM(
                CASE
                    WHEN LOWER(COALESCE(pa.match_method, '')) LIKE '%%email%%'
                    THEN 1 ELSE 0
                END
            ) AS matched_by_email

        FROM parcel_attribution pa

        INNER JOIN `tabCustomer` c
            ON c.name = pa.customer_id

        WHERE pa.is_eligible = 1
          AND {" AND ".join(conditions)}
          {merchant_condition}

        GROUP BY
            pa.customer_id,
            c.customer_name

        ORDER BY
            total_parcels DESC,
            pa.customer_id ASC

        LIMIT %s OFFSET %s
    """

    query_values.extend([page_size, offset])

    return frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )


def _get_merchant_count(filters, conditions, values):
    """
    Count distinct eligible Customers for pagination.
    """
    cte = build_parcel_attribution_cte()

    merchant_condition = ""
    query_values = list(values)

    if filters.get("merchant"):
        merchant_condition = " AND pa.customer_id = %s"
        query_values.append(filters["merchant"])

    query = f"""
        {cte}

        SELECT
            COUNT(DISTINCT pa.customer_id) AS total_merchants

        FROM parcel_attribution pa

        WHERE pa.is_eligible = 1
          AND {" AND ".join(conditions)}
          {merchant_condition}
    """

    result = frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )

    return int(result[0].get("total_merchants") or 0)


def get_merchant_data(filters=None, page=1, page_size=DEFAULT_PAGE_SIZE):
    """
    Generate merchant analytics.

    Supported filters:
        from_date
        to_date
        classification
        apm
        status
        merchant

    Production merchant aggregates include only eligible parcels.
    Data-quality summary retains excluded physical parcels.
    """
    check_parcel_read_permission()

    if not frappe.has_permission("Customer", "read"):
        frappe.throw(
            "You do not have permission to read Customer records."
        )

    parsed_filters = parse_filters(filters)

    try:
        page = max(int(page), 1)
        page_size = int(page_size)
    except (TypeError, ValueError):
        frappe.throw("Invalid pagination parameters.")

    if page_size < 1:
        page_size = DEFAULT_PAGE_SIZE

    page_size = min(page_size, MAX_PAGE_SIZE)

    conditions, values = _build_conditions(parsed_filters)

    summary = _get_attribution_summary(
        parsed_filters,
        conditions,
        values,
    )

    total_merchants = _get_merchant_count(
        parsed_filters,
        conditions,
        values,
    )

    merchants = _get_merchant_aggregates(
        parsed_filters,
        conditions,
        values,
        page,
        page_size,
    )

    total_pages = (
        (total_merchants + page_size - 1) // page_size
        if total_merchants
        else 0
    )

    return {
        "success": True,
        "generated_at": str(now_datetime()),

        "filters": {
            "from_date": (
                str(parsed_filters["from_date"])
                if parsed_filters.get("from_date")
                else None
            ),
            "to_date": (
                str(parsed_filters["to_date"])
                if parsed_filters.get("to_date")
                else None
            ),
            "classification": parsed_filters.get("classification"),
            "apm": parsed_filters.get("apm"),
            "status": parsed_filters.get("status"),
            "merchant": parsed_filters.get("merchant"),
        },

        "summary": summary,
        "merchant_count": total_merchants,
        "merchants": merchants,

        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_merchants": total_merchants,
            "total_pages": total_pages,
            "has_next_page": page < total_pages,
            "has_previous_page": page > 1,
        },
    }


@frappe.whitelist()
def get_merchants(filters=None, page=1, page_size=DEFAULT_PAGE_SIZE):
    """
    Whitelisted endpoint for merchant analytics.

    /api/method/company_customizations.api.business_analytics.merchants.get_merchants
    """
    return get_merchant_data(
        filters=filters,
        page=page,
        page_size=page_size,
    )
