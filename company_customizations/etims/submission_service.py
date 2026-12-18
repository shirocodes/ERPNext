
"""CHUI eTIMS submission creation — mock phase."""

import hashlib

import frappe

from kenya_compliance_via_slade.kenya_compliance_via_slade.queue.identity import (
    build_request_id,
)
from kenya_compliance_via_slade.kenya_compliance_via_slade.queue.job_store import (
    enqueue_job,
)
from .validator import validate_submission
from .payload_builder import build_payload

DOCTYPE = "CHUI eTIMS Submission"
ROUTE = "ChuiOscuSalesSubmit"


def create_mock_submission(parcel_id, transaction_id, company):
    """Create or reuse a mock submission for one test sale."""

    if not frappe.conf.get("chui_etims_mock_enabled"):
        frappe.throw("CHUI eTIMS mock mode is disabled")

    if not all([parcel_id, transaction_id, company]):
        frappe.throw("Parcel, transaction and company are required")

    # Mock assumption: transaction_id identifies one taxable sale.
    raw_key = f"CHUI|{company}|{parcel_id}|{transaction_id}"
    key = hashlib.sha256(raw_key.encode()).hexdigest()

    existing = frappe.db.get_value(
        DOCTYPE, {"idempotency_key": key}, "name"
    )

    if existing:
        return existing

    frappe.db.savepoint("chui_submission_insert")

    try:
        submission = frappe.get_doc({
            "doctype": DOCTYPE,
            "parcel_id": parcel_id,
            "transaction_id": transaction_id,
            "idempotency_key": key,
            "payment_status": "MOCK_PAID",
            "submission_status": "Pending",
        })
        submission.insert(ignore_permissions=True)

    except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
        frappe.db.rollback(save_point="chui_submission_insert")
        existing = frappe.db.get_value(
            DOCTYPE, {"idempotency_key": key}, "name"
        )
        if existing:
            return existing
        raise

    payload = {
        "document_name": submission.name,
        "company": company,
        "parcel_id": parcel_id,
        "transaction_id": transaction_id,
        "test_mode": (mode == "mock") or test_mode,
    }

    request_id = build_request_id(
        route_key=ROUTE,
        request_method="POST",
        company=company,
        settings_name=None,
        reference_doctype=DOCTYPE,
        reference_docname=submission.name,
        request_data=payload,
        page=1,
    )

    queue_name = enqueue_job({
        "route_key": ROUTE,
        "request_method": "POST",
        "status": "Pending",
        "company": company,
        "reference_doctype": DOCTYPE,
        "reference_docname": submission.name,
        "request_data": frappe.as_json(payload),
        "request_id": request_id,
        "dedupe_key": request_id,
    })

    frappe.db.set_value(
        DOCTYPE,
        submission.name,
        {
            "queue_job": queue_name,
            "submission_status": "Queued",
        },
    )

    return submission.name

