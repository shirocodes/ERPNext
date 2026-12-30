# pyright: reportMissingImports=false
import frappe
from frappe.utils import now_datetime


PIPELINE_STATUS_FIELDS = {
    "ict_assessment": "ICT Team Assessment",
    "sandbox": "Sandbox Testing",
    # "marketing_ops_training": "Marketing Team Assessment",
    "sign_off": "Post-Sandbox Testing",
    "live": "Production Ready",
}

REQUIRED_LEAD_FIELDS = [
    "status",
    "custom_category",
    "custom_integration_required",
    "custom_does_the_merchant_have_an_online_presence",
    "custom_ecommerce_platform_confirmed",
    "custom_checkout_available",
    "custom_integration_status",
    "custom_ict_approval_status",
    "custom_type_of_integration",
    "custom_daily_deliveries_nairobi_area",
    "custom_expected_monthly_deliveries",

    # Sign-Off requirements
    "custom_contracts__agreements",
    "custom_ready_agreements_and_contracts_",
    "custom_production_goready",
    "custom_contract__agreements",
    "custom_training_done",
]


def _as_number(value):
    """Convert a value to a number, treating empty values as zero."""
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0

def _has_contract_attachment(lead):
    """
    A Lead qualifies for Sign-Off if at least one
    Contracts & Agreements attachment is populated.
    """

    attachment_fields = [
        "custom_contracts__agreements",
        "custom_contract__agreements",
    ]

    return any(
        bool(str(lead.get(field) or "").strip())
        for field in attachment_fields
    )

def _get_sign_off_qualification(lead):
    """
    Return all reasons why a Lead qualifies for Sign-Off.
    """

    qualifications = []

    # ICT qualification
    if (
        lead.get("custom_integration_status")
        == "Post-Sandbox Testing"
    ):
        qualifications.append("Post-Sandbox Testing")

    # Documentation qualification
    if _has_contract_attachment(lead):
        qualifications.append("Contracts & Agreements Attached")

    # Operations qualification
    if (
        (lead.get("custom_training_done") or "")
        .strip().upper() == "YES"
    ):
        qualifications.append("Operations Training Completed")

    return qualifications

def _is_sales_assessment_qualified(lead):
    """
    Sales Assessment qualification:

    Integration Required = NO OR blank
    AND
    (
        (E-commerce Platform = YES AND Checkout Available = YES)
        OR
        (Online Presence = YES)
    )
    """

    integration_required = (
        lead.get("custom_integration_required") or ""
    ).strip().upper()

    online_presence = (
        lead.get("custom_does_the_merchant_have_an_online_presence") or ""
    ).strip().upper()

    ecommerce_platform = (
        lead.get("custom_ecommerce_platform_confirmed") or ""
    ).strip().upper()

    checkout_available = (
        lead.get("custom_checkout_available") or ""
    ).strip().upper()

    ecommerce_qualified = (
        ecommerce_platform == "YES"
        and checkout_available == "YES"
    )

    online_presence_qualified = (
        online_presence == "YES"
    )

    return (
        integration_required in ("", "NO")
        and (
            ecommerce_qualified
            or online_presence_qualified
        )
    )


def _is_sent_back_to_sales(lead):
    """
    Exception:
    Returned to Sales Requirements Gathering
    because ICT rejected or requested clarification.
    """
    return (
        lead.get("custom_integration_status") == "Sales Requirements Gathering"
        and lead.get("custom_ict_approval_status")
        in ("Rejected", "Requires Clarification")
    )


