
import frappe
from frappe.utils import getdate
from datetime import timedelta
import re


PARCEL_DOCTYPE = "Chui Parcels"

ALLOWED_CLASSIFICATIONS = ("B2C", "C2C")

VALID_SQL_ALIAS = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

# Reporting periods use the same local creation timestamp as the date filter.
REPORT_PERIOD_EXPRESSIONS = {
    "whole_range": "CAST(NULL AS DATE)",
    "daily": "DATE({date_field})",
    "weekly": "DATE_SUB(DATE({date_field}), INTERVAL WEEKDAY({date_field}) DAY)",
    "monthly": "DATE_SUB(DATE({date_field}), INTERVAL DAYOFMONTH({date_field}) - 1 DAY)",
}


def get_report_period_expression(group_by, alias="pa"):
    if not isinstance(group_by, str) or group_by not in REPORT_PERIOD_EXPRESSIONS:
        frappe.throw("Invalid reporting period.")

    return REPORT_PERIOD_EXPRESSIONS[group_by].format(
        date_field=f"{_validate_sql_alias(alias)}.creation"
    )


def add_attributed_merchant_condition(conditions, values, merchant, alias="pa"):
    if merchant:
        conditions.append(f"{_validate_sql_alias(alias)}.customer_id = %s")
        values.append(merchant)


def parse_filters(filters=None):
    """
    Parse and validate dashboard filters.

    Supported:
        from_date
        to_date
        classification
        apm
        status
        merchant
    """

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)

    filters = filters or {}

    if not isinstance(filters, dict):
        frappe.throw("Invalid dashboard filters.")

    result = {}

    # Date range
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")

    try:
        if from_date:
            result["from_date"] = getdate(from_date)

        if to_date:
            result["to_date"] = getdate(to_date)

    except (TypeError, ValueError):
        frappe.throw("Invalid date filter.")

    if (
        result.get("from_date")
        and result.get("to_date")
        and result["from_date"] > result["to_date"]
    ):
        frappe.throw("Start date cannot be later than end date.")

    # Parcel classification
    classification = filters.get("classification")

    if classification:
        classification = str(classification).strip().upper()

        if classification not in ALLOWED_CLASSIFICATIONS:
            frappe.throw("Invalid parcel classification.")

        result["classification"] = classification

    # APM identifier
    apm = filters.get("apm")

    if apm:
        result["apm"] = str(apm).strip()

    # Parcel status
    status = filters.get("status")

    if status:
        result["status"] = str(status).strip()

    # Merchant filter
    merchant = filters.get("merchant")

    if merchant:
        result["merchant"] = str(merchant).strip()

    return result


def _validate_sql_alias(alias):
    """Validate SQL aliases before using them in query construction."""

    if not isinstance(alias, str) or not VALID_SQL_ALIAS.fullmatch(alias):
        frappe.throw("Invalid SQL table alias.")

    return alias


def build_parcel_conditions(filters=None, alias="p"):
    """
    Build parameterised SQL conditions for Chui Parcels.

    Date filtering uses creation.
    Only physical B2C and C2C parcels are included.

    Returns:
        (conditions, values)
    """

    filters = parse_filters(filters)
    alias = _validate_sql_alias(alias)

    conditions = []
    values = []

    # Exclude virtual BTI parcels.
    conditions.append(
        f"{alias}.parcel_type IN (%s, %s)"
    )
    values.extend(ALLOWED_CLASSIFICATIONS)

    if filters.get("from_date"):
        conditions.append(f"{alias}.creation >= %s")
        values.append(filters["from_date"])

    if filters.get("to_date"):
        conditions.append(f"{alias}.creation < %s")
        values.append(
            filters["to_date"] + timedelta(days=1)
        )

    if filters.get("classification"):
        conditions.append(
            f"{alias}.parcel_type = %s"
        )
        values.append(filters["classification"])

    if filters.get("status"):
        conditions.append(
            f"{alias}.last_status = %s"
        )
        values.append(filters["status"])

    if filters.get("apm"):
        conditions.append(
            f"({alias}.source_apmid = %s "
            f"OR {alias}.destination_apmid = %s)"
        )
        values.extend([
            filters["apm"],
            filters["apm"]
        ])

    return conditions, values


