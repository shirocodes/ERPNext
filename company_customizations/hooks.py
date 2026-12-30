app_name = "company_customizations"
app_title = "Chui custom-erp"
app_publisher = "Sammy"
app_description = "Custom erp logic and features for internal use. Built to overide and supplement current erpnext native logic"
app_email = "dennis.sammy@speedychui.africa"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
#       {
#               "name": "company_customizations",
#               "logo": "/assets/company_customizations/logo.png",
#               "title": "Chui custom-erp",
#               "route": "/company_customizations",
#               "has_permission": "company_customizations.api.permission.has_app_permission"
#       }
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/company_customizations/css/company_customizations.css"
app_include_js = [
	#"/assets/company_customizations/js/company_customizations.js",
	"/assets/company_customizations/js/approval_actions.js",
	"/assets/company_customizations/js/apm_inspection.js"
]

# include js, css files in header of web template
# web_include_css = "/assets/company_customizations/css/company_customizations.css"
# web_include_js = "/assets/company_customizations/js/company_customizations.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "company_customizations/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}
doctype_js = {
    "Purchase Invoice": "overrides/purchase_invoice.js",
    "APM Inspection": "overrides/apm_inspection.js",
}
# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "company_customizations/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
#       "Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
#       "methods": "company_customizations.utils.jinja_methods",
#       "filters": "company_customizations.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "company_customizations.install.before_install"
# after_install = "company_customizations.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "company_customizations.uninstall.before_uninstall"
# after_uninstall = "company_customizations.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "company_customizations.utils.before_app_install"
# after_app_install = "company_customizations.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "company_customizations.utils.before_app_uninstall"
# after_app_uninstall = "company_customizations.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "company_customizations.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

permission_query_conditions = {
	#"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
	"Approval Request":"company_customizations.approvals.permissions.approval_request_query_conditions"
}
#
has_permission = {
	"Approval Request":"company_customizations.approvals.permissions.has_approval_request_permission"
	#"Event": "frappe.desk.doctype.event.event.has_permission",
}
CUSTOMIZED_DOCTYPES = [
    "Customer",
    "Chui Parcels",
    "Lead"
]
fixtures = [
    {
        "dt": "Role",
        "filters": [
            ["name", "not in", ["Administrator", "Guest", "All", "System Manager"]]
        ],
    },
    {"dt": "Workflow State"},
    {"dt": "Workflow Action Master"},
    {
        "dt": "Workflow",
        "filters": [
            [
                "name",
                "in",
                [
                    "ICT Assessment Workflow",
                    "Lead Sales Workflow",
                    "Marketing Operations Workflow",
                    "Finance Signoff Workflow",
                    "Contract Approval Workflow"
                ],
            ]
        ],
    },{
        "dt": "Server Script",
        "filters": [
            [
                "name",
                "in",
                [
                    "ICT after save",
                    "Finance Check from Marketing Ops",
                    "Marketing Operations Gate",
                    "Finance Signoff Gate",
                    "Lead ICT Handover",
                    "Lead Sales Gate",
                    "ICT Assessment Gate",
					"Post Parcel",
					"update_customer",
					"create_customer",
					"get_customers",
					"customer  data update",
					"Company data update",
                    "Contract Record - Protect Submitted Documents",
                    "Contract Record - Before Submit",
                    "Contract Record - Before Save"
                ],
            ]
        ],
    },{
        "dt": "Notification",
        "filters": [
            [
                "name",
                "in",
                [
                    "Lead – Handed Over to ICT",
                    "Finance – Decision",
                    "ICT – Stage Changed",
                    "Marketing Ops – New Assessment",
                    "Finance – Signoff Required",
                    "Lead – Sales Review Required"
                ],
            ]
        ],
    },{
        "dt": "Custom Field",
        "filters": [["dt", "in", CUSTOMIZED_DOCTYPES]],
    },
    {
        "dt": "Property Setter",
        "filters": [["doc_type", "in", CUSTOMIZED_DOCTYPES]],
    },
    {
        "dt": "Client Script",
        "or_filters": [
            ["dt", "in", CUSTOMIZED_DOCTYPES],
            ["name", "in", ["Progress Tracker Lead","Progress Tracker finance","Progress Tracker Marketing","Progress Tracker ICT","API Integration Selection"]],
        ]
    },{
        "dt": "DocType",
        "filters": [
            ["name", "in", ["CHUI eTIMS Submission", "Merchant Task","Merchant Progress Note"]]
        ],
    },{
        "dt": "Custom HTML Block",
        "filters": [
            ["name", "in", ["CHUI Merchant Integration Overview"]]
        ],
    }
]
# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
#       "ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"APM Inspection": {
        "before_save": "company_customizations.apm_inspection.update_inspection_timestamps"
    },
	"*": {
		#"on_update": "method",
		#"on_cancel": "method",
		"on_trash": (
			"company_customizations.approvals.guard."
			"validate_deletion"
		)
	},
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
#       "all": [
#               "company_customizations.tasks.all"
#       ],
#       "daily": [
#               "company_customizations.tasks.daily"
#       ],
#       "hourly": [
#               "company_customizations.tasks.hourly"
#       ],
#       "weekly": [
#               "company_customizations.tasks.weekly"
#       ],
#       "monthly": [
#               "company_customizations.tasks.monthly"
#       ],
# }

# Testing
# -------

# before_tests = "company_customizations.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
#       "frappe.desk.doctype.event.event.get_events": "company_customizations.event.get_events"
# }
override_whitelisted_methods = {
    "erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool.get_linked_payments":
        "company_customizations.bank_reconciliation.get_linked_payments",

    "erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry":
        "company_customizations.payment_entry.get_payment_entry",
}
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
#       "Task": "company_customizations.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["company_customizations.utils.before_request"]
# after_request = ["company_customizations.utils.after_request"]

# Job Events
# ----------
# before_job = ["company_customizations.utils.before_job"]
# after_job = ["company_customizations.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
#       {
#               "doctype": "{doctype_1}",
#               "filter_by": "{filter_by}",
#               "redact_fields": ["{field_1}", "{field_2}"],
#               "partial": 1,
#       },
#       {
#               "doctype": "{doctype_2}",
#               "filter_by": "{filter_by}",
#               "partial": 1,
#       },
#       {
#               "doctype": "{doctype_3}",
#               "strict": False,
#       },
#       {
#               "doctype": "{doctype_4}"
#       }
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
#       "company_customizations.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
#       "Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
