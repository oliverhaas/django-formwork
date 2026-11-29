"""Template context processors for the example."""

from __future__ import annotations

from django.utils.functional import SimpleLazyObject


def account(request) -> dict[str, object]:
    """The signed-in user's member and profile, for the menu in the top bar. Either can be missing.

    A context processor here wins over a view's context, so the names are ones no view uses.
    """
    user = getattr(request, "user", None)
    return {
        "my_member": SimpleLazyObject(lambda: getattr(user, "member", None)),
        "my_profile": SimpleLazyObject(lambda: getattr(user, "profile", None)),
    }
