
import frappe
from frappe.desk.utils import provide_binary_file
from frappe.utils import add_days, add_months, getdate, now_datetime, sbool
from frappe.utils.xlsxutils import make_xlsx

from .helpers import (
    PARCEL_DOCTYPE,
    add_attributed_merchant_condition,
    build_parcel_attribution_cte,
    build_parcel_conditions,
    check_parcel_read_permission,
    get_report_period_expression,
    parse_filters,
)


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_EXPORT_ROWS = 50000


# Fixed internal mappings. These are SQL identifiers, not user input.
APM_DIMENSIONS = {
    "source": {
        "id_field": "source_apmid",
        "name_field": "source_apm_name",
        "label": "Source",
    },
    "destination": {
        "id_field": "destination_apmid",
        "name_field": "destination_apm_name",
        "label": "Destination",
    },
}


def _build_conditions(filters, include_apm=True):
    """
    Build parameterised filters against parcel_attribution (alias pa).
    """
    filters = dict(filters or {})

    if not include_apm:
        filters.pop("apm", None)

    conditions, values = build_parcel_conditions(filters, alias="pa")
    add_attributed_merchant_condition(conditions, values, filters.get("merchant"))
    return conditions, values


def _build_dimension_conditions(filters, dimension):
    """
    Build common filters plus an APM filter for one dimension only.
    """
    if dimension not in APM_DIMENSIONS:
        frappe.throw("Invalid APM dimension.")

    conditions, values = _build_conditions(
        filters,
        include_apm=False,
    )

    selected_apm = (filters or {}).get("apm")

    if selected_apm:
        id_field = APM_DIMENSIONS[dimension]["id_field"]
        conditions.append(f"pa.{id_field} = %s")
        values.append(selected_apm)

    return conditions, values


NETWORK_USAGE_CATEGORIES = {
    "all": "1 = 1",
    "source": "source_parcels > 0",
    "destination": "destination_parcels > 0",
    "either": "source_parcels > 0 OR destination_parcels > 0",
    "never_used": "source_parcels = 0 AND destination_parcels = 0",
    "source_only": "source_parcels > 0 AND destination_parcels = 0",
    "destination_only": "source_parcels = 0 AND destination_parcels > 0",
    "both": "source_parcels > 0 AND destination_parcels > 0",
}


# -------------------------------------------------------------------------
# INSTALLED APM NETWORK
# -------------------------------------------------------------------------

def _build_network_apm_ctes(filters):
    """
    Build installed APM inventory and activity CTEs.

    Inventory:
        - Location.custom_box_code must follow ke + digits.
        - ke0042 is excluded.
        - Inventory is independent of the parcel date range.

    Activity:
        - Only eligible physical parcels are considered.
        - Date, classification and status filters apply.
        - Source and destination activity are calculated independently.
        - Each APM is counted once in the inventory.
    """
    conditions, values = _build_conditions(
        filters,
        include_apm=False,
    )

    cte = build_parcel_attribution_cte()

    query_ctes = f"""
        {cte},

        installed_apms AS (
            SELECT
                LOWER(TRIM(custom_box_code)) AS apm_code,
                MIN(name) AS location_id,
                MIN(location_name) AS apm_name

            FROM `tabLocation`

            WHERE
                custom_box_code IS NOT NULL
                AND TRIM(custom_box_code) != ''
                AND LOWER(TRIM(custom_box_code)) REGEXP '^ke[0-9]+$'
                AND LOWER(TRIM(custom_box_code)) != 'ke0042'

            GROUP BY LOWER(TRIM(custom_box_code))
        ),

        filtered_parcels AS (
            SELECT pa.*

            FROM parcel_attribution pa

            WHERE pa.is_eligible = 1
              AND {" AND ".join(conditions)}
        ),

        apm_activity_rows AS (
            SELECT
                installed.apm_code,
                fp.parcel_name,
                'source' AS activity_role

            FROM filtered_parcels fp

            INNER JOIN installed_apms installed
                ON installed.apm_code = LOWER(TRIM(fp.source_apmid))

            WHERE
                fp.source_apmid IS NOT NULL
                AND TRIM(fp.source_apmid) != ''
                AND TRIM(fp.source_apmid) != '0'

            UNION ALL

            SELECT
                installed.apm_code,
                fp.parcel_name,
                'destination' AS activity_role

            FROM filtered_parcels fp

            INNER JOIN installed_apms installed
                ON installed.apm_code = LOWER(TRIM(fp.destination_apmid))

            WHERE
                fp.destination_apmid IS NOT NULL
                AND TRIM(fp.destination_apmid) != ''
                AND TRIM(fp.destination_apmid) != '0'
        ),

        apm_activity AS (
            SELECT
                apm_code,

                COUNT(DISTINCT CASE
                    WHEN activity_role = 'source'
                    THEN parcel_name
                END) AS source_parcels,

                COUNT(DISTINCT CASE
                    WHEN activity_role = 'destination'
                    THEN parcel_name
                END) AS destination_parcels,

                COUNT(DISTINCT parcel_name) AS total_parcels

            FROM apm_activity_rows

            GROUP BY apm_code
        ),

        network_apms AS (
            SELECT
                installed.apm_code,
                installed.location_id,
                installed.apm_name,

                COALESCE(activity.source_parcels, 0)
                    AS source_parcels,

                COALESCE(activity.destination_parcels, 0)
                    AS destination_parcels,

                COALESCE(activity.total_parcels, 0)
                    AS total_parcels,

                CASE
                    WHEN COALESCE(activity.source_parcels, 0) > 0
                     AND COALESCE(activity.destination_parcels, 0) > 0
                        THEN 'both'

                    WHEN COALESCE(activity.source_parcels, 0) > 0
                        THEN 'source_only'

                    WHEN COALESCE(activity.destination_parcels, 0) > 0
                        THEN 'destination_only'

                    ELSE 'never_used'
                END AS usage_category

            FROM installed_apms installed

            LEFT JOIN apm_activity activity
                ON activity.apm_code = installed.apm_code
        )
    """

    return query_ctes, values


