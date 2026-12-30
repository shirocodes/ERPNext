
import frappe
from frappe.utils import now_datetime

from .helpers import (
    check_parcel_read_permission,
    parse_filters,
    build_parcel_conditions,
    build_eligible_parcel_conditions,
    build_parcel_attribution_cte,
)

# Reuse existing merchant attribution logic.
from .merchants import (
    _build_conditions as _build_merchant_conditions,
    _get_attribution_summary,
)

# Reuse existing installed APM network logic.
from .apms import _get_network_apm_summary


# Maximum number of grouped records returned by an Overview query.
MAX_GROUPED_RESULTS = 1000

# Only these classifications are eligible for business analytics.
VALID_PARCEL_TYPES = ("B2C", "C2C")

# Valid source/destination APM dimensions.
APM_DIMENSIONS = {
    "source": {
        "id_field": "source_apmid",
        "name_field": "source_apm_name",
    },
    "destination": {
        "id_field": "destination_apmid",
        "name_field": "destination_apm_name",
    },
}


def _add_merchant_filter(conditions, values, filters):
    """
    Apply merchant filtering using the attributed Customer document ID.

    The merchant filter is parameterised and applies to the
    attributed Customer ID.
    """
    merchant = filters.get("merchant")

    if merchant:
        conditions.append("pa.customer_id = %s")
        values.append(merchant)

    return conditions, values


def _build_eligible_conditions(filters, include_apm=True):
    """
    Build conditions for eligible parcels.

    Common filters:
        - Date range
        - Classification
        - Parcel status
        - Merchant

    APM filtering can be excluded when calculating
    dimension-independent totals.
    """
    filters = dict(filters or {})

    if not include_apm:
        filters.pop("apm", None)

    conditions, values = build_eligible_parcel_conditions(
        filters=filters,
        alias="pa",
    )

    return _add_merchant_filter(
        conditions,
        values,
        filters,
    )


def _build_all_attribution_conditions(filters):
    """
    Build conditions for all physical parcels, including
    excluded records, for data-quality reporting.
    """
    filters = dict(filters or {})

    conditions, values = build_parcel_conditions(
        filters=filters,
        alias="pa",
    )

    return _add_merchant_filter(
        conditions,
        values,
        filters,
    )


def _run_query(query, values=None):
    """
    Execute a parameterised query using the shared attribution CTE.
    """
    cte = build_parcel_attribution_cte()

    sql = f"""
        {cte}

        {query}
    """

    return frappe.db.sql(
        sql,
        values or [],
        as_dict=True,
    )


def _get_summary(conditions, values):
    """
    Return eligible parcel totals and classification totals.

    This retains the original Overview summary semantics:
    all counts represent eligible physical parcels only.
    """
    query = f"""
        SELECT
            COUNT(*) AS total_parcels,

            SUM(
                CASE
                    WHEN pa.parcel_type = 'B2C' THEN 1
                    ELSE 0
                END
            ) AS b2c_parcels,

            SUM(
                CASE
                    WHEN pa.parcel_type = 'C2C' THEN 1
                    ELSE 0
                END
            ) AS c2c_parcels

        FROM parcel_attribution pa

        WHERE {" AND ".join(conditions)}
    """

    result = _run_query(query, values)

    row = result[0] if result else {}

    return {
        "total_parcels": int(row.get("total_parcels") or 0),
        "b2c_parcels": int(row.get("b2c_parcels") or 0),
        "c2c_parcels": int(row.get("c2c_parcels") or 0),
    }


def _get_classification_distribution(conditions, values):
    """
    Return eligible parcel counts by classification.
    """
    query = f"""
        SELECT
            pa.parcel_type AS classification,
            COUNT(*) AS parcel_count

        FROM parcel_attribution pa

        WHERE {" AND ".join(conditions)}

        GROUP BY pa.parcel_type

        ORDER BY parcel_count DESC
    """

    return _run_query(query, values)


