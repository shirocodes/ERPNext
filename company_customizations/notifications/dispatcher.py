import frappe
from frappe.core.doctype.sms_settings.sms_settings import send_sms
from frappe.utils import now_datetime


@frappe.whitelist()
def save_dispatch_log(
    notification_name,
    reference_doctype,
    reference_name,
    recipient=None,
):
    """Create or requeue a dispatch log without sending or enqueueing anything.

    The caller owns the transaction. In a normal Frappe request/job, Frappe
    commits it at the end; from bench console or a test, call frappe.db.commit().
    Returns the saved Notification Dispatch Log name.
    """
    notification_key = f"{notification_name}:{reference_doctype}:{reference_name}:SMS"
    existing = frappe.db.get_value(
        "Notification Dispatch Log",
        {"notification_key": notification_key},
        ["name", "status"],
        as_dict=True,
    )

    if existing and existing.status in ("Queued", "Sent"):
        return existing.name

    if not recipient:
        reference = frappe.get_doc(reference_doctype, reference_name)
        recipient = reference.get("mobile_no") or reference.get("phone") or ""
    recipient = recipient.strip() if recipient else ""

    values = {
        "notification_key": notification_key,
        "notification": notification_name,
        "reference_doctype": reference_doctype,
        "reference_name": reference_name,
        "channel": "SMS",
        "recipient": recipient,
        "status": "Queued" if recipient else "Failed",
        "error_message": "" if recipient else "Missing recipient phone number",
    }

    if existing:
        log = frappe.get_doc("Notification Dispatch Log", existing.name)
        log.update(values)
        log.save(ignore_permissions=True)
    else:
        log = frappe.get_doc({"doctype": "Notification Dispatch Log", **values})
        log.insert(ignore_permissions=True)

    return log.name


@frappe.whitelist()
def send_dispatch_log(log_name):
    """Render and send one saved dispatch log immediately; callable for manual testing."""
    log = frappe.get_doc("Notification Dispatch Log", log_name)
    if log.status != "Queued":
        return log.status

    try:
        doc = frappe.get_doc(log.reference_doctype, log.reference_name)
        notif = frappe.get_doc("Notification", log.notification)
        message = frappe.render_template(notif.message, {"doc": doc})
        send_sms([log.recipient], message, success_msg=False)
        log.status = "Sent"
        log.sent_on = now_datetime()
        log.error_message = ""
        log.save(ignore_permissions=True)
        frappe.db.commit()
        return log.status
    except Exception:
        log.reload()
        log.status = "Failed"
        log.error_message = frappe.get_traceback()
        log.save(ignore_permissions=True)
        frappe.db.commit()
        raise


@frappe.whitelist()
def queue_sms_notification(
    notification_name,
    doctype,
    docname,
    phone_number=None,
    check_is_already_sent=False,
):
    """Save a dispatch log and enqueue its send after the transaction commits."""
    log_name = save_dispatch_log(
        notification_name,
        doctype,
        docname,
        recipient=phone_number,
    )
    log = frappe.get_doc("Notification Dispatch Log", log_name)
    if log.status == "Queued":
        frappe.enqueue(
            "company_customizations.notifications.dispatcher._process_queued_sms",
            queue="short",
            log_name=log_name,
            enqueue_after_commit=True,
        )
    return log_name


def _process_queued_sms(log_name):
    """Background worker entry point."""
    send_dispatch_log(log_name)


def send_missing_welcome_sms():
    """Optional scheduled catch-up job for customers without a queued/sent welcome SMS."""
    dispatched_customers = frappe.get_all(
        "Notification Dispatch Log",
        filters={
            "notification": "Customer Welcome SMS",
            "reference_doctype": "Customer",
            "channel": "SMS",
            "status": ["in", ["Queued", "Sent"]],
        },
        pluck="reference_name",
    )
    missing_customers = frappe.get_all(
        "Customer",
        filters={
            "name": ["not in", dispatched_customers or [""]],
            "disabled": 0,
        },
        pluck="name",
    )

    for customer_name in missing_customers:
        try:
            queue_sms_notification(
                "Customer Welcome SMS",
                "Customer",
                customer_name,
                check_is_already_sent=True,
            )
        except Exception:
            frappe.db.rollback()
            frappe.log_error(
                title="Welcome SMS Queue Failed",
                message=frappe.get_traceback(),
                reference_doctype="Customer",
                reference_name=customer_name,
            )