def _get_network_apm_summary(filters, include_merchant=False):
    """
    Calculate network utilisation against the complete installed
    APM inventory.

    Parcel activity follows selected reporting filters.
    Installed inventory does not.
    """
    filters = dict(filters or {})
    if not include_merchant:
        filters.pop("merchant", None)
    query_ctes, values = _build_network_apm_ctes(filters)

    query = f"""
        {query_ctes}

        SELECT
            COUNT(*) AS total_installed_apms,

            SUM(source_parcels > 0)
                AS source_apms_used,

            SUM(destination_parcels > 0)
                AS destination_apms_used,

            SUM(
                source_parcels > 0
                OR destination_parcels > 0
            ) AS apms_used_either_role,

            SUM(
                source_parcels = 0
                AND destination_parcels = 0
            ) AS apms_never_used,

            SUM(
                source_parcels > 0
                AND destination_parcels = 0
            ) AS source_only,

            SUM(
                source_parcels = 0
                AND destination_parcels > 0
            ) AS destination_only,

            SUM(
                source_parcels > 0
                AND destination_parcels > 0
            ) AS both_source_and_destination,

            (
                SELECT COUNT(DISTINCT parcel_name)
                FROM filtered_parcels
            ) AS total_parcels_transacted

        FROM network_apms
    """

    result = frappe.db.sql(
        query,
        values,
        as_dict=True,
    )

    row = result[0] if result else {}

    installed = int(row.get("total_installed_apms") or 0)

    source = int(row.get("source_apms_used") or 0)
    destination = int(row.get("destination_apms_used") or 0)
    either = int(row.get("apms_used_either_role") or 0)
    never_used = int(row.get("apms_never_used") or 0)

    source_only = int(row.get("source_only") or 0)
    destination_only = int(row.get("destination_only") or 0)
    both = int(row.get("both_source_and_destination") or 0)

    def percentage(count):
        return round(count / installed * 100, 2) if installed else 0

    return {
        "total_parcels_transacted": int(
            row.get("total_parcels_transacted") or 0
        ),

        "total_installed_apms": installed,

        "source_apms_used": source,
        "destination_apms_used": destination,
        "apms_used_either_role": either,
        "apms_never_used": never_used,

        "source_only": source_only,
        "destination_only": destination_only,
        "both_source_and_destination": both,

        "source_usage_percentage": percentage(source),
        "destination_usage_percentage": percentage(destination),
        "network_utilisation_percentage": percentage(either),
        "never_used_percentage": percentage(never_used),

        "source_only_percentage": percentage(source_only),
        "destination_only_percentage": percentage(destination_only),
        "both_percentage": percentage(both),

        "inventory_reconciliation": (
            source_only + destination_only + both + never_used
            == installed
        ),
    }


def _get_network_apms(filters, page, page_size, usage_category="all"):
    """
    Return paginated installed APM inventory.
    """
    if usage_category not in NETWORK_USAGE_CATEGORIES:
        frappe.throw("Invalid APM usage category.")

    query_ctes, values = _build_network_apm_ctes(filters)

    category_condition = NETWORK_USAGE_CATEGORIES[usage_category]
    offset = (page - 1) * page_size

    query = f"""
        {query_ctes}

        SELECT
            apm_code,
            location_id,
            apm_name,
            source_parcels,
            destination_parcels,
            total_parcels,
            usage_category

        FROM network_apms

        WHERE {category_condition}

        ORDER BY
            total_parcels DESC,
            apm_code ASC

        LIMIT %s OFFSET %s
    """

    query_values = list(values)
    query_values.extend([page_size, offset])

    return frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )


# -------------------------------------------------------------------------
# OVERALL APM SUMMARY
# -------------------------------------------------------------------------

def _get_apm_summary(conditions, values):
    """
    Overall eligible parcel and APM coverage summary.

    Source collection channels:
        - Recognised physical source APM
        - JUMIA merchant collection
        - Source APM not recorded
        - Unrecognised source APM
    """
    cte = build_parcel_attribution_cte()

    query = f"""
        {cte}

        SELECT
            COUNT(*) AS eligible_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    pa.source_apmid IS NOT NULL
                    AND TRIM(pa.source_apmid) != ''
                    AND TRIM(pa.source_apmid) != '0'
                    AND source_location.name IS NOT NULL
                THEN pa.parcel_name
            END) AS source_valid_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    pa.destination_apmid IS NOT NULL
                    AND TRIM(pa.destination_apmid) != ''
                    AND TRIM(pa.destination_apmid) != '0'
                    AND destination_location.name IS NOT NULL
                THEN pa.parcel_name
            END) AS destination_valid_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    pa.source_apmid IS NULL
                    OR TRIM(pa.source_apmid) = ''
                    OR TRIM(pa.source_apmid) = '0'
                THEN pa.parcel_name
            END) AS source_missing_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    pa.destination_apmid IS NULL
                    OR TRIM(pa.destination_apmid) = ''
                    OR TRIM(pa.destination_apmid) = '0'
                THEN pa.parcel_name
            END) AS destination_missing_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    pa.source_apmid IS NOT NULL
                    AND TRIM(pa.source_apmid) != ''
                    AND TRIM(pa.source_apmid) != '0'
                    AND source_location.name IS NULL
                THEN pa.parcel_name
            END) AS source_unmatched_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    pa.destination_apmid IS NOT NULL
                    AND TRIM(pa.destination_apmid) != ''
                    AND TRIM(pa.destination_apmid) != '0'
                    AND destination_location.name IS NULL
                THEN pa.parcel_name
            END) AS destination_unmatched_parcels,

            COUNT(DISTINCT CASE
                WHEN
                    (
                        pa.source_apmid IS NULL
                        OR TRIM(pa.source_apmid) = ''
                        OR TRIM(pa.source_apmid) = '0'
                    )
                    AND pa.customer_id = 'JUMIA'
                    AND destination_location.name IS NOT NULL
                THEN pa.parcel_name
            END) AS jumia_merchant_collection_parcels

        FROM parcel_attribution pa

        LEFT JOIN `tabLocation` source_location
            ON source_location.custom_box_code = pa.source_apmid

        LEFT JOIN `tabLocation` destination_location
            ON destination_location.custom_box_code = pa.destination_apmid

        WHERE pa.is_eligible = 1
          AND {" AND ".join(conditions)}
    """

    result = frappe.db.sql(query, values, as_dict=True)
    row = result[0] if result else {}

    eligible = int(row.get("eligible_parcels") or 0)

    source_valid = int(row.get("source_valid_parcels") or 0)
    destination_valid = int(row.get("destination_valid_parcels") or 0)

    source_missing = int(row.get("source_missing_parcels") or 0)
    destination_missing = int(row.get("destination_missing_parcels") or 0)

    source_unmatched = int(row.get("source_unmatched_parcels") or 0)
    destination_unmatched = int(row.get("destination_unmatched_parcels") or 0)

    jumia_collection = int(
        row.get("jumia_merchant_collection_parcels") or 0
    )

    source_not_recorded = max(source_missing - jumia_collection, 0)

    def percentage(count):
        return round(count / eligible * 100, 2) if eligible else 0

    return {
        "eligible_parcels": eligible,

        "source": {
            "valid_parcels": source_valid,
            "missing_parcels": source_missing,
            "unmatched_parcels": source_unmatched,
            "coverage_percentage": percentage(source_valid),
            "jumia_merchant_collection_parcels": jumia_collection,
            "source_not_recorded_parcels": source_not_recorded,
        },

        "destination": {
            "valid_parcels": destination_valid,
            "missing_parcels": destination_missing,
            "unmatched_parcels": destination_unmatched,
            "coverage_percentage": percentage(destination_valid),
        },

        "source_collection_channels": {
            "physical_source_apm": {
                "parcels": source_valid,
                "percentage": percentage(source_valid),
            },
            "merchant_collection_jumia": {
                "parcels": jumia_collection,
                "percentage": percentage(jumia_collection),
            },
            "source_apm_not_recorded": {
                "parcels": source_not_recorded,
                "percentage": percentage(source_not_recorded),
            },
            "unrecognised_source_apm": {
                "parcels": source_unmatched,
                "percentage": percentage(source_unmatched),
            },
        },
    }


