from django import template
from django.templatetags.static import static
from django.utils.html import format_html, format_html_join

from django_formwork._cdn import ALPINE_SCRIPT, HTMX_SCRIPTS, integrity_attrs, script_url

register = template.Library()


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

    ``{% formwork_js %}`` already imports the core. Use one tag or the
    other: with hashed static file names the browser sees two URLs and
    runs the core twice.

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
    htmx_urls = [script_url(src) for src in HTMX_SCRIPTS]
    htmx = format_html_join("\n", '<script src="{}"{}></script>', ((url, integrity_attrs(url)) for url in htmx_urls))
    alpine_url = script_url(ALPINE_SCRIPT)
    alpine = format_html('<script defer src="{}"{}></script>', alpine_url, integrity_attrs(alpine_url))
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
