import frappe
from frappe.utils import sbool
from frappe.utils.password import get_decrypted_password


@frappe.whitelist()
def get_secret(key_name, is_plain=False):
    if not frappe.flags.in_safe_exec and frappe.request:
        frappe.throw("Not permitted", frappe.PermissionError)

    active_envs = frappe.get_all("ENV_SETTINGS", filters={"is_active": 1}, pluck="name")
    if not active_envs:
        frappe.throw("No active ENV_SETTINGS profile found")

    row = frappe.db.get_value(
        "ENV_SECRET",
        {"parent": ["in", active_envs], "parenttype": "ENV_SETTINGS", "key_name": key_name},
        ["name", "plain_value"],
        as_dict=True,
    )
    if not row:
        frappe.throw(f"Missing key {key_name} in ENV_SETTINGS")

    if sbool(is_plain):
        return row.plain_value
    return get_decrypted_password("ENV_SECRET", row.name, "value")