# -------------------------------------------------------------------------
# SOURCE AND DESTINATION APM RANKINGS
# -------------------------------------------------------------------------

def _get_apm_aggregates(
    dimension,
    conditions,
    values,
    page,
    page_size,
):
    """
    Return paginated APM activity aggregates for one dimension.
    """
    config = APM_DIMENSIONS[dimension]
    id_field = config["id_field"]
    offset = (page - 1) * page_size

    cte = build_parcel_attribution_cte()

    query = f"""
        {cte}

        SELECT
            pa.{id_field} AS apm_code,
            location.name AS location_id,
            location.location_name AS apm_name,

            COUNT(DISTINCT pa.parcel_name) AS total_parcels,
            COUNT(DISTINCT pa.customer_id) AS unique_merchants,

            COUNT(DISTINCT CASE
                WHEN pa.parcel_type = 'B2C'
                THEN pa.parcel_name
            END) AS b2c_parcels,

            COUNT(DISTINCT CASE
                WHEN pa.parcel_type = 'C2C'
                THEN pa.parcel_name
            END) AS c2c_parcels,

            COUNT(DISTINCT CASE
                WHEN pa.match_method = 'Matched by Phone'
                THEN pa.parcel_name
            END) AS matched_by_phone,

            COUNT(DISTINCT CASE
                WHEN pa.match_method = 'Matched by Email'
                THEN pa.parcel_name
            END) AS matched_by_email

        FROM parcel_attribution pa

        INNER JOIN `tabLocation` location
            ON location.custom_box_code = pa.{id_field}

        WHERE pa.is_eligible = 1
          AND pa.{id_field} IS NOT NULL
          AND TRIM(pa.{id_field}) != ''
          AND TRIM(pa.{id_field}) != '0'
          AND {" AND ".join(conditions)}

        GROUP BY
            pa.{id_field},
            location.name,
            location.location_name

        ORDER BY
            total_parcels DESC,
            pa.{id_field} ASC

        LIMIT %s OFFSET %s
    """

    query_values = list(values)
    query_values.extend([page_size, offset])

    return frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )


def _get_apm_count(dimension, conditions, values):
    """
    Count distinct valid APMs for source/destination pagination.
    """
    config = APM_DIMENSIONS[dimension]
    id_field = config["id_field"]

    cte = build_parcel_attribution_cte()

    query = f"""
        {cte}

        SELECT
            COUNT(DISTINCT pa.{id_field}) AS total_apms

        FROM parcel_attribution pa

        INNER JOIN `tabLocation` location
            ON location.custom_box_code = pa.{id_field}

        WHERE pa.is_eligible = 1
          AND pa.{id_field} IS NOT NULL
          AND TRIM(pa.{id_field}) != ''
          AND TRIM(pa.{id_field}) != '0'
          AND {" AND ".join(conditions)}
    """

    result = frappe.db.sql(
        query,
        values,
        as_dict=True,
    )

    return int(result[0].get("total_apms") or 0)


# -------------------------------------------------------------------------
# ALL APMs: COMBINED ACTIVITY DATASET
# -------------------------------------------------------------------------

def _build_all_apm_ctes(filters, *, report_dimension=None):
    """
    Build a unified APM activity dataset.

    Each parcel is counted once per APM, even when the same
    APM is both its source and destination.

    The selected APM filter is intentionally excluded here.
    It is applied to the displayed ranking or merchant rows,
    while merchant-share denominators use the complete dataset.
    """
    conditions, values = _build_conditions(
        filters,
        include_apm=False,
    )

    cte = build_parcel_attribution_cte()
    location_scope = ""
    activities = ("source", "destination")
    if report_dimension:
        # Use the same record visibility as Frappe list queries for this report.
        conditions.extend([
            f"pa.parcel_name IN ({_readable_names_sql(PARCEL_DOCTYPE)})",
            f"pa.customer_id IN ({_readable_names_sql('Customer')})",
        ])
        location_scope = f"AND name IN ({_readable_names_sql('Location')})"
        if filters.get("apm"):
            location_scope += " AND LOWER(TRIM(custom_box_code)) = %s"
            values.append(filters["apm"].lower())
        if report_dimension != "all":
            activities = (report_dimension,)

    activity_sql = " UNION ALL ".join(
        f"""
            SELECT
                locations.apm_code, locations.location_id, locations.apm_name,
                fp.parcel_name, fp.customer_id, fp.customer_name, fp.parcel_type,
                fp.creation, fp.last_status, '{dimension}' AS activity_role
            FROM filtered_parcels fp
            INNER JOIN apm_locations locations
                ON locations.apm_code = LOWER(TRIM(fp.{APM_DIMENSIONS[dimension]['id_field']}))
        """
        for dimension in activities
    )

    query_ctes = f"""
        {cte},

        filtered_parcels AS (
            SELECT pa.*

            FROM parcel_attribution pa

            WHERE pa.is_eligible = 1
              AND {" AND ".join(conditions)}
        ),

        apm_locations AS (
            SELECT
                LOWER(TRIM(custom_box_code)) AS apm_code,
                MIN(name) AS location_id,
                MIN(location_name) AS apm_name

            FROM `tabLocation`

            WHERE custom_box_code IS NOT NULL
              AND TRIM(custom_box_code) != ''
              AND TRIM(custom_box_code) != '0'
              {location_scope}

            GROUP BY LOWER(TRIM(custom_box_code))
        ),

        apm_activity_rows AS (
            {activity_sql}
        ),

        apm_parcel_activity AS (
            SELECT
                apm_code,
                MIN(location_id) AS location_id,
                MIN(apm_name) AS apm_name,

                parcel_name,
                customer_id,
                parcel_type,
                MIN(customer_name) AS customer_name,
                MIN(creation) AS creation,
                MIN(last_status) AS last_status,

                MAX(activity_role = 'source') AS is_source,
                MAX(activity_role = 'destination') AS is_destination

            FROM apm_activity_rows

            GROUP BY
                apm_code,
                parcel_name,
                customer_id,
                parcel_type
        )
    """

    return query_ctes, values


