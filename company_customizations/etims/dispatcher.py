"""CHUI OSCU job dispatcher for mock and sandbox modes."""

import frappe


CHUI_ROUTE = "ChuiOscuSalesSubmit"
SUBMISSION_DOCTYPE = "CHUI eTIMS Submission"
SETTINGS_DOCTYPE = "CHUI Sales Integration Settings"


def process_job(job_name: str) -> dict:
    """Dispatch one CHUI queue job to the selected provider."""

    job = frappe.get_doc(
        "eTims Job Queue",
        job_name,
    )

    if job.route_key != CHUI_ROUTE:
        frappe.throw("Unsupported CHUI eTIMS route")

    if job.reference_doctype != SUBMISSION_DOCTYPE:
        frappe.throw("Invalid CHUI submission reference")

    payload = frappe.parse_json(job.request_data) or {}

    if not isinstance(payload, dict):
        frappe.throw("Invalid CHUI queue payload")

    submission = frappe.get_doc(
        SUBMISSION_DOCTYPE,
        job.reference_docname,
    )

    _validate_references(job, submission, payload)

    mode = (
        payload.get("submission_mode")
        or submission.get("submission_mode")
        or "mock"
    ).strip().lower()

    if mode == "mock":
        return process_mock_job(
            job=job,
            submission=submission,
            payload=payload,
        )

    if mode == "sandbox":
        return process_sandbox_job(
            job=job,
            submission=submission,
            payload=payload,
        )

    frappe.throw(
        f"Unsupported CHUI submission mode: {mode}"
    )


def _validate_references(job, submission, payload):
    """Ensure the queue job and submission refer to the same work."""

    payload_document = payload.get("document_name")

    if (
        payload_document
        and payload_document != submission.name
    ):
        frappe.throw(
            "CHUI queue payload document reference mismatch"
        )

    if (
        submission.queue_job
        and submission.queue_job != job.name
    ):
        frappe.throw(
            "CHUI submission queue reference mismatch"
        )


def process_mock_job(job, submission, payload) -> dict:
    """Process a CHUI mock submission."""

    if not frappe.conf.get("chui_etims_mock_enabled"):
        frappe.throw("CHUI eTIMS mock mode is disabled")

    if payload.get("test_mode") is not True:
        frappe.throw("Invalid CHUI mock payload")

    stored_mode = submission.get("submission_mode")

    if stored_mode and stored_mode != "mock":
        frappe.throw(
            "CHUI submission mode conflicts with mock dispatch"
        )

    if submission.submission_status == "Mock Completed":
        return {
            "status": "mock_success",
            "job_name": job.name,
            "submission": submission.name,
            "already_processed": True,
        }

    submission.db_set(
        "submission_status",
        "Processing",
        update_modified=True,
    )

    response = {
        "mode": "mock",
        "status": "mock_success",
        "queue_job": job.name,
        "submission": submission.name,
        "message": "CHUI OSCU mock execution successful",
    }

    submission.db_set(
        {
            "submission_status": "Mock Completed",
            "kra_response": frappe.as_json(response),
            "last_error": None,
        },
        update_modified=True,
    )

    return response


def process_sandbox_job(job, submission, payload) -> dict:
    """Route a sandbox submission to the OSCU provider."""

    settings = frappe.get_single(SETTINGS_DOCTYPE)

    if not settings.enabled:
        frappe.throw(
            "CHUI Sales Integration is disabled"
        )

    if settings.oscu_environment != "Sandbox":
        frappe.throw(
            "CHUI OSCU settings are not configured for Sandbox"
        )

    payload_mode = (
        payload.get("submission_mode") or ""
    ).strip().lower()

    stored_mode = (
        submission.get("submission_mode") or ""
    ).strip().lower()

    if payload_mode != "sandbox":
        frappe.throw(
            "Queue payload is not a sandbox submission"
        )

    if stored_mode != "sandbox":
        frappe.throw(
            "Submission record is not configured for sandbox"
        )

    # The provider loads the cmcKey directly from the Password field.
    # The key must never be included in job.request_data.
    return frappe.get_attr(
        "company_customizations.etims.oscu_sandbox."
        "process_sandbox_job"
    )(job)