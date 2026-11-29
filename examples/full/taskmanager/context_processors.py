"""Template context processors for the example."""

from __future__ import annotations

from django.utils.functional import SimpleLazyObject

from .models import Profile


def profile(_request) -> dict[str, object]:
    """The local profile, for the avatar in the top bar."""
    return {"profile": SimpleLazyObject(Profile.load)}
