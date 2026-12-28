"""The htmx and Alpine.js builds that formwork loads, in the versions its tests run.

They load from their CDNs, or with ``FORMWORK_LOCAL_SCRIPTS = True`` from the copies in formwork's static files.
``FORMWORK_ALPINE_CSP = True`` takes Alpine's CSP build, which runs without ``'unsafe-eval'``.
"""

from django.conf import settings
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import SafeString, mark_safe

_HTMX = "https://unpkg.com/htmx.org@4.0.2/dist"

#: htmx and its Alpine bridge, which a morph needs to keep what Alpine wrote.
HTMX_SCRIPTS = (f"{_HTMX}/htmx.min.js", f"{_HTMX}/ext/hx-alpine-compat.min.js")
HTMX_PRELOAD_SCRIPT = f"{_HTMX}/ext/hx-preload.min.js"
ALPINE_SCRIPT = "https://cdn.jsdelivr.net/npm/alpinejs@3.17.6/dist/cdn.min.js"
ALPINE_CSP_SCRIPT = "https://cdn.jsdelivr.net/npm/@alpinejs/csp@3.17.6/dist/cdn.min.js"

#: The static path of formwork's copy of each build, byte for byte the file the CDN serves.
LOCAL_COPIES = {
    HTMX_SCRIPTS[0]: "formwork/vendor/htmx/htmx.min.js",
    HTMX_SCRIPTS[1]: "formwork/vendor/htmx/ext/hx-alpine-compat.min.js",
    HTMX_PRELOAD_SCRIPT: "formwork/vendor/htmx/ext/hx-preload.min.js",
    ALPINE_SCRIPT: "formwork/vendor/alpinejs/cdn.min.js",
    ALPINE_CSP_SCRIPT: "formwork/vendor/alpinejs/csp.min.js",
}

#: The hash of each build. A browser runs a CDN's file only while it is the one that formwork's tests ran.
INTEGRITY = {
    HTMX_SCRIPTS[0]: "sha384-6NzMyCdh08UZ4b4M17SJJKQLdDijx4z2IqqKLKD0Q/PzCFQLpFuk3konY0WgqbTy",
    HTMX_SCRIPTS[1]: "sha384-M3WRSUbYGta8wFWkcZcNj+n7cx90JkGDzvOn5M6FNsErfOjIn/9uQjzFxjFAOG5p",
    HTMX_PRELOAD_SCRIPT: "sha384-7gaXKgQyxJfh9ekNnYPYQ27fsBHx1Qgya7sMCEFLlsW57R8l6rEnCWO8ucRcmYrP",
    ALPINE_SCRIPT: "sha384-xIMl+lkjsDN8G/RIDBscY4bn6EwDgUiYfxXAt02gtaARqjJCvekwd9j1fMnY6n5x",
    ALPINE_CSP_SCRIPT: "sha384-ZhqDvbMi8/X+HL8i7aCYebHXgRRPShaPu/q79YlMyhkNawHdYdgmdAiASCiEVaZ8",
}


def script_url(src: str) -> str:
    """The URL a page loads ``src`` from.

    ``FORMWORK_ALPINE_CSP`` swaps Alpine for its CSP build, ``FORMWORK_LOCAL_SCRIPTS`` a CDN build for formwork's copy.
    """
    if src == ALPINE_SCRIPT and getattr(settings, "FORMWORK_ALPINE_CSP", False):
        src = ALPINE_CSP_SCRIPT
    if getattr(settings, "FORMWORK_LOCAL_SCRIPTS", False) and src in LOCAL_COPIES:
        return static(LOCAL_COPIES[src])
    return src


def integrity_attrs(url: str) -> SafeString:
    """The ``integrity`` and ``crossorigin`` attributes for a script tag, empty for a URL that is not a CDN build's."""
    if url not in INTEGRITY:
        return mark_safe("")
    return format_html(' integrity="{}" crossorigin="anonymous"', INTEGRITY[url])
