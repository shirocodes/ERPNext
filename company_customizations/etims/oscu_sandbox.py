import re
import uuid

import frappe
import requests
from frappe.utils import get_datetime, getdate, now_datetime

from .sales_integration.invoice_processor import money, validate_totals


SETTINGS = "CHUI Sales Integration Settings"
SUBMISSION = "CHUI eTIMS Submission"
SALES_URL = "https://etims-api-sbx.kra.go.ke/etims-api/saveTrnsSalesOsdc"
CLAIM_TIMEOUT_SECONDS = 120

# Responses that explicitly reject this request. Duplicate, server error,
# and unfamiliar codes stay Unknown until reconciled.
REJECTION_CODES = {"900", "901", "903", "910", "911", "912"}

PAYMENT_METHOD_CODES = {
    "CASH": "01",
    "CREDIT": "02",
    "CASH/CREDIT": "03",
    "BANK CHECK": "04",
    "CHEQUE": "04",
    "DEBIT CARD": "05",
    "CREDIT CARD": "05",
    "CARD": "05",
    "MPESA": "06",
    "M-PESA": "06",
    "M PESA": "06",
    "MOBILE MONEY": "06",
    "AIRTEL MONEY": "06",
    "T-KASH": "06",
    "TKASH": "06",
    "OTHER": "07",
}


def validate_sandbox_sale(transaction, invoice):
    if (
        transaction.payment_status != "PAID"
        or transaction.service_type != "SEND"
        or transaction.is_postpaid
        or transaction.customer_type != "B2C"
        or transaction.currency != "KES"
        or invoice.currency != "KES"
        or invoice.docstatus != 1
        or invoice.is_return
        or invoice.get("custom_chui_sales_transaction") != transaction.name
        or invoice.customer != transaction.customer
    ):
        frappe.throw("Sandbox requires a submitted, prepaid B2C SEND invoice in KES")

    if not re.fullmatch(r"[A-Z]\d{9}[A-Z]", (invoice.tax_id or "").strip()):
        frappe.throw("Sandbox B2C invoice requires a valid-format customer PIN")

    validate_totals(invoice, transaction)


def build_sales_request(submission, transaction, invoice, settings):
    item_code = (settings.oscu_sandbox_item_code or "").strip()
    if not item_code:
        frappe.throw("Configure the registered sandbox item code")

    if (
        len(invoice.items) != 1
        or invoice.items[0].item_code != settings.delivery_item
        or invoice.items[0].qty != 1
    ):
        frappe.throw("Sandbox invoice must contain one configured delivery item")

    net = money(invoice.net_total)
    vat = money(invoice.total_taxes_and_charges)
    gross = money(invoice.grand_total)

    if (
        net <= 0
        or net + vat != gross
        or money(net * money("0.16")) != vat
        or money(transaction.vat_rate) != money("16")
    ):
        frappe.throw("Sandbox invoice amounts must reconcile at 16% VAT")

    # Supply the KRA payment code verified for the source payment channel.
    payment_channel = (transaction.payment_channel or "").strip()
    payment_codes = frappe.conf.get("chui_oscu_payment_codes") or {}
    payment_code = resolve_payment_code(
        transaction.payment_channel
    )
    if not isinstance(payment_code, str) or not re.fullmatch(r"\d{2}", payment_code):
        frappe.throw("Configure the OSCU payment code for this payment channel")

    if not transaction.payment_date:
        frappe.throw("CHUI transaction requires a payment timestamp")

    paid_at = get_datetime(transaction.payment_date).strftime("%Y%m%d%H%M%S")
    sale_date = getdate(invoice.posting_date).strftime("%Y%m%d")
    pin = invoice.tax_id.strip()
    operator = "CHUI"

    payload = {
        "trdInvcNo": submission.oscu_invoice_reference,
        "invcNo": int(submission.oscu_invoice_number),
        "orgInvcNo": 0,
        "custTin": pin,
        "custNm": invoice.customer_name,
        "salesTyCd": "N",
        "rcptTyCd": "S",
        "pmtTyCd": payment_code,
        "salesSttsCd": "02",
        "cfmDt": paid_at,
        "salesDt": sale_date,
        "stockRlsDt": None,
        "totItemCnt": 1,
        "totTaxblAmt": float(net),
        "totTaxAmt": float(vat),
        "totAmt": float(gross),
        "prchrAcptcYn": "N",
        "regrId": operator,
        "regrNm": operator,
        "modrId": operator,
        "modrNm": operator,
        "receipt": {
            "custTin": pin,
            "rcptPbctDt": paid_at,
            "prchrAcptcYn": "N",
        },
        "itemList": [{
            "itemSeq": 1,
            "itemCd": item_code,
            "itemClsCd": "78100000",
            "itemNm": invoice.items[0].item_name,
            "pkgUnitCd": "OU",
            "pkg": 1,
            "qtyUnitCd": "NO",
            "qty": 1,
            "prc": float(gross),
            "splyAmt": float(gross),
            "dcRt": 0,
            "dcAmt": 0,
            "taxTyCd": "B",
            "taxblAmt": float(net),
            "taxAmt": float(vat),
            "totAmt": float(gross),
        }],
    }

    for category in "ABCDE":
        payload[f"taxblAmt{category}"] = float(net) if category == "B" else 0
        payload[f"taxAmt{category}"] = float(vat) if category == "B" else 0
        payload[f"taxRt{category}"] = 16 if category == "B" else 0

    return payload