@frappe.whitelist()
def get_dashboard_data():
    """Return permission-aware CRM dashboard aggregates."""

    if not frappe.has_permission("Lead", "read"):
        frappe.throw(
            "You do not have permission to view Lead records.",
            frappe.PermissionError,
        )

    # Verify that all required custom fields exist.
    meta = frappe.get_meta("Lead")

    missing_fields = [
        fieldname
        for fieldname in REQUIRED_LEAD_FIELDS
        if not meta.has_field(fieldname)
    ]

    if missing_fields:
        frappe.throw(
            "The CRM dashboard cannot run because these Lead fields are missing: "
            + ", ".join(missing_fields)
        )

    fields = ["name"] + REQUIRED_LEAD_FIELDS

    # Retrieve Leads while respecting the current user's permissions.
    leads = frappe.get_list(
        "Lead",
        fields=fields,
        filters={"docstatus": ["<", 2]},
        limit_page_length=100000,
        order_by="name asc",
    )

    # Pipeline totals.
    pipeline = {
        "total_leads": len(leads),
        "b2c_converted_leads": sum(
            1 for lead in leads
            if (
                lead.get("custom_category") == "B2C"
                and lead.get("status") == "Converted"
            )
        ),
        "sales_assessment": 0,
        "ict_assessment": 0,
        "sandbox": 0,
        "marketing_ops_training": 0,
        "sign_off": 0,
        "live": 0,
    }

    sent_back_to_sales = 0

    # Integration type breakdown.
    integration_type_counts = {}
    integration_type_blank_count = 0

    # Delivery metrics.
    daily_deliveries_total = 0
    daily_deliveries_populated_count = 0

    expected_monthly_deliveries_total = 0
    expected_monthly_deliveries_populated_count = 0

    # Daily delivery totals by pipeline stage.
    pipeline_delivery_metrics = {
       "total_leads": {
           "total": 0,
           "populated_lead_count": 0,
       },
       "sales_assessment": {
           "total": 0,
           "populated_lead_count": 0,
       },
       "ict_assessment": {
           "total": 0,
           "populated_lead_count": 0,
       },
       "sandbox": {
          "total": 0,
          "populated_lead_count": 0,
       },
       "marketing_ops_training": {
          "total": 0,
          "populated_lead_count": 0,
       },
       "sign_off": {
          "total": 0,
          "populated_lead_count": 0,
       },
       "live": {
          "total": 0,
          "populated_lead_count": 0,
       }
    }
    # Process the retrieved Lead records.
    for lead in leads:

        # Get daily delivery value
        daily_value = _as_number(
            lead.get("custom_daily_deliveries_nairobi_area")
        )

       # Stage 1: All Leads.
        stage = pipeline_delivery_metrics["total_leads"]

        if daily_value > 0:
            stage["total"] += daily_value
            stage["populated_lead_count"] += 1
        # Sales qualification.
        if _is_sales_assessment_qualified(lead):
            pipeline["sales_assessment"] += 1
            stage = pipeline_delivery_metrics["sales_assessment"]

            if daily_value > 0:
                stage["total"] += daily_value
                stage["populated_lead_count"] += 1
        # ICT, Sandbox, Marketing/Ops and Sign-off stages.
        # for key, status in PIPELINE_STATUS_FIELDS.items():
        #     if lead.get("custom_integration_status") == status:
        #         pipeline[key] += 1

        #         stage = pipeline_delivery_metrics[key]

        #         if daily_value > 0:
        #             stage["total"] += daily_value
        #             stage["populated_lead_count"] += 1
        # Exception: Sent Back to Sales.
        # ICT, Sandbox, Marketing/Ops and Sign-Off stages.
        for key, status in PIPELINE_STATUS_FIELDS.items():

            if key == "sign_off":

                qualifications = _get_sign_off_qualification(lead)

                qualifies = bool(qualifications)

            else:

                qualifies = (
                    lead.get("custom_integration_status") == status
                )

            if qualifies:

                pipeline[key] += 1

                stage = pipeline_delivery_metrics[key]

                if daily_value > 0:
                    stage["total"] += daily_value
                    stage["populated_lead_count"] += 1
        
        if _is_sent_back_to_sales(lead):
            sent_back_to_sales += 1

        # Integration type breakdown.
        integration_type = lead.get("custom_type_of_integration")

        if integration_type:
            integration_type_counts[integration_type] = (
                integration_type_counts.get(integration_type, 0) + 1
            )
        else:
            integration_type_blank_count += 1

        # Daily deliveries.
        daily_value = lead.get("custom_daily_deliveries_nairobi_area")

        if _as_number(daily_value) > 0:
            daily_deliveries_total += _as_number(daily_value)
            daily_deliveries_populated_count += 1

        # Expected monthly deliveries.
        monthly_value = lead.get("custom_expected_monthly_deliveries")

        if _as_number(monthly_value) > 0:
            expected_monthly_deliveries_total += _as_number(monthly_value)
            expected_monthly_deliveries_populated_count += 1

    # Return dashboard data.
    return {
        "generated_at": now_datetime().isoformat(),

        "pipeline": pipeline,
        "pipeline_delivery_metrics": pipeline_delivery_metrics,

        "exceptions": {
            "sent_back_to_sales": sent_back_to_sales,
        },

        "integration_types": {
            "counts": integration_type_counts,
            "blank_count": integration_type_blank_count,
        },

        "delivery_metrics": {
            "daily_deliveries_nairobi_area": {
                "total": daily_deliveries_total,
                "populated_lead_count": daily_deliveries_populated_count,
            },
            "expected_monthly_deliveries": {
                "total": expected_monthly_deliveries_total,
                "populated_lead_count": expected_monthly_deliveries_populated_count,
            },
        },

        "record_scope": {
            "doctype": "Lead",
            "filter": "docstatus < 2",
            "permission_aware": True,
        },
    }

