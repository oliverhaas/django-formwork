"""Taskwork's Jinja2 environment: formwork's, with the filters and the themes its pages use."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from django.template.defaultfilters import date, linebreaks_filter, linebreaksbr, pluralize
from django.utils import timezone
from django.utils.timesince import timesince

from django_formwork.jinja import environment as formwork_environment

if TYPE_CHECKING:
    import jinja2

# The DaisyUI themes of the theme menu, after "System".
THEMES = [
    "cupcake",
    "light",
    "dark",
    "emerald",
    "corporate",
    "synthwave",
    "retro",
    "valentine",
    "garden",
    "forest",
    "aqua",
    "pastel",
    "fantasy",
    "dracula",
    "autumn",
    "business",
    "lemonade",
    "night",
    "coffee",
    "winter",
    "nord",
    "sunset",
]


def ago(value: datetime) -> str:
    """The time since ``value`` in its largest unit: 5 minutes ago, 3 days ago."""
    if timezone.now() - value < timedelta(minutes=1):
        return "just now"
    return f"{timesince(value, depth=1)} ago"


def badge(color: str) -> str:
    """Badge classes for a color. Neutral is a ghost badge, as in the admin list."""
    return "badge-ghost" if color == "neutral" else f"badge-soft badge-{color}"


def environment(**options: Any) -> jinja2.Environment:
    env = formwork_environment(**options)
    env.filters.update(
        {
            "ago": ago,
            "badge": badge,
            "date": date,
            "linebreaks": linebreaks_filter,
            "linebreaksbr": linebreaksbr,
            "pluralize": pluralize,
        },
    )
    env.globals["themes"] = THEMES
    return env