def _get_all_apm_aggregates(filters, page, page_size):
    """
    Return combined APM rankings.

    total_parcels is distinct per APM. It is not the sum of
    source_parcels and destination_parcels.
    """
    query_ctes, values = _build_all_apm_ctes(filters)

    selected_apm = (filters or {}).get("apm")
    selected_condition = ""
    query_values = list(values)

    if selected_apm:
        selected_condition = "WHERE apm_code = %s"
        query_values.append(str(selected_apm).strip().lower())

    offset = (page - 1) * page_size

    query = f"""
        {query_ctes}

        SELECT
            apm_code,
            MIN(location_id) AS location_id,
            MIN(apm_name) AS apm_name,

            COUNT(DISTINCT CASE
                WHEN is_source = 1
                THEN parcel_name
            END) AS source_parcels,

            COUNT(DISTINCT CASE
                WHEN is_destination = 1
                THEN parcel_name
            END) AS destination_parcels,

            COUNT(DISTINCT parcel_name) AS total_parcels,

            COUNT(DISTINCT customer_id) AS unique_merchants,

            COUNT(DISTINCT CASE
                WHEN parcel_type = 'B2C'
                THEN parcel_name
            END) AS b2c_parcels,

            COUNT(DISTINCT CASE
                WHEN parcel_type = 'C2C'
                THEN parcel_name
            END) AS c2c_parcels

        FROM apm_parcel_activity

        {selected_condition}

        GROUP BY apm_code

        ORDER BY
            total_parcels DESC,
            apm_code ASC

        LIMIT %s OFFSET %s
    """

    query_values.extend([page_size, offset])

    return frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )


def _get_all_apm_count(filters):
    """
    Count distinct APMs for combined APM pagination.
    """
    query_ctes, values = _build_all_apm_ctes(filters)

    selected_apm = (filters or {}).get("apm")
    selected_condition = ""
    query_values = list(values)

    if selected_apm:
        selected_condition = "WHERE apm_code = %s"
        query_values.append(str(selected_apm).strip().lower())

    query = f"""
        {query_ctes}

        SELECT COUNT(*) AS total_apms

        FROM (
            SELECT apm_code

            FROM apm_parcel_activity

            GROUP BY apm_code
        ) combined_apms

        {selected_condition}
    """

    result = frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )

    return int(result[0].get("total_apms") or 0)


# -------------------------------------------------------------------------
# SOURCE AND DESTINATION MERCHANT CONCENTRATION
# -------------------------------------------------------------------------

def _get_merchant_apm_aggregates(
    dimension,
    common_conditions,
    common_values,
    selected_apm,
    page,
    page_size,
):
    """
    Return merchant concentration by source or destination APM.

    APM volume share:
        Merchant's share of the APM's eligible parcel volume.

    Merchant volume share:
        APM's share of the merchant's eligible parcel volume
        across all valid APMs in this dimension.

    The selected APM filters displayed rows only. It does not
    narrow either denominator.
    """
    if dimension not in APM_DIMENSIONS:
        frappe.throw("Invalid APM dimension.")

    config = APM_DIMENSIONS[dimension]
    id_field = config["id_field"]

    offset = (page - 1) * page_size

    selected_condition = ""
    query_values = list(common_values)

    if selected_apm:
        selected_condition = "WHERE mac.apm_code = %s"
        query_values.append(selected_apm)

    cte = build_parcel_attribution_cte()

    query = f"""
        {cte},

        merchant_apm_counts AS (
            SELECT
                pa.{id_field} AS apm_code,
                pa.customer_id,
                c.customer_name AS merchant_name,

                COUNT(DISTINCT pa.parcel_name) AS parcel_count,

                COUNT(DISTINCT CASE
                    WHEN pa.parcel_type = 'B2C'
                    THEN pa.parcel_name
                END) AS b2c_parcels,

                COUNT(DISTINCT CASE
                    WHEN pa.parcel_type = 'C2C'
                    THEN pa.parcel_name
                END) AS c2c_parcels

            FROM parcel_attribution pa

            INNER JOIN `tabCustomer` c
                ON c.name = pa.customer_id

            INNER JOIN `tabLocation` location
                ON location.custom_box_code = pa.{id_field}

            WHERE pa.is_eligible = 1
              AND pa.{id_field} IS NOT NULL
              AND TRIM(pa.{id_field}) != ''
              AND TRIM(pa.{id_field}) != '0'
              AND {" AND ".join(common_conditions)}

            GROUP BY
                pa.{id_field},
                pa.customer_id,
                c.customer_name
        ),

        apm_totals AS (
            SELECT
                apm_code,
                SUM(parcel_count) AS apm_total_parcels

            FROM merchant_apm_counts

            GROUP BY apm_code
        ),

        merchant_totals AS (
            SELECT
                customer_id,
                SUM(parcel_count) AS merchant_total_parcels

            FROM merchant_apm_counts

            GROUP BY customer_id
        )

        SELECT
            mac.apm_code,
            location.name AS location_id,
            location.location_name AS apm_name,

            mac.customer_id AS merchant,
            mac.merchant_name,

            mac.parcel_count AS total_parcels,
            mac.b2c_parcels,
            mac.c2c_parcels,

            at.apm_total_parcels,
            mt.merchant_total_parcels,

            ROUND(
                mac.parcel_count
                / NULLIF(at.apm_total_parcels, 0) * 100,
                2
            ) AS apm_volume_share_percentage,

            ROUND(
                mac.parcel_count
                / NULLIF(mt.merchant_total_parcels, 0) * 100,
                2
            ) AS merchant_volume_share_percentage

        FROM merchant_apm_counts mac

        INNER JOIN apm_totals at
            ON at.apm_code = mac.apm_code

        INNER JOIN merchant_totals mt
            ON mt.customer_id = mac.customer_id

        INNER JOIN `tabLocation` location
            ON location.custom_box_code = mac.apm_code

        {selected_condition}

        ORDER BY
            mac.parcel_count DESC,
            mac.apm_code ASC,
            mac.customer_id ASC

        LIMIT %s OFFSET %s
    """

    query_values.extend([page_size, offset])

    return frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )


