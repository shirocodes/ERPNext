import frappe
from frappe.utils import sbool
from frappe.utils.password import get_decrypted_password


@frappe.whitelist()
def get_secret(key_name, is_plain=False):
	if not frappe.flags.in_safe_exec and frappe.request:
		frappe.throw("Not permitted", frappe.PermissionError)

	active_env = frappe.db.get_value("ENV_SETTINGS", {"is_active": 1}, "name")
	if not active_env:
		frappe.throw("No active ENV_SETTINGS profile found")

	row = frappe.db.get_value(
		"ENV_SECRET",
		{"parent": active_env, "parenttype": "ENV_SETTINGS", "key_name": key_name},
		["name", "plain_value"],
		as_dict=True,
	)
	if not row:
		frappe.throw(f"Missing key {key_name} in ENV_SETTINGS")

	if sbool(is_plain):
		return row.plain_value
	return get_decrypted_password("ENV_SECRET", row.name, "value")