@frappe.whitelist()
def get_pipeline_leads(stage, start=0, page_length=20):
    """
    Return a permission-aware, paginated list of Leads
    belonging to a selected integration pipeline stage.

    Read-only endpoint.
    """

    # Verify Lead read permission.
    if not frappe.has_permission("Lead", "read"):
        frappe.throw(
            "You do not have permission to view Lead records.",
            frappe.PermissionError,
        )

    # Supported pipeline stages.
    valid_stages = {
        "sales_assessment",
        "ict_assessment",
        "sandbox",
        # "marketing_ops_training",
        "sign_off",
        "live"
    }

    if stage not in valid_stages:
        frappe.throw("Invalid integration pipeline stage.")

    # Validate pagination parameters.
    try:
        start = max(int(start), 0)
        page_length = int(page_length)
    except (TypeError, ValueError):
        frappe.throw("Invalid pagination parameters.")

    # Limit page size to protect server performance.
    page_length = min(max(page_length, 1), 100)

    # Base filters.
    filters = {
        "docstatus": ["<", 2],
    }

    # Fields required by the drill-down panel.
    requested_fields = [
        "name",
        "lead_name",
        "company_name",
        "status",
        "custom_integration_required",
        "custom_does_the_merchant_have_an_online_presence",
        "custom_ecommerce_platform_confirmed",
        "custom_checkout_available",
        "custom_integration_status",
        "custom_type_of_integration",
        "custom_ict_approval_status",
        "custom_daily_deliveries_nairobi_area",
        "custom_expected_monthly_deliveries",

        # Sign-Off requirements
        "custom_contracts__agreements",
        "custom_ready_agreements_and_contracts_",
        "custom_production_goready",
        "custom_contract__agreements",
        "custom_training_done",
    ]

    # Include only fields available on the Lead DocType.
    meta = frappe.get_meta("Lead")

    fields = [
        fieldname
        for fieldname in requested_fields
        if fieldname == "name" or meta.has_field(fieldname)
    ]

    # Sales Assessment:
    # Integration Required = NO OR blank
    # AND (Online Presence = YES OR E-commerce Platform = YES)
    if stage == "sales_assessment":

        # Retrieve candidates with either Online Presence or
        # E-commerce Platform confirmed as YES.
        candidate_leads = frappe.get_list(
            "Lead",
            fields=fields,
            filters=filters,
            or_filters=[
                {
                    "custom_does_the_merchant_have_an_online_presence": "YES"
                },
                {
                    "custom_ecommerce_platform_confirmed": "YES"
                },
            ],
            order_by="modified desc",
            limit_page_length=100000,
        )

        # Filter candidates to those that meet the full Sales Assessment criteria.
        qualifying_leads = [
            lead
            for lead in candidate_leads
            if _is_sales_assessment_qualified(lead)
        ]

        # Apply pagination only after qualification.
        has_more = len(qualifying_leads) > start + page_length

        leads = qualifying_leads[start:start + page_length]

    elif stage == "sign_off":

        or_filters = [
            {
                "custom_integration_status":
                    PIPELINE_STATUS_FIELDS["sign_off"]
            },
            {
                "custom_contracts__agreements":
                    ["is", "set"]
            },
            {
                "custom_contract__agreements":
                    ["is", "set"]
            },
            {
                "custom_training_done": "YES"
            },
        ]

        candidate_leads = frappe.get_list(
            "Lead",
            fields=fields,
            filters=filters,
            or_filters=or_filters,
            order_by="modified desc",
            limit_page_length=100000,
        )

        # Apply central Sign-Off qualification.
        qualifying_leads = []

        for lead in candidate_leads:

            qualifications = _get_sign_off_qualification(lead)

            if qualifications:

                lead["sign_off_qualification"] = (
                    " + ".join(qualifications)
                )

                qualifying_leads.append(lead)

        # Pagination
        has_more = (
            len(qualifying_leads) > start + page_length
        )

        leads = qualifying_leads[
            start:start + page_length
        ]
    else:
        # Other pipeline stages retain their existing database-level filtering and pagination.
        filters["custom_integration_status"] = (
            PIPELINE_STATUS_FIELDS[stage]
        )

        leads = frappe.get_list(
            "Lead",
            fields=fields,
            filters=filters,
            order_by="modified desc",
            limit_start=start,
            limit_page_length=page_length + 1,
        )

        # Fetch one extra record to determine whether another
        # page exists.
        has_more = len(leads) > page_length

        # Remove the extra record used for pagination detection.
        leads = leads[:page_length]

    return {
        "stage": stage,
        "records": leads,
        "pagination": {
            "start": start,
            "page_length": page_length,
            "returned_count": len(leads),
            "has_more": has_more,
            "next_start": (
                start + page_length if has_more else None
            ),
            "previous_start": (
                max(start - page_length, 0) if start > 0 else None
            ),
        },
        "record_scope": {
            "doctype": "Lead",
            "filter": "docstatus < 2",
            "permission_aware": True,
        },
    }


