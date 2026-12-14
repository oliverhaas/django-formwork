"""The Jinja2 environment for a project's own pages, with the globals that formwork's page layout calls."""

from __future__ import annotations

from typing import Any

import jinja2
from django.conf import settings
from django.contrib.messages import get_messages
from django.templatetags.static import static
from django.urls import NoReverseMatch, reverse
from django.utils.translation import get_language, gettext, ngettext, npgettext, pgettext

from django_formwork.pagination import page_links
from django_formwork.templatetags.formwork import formwork_head

__all__ = ["environment", "optional_url", "querystring", "themes", "url"]


def url(viewname: str, *args: object, **kwargs: object) -> str:
    """The URL of a URL name, as ``{% url %}`` gives it."""
    return reverse(viewname, args=args or None, kwargs=kwargs or None)


def optional_url(viewname: str, *args: object, **kwargs: object) -> str:
    """The URL of a URL name, or an empty string where the project routes no such name."""
    try:
        return url(viewname, *args, **kwargs)
    except NoReverseMatch:
        return ""


def themes() -> tuple[str, str]:
    """The light and the dark theme of the theme menu, from ``FORMWORK_THEMES``."""
    light, dark = getattr(settings, "FORMWORK_THEMES", ("light", "dark"))
    return light, dark


@jinja2.pass_context
def querystring(context: jinja2.runtime.Context, **params: object) -> str:
    """The request's query string with ``params`` set, as ``{% querystring %}`` gives it; ``None`` drops a key."""
    query = context["request"].GET.copy()
    for key, value in params.items():
        if value is None:
            query.pop(key, None)
        else:
            query[key] = str(value)
    return f"?{query.urlencode()}"


def environment(**options: Any) -> jinja2.Environment:
    extensions = list(options.pop("extensions", ()))
    if "jinja2.ext.i18n" not in extensions:
        extensions.append("jinja2.ext.i18n")
    env = jinja2.Environment(extensions=extensions, **options)  # noqa: S701 (Django's backend turns autoescape on)
    env.install_gettext_callables(  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
        gettext,
        ngettext,
        newstyle=True,
        pgettext=pgettext,
        npgettext=npgettext,
    )
    env.globals.update(  # ty: ignore[no-matching-overload]
        {
            "formwork_head": formwork_head,
            "formwork_themes": themes,
            "get_language": get_language,
            "get_messages": get_messages,
            "optional_url": optional_url,
            "page_links": page_links,
            "querystring": querystring,
            "static": static,
            "url": url,
        },
    )
    return env