def build_parcel_attribution_cte():
    """
    Shared parcel-to-Customer attribution and classification logic.

    Matching priority:
        1. Unique sender_phone -> Customer.mobile_no match.
        2. Email fallback only when no phone match exists.
        3. Ambiguous phone matches never fall through to email.

    Classification:
        Customer.customer_group must equal parcel_type.

    Output CTE:
        parcel_attribution

    Important output fields:
        parcel_name
        parcel_type
        customer_id
        customer_name
        customer_group
        match_method
        data_quality_status
        is_eligible

    Eligibility:
        is_eligible = 1 only when a unique Customer is matched
        and customer_group equals parcel_type.
    """

    return """
        WITH phone_matches AS (
            SELECT
                TRIM(mobile_no) AS phone,
                COUNT(*) AS match_count,
                MIN(name) AS customer_id
            FROM `tabCustomer`
            WHERE mobile_no IS NOT NULL
              AND TRIM(mobile_no) != ''
            GROUP BY TRIM(mobile_no)
        ),

        email_matches AS (
            SELECT
                LOWER(TRIM(email_id)) AS email,
                COUNT(*) AS match_count,
                MIN(name) AS customer_id
            FROM `tabCustomer`
            WHERE email_id IS NOT NULL
              AND TRIM(email_id) != ''
            GROUP BY LOWER(TRIM(email_id))
        ),

        parcel_matches AS (
            SELECT
                p.name AS parcel_name,
                p.creation,
                p.parcel_type,
                p.last_status,

                p.source_apmid,
                p.source_apm_name,
                p.destination_apmid,
                p.destination_apm_name,

                CASE
                    WHEN pm.match_count = 1
                        THEN pm.customer_id

                    WHEN pm.match_count > 1
                        THEN NULL

                    WHEN pm.match_count IS NULL
                         AND em.match_count = 1
                        THEN em.customer_id

                    ELSE NULL
                END AS customer_id,

                CASE
                    WHEN pm.match_count = 1
                        THEN 'Matched by Phone'

                    WHEN pm.match_count > 1
                        THEN 'Ambiguous Phone'

                    WHEN pm.match_count IS NULL
                         AND em.match_count = 1
                        THEN 'Matched by Email'

                    WHEN pm.match_count IS NULL
                         AND em.match_count > 1
                        THEN 'Ambiguous Email'

                    ELSE 'Unmatched'
                END AS match_method

            FROM `tabChui Parcels` p

            LEFT JOIN phone_matches pm
                ON TRIM(p.sender_phone) = pm.phone

            LEFT JOIN email_matches em
                ON LOWER(TRIM(p.sender_email)) = em.email

            WHERE p.parcel_type IN ('B2C', 'C2C')
        ),

        parcel_attribution AS (
            SELECT
                pm.*,

                c.customer_name,
                c.customer_group,

                CASE
                    WHEN pm.match_method = 'Ambiguous Phone'
                        THEN 'AMBIGUOUS_PHONE'

                    WHEN pm.match_method = 'Ambiguous Email'
                        THEN 'AMBIGUOUS_EMAIL'

                    WHEN pm.match_method = 'Unmatched'
                        THEN 'UNMATCHED'

                    WHEN c.name IS NULL
                        THEN 'UNMATCHED'

                    WHEN c.customer_group IS NULL
                         OR TRIM(c.customer_group) = ''
                         OR UPPER(TRIM(c.customer_group))
                            NOT IN ('B2C', 'C2C')
                        THEN 'UNCLASSIFIED_CUSTOMER'

                    WHEN UPPER(TRIM(c.customer_group))
                         != UPPER(TRIM(pm.parcel_type))
                        THEN 'CLASSIFICATION_MISMATCH'

                    ELSE 'ELIGIBLE'
                END AS data_quality_status,

                CASE
                    WHEN pm.match_method IN (
                        'Matched by Phone',
                        'Matched by Email'
                    )
                    AND UPPER(TRIM(c.customer_group))
                        = UPPER(TRIM(pm.parcel_type))
                    THEN 1

                    ELSE 0
                END AS is_eligible

            FROM parcel_matches pm

            LEFT JOIN `tabCustomer` c
                ON c.name = pm.customer_id
        )
    """


def build_eligible_parcel_conditions(filters=None, alias="pa"):
    """
    Build conditions for production-eligible parcels.

    IMPORTANT:
        The query using these conditions must include
        build_parcel_attribution_cte() first.

    The alias must refer to parcel_attribution,
    normally 'pa'.

    Returns:
        (conditions, values)
    """

    alias = _validate_sql_alias(alias)

    conditions, values = build_parcel_conditions(
        filters=filters,
        alias=alias
    )

    conditions.append(f"{alias}.is_eligible = 1")

    return conditions, values


def check_parcel_read_permission():
    """
    Basic DocType read-permission check.

    Direct SQL does not automatically apply row-level
    User Permissions. API endpoints must account for
    the site's actual permission model.
    """

    if not frappe.has_permission(PARCEL_DOCTYPE, "read"):
        frappe.throw(
            "You do not have permission to view parcel analytics.",
            frappe.PermissionError,
        )


def get_parcel_table():
    """Return the validated SQL table name."""

    return "`tabChui Parcels`"