def _get_status_distribution(conditions, values):
    """
    Return eligible parcel counts by status.

    NULL, empty and whitespace-only statuses are retained
    under the label 'Not Recorded'.
    """
    query = f"""
        SELECT
            CASE
                WHEN pa.last_status IS NULL
                     OR TRIM(pa.last_status) = ''
                    THEN 'Not Recorded'

                ELSE TRIM(pa.last_status)
            END AS status,

            COUNT(*) AS parcel_count

        FROM parcel_attribution pa

        WHERE {" AND ".join(conditions)}

        GROUP BY
            CASE
                WHEN pa.last_status IS NULL
                     OR TRIM(pa.last_status) = ''
                    THEN 'Not Recorded'

                ELSE TRIM(pa.last_status)
            END

        ORDER BY parcel_count DESC

        LIMIT %s
    """

    query_values = list(values) + [MAX_GROUPED_RESULTS]

    return _run_query(query, query_values)


def _get_apm_activity(
    dimension,
    conditions,
    values,
    selected_apm=None,
):
    """
    Return eligible parcel activity grouped by one APM dimension.

    Source activity is filtered only by source_apmid.
    Destination activity is filtered only by destination_apmid.

    Invalid APM identifiers are excluded:
        - NULL
        - Empty strings
        - Whitespace-only strings
        - '0'

    Note:
        This retains the existing Overview behaviour and does not
        require the APM identifier to match an installed Location.
        Unrecognised identifiers can therefore still appear here.
    """
    if dimension not in APM_DIMENSIONS:
        frappe.throw("Invalid APM dimension.")

    config = APM_DIMENSIONS[dimension]

    apm_field = config["id_field"]
    name_field = config["name_field"]

    apm_conditions = list(conditions)

    apm_conditions.extend([
        f"pa.{apm_field} IS NOT NULL",
        f"TRIM(pa.{apm_field}) NOT IN ('', '0')",
    ])

    query_values = list(values)

    # Dimension-specific filtering.
    if selected_apm:
        apm_conditions.append(
            f"pa.{apm_field} = %s"
        )
        query_values.append(selected_apm)

    query = f"""
        SELECT
            pa.{apm_field} AS apm_code,

            COALESCE(
                NULLIF(MAX(TRIM(pa.{name_field})), ''),
                pa.{apm_field}
            ) AS apm_name,

            COUNT(*) AS parcel_count

        FROM parcel_attribution pa

        WHERE {" AND ".join(apm_conditions)}

        GROUP BY pa.{apm_field}

        ORDER BY parcel_count DESC

        LIMIT %s
    """

    query_values.append(MAX_GROUPED_RESULTS)

    return _run_query(query, query_values)


def _get_data_quality(filters, attribution_summary=None):
    """
    Return parcel attribution quality statistics.

    The by_status breakdown remains an Overview-specific query.

    Headline attribution totals and exclusion categories are reused
    from merchants.py when an attribution summary is supplied.

    Unlike production KPIs, this includes both eligible and excluded
    physical parcels.

    When an APM filter is supplied, the existing overall source OR
    destination APM filter semantics are retained.
    """
    conditions, values = _build_all_attribution_conditions(
        filters
    )

    query = f"""
        SELECT
            pa.data_quality_status,
            COUNT(*) AS parcel_count

        FROM parcel_attribution pa

        WHERE {" AND ".join(conditions)}

        GROUP BY pa.data_quality_status

        ORDER BY parcel_count DESC
    """

    rows = _run_query(query, values)

    quality = {
        "total_physical_parcels": 0,
        "eligible_parcels": 0,
        "excluded_parcels": 0,
        "by_status": rows,
    }

    # Retain the status-based calculation as a fallback.
    for row in rows:
        count = int(row.get("parcel_count") or 0)

        quality["total_physical_parcels"] += count

        if row.get("data_quality_status") == "ELIGIBLE":
            quality["eligible_parcels"] += count
        else:
            quality["excluded_parcels"] += count

    # Use the shared merchant attribution result as the source
    # of truth for the headline totals and exclusion categories.
    if attribution_summary:
        quality.update({
            "total_physical_parcels": int(
                attribution_summary.get("total_parcels") or 0
            ),
            "eligible_parcels": int(
                attribution_summary.get("eligible_parcels") or 0
            ),
            "excluded_parcels": int(
                attribution_summary.get("excluded_parcels") or 0
            ),
            "exclusion_categories_total": int(
                attribution_summary.get("exclusion_categories_total") or 0
            ),
            "exclusion_reconciliation_difference": int(
                attribution_summary.get(
                    "exclusion_reconciliation_difference"
                ) or 0
            ),
            "exclusions_reconcile": attribution_summary.get(
                "exclusions_reconcile"
            ),
            "classification_mismatches": int(
                attribution_summary.get("classification_mismatches") or 0
            ),
            "ambiguous_phone": int(
                attribution_summary.get("ambiguous_phone") or 0
            ),
            "ambiguous_email": int(
                attribution_summary.get("ambiguous_email") or 0
            ),
            "unmatched_parcels": int(
                attribution_summary.get("unmatched_parcels") or 0
            ),
            "unclassified_customer": int(
                attribution_summary.get("unclassified_customer") or 0
            ),
            "matched_by_phone": int(
                attribution_summary.get("matched_by_phone") or 0
            ),
            "matched_by_email": int(
                attribution_summary.get("matched_by_email") or 0
            ),
        })

    return quality


