"""Range widget."""

from __future__ import annotations

from typing import Any

from django import forms

from ._base import _FormworkTemplatesMixin, _ModuleScript


class Range(_FormworkTemplatesMixin, forms.NumberInput):
    """HTML5 range slider styled with DaisyUI.

    A slider cannot show an empty value, or one outside its bounds or steps. A hidden input posts the
    value until the user moves the slider.

    Usage::

        from django_formwork.widgets import Range

        volume = forms.IntegerField(widget=Range(attrs={"min": 0, "max": 100}))
    """

    input_type = "range"
    template_name = "formwork/widgets/range.html"

    class Media:
        js = (_ModuleScript("formwork/widgets/range.js"),)

    def get_context(self, name: str, value: object, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        # Data and htmx attrs go on the hidden input, which fires `input` and `change`.
        attrs = widget["attrs"]
        hidden = {key: val for key, val in attrs.items() if key.startswith(("data-", "hx-"))}
        widget["attrs"] = {key: val for key, val in attrs.items() if key not in hidden}
        widget["hidden"] = {"attrs": hidden | {key: attrs[key] for key in ("disabled", "form") if key in attrs}}
        return context