def _get_merchant_apm_count(dimension, conditions, values):
    """
    Count distinct source/destination APM and merchant combinations.
    """
    config = APM_DIMENSIONS[dimension]
    id_field = config["id_field"]

    cte = build_parcel_attribution_cte()

    query = f"""
        {cte}

        SELECT
            COUNT(*) AS total_rows

        FROM (
            SELECT
                pa.{id_field},
                pa.customer_id

            FROM parcel_attribution pa

            INNER JOIN `tabLocation` location
                ON location.custom_box_code = pa.{id_field}

            WHERE pa.is_eligible = 1
              AND pa.{id_field} IS NOT NULL
              AND TRIM(pa.{id_field}) != ''
              AND TRIM(pa.{id_field}) != '0'
              AND {" AND ".join(conditions)}

            GROUP BY
                pa.{id_field},
                pa.customer_id

        ) merchant_apm_groups
    """

    result = frappe.db.sql(
        query,
        values,
        as_dict=True,
    )

    return int(result[0].get("total_rows") or 0)


# -------------------------------------------------------------------------
# ALL APMs: MERCHANT CONCENTRATION
# -------------------------------------------------------------------------

def _get_all_merchant_apm_aggregates(filters, page, page_size):
    """
    Return combined APM/merchant concentration.

    Each parcel is counted once per APM, including when that
    APM is both the source and destination.

    Share denominators use the complete combined dataset.
    The selected APM filters displayed rows only.
    """
    query_ctes, values = _build_all_apm_ctes(filters)

    selected_apm = (filters or {}).get("apm")
    selected_condition = ""
    query_values = list(values)

    if selected_apm:
        selected_condition = "WHERE mac.apm_code = %s"
        query_values.append(str(selected_apm).strip().lower())

    offset = (page - 1) * page_size

    query = f"""
        {query_ctes},

        merchant_apm_counts AS (
            SELECT
                apa.apm_code,
                MIN(apa.location_id) AS location_id,
                MIN(apa.apm_name) AS apm_name,

                apa.customer_id,
                MIN(c.customer_name) AS merchant_name,

                COUNT(DISTINCT apa.parcel_name) AS parcel_count,

                COUNT(DISTINCT CASE
                    WHEN apa.parcel_type = 'B2C'
                    THEN apa.parcel_name
                END) AS b2c_parcels,

                COUNT(DISTINCT CASE
                    WHEN apa.parcel_type = 'C2C'
                    THEN apa.parcel_name
                END) AS c2c_parcels

            FROM apm_parcel_activity apa

            INNER JOIN `tabCustomer` c
                ON c.name = apa.customer_id

            GROUP BY
                apa.apm_code,
                apa.customer_id
        ),

        apm_totals AS (
            SELECT
                apm_code,
                SUM(parcel_count) AS apm_total_parcels

            FROM merchant_apm_counts

            GROUP BY apm_code
        ),

        merchant_totals AS (
            SELECT
                customer_id,
                SUM(parcel_count) AS merchant_total_parcels

            FROM merchant_apm_counts

            GROUP BY customer_id
        )

        SELECT
            mac.apm_code,
            mac.location_id,
            mac.apm_name,

            mac.customer_id AS merchant,
            mac.merchant_name,

            mac.parcel_count AS total_parcels,
            mac.b2c_parcels,
            mac.c2c_parcels,

            at.apm_total_parcels,
            mt.merchant_total_parcels,

            ROUND(
                mac.parcel_count
                / NULLIF(at.apm_total_parcels, 0) * 100,
                2
            ) AS apm_volume_share_percentage,

            ROUND(
                mac.parcel_count
                / NULLIF(mt.merchant_total_parcels, 0) * 100,
                2
            ) AS merchant_volume_share_percentage

        FROM merchant_apm_counts mac

        INNER JOIN apm_totals at
            ON at.apm_code = mac.apm_code

        INNER JOIN merchant_totals mt
            ON mt.customer_id = mac.customer_id

        {selected_condition}

        ORDER BY
            mac.parcel_count DESC,
            mac.apm_code ASC,
            mac.customer_id ASC

        LIMIT %s OFFSET %s
    """

    query_values.extend([page_size, offset])

    return frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )


def _get_all_merchant_apm_count(filters):
    """
    Count distinct combined APM/merchant combinations.
    """
    query_ctes, values = _build_all_apm_ctes(filters)

    selected_apm = (filters or {}).get("apm")
    selected_condition = ""
    query_values = list(values)

    if selected_apm:
        selected_condition = "WHERE apm_code = %s"
        query_values.append(str(selected_apm).strip().lower())

    query = f"""
        {query_ctes}

        SELECT COUNT(*) AS total_rows

        FROM (
            SELECT
                apm_code,
                customer_id

            FROM apm_parcel_activity

            GROUP BY
                apm_code,
                customer_id
        ) merchant_apm_groups

        {selected_condition}
    """

    result = frappe.db.sql(
        query,
        query_values,
        as_dict=True,
    )

    return int(result[0].get("total_rows") or 0)


# -------------------------------------------------------------------------
# APM DATA QUALITY
# -------------------------------------------------------------------------

