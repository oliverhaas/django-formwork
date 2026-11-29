import warnings
from typing import TYPE_CHECKING, Any

from django import template
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from django_formwork._cdn import ALPINE_SCRIPT, HTMX_SCRIPTS
from django_formwork.pagination import page_links

if TYPE_CHECKING:
    from django.core.paginator import Page

register = template.Library()


@register.simple_tag
def formwork_css() -> str:
    """Deprecated, removed in 0.2.0: links ``formwork.css`` unbuilt, though it is Tailwind input.

    Import ``formwork.css`` from the project's Tailwind entry point and link the built file instead.
    """
    warnings.warn(
        "{% formwork_css %} links formwork.css unbuilt, so its styles do not apply, and goes away in 0.2.0. "
        "Import formwork.css from your Tailwind entry point and link the built CSS instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return format_html('<link rel="stylesheet" href="{}">', static("formwork/formwork.css"))


@register.simple_tag
def formwork_js() -> str:
    """Output a ``<script type="module">`` tag for the formwork bundle.

    Loads ``formwork.js`` as an ES module, which imports the page-global
    core (htmx morph extension, dirty-tracking, native-validation
    disabling) and each widget's Alpine.data component from
    ``formwork/widgets/*.js``.

    For per-form loading via ``{{ form.media }}``, use
    ``{% formwork_core_js %}`` instead, which loads only the page-global
    core; widget JS is then included automatically per form via
    Django's Media plumbing.

    Usage::

        {% load formwork %}
        {% formwork_js %}
    """
    return format_html('<script type="module" src="{}"></script>', static("formwork/formwork.js"))


@register.simple_tag
def formwork_core_js() -> str:
    """Output a ``<script type="module">`` tag for the formwork core only.

    Loads ``formwork-core.js``: the page-global htmx morph extension,
    dirty-tracking, and native-validation disabling.  Use together with
    ``{{ form.media }}`` to load per-widget Alpine code on a per-form
    basis instead of via the full bundle.

    ``{% formwork_js %}`` already imports the core, so combining both
    tags is safe but redundant (ES module dedup by URL means the core
    only executes once).

    Usage::

        {% load formwork %}
        {% formwork_core_js %}
        {{ form.media }}
    """
    return format_html('<script type="module" src="{}"></script>', static("formwork/formwork-core.js"))


@register.simple_tag
def formwork_head(*stylesheets: str) -> str:
    """Link the stylesheets (static paths or URLs), then load htmx, its Alpine bridge, formwork and Alpine.js."""
    links = format_html_join(
        "\n", '<link rel="stylesheet" href="{}">', ((href if "//" in href else static(href),) for href in stylesheets)
    )
    htmx = format_html_join("\n", '<script src="{}"></script>', ((src,) for src in HTMX_SCRIPTS))
    alpine = format_html('<script defer src="{}"></script>', ALPINE_SCRIPT)
    return format_html_join("\n", "{}", ((part,) for part in (links, htmx, formwork_js(), alpine) if part))


@register.filter
def attr(attrs: dict, key: str) -> str:
    """Look up a widget attr by its literal (possibly hyphenated) key.

    DTL cannot traverse hyphenated keys via dot syntax
    (``widget.attrs.aria-invalid`` is a syntax error) and has no
    subscript form, so this filter bridges the gap for keys like
    ``aria-invalid`` / ``aria-describedby`` that Django writes onto a
    widget's attrs.
    """
    return attrs.get(key, "")


def _href(target: str) -> str:
    """A URL as given, or the URL of a URL name."""
    return target if "/" in target else reverse(target)


@register.inclusion_tag("formwork/components.html#brand")
def brand(name: str, icon: str = "box", href: str = "/", tagline: str = "") -> dict[str, Any]:
    """The site's name and icon at the top of the sidebar, linking to ``href`` (a URL or a URL name)."""
    return {"name": name, "icon": icon, "href": _href(href), "tagline": tagline}


@register.inclusion_tag("formwork/components.html#nav_link", takes_context=True)
def nav_link(context: template.Context, target: str, label: str, icon: str = "") -> dict[str, Any]:
    """A sidebar link to ``target``, a URL or a URL name, marked current on its page and the pages below it.

    The site's root, ``/``, is current on itself only.
    """
    href = _href(target)
    request = context.get("request")
    path = request.path if request else ""
    current = path == href or (href.endswith("/") and href != "/" and path.startswith(href))
    return {"href": href, "label": label, "icon": icon, "current": current}


@register.inclusion_tag("formwork/components.html#nav_title")
def nav_title(label: str) -> dict[str, Any]:
    """A heading over the sidebar links that follow it."""
    return {"label": label}


@register.inclusion_tag("formwork/components.html#pagination")
def pagination(page: Page[Any]) -> dict[str, Any]:
    """The pager of a list's ``page``, nothing while the list fits one page. Its links keep the query string."""
    links = page_links(page.paginator, page.number) if page.paginator.num_pages > 1 else []
    return {"page": page, "links": links}