def _get_parcel_attribution_summary(filters):
    """
    Reuse merchants.py attribution logic for physical parcel totals.

    This includes eligible and excluded physical parcels and
    provides the exclusion breakdown and reconciliation result.

    It deliberately does not call get_merchant_data(), which would
    perform additional merchant aggregation and pagination queries.
    """
    conditions, values = _build_merchant_conditions(filters)

    return _get_attribution_summary(
        filters,
        conditions,
        values,
    )


def _get_network_summary(filters):
    """
    Reuse apms.py network logic for installed APM inventory
    and utilisation.

    The network summary uses installed APM inventory independently
    of the parcel date range, while activity is based on eligible
    parcels matching the selected dataset.

    The selected APM filter is intentionally not used to reduce
    the installed network inventory.
    """
    if not frappe.has_permission("Location", "read"):
        frappe.throw(
            "You do not have permission to view APM network information.",
            frappe.PermissionError,
        )

    return _get_network_apm_summary(filters)


def get_overview_data(filters=None):
    """
    Generate Overview dashboard aggregates.

    Supported filters:
        from_date
        to_date
        classification
        apm
        status
        merchant

    Summary:
        Existing eligible-only parcel totals are retained under
        the 'summary' key.

    Parcel summary:
        Inclusive physical parcel totals, including eligible
        and excluded parcels, are provided under 'parcel_summary'.

    Attribution:
        Exclusion categories and reconciliation are sourced
        from merchants.py.

    APM network:
        Installed APM inventory and utilisation are sourced
        from apms.py.

    Data quality:
        Includes eligible and excluded physical parcels.
    """
    check_parcel_read_permission()

    parsed_filters = parse_filters(filters)

    # ---------------------------------------------------------
    # 1. Shared merchant attribution summary
    # ---------------------------------------------------------
    #
    # Includes all physical parcels matching the selected filters,
    # including records excluded from production merchant KPIs.
    #
    # Merchant filtering follows the existing merchants.py logic.
    #
    attribution_summary = _get_parcel_attribution_summary(
        parsed_filters
    )

    # Provide an explicit physical parcel summary without changing
    # the existing eligible-only 'summary' response semantics.
    parcel_summary = {
        "total_parcels": int(
            attribution_summary.get("total_parcels") or 0
        ),
        "b2c_parcels": int(
            attribution_summary.get("total_b2c_parcels") or 0
        ),
        "c2c_parcels": int(
            attribution_summary.get("total_c2c_parcels") or 0
        ),
        "eligible_parcels": int(
            attribution_summary.get("eligible_parcels") or 0
        ),
        "excluded_parcels": int(
            attribution_summary.get("excluded_parcels") or 0
        ),
        "matched_parcels": int(
            attribution_summary.get("matched_parcels") or 0
        ),
        "matched_by_phone": int(
            attribution_summary.get("matched_by_phone") or 0
        ),
        "matched_by_email": int(
            attribution_summary.get("matched_by_email") or 0
        ),
        "classification_mismatches": int(
            attribution_summary.get("classification_mismatches") or 0
        ),
        "ambiguous_phone": int(
            attribution_summary.get("ambiguous_phone") or 0
        ),
        "ambiguous_email": int(
            attribution_summary.get("ambiguous_email") or 0
        ),
        "unmatched_parcels": int(
            attribution_summary.get("unmatched_parcels") or 0
        ),
        "unclassified_customer": int(
            attribution_summary.get("unclassified_customer") or 0
        ),
        "exclusion_categories_total": int(
            attribution_summary.get("exclusion_categories_total") or 0
        ),
        "exclusion_reconciliation_difference": int(
            attribution_summary.get(
                "exclusion_reconciliation_difference"
            ) or 0
        ),
        "exclusions_reconcile": attribution_summary.get(
            "exclusions_reconcile"
        ),
    }

    # ---------------------------------------------------------
    # 2. Eligible parcel conditions
    # ---------------------------------------------------------
    #
    # The overall parcel count and distributions retain the existing
    # source OR destination APM filter behaviour.
    #
    eligible_conditions, eligible_values = (
        _build_eligible_conditions(
            parsed_filters,
            include_apm=True,
        )
    )

    # ---------------------------------------------------------
    # 3. Existing eligible-only summary
    # ---------------------------------------------------------
    summary = _get_summary(
        eligible_conditions,
        eligible_values,
    )

    # ---------------------------------------------------------
    # 4. Classification distribution
    # ---------------------------------------------------------
    classification_data = _get_classification_distribution(
        eligible_conditions,
        eligible_values,
    )

    # ---------------------------------------------------------
    # 5. Status distribution
    # ---------------------------------------------------------
    status_data = _get_status_distribution(
        eligible_conditions,
        eligible_values,
    )

    # ---------------------------------------------------------
    # 6. Source APM activity
    # ---------------------------------------------------------
    #
    # The selected APM is applied to source_apmid only.
    #
    source_apm_activity = _get_apm_activity(
        dimension="source",
        conditions=eligible_conditions,
        values=eligible_values,
        selected_apm=parsed_filters.get("apm"),
    )

    # ---------------------------------------------------------
    # 7. Destination APM activity
    # ---------------------------------------------------------
    #
    # The selected APM is applied to destination_apmid only.
    #
    destination_apm_activity = _get_apm_activity(
        dimension="destination",
        conditions=eligible_conditions,
        values=eligible_values,
        selected_apm=parsed_filters.get("apm"),
    )

    # ---------------------------------------------------------
    # 8. Installed APM network summary
    # ---------------------------------------------------------
    #
    # Reuses the installed inventory and utilisation calculations
    # from apms.py.
    #
    network_summary = _get_network_summary(
        parsed_filters
    )

    # ---------------------------------------------------------
    # 9. Data quality
    # ---------------------------------------------------------
    #
    # Keeps the existing by_status breakdown while reusing
    # merchants.py attribution counts and exclusion categories.
    #
    data_quality = _get_data_quality(
        parsed_filters,
        attribution_summary=attribution_summary,
    )

    # ---------------------------------------------------------
    # 10. Response
    # ---------------------------------------------------------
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

        # Existing eligible-only summary.
        "summary": summary,

        # New inclusive physical parcel summary.
        "parcel_summary": parcel_summary,

        # Existing Overview-specific distributions.
        "classification": classification_data,

        "status_distribution": status_data,

        "source_apm_activity": source_apm_activity,

        "destination_apm_activity": destination_apm_activity,

        # Installed APM inventory and utilisation.
        "network": network_summary,

        # Attribution quality and exclusion breakdown.
        "data_quality": data_quality,
    }


@frappe.whitelist()
def get_overview(filters=None):
    """
    Whitelisted endpoint for the Overview dashboard.

    Example:
        /api/method/company_customizations.api.business_analytics.overview.get_overview
    """
    return get_overview_data(filters)