def create_invoice_submission(transaction_name, test_mode=True, *, mode="mock"):
    """Create and enqueue a submission from an invoiced transaction."""

    """Create or reuse the submission for one invoiced CHUI sale."""
    if mode not in {"mock", "sandbox"}:
        frappe.throw("Unsupported CHUI submission mode")

    if mode == "mock":
        if test_mode is not True:
            frappe.throw("Use mode='sandbox' for sandbox submissions")
        if not frappe.conf.get("chui_etims_mock_enabled"):
            frappe.throw("CHUI eTIMS mock mode is disabled")
    else:
        settings = frappe.get_single("CHUI Sales Integration Settings")
        if settings.oscu_environment != "Sandbox":
            frappe.throw("CHUI OSCU environment must be Sandbox")

    transaction = frappe.get_doc(
        "CHUI Sales Transaction",
        transaction_name,
        for_update=True,
    )

    if not transaction.sales_invoice:
        frappe.throw("Transaction has no linked Sales Invoice")

    invoice = frappe.get_doc(
        "Sales Invoice",
        transaction.sales_invoice,
    )

    raw_key = (
        f"CHUI|{invoice.company}|"
        f"{transaction.parcel_id}|"
        f"{transaction.transaction_id}"
    )

    key = hashlib.sha256(raw_key.encode()).hexdigest()

    existing = frappe.db.get_value(
        DOCTYPE,
        {"idempotency_key": key},
        "name",
    )

    if existing:
        submission = frappe.get_doc(DOCTYPE, existing)

        if (submission.get("submission_mode") or "mock").strip().lower() != mode:
            frappe.throw("This sale already has a submission in a different mode")

        if (
            submission.sales_invoice != invoice.name
            or submission.sales_transaction != transaction.name
        ):
            frappe.throw("Existing submission reference conflict")

        return {
            "status": "Already Exists",
            "submission": submission.name,
            "queue_job": submission.queue_job,
            "submission_status": submission.submission_status,
        }

    validate_submission(transaction, invoice)

    reference = None
    invoice_number = None

    if mode == "sandbox":
        from .oscu_sandbox import validate_sandbox_sale

        validate_sandbox_sale(transaction, invoice)

        reference = invoice.name
        if len(reference) > 50:
            frappe.throw("Sales Invoice name exceeds the OSCU reference length")

        # Use the numeric suffix of the existing ERPNext invoice series.
        # Reserve this number range for CHUI on the sandbox device.
        suffix = reference.rsplit("-", 1)[-1]
        if not suffix.isascii() or not suffix.isdecimal() or int(suffix) <= 0:
            frappe.throw("Sales Invoice requires a positive numeric series suffix")

        invoice_number = str(int(suffix))

        if frappe.db.exists(DOCTYPE, {
            "submission_mode": "sandbox",
            "oscu_invoice_number": invoice_number,
        }):
            frappe.throw("OSCU invoice number already used by a sandbox submission")

    frappe.db.savepoint("chui_invoice_handover")

    try:
        payload = build_payload(
            transaction,
            invoice,
            test_mode=(mode == "mock"),
        )

        invoice_reference = invoice.name

        payload.update({
            "submission_mode": mode,
            "oscu_invoice_reference": invoice_reference,
			"oscu_invoice_number": invoice_number
        })

        submission = frappe.get_doc({
            "doctype": DOCTYPE,
            "parcel_id": transaction.parcel_id,
            "transaction_id": transaction.transaction_id,
            "idempotency_key": key,
            "payment_status": "PAID",
            "submission_status": "Pending",
            "submission_mode": mode,
            "oscu_invoice_reference": invoice_reference,
			"oscu_invoice_number": invoice_number,
            "sales_transaction": transaction.name,
            "sales_invoice": invoice.name,
            "request_payload": frappe.as_json(payload),
        })

        submission.insert()

        payload["document_name"] = submission.name

        request_id = build_request_id(
            route_key=ROUTE,
            request_method="POST",
            company=invoice.company,
            settings_name=None,
            reference_doctype=DOCTYPE,
            reference_docname=submission.name,
            request_data=payload,
            page=1,
        )

        queue_name = enqueue_job({
            "route_key": ROUTE,
            "request_method": "POST",
            "status": "Pending",
            "company": invoice.company,
            "reference_doctype": DOCTYPE,
            "reference_docname": submission.name,
            "request_data": frappe.as_json(payload),
            "request_id": request_id,
            "dedupe_key": request_id,
        })

        if not queue_name:
            raise ValueError("Queue insertion failed")

        submission.queue_job = queue_name
        submission.submission_status = "Queued"
        submission.save()

        transaction.etims_submission = submission.name
        transaction.save()

        return {
            "status": "Queued",
            "submission": submission.name,
            "queue_job": queue_name,
        }

    except Exception:
        frappe.db.rollback(
            save_point="chui_invoice_handover"
        )
        raise
