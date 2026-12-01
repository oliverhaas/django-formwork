"""Django settings for the full example project (task manager)."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "example-only-not-for-production"

DEBUG = True

ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.staticfiles",
    "django.contrib.sessions",
    "django.contrib.messages",
    "allauth",
    "allauth.account",
    "django.forms",
    "django_iconx",
    "django_filters",
    "django_nplus1",
    "django_formwork",
    "django_formwork.admin",
    "taskmanager",
    "people",
    "crm",
    "billing",
    "helpdesk",
    "recruiting",
    "events",
    "content",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # Logs a relation that the rows of a page load one at a time; the tests raise instead.
    "django_nplus1.NPlus1Middleware",
]

ROOT_URLCONF = "taskmanager.urls"

# The pages are Jinja2. It comes first, so a page of jinja2/ overrides an app's Django template of the same name.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.jinja2.Jinja2",
        "DIRS": [BASE_DIR / "jinja2"],
        "APP_DIRS": True,
        "OPTIONS": {
            "environment": "taskmanager.jinja.environment",
            "context_processors": ["taskmanager.context_processors.account"],
        },
    },
    # django.contrib.admin wants a Django engine, and allauth writes its emails and messages with it.
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

FORM_RENDERER = "django_formwork.FormworkRenderer"

FORMWORK_ADMIN_SITE = "taskmanager.admin_site.TaskworkAdminSite"

STATIC_URL = "/static/"
# htmx comes from the repo root's node_modules, where patch-package applies the open htmx PR 4233
# (patches/htmx.org+4.0.2.patch). Without it, every swap restyles the whole page.
STATICFILES_DIRS = [BASE_DIR / "static", ("htmx", BASE_DIR.parent.parent / "node_modules" / "htmx.org" / "dist")]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    },
}

# With TASKWORK_POSTGRES set to a database name, the example runs on PostgreSQL and
# django-pghistory records a few models (the audit app). The README has the setup.
if TASKWORK_POSTGRES := os.environ.get("TASKWORK_POSTGRES"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": TASKWORK_POSTGRES}}
    INSTALLED_APPS += ["pgtrigger", "pghistory", "audit"]
    # migrate installs the triggers, so the apps' own migrations stay the same on SQLite.
    PGTRIGGER_MIGRATIONS = False
    PGTRIGGER_INSTALL_ON_MIGRATE = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"

# Accounts: django-allauth, with the email address as the login. Emails go to the console.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
ACCOUNT_EMAIL_VERIFICATION = "optional"
# "Send me a sign-in code" mails six digits, which the code page takes in an OTPInput.
ACCOUNT_LOGIN_BY_CODE_ENABLED = True
ACCOUNT_LOGIN_BY_CODE_FORMAT = {"numeric": True, "length": 6, "dashed": False}
ACCOUNT_FORMS = {
    "login": "taskmanager.account_forms.LoginForm",
    "signup": "taskmanager.account_forms.SignupForm",
    "change_password": "taskmanager.account_forms.ChangePasswordForm",
    "set_password": "taskmanager.account_forms.SetPasswordForm",
    "reset_password_from_key": "taskmanager.account_forms.ResetPasswordKeyForm",
    "confirm_login_code": "taskmanager.account_forms.ConfirmLoginCodeForm",
}
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "dashboard"
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
# The landing page's contact form writes to this address.
SUPPORT_EMAIL = "support@taskwork.example"