def send_sales_request(device, payload):
    """Return only response fields used for audit and reconciliation."""
    try:
        response = requests.post(
            SALES_URL,
            headers=device,
            json={**payload, **device},
            timeout=(5, 30),
            allow_redirects=False,
        )
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        return "sandbox_unknown", {"error_type": type(exc).__name__}

    summary = {"http_status": response.status_code}
    if not isinstance(result, dict):
        return "sandbox_unknown", summary

    code = result.get("resultCd")
    summary["resultCd"] = code if isinstance(code, str) and re.fullmatch(r"\d{3}", code) else None

    data = result.get("data")
    if isinstance(data, dict):
        summary["data"] = {
            key: data[key] for key in (
                "curRcptNo", "totRcptNo", "rcptSign", "intrlData", "sdcDateTime"
            )
            if isinstance(data.get(key), (str, int))
        }

    receipt = summary.get("data", {})
    if response.ok and code == "000" and receipt.get("curRcptNo") and receipt.get("rcptSign"):
        return "sandbox_success", summary
    if response.ok and code in REJECTION_CODES:
        return "sandbox_rejected", summary
    return "sandbox_unknown", summary


def process_sandbox_job(job):
    submission = frappe.get_doc(SUBMISSION, job.reference_docname, for_update=True)

    submission_mode = (
        submission.get("submission_mode") or ""
    ).strip().lower()

    if (
        submission_mode != "sandbox"
        or submission.queue_job != job.name
    ):
        frappe.throw(
            "Sandbox job does not match the linked submission"
        )

    status = submission.submission_status
    if submission.submission_status == "Submitted":
        return {
            "status": "sandbox_success",
            "submission": submission.name,
            "already_processed": True,
        }

    if submission.submission_status == "Failed":
        return {
            "status": "sandbox_rejected",
            "submission": submission.name,
            "already_processed": True,
        }

    if submission.submission_status == "Unknown":
        return {
            "status": "sandbox_unknown",
            "submission": submission.name,
            "reconciliation_required": True,
        }

    if submission.oscu_send_token:
        claimed_at = get_datetime(submission.oscu_send_claimed_at)
        elapsed = (now_datetime() - claimed_at).total_seconds()
        if elapsed < CLAIM_TIMEOUT_SECONDS:
            return {"status": "sandbox_in_progress"}

        submission.db_set({
            "submission_status": "Unknown",
            "last_error": "Previous OSCU request needs reconciliation",
        })
        return {"status": "sandbox_unknown"}

    if status != "Queued":
        frappe.throw("Sandbox submission is not queued")

    settings = frappe.get_single(SETTINGS)
    if settings.oscu_environment != "Sandbox":
        frappe.throw("CHUI OSCU environment must be Sandbox")

    transaction = frappe.get_doc("CHUI Sales Transaction", submission.sales_transaction)
    invoice = frappe.get_doc("Sales Invoice", submission.sales_invoice)
    if invoice.company != settings.company or invoice.name != transaction.sales_invoice:
        frappe.throw("Sandbox invoice does not match the configured company or transaction")
    if invoice.sent_to_etims or invoice.prevent_etims_submission:
        frappe.throw("Sales Invoice is already sent or blocked from eTIMS")

    validate_sandbox_sale(transaction, invoice)
    payload = build_sales_request(submission, transaction, invoice, settings)
    device = {
        "tin": (settings.oscu_tin or "").strip(),
        "bhfId": (settings.oscu_bhf_id or "").strip(),
        "cmcKey": settings.get_password("oscu_cmc_key"),
    }
    if not all(device.values()):
        frappe.throw("Sandbox device settings are incomplete")

    token = uuid.uuid4().hex
    submission.db_set({
        "submission_status": "Processing",
        "oscu_send_token": token,
        "oscu_send_claimed_at": now_datetime(),
        "request_payload": frappe.as_json(payload),
    })

    # This worker transaction must be isolated from the caller's writes.
    # Commit the claim before the external call so a restart cannot resend.
    frappe.db.commit()

    outcome, response = send_sales_request(device, payload)

    try:
        submission = frappe.get_doc(SUBMISSION, submission.name, for_update=True)
        if submission.oscu_send_token != token:
            frappe.throw("OSCU send claim changed")

        fields = {"kra_response": frappe.as_json(response)}
        if outcome == "sandbox_success":
            invoice = frappe.get_doc("Sales Invoice", submission.sales_invoice, for_update=True)
            if invoice.docstatus != 1 or invoice.sent_to_etims:
                frappe.throw("Sales Invoice changed during OSCU submission")

            receipt_no = str(response["data"]["curRcptNo"])
            fields.update({
                "submission_status": "Submitted",
                "kra_invoice_number": receipt_no,
                "submitted_at": now_datetime(),
                "last_error": None,
            })
            invoice.db_set({"sent_to_etims": 1, "etims_id": receipt_no})
        elif outcome == "sandbox_rejected":
            fields.update({
                "submission_status": "Failed",
                "last_error": f"KRA rejected the sale with code {response['resultCd']}",
            })
        else:
            fields.update({
                "submission_status": "Unknown",
                "last_error": "Reconcile the original OSCU invoice reference",
            })

        submission.db_set(fields)
        frappe.db.commit()
        return {"status": outcome}

    except Exception:
        frappe.db.rollback()
        submission = frappe.get_doc(SUBMISSION, job.reference_docname, for_update=True)
        if submission.oscu_send_token == token and submission.submission_status != "Submitted":
            submission.db_set({
                "submission_status": "Unknown",
                "kra_response": frappe.as_json(response),
                "last_error": "OSCU response received but ERPNext finalization failed",
            })
            frappe.db.commit()
        return {"status": "sandbox_unknown"}


def resolve_payment_code(payment_channel):
    """Map a CHUI payment channel to the KRA payment method code."""

    channel = str(payment_channel or "").strip().upper()

    payment_code = PAYMENT_METHOD_CODES.get(channel)

    if not payment_code:
        frappe.throw(
            f"Unsupported OSCU payment channel: "
            f"{payment_channel or 'Not provided'}"
        )

    return payment_code