def _get_apm_data_quality(conditions, values):
    """
    Return source and destination APM identifier quality counts.

    Source missing identifiers are split into:
        - JUMIA merchant collection
        - Source APM not recorded
    """
    cte = build_parcel_attribution_cte()

    query = f"""
        {cte}

        SELECT
            'Source' AS dimension,

            COUNT(DISTINCT CASE
                WHEN
                    pa.source_apmid IS NULL
                    OR TRIM(pa.source_apmid) = ''
                    OR TRIM(pa.source_apmid) = '0'
                THEN pa.parcel_name
            END) AS missing_identifiers,

            COUNT(DISTINCT CASE
                WHEN
                    pa.source_apmid IS NOT NULL
                    AND TRIM(pa.source_apmid) != ''
                    AND TRIM(pa.source_apmid) != '0'
                    AND source_location.name IS NULL
                THEN pa.parcel_name
            END) AS unmatched_identifiers,

            COUNT(DISTINCT CASE
                WHEN
                    (
                        pa.source_apmid IS NULL
                        OR TRIM(pa.source_apmid) = ''
                        OR TRIM(pa.source_apmid) = '0'
                    )
                    AND pa.customer_id = 'JUMIA'
                    AND destination_location.name IS NOT NULL
                THEN pa.parcel_name
            END) AS jumia_merchant_collection

        FROM parcel_attribution pa

        LEFT JOIN `tabLocation` source_location
            ON source_location.custom_box_code = pa.source_apmid

        LEFT JOIN `tabLocation` destination_location
            ON destination_location.custom_box_code = pa.destination_apmid

        WHERE pa.is_eligible = 1
          AND {" AND ".join(conditions)}

        UNION ALL

        SELECT
            'Destination' AS dimension,

            COUNT(DISTINCT CASE
                WHEN
                    pa.destination_apmid IS NULL
                    OR TRIM(pa.destination_apmid) = ''
                    OR TRIM(pa.destination_apmid) = '0'
                THEN pa.parcel_name
            END) AS missing_identifiers,

            COUNT(DISTINCT CASE
                WHEN
                    pa.destination_apmid IS NOT NULL
                    AND TRIM(pa.destination_apmid) != ''
                    AND TRIM(pa.destination_apmid) != '0'
                    AND destination_location.name IS NULL
                THEN pa.parcel_name
            END) AS unmatched_identifiers,

            0 AS jumia_merchant_collection

        FROM parcel_attribution pa

        LEFT JOIN `tabLocation` destination_location
            ON destination_location.custom_box_code = pa.destination_apmid

        WHERE pa.is_eligible = 1
          AND {" AND ".join(conditions)}
    """

    result = frappe.db.sql(
        query,
        list(values) + list(values),
        as_dict=True,
    )

    quality = {
        "source": {
            "missing_identifiers": 0,
            "not_recorded_identifiers": 0,
            "jumia_merchant_collection": 0,
            "unmatched_identifiers": 0,
        },
        "destination": {
            "missing_identifiers": 0,
            "unmatched_identifiers": 0,
        },
    }

    for row in result:
        key = row["dimension"].lower()

        missing = int(row.get("missing_identifiers") or 0)
        jumia = int(row.get("jumia_merchant_collection") or 0)

        quality[key] = {
            "missing_identifiers": missing,
            "unmatched_identifiers": int(
                row.get("unmatched_identifiers") or 0
            ),
        }

        if key == "source":
            quality[key].update({
                "jumia_merchant_collection": jumia,
                "not_recorded_identifiers": max(missing - jumia, 0),
            })

    return quality


def _get_all_apm_data_quality(conditions, values):
    """
    Return combined APM identifier quality.

    Counts distinct parcels, not identifier occurrences.

    Missing:
        At least one identifier is missing, excluding the
        intentional JUMIA source collection exception when
        its destination APM is recognised.

    Unmatched:
        At least one populated source or destination identifier
        does not match a Location.custom_box_code.
    """
    cte = build_parcel_attribution_cte()

    source_missing = """
        (
            pa.source_apmid IS NULL
            OR TRIM(pa.source_apmid) = ''
            OR TRIM(pa.source_apmid) = '0'
        )
    """

    destination_missing = """
        (
            pa.destination_apmid IS NULL
            OR TRIM(pa.destination_apmid) = ''
            OR TRIM(pa.destination_apmid) = '0'
        )
    """

    jumia_source_collection = f"""
        (
            pa.customer_id = 'JUMIA'
            AND {source_missing}
            AND EXISTS (
                SELECT 1
                FROM `tabLocation` jl
                WHERE LOWER(TRIM(jl.custom_box_code)) =
                      LOWER(TRIM(pa.destination_apmid))
            )
        )
    """

    source_unmatched = """
        (
            pa.source_apmid IS NOT NULL
            AND TRIM(pa.source_apmid) != ''
            AND TRIM(pa.source_apmid) != '0'
            AND NOT EXISTS (
                SELECT 1
                FROM `tabLocation` sl
                WHERE LOWER(TRIM(sl.custom_box_code)) =
                      LOWER(TRIM(pa.source_apmid))
            )
        )
    """

    destination_unmatched = """
        (
            pa.destination_apmid IS NOT NULL
            AND TRIM(pa.destination_apmid) != ''
            AND TRIM(pa.destination_apmid) != '0'
            AND NOT EXISTS (
                SELECT 1
                FROM `tabLocation` dl
                WHERE LOWER(TRIM(dl.custom_box_code)) =
                      LOWER(TRIM(pa.destination_apmid))
            )
        )
    """

    query = f"""
        {cte}

        SELECT
            COUNT(DISTINCT CASE
                WHEN
                    (
                        {source_missing}
                        AND NOT {jumia_source_collection}
                    )
                    OR {destination_missing}
                THEN pa.parcel_name
            END) AS missing_identifiers,

            COUNT(DISTINCT CASE
                WHEN
                    {source_unmatched}
                    OR {destination_unmatched}
                THEN pa.parcel_name
            END) AS unmatched_identifiers

        FROM parcel_attribution pa

        WHERE pa.is_eligible = 1
          AND {" AND ".join(conditions)}
    """

    result = frappe.db.sql(
        query,
        values,
        as_dict=True,
    )

    row = result[0] if result else {}

    return {
        "missing_identifiers": int(
            row.get("missing_identifiers") or 0
        ),
        "unmatched_identifiers": int(
            row.get("unmatched_identifiers") or 0
        ),
    }


# -------------------------------------------------------------------------
# MAIN API DATA BUILDER
# -------------------------------------------------------------------------

def _check_apm_permissions():
    check_parcel_read_permission()
    for doctype in ("Customer", "Location"):
        if not frappe.has_permission(doctype, "read"):
            frappe.throw(
                f"You do not have permission to read {doctype} records.", frappe.PermissionError
            )


def _readable_names_sql(doctype):
    query = frappe.get_list(doctype, fields=["name"], order_by="", run=False)
    # The outer SQL binds parameters separately. Preserve any literal percent signs.
    if not query:
        frappe.throw("You do not have permission to view APM activity.", frappe.PermissionError)
    return query.replace("%", "%%")


