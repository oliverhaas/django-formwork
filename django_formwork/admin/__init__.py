"""A Django admin on formwork forms, django-filter, htmx and Jinja2.

The names match ``django.contrib.admin``, so an ``admin.py`` mostly switches its import.
"""

from __future__ import annotations

import sys
import traceback
from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from django.contrib.admin.filters import (
        AllValuesFieldListFilter,
        BooleanFieldListFilter,
        ChoicesFieldListFilter,
        DateFieldListFilter,
        EmptyFieldListFilter,
        FieldListFilter,
        ListFilter,
        RelatedFieldListFilter,
        RelatedOnlyFieldListFilter,
        SimpleListFilter,
    )
    from django.contrib.admin.options import ShowFacets

    from django_formwork.admin.decorators import action, display, register, slot
    from django_formwork.admin.history_admin import HistoryAdmin
    from django_formwork.admin.options import (
        HORIZONTAL,
        VERTICAL,
        Action,
        ActionLocation,
        ModelAdmin,
        StackedInline,
        TabularInline,
    )
    from django_formwork.admin.sites import AdminSite, site

_EXPORTS = {
    "Action": "django_formwork.admin.options",
    "ActionLocation": "django_formwork.admin.options",
    "AdminSite": "django_formwork.admin.sites",
    "AllValuesFieldListFilter": "django.contrib.admin.filters",
    "BooleanFieldListFilter": "django.contrib.admin.filters",
    "ChoicesFieldListFilter": "django.contrib.admin.filters",
    "DateFieldListFilter": "django.contrib.admin.filters",
    "EmptyFieldListFilter": "django.contrib.admin.filters",
    "FieldListFilter": "django.contrib.admin.filters",
    "HORIZONTAL": "django_formwork.admin.options",
    "HistoryAdmin": "django_formwork.admin.history_admin",
    "ListFilter": "django.contrib.admin.filters",
    "ModelAdmin": "django_formwork.admin.options",
    "RelatedFieldListFilter": "django.contrib.admin.filters",
    "RelatedOnlyFieldListFilter": "django.contrib.admin.filters",
    "ShowFacets": "django.contrib.admin.options",
    "SimpleListFilter": "django.contrib.admin.filters",
    "StackedInline": "django_formwork.admin.options",
    "TabularInline": "django_formwork.admin.options",
    "VERTICAL": "django_formwork.admin.options",
    "action": "django_formwork.admin.decorators",
    "display": "django_formwork.admin.decorators",
    "register": "django_formwork.admin.decorators",
    "site": "django_formwork.admin.sites",
    "slot": "django_formwork.admin.decorators",
}

__all__ = [
    "HORIZONTAL",
    "VERTICAL",
    "Action",
    "ActionLocation",
    "AdminSite",
    "AllValuesFieldListFilter",
    "BooleanFieldListFilter",
    "ChoicesFieldListFilter",
    "DateFieldListFilter",
    "EmptyFieldListFilter",
    "FieldListFilter",
    "HistoryAdmin",
    "ListFilter",
    "ModelAdmin",
    "RelatedFieldListFilter",
    "RelatedOnlyFieldListFilter",
    "ShowFacets",
    "SimpleListFilter",
    "StackedInline",
    "TabularInline",
    "action",
    "autodiscover",
    "display",
    "register",
    "site",
    "slot",
]


def autodiscover() -> None:
    """Import every installed app's admin module (``FORMWORK_ADMIN_AUTODISCOVER``, ``admin`` by default).

    Skips Django's own apps and an admin module that fails on the site of ``django.contrib.admin``, such as
    django-allauth's: a project with only this admin does not install that site.
    """
    from django.apps import apps
    from django.conf import settings
    from django.utils.module_loading import module_has_submodule

    from django_formwork.admin.sites import site

    # User and Group register first, so an app's admin module can unregister them.
    if apps.is_installed("django.contrib.auth"):
        import_module("django_formwork.admin.auth")
    module = getattr(settings, "FORMWORK_ADMIN_AUTODISCOVER", "admin")
    for app_config in apps.get_app_configs():
        if app_config.name.startswith("django.contrib."):
            continue
        registry = dict(site._registry)
        try:
            import_module(f"{app_config.name}.{module}")
        except Exception as exc:
            # A failed import runs again on the next request, so it must not leave half its registrations.
            site._registry = registry
            if module_has_submodule(app_config.module, module) and not _from_djangos_site(exc):
                raise


def _from_djangos_site(exc: Exception) -> bool:
    """Whether ``exc`` comes from the site of ``django.contrib.admin``, which fails while that app is not installed."""
    sites = sys.modules.get("django.contrib.admin.sites")
    if sites is None or type(exc) is not LookupError:
        return False
    setup = sites.DefaultAdminSite._setup.__code__
    return any(frame.f_code is setup for frame, _ in traceback.walk_tb(exc.__traceback__))


def __getattr__(name: str) -> Any:
    module_path = _EXPORTS.get(name)
    if module_path is None:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    value = getattr(import_module(module_path), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_EXPORTS})
