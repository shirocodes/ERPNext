import requests
import frappe

SANDBOX_URL = "https://etims-api-sbx.kra.go.ke/etims-api"


def select_code_list():
    settings = frappe.get_single("CHUI Sales Integration Settings")

    if settings.oscu_environment != "Sandbox":
        frappe.throw("Only sandbox OSCU calls are enabled")

    tin = settings.oscu_tin
    bhf_id = settings.oscu_bhf_id
    cmc_key = settings.get_password("oscu_cmc_key")

    if not all((tin, bhf_id, cmc_key)):
        frappe.throw("OSCU sandbox settings are incomplete")

    response = requests.post(
        f"{SANDBOX_URL}/selectCodeList",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "tin": tin,
            "bhfid": bhf_id,
            "cmckey": cmc_key,
        },
        json={
            "tin": tin,
            "bhfId": bhf_id,
            "cmcKey": cmc_key,
            "lastReqDt": "20180520000000",
        },
        timeout=20,
    )
    response.raise_for_status()
    return response.json()

def select_item_classifications(last_req_dt="20180523000000"):
    settings = frappe.get_single("CHUI Sales Integration Settings")
    tin = settings.oscu_tin
    bhf_id = settings.oscu_bhf_id
    cmc_key = settings.get_password("oscu_cmc_key")

    if settings.oscu_environment != "Sandbox":
        frappe.throw("Only sandbox OSCU calls are enabled")
    if not all((tin, bhf_id, cmc_key)):
        frappe.throw("OSCU sandbox settings are incomplete")

    response = requests.post(
        f"{SANDBOX_URL}/selectItemClsList",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "tin": tin,
            "bhfid": bhf_id,
            "cmckey": cmc_key,
        },
        json={
            "tin": tin,
            "bhfId": bhf_id,
            "cmcKey": cmc_key,
            "lastReqDt": last_req_dt,
        },
        timeout=20,
    )
    response.raise_for_status()
    return response.json()