def _build_activity_report(filters, dimension, group_by, report, period_start):
    _check_apm_permissions()
    filters = parse_filters(filters)
    if dimension not in ("all", *APM_DIMENSIONS):
        frappe.throw("Invalid APM dimension.")
    if report not in ("merchants", "parcels"):
        frappe.throw("Invalid APM report.")

    period_expression = get_report_period_expression(group_by, alias="apa")
    merchant = filters.pop("merchant", None)
    period_condition = ""

    if report == "parcels":
        if not filters.get("apm") or not merchant:
            frappe.throw("Select an APM and merchant to view parcels.")
        if group_by != "whole_range":
            if not period_start:
                frappe.throw("Select a reporting period to view parcels.")
            period_start = getdate(period_start)
            period_end = (
                add_months(period_start, 1) if group_by == "monthly"
                else add_days(period_start, 7 if group_by == "weekly" else 1)
            )
            filters["from_date"] = max(filters.get("from_date", period_start), period_start)
            last_day = add_days(period_end, -1)
            filters["to_date"] = min(filters.get("to_date", last_day), last_day)
            if filters["from_date"] > filters["to_date"]:
                frappe.throw("The reporting period must overlap the selected date range.")
            period_condition = "WHERE period_start = %s"
        filters["merchant"] = merchant

    ctes, values = _build_all_apm_ctes(filters, report_dimension=dimension)
    query = f"""
        {ctes},
        period_activity AS (
            SELECT apa.*, {period_expression} AS period_start
            FROM apm_parcel_activity apa
        )
    """

    if report == "parcels":
        if period_condition:
            values.append(period_start)

        return query + f"""
            SELECT period_start, apm_code, apm_name, customer_id AS merchant,
                   customer_name AS merchant_name, parcel_name, creation, parcel_type, last_status,
                   CASE WHEN is_source = 1 AND is_destination = 1 THEN 'Both'
                        WHEN is_source = 1 THEN 'Source' ELSE 'Destination' END AS apm_role
            FROM period_activity
            {period_condition}
            ORDER BY creation DESC, parcel_name ASC
        """, values

    merchant_condition = ""
    if merchant:
        merchant_condition = "WHERE merchant = %s"
        values.append(merchant)

    return query + f"""
        , merchant_counts AS (
            SELECT period_start, apm_code, MIN(apm_name) AS apm_name,
                   customer_id AS merchant, MIN(customer_name) AS merchant_name,
                   COUNT(*) AS total_parcels,
                   SUM(parcel_type = 'B2C') AS b2c_parcels,
                   SUM(parcel_type = 'C2C') AS c2c_parcels
            FROM period_activity
            GROUP BY period_start, apm_code, customer_id
        ), merchant_shares AS (
            SELECT merchant_counts.*,
                   ROUND(100 * total_parcels / SUM(total_parcels) OVER (
                       PARTITION BY period_start, apm_code
                   ), 2) AS apm_volume_share_percentage
            FROM merchant_counts
        )
        SELECT * FROM merchant_shares
        {merchant_condition}
        ORDER BY period_start DESC, total_parcels DESC, apm_code ASC, merchant ASC
    """, values


@frappe.whitelist()
def get_apm_activity(
    filters=None, dimension="all", group_by="whole_range", report="merchants",
    period_start=None, page=1, page_size=DEFAULT_PAGE_SIZE,
):
    try:
        page = max(1, int(page))
        page_size = min(MAX_PAGE_SIZE, max(1, int(page_size)))
    except (TypeError, ValueError):
        frappe.throw("Invalid pagination parameters.")

    query, values = _build_activity_report(filters, dimension, group_by, report, period_start)
    rows = frappe.db.sql(
        query + " LIMIT %s OFFSET %s",
        [*values, page_size + 1, (page - 1) * page_size],
        as_dict=True,
    )
    return {"rows": rows[:page_size], "page": page, "has_next": len(rows) > page_size}


@frappe.whitelist(methods=["POST"])
def export_apm_activity(
    filters=None, dimension="all", group_by="whole_range", report="merchants", period_start=None,
):
    query, values = _build_activity_report(filters, dimension, group_by, report, period_start)
    rows = frappe.db.sql(query + " LIMIT %s", [*values, MAX_EXPORT_ROWS + 1], as_dict=True)
    if len(rows) > MAX_EXPORT_ROWS:
        frappe.throw(f"The export exceeds {MAX_EXPORT_ROWS:,} rows. Narrow the filters and try again.")

    columns = [
        ("APM code", "apm_code"), ("APM name", "apm_name"),
        ("Merchant ID", "merchant"), ("Merchant name", "merchant_name"),
    ]
    if group_by != "whole_range":
        columns.insert(0, ("Period starting", "period_start"))
    if report == "parcels":
        columns.extend([
            ("Parcel ID", "parcel_name"), ("Created", "creation"), ("Type", "parcel_type"),
            ("Status", "last_status"), ("APM role", "apm_role"),
        ])
    else:
        columns.extend([
            ("Parcels", "total_parcels"), ("B2C", "b2c_parcels"), ("C2C", "c2c_parcels"),
            ("Share of APM (%)", "apm_volume_share_percentage"),
        ])

    def excel_value(value):
        # openpyxl treats values beginning with '=' as formulas.
        return "'" + value if isinstance(value, str) and value.startswith("=") else value

    data = [[label for label, _field in columns]]
    data.extend([excel_value(row.get(field)) for _label, field in columns] for row in rows)
    workbook = make_xlsx(data, "Data Export")
    provide_binary_file("APM " + report, "xlsx", workbook.getvalue())


