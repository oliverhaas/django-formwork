"""The htmx and Alpine.js builds that formwork loads, in the versions its tests run.

They load from their CDNs, or with ``FORMWORK_LOCAL_SCRIPTS = True`` from the copies in formwork's static files.
"""

from django.conf import settings
from django.templatetags.static import static

_HTMX = "https://unpkg.com/htmx.org@4.0.2/dist"

#: htmx and its Alpine bridge, which a morph needs to keep what Alpine wrote.
HTMX_SCRIPTS = (f"{_HTMX}/htmx.min.js", f"{_HTMX}/ext/hx-alpine-compat.min.js")
HTMX_PRELOAD_SCRIPT = f"{_HTMX}/ext/hx-preload.min.js"
ALPINE_SCRIPT = "https://cdn.jsdelivr.net/npm/alpinejs@3.17.6/dist/cdn.min.js"

#: The static path of formwork's copy of each build, byte for byte the file the CDN serves.
LOCAL_COPIES = {
    HTMX_SCRIPTS[0]: "formwork/vendor/htmx/htmx.min.js",
    HTMX_SCRIPTS[1]: "formwork/vendor/htmx/ext/hx-alpine-compat.min.js",
    HTMX_PRELOAD_SCRIPT: "formwork/vendor/htmx/ext/hx-preload.min.js",
    ALPINE_SCRIPT: "formwork/vendor/alpinejs/cdn.min.js",
}


def script_url(src: str) -> str:
    """The URL a page loads ``src`` from: formwork's static copy of a CDN build when ``FORMWORK_LOCAL_SCRIPTS`` is on."""
    if getattr(settings, "FORMWORK_LOCAL_SCRIPTS", False) and src in LOCAL_COPIES:
        return static(LOCAL_COPIES[src])
    return src
