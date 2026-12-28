"""Settings for the e2e tests under a strict Content Security Policy, with Alpine's CSP build."""

from django.utils.csp import CSP

from .e2e import *  # noqa: F403

FORMWORK_ALPINE_CSP = True
MIDDLEWARE = [*MIDDLEWARE, "django.middleware.csp.ContentSecurityPolicyMiddleware"]  # noqa: F405
SECURE_CSP = {
    "default-src": [CSP.SELF],
    # The icons that the CSS holds, and the preview of a picked image.
    "img-src": [CSP.SELF, "data:", "blob:"],
}