def get_apm_data(
    filters=None,
    page=1,
    page_size=DEFAULT_PAGE_SIZE,
    usage_category=None,
    include_merchant_concentration=True,
):
    """
    Generate APM and merchant concentration analytics.

    Supported filters:
        from_date
        to_date
        classification
        apm
        status

    Returns:
        summary
        network
        network_apms
        all_apms
        source_apms
        destination_apms
        all_merchant_concentration
        source_merchant_concentration
        destination_merchant_concentration
        data_quality
        pagination

    All APM rankings and merchant concentration are based on
    eligible physical parcels. Combined totals are deduplicated
    per parcel and APM.
    """
    _check_apm_permissions()

    parsed_filters = parse_filters(filters)

    try:
        page = max(int(page), 1)
        page_size = int(page_size)
    except (TypeError, ValueError):
        frappe.throw("Invalid pagination parameters.")

    if page_size < 1:
        page_size = DEFAULT_PAGE_SIZE

    page_size = min(page_size, MAX_PAGE_SIZE)

    if usage_category == "":
        usage_category = None

    if (
        usage_category is not None
        and usage_category not in NETWORK_USAGE_CATEGORIES
    ):
        frappe.throw("Invalid APM usage category.")

    # Global APM filter:
    # Used by summary and data-quality results.
    # Retains existing source OR destination filter behaviour.
    conditions, values = _build_conditions(
        parsed_filters,
        include_apm=True,
    )

    # Common filters:
    # Used for merchant denominators across all APMs.
    common_conditions, common_values = _build_conditions(
        parsed_filters,
        include_apm=False,
    )

    # Dimension-specific filters:
    source_conditions, source_values = _build_dimension_conditions(
        parsed_filters,
        "source",
    )

    destination_conditions, destination_values = _build_dimension_conditions(
        parsed_filters,
        "destination",
    )

    selected_apm = parsed_filters.get("apm")

    # 1. Installed APM network summary.
    # Deliberately ignores selected APM filter.
    network_summary = _get_network_apm_summary(parsed_filters, include_merchant=True)

    # Load detailed inventory only when a category is requested.
    network_apms = []
    network_apm_count = 0
    network_apm_total_pages = 0

    if usage_category is not None:
        network_apms = _get_network_apms(
            parsed_filters,
            page,
            page_size,
            usage_category,
        )

        category_totals = {
            "all": network_summary["total_installed_apms"],
            "source": network_summary["source_apms_used"],
            "destination": network_summary["destination_apms_used"],
            "either": network_summary["apms_used_either_role"],
            "never_used": network_summary["apms_never_used"],
            "source_only": network_summary["source_only"],
            "destination_only": network_summary["destination_only"],
            "both": network_summary["both_source_and_destination"],
        }

        network_apm_count = category_totals[usage_category]

        network_apm_total_pages = (
            (network_apm_count + page_size - 1) // page_size
            if network_apm_count
            else 0
        )

    # 2. Overall APM summary.
    summary = _get_apm_summary(
        conditions,
        values,
    )

    # 3. All APM rankings.
    all_apms = _get_all_apm_aggregates(
        parsed_filters,
        page,
        page_size,
    )

    all_apm_count = _get_all_apm_count(
        parsed_filters,
    )

    # 4. Source APM rankings.
    source_apms = _get_apm_aggregates(
        "source",
        source_conditions,
        source_values,
        page,
        page_size,
    )

    source_apm_count = _get_apm_count(
        "source",
        source_conditions,
        source_values,
    )

    # 5. Destination APM rankings.
    destination_apms = _get_apm_aggregates(
        "destination",
        destination_conditions,
        destination_values,
        page,
        page_size,
    )

    destination_apm_count = _get_apm_count(
        "destination",
        destination_conditions,
        destination_values,
    )

    all_merchant_concentration = []
    source_merchant_concentration = []
    destination_merchant_concentration = []
    all_merchant_count = source_merchant_count = destination_merchant_count = 0
    if sbool(include_merchant_concentration):
        # 6. All APM merchant concentration.
        # Denominators use the complete combined dataset.
        all_merchant_concentration = _get_all_merchant_apm_aggregates(
            parsed_filters,
            page,
            page_size,
        )

        all_merchant_count = _get_all_merchant_apm_count(
            parsed_filters,
        )

        # 7. Source merchant concentration and distribution.
        source_merchant_concentration = _get_merchant_apm_aggregates(
            "source",
            common_conditions,
            common_values,
            selected_apm,
            page,
            page_size,
        )

        source_merchant_count = _get_merchant_apm_count(
            "source",
            source_conditions,
            source_values,
        )

        # 8. Destination merchant concentration and distribution.
        destination_merchant_concentration = _get_merchant_apm_aggregates(
            "destination",
            common_conditions,
            common_values,
            selected_apm,
            page,
            page_size,
        )

        destination_merchant_count = _get_merchant_apm_count(
            "destination",
            destination_conditions,
            destination_values,
        )

    # 9. APM identifier data quality.
    data_quality = _get_apm_data_quality(
        conditions,
        values,
    )

    data_quality["all"] = _get_all_apm_data_quality(
        conditions,
        values,
    )

    def total_pages(count):
        return (
            (count + page_size - 1) // page_size
            if count
            else 0
        )

    all_apm_total_pages = total_pages(all_apm_count)
    all_merchant_total_pages = total_pages(all_merchant_count)
    source_apm_total_pages = total_pages(source_apm_count)
    destination_apm_total_pages = total_pages(destination_apm_count)
    source_merchant_total_pages = total_pages(source_merchant_count)
    destination_merchant_total_pages = total_pages(destination_merchant_count)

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

        "network": network_summary,
        "network_apms": network_apms,
        "network_usage_category": usage_category,

        "all_apms": all_apms,
        "source_apms": source_apms,
        "destination_apms": destination_apms,

        "all_merchant_concentration": all_merchant_concentration,

        "source_merchant_concentration": source_merchant_concentration,
        "destination_merchant_concentration": destination_merchant_concentration,

        # Distribution and concentration share the same relationship rows.
        "source_merchant_distribution": source_merchant_concentration,
        "destination_merchant_distribution": destination_merchant_concentration,

        "data_quality": data_quality,

        "pagination": {
            "page": page,
            "page_size": page_size,

            "all_apms": {
                "total": all_apm_count,
                "total_pages": all_apm_total_pages,
                "has_next_page": page < all_apm_total_pages,
                "has_previous_page": page > 1,
            },

            "all_merchant_combinations": {
                "total": all_merchant_count,
                "total_pages": all_merchant_total_pages,
                "has_next_page": page < all_merchant_total_pages,
                "has_previous_page": page > 1,
            },

            "source_apms": {
                "total": source_apm_count,
                "total_pages": source_apm_total_pages,
                "has_next_page": page < source_apm_total_pages,
                "has_previous_page": page > 1,
            },

            "destination_apms": {
                "total": destination_apm_count,
                "total_pages": destination_apm_total_pages,
                "has_next_page": page < destination_apm_total_pages,
                "has_previous_page": page > 1,
            },

            "source_merchant_combinations": {
                "total": source_merchant_count,
                "total_pages": source_merchant_total_pages,
                "has_next_page": page < source_merchant_total_pages,
                "has_previous_page": page > 1,
            },

            "destination_merchant_combinations": {
                "total": destination_merchant_count,
                "total_pages": destination_merchant_total_pages,
                "has_next_page": page < destination_merchant_total_pages,
                "has_previous_page": page > 1,
            },

            "network_apms": {
                "total": network_apm_count,
                "total_pages": network_apm_total_pages,
                "has_next_page": page < network_apm_total_pages,
                "has_previous_page": page > 1,
            },
        },
    }


@frappe.whitelist()
def get_apms(
    filters=None,
    page=1,
    page_size=DEFAULT_PAGE_SIZE,
    usage_category=None,
    include_merchant_concentration=True,
):
    """
    Whitelisted endpoint for APM analytics.

    /api/method/company_customizations.api.business_analytics.apms.get_apms
    """
    return get_apm_data(
        filters=filters,
        page=page,
        page_size=page_size,
        usage_category=usage_category,
        include_merchant_concentration=include_merchant_concentration,
    )
