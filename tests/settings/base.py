from pathlib import Path

SECRET_KEY = "django-formwork-test-secret-key"

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django_nplus1.NPlus1Middleware",
]
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.forms",
    "django_iconx",
    "django_nplus1",
    "django_formwork",
    "django_formwork.admin",
    "e2e",
    "admin_app",
]

STATIC_URL = "/static/"
_REPO = Path(__file__).resolve().parent.parent.parent
STATICFILES_DIRS = [
    str(_REPO / "django_formwork" / "static"),
    ("htmx", str(_REPO / "node_modules" / "htmx.org" / "dist")),
    ("alpinejs", str(_REPO / "node_modules" / "alpinejs" / "dist")),
]
FORMWORK_LOCAL_SCRIPTS = True

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
    {
        "BACKEND": "django.template.backends.jinja2.Jinja2",
        "APP_DIRS": True,
        "OPTIONS": {"environment": "django_formwork.jinja.environment"},
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

NPLUS1_RAISE = True