@frappe.whitelist()
def get_exception_leads(start=0, page_length=20):
    """
    Return permission-aware, paginated Leads
    classified as Sent Back to Sales.

    Conditions:
    1. Integration Status = Sales Requirements Gathering
    2. ICT Approval Status = Rejected OR Requires Clarification

    Read-only endpoint.
    """

    # Verify Lead read permission.
    if not frappe.has_permission("Lead", "read"):
        frappe.throw(
            "You do not have permission to view Lead records.",
            frappe.PermissionError,
        )

    # Validate pagination parameters.
    try:
        start = max(int(start), 0)
        page_length = int(page_length)
    except (TypeError, ValueError):
        frappe.throw("Invalid pagination parameters.")

    # Protect server performance.
    page_length = min(max(page_length, 1), 100)

    # Retrieve Leads matching the exception conditions.
    filters = {
        "docstatus": ["<", 2],
        "custom_integration_status": "Sales Requirements Gathering",
        "custom_ict_approval_status": [
            "in",
            ["Rejected", "Requires Clarification"]
        ],
    }

    requested_fields = [
        "name",
        "lead_name",
        "company_name",
        "status",
        "custom_integration_required",
        "custom_integration_status",
        "custom_ict_approval_status",
        "custom_type_of_integration",
        "custom_daily_deliveries_nairobi_area",
        "custom_expected_monthly_deliveries",
        "modified",
    ]

    # Include only fields available in the Lead DocType.
    meta = frappe.get_meta("Lead")

    fields = [
        fieldname
        for fieldname in requested_fields
        if fieldname == "name" or meta.has_field(fieldname)
    ]

    # Fetch one extra record to determine whether another
    # page exists.
    leads = frappe.get_list(
        "Lead",
        fields=fields,
        filters=filters,
        order_by="modified desc",
        limit_start=start,
        limit_page_length=page_length + 1,
    )

    has_more = len(leads) > page_length

    # Remove the extra record.
    leads = leads[:page_length]

    return {
        "exception": "sent_back_to_sales",
        "records": leads,
        "pagination": {
            "start": start,
            "page_length": page_length,
            "returned_count": len(leads),
            "has_more": has_more,
            "next_start": (
                start + page_length if has_more else None
            ),
            "previous_start": (
                max(start - page_length, 0) if start > 0 else None
            ),
        },
        "record_scope": {
            "doctype": "Lead",
            "filter": "docstatus < 2",
            "permission_aware": True,
        },
    }